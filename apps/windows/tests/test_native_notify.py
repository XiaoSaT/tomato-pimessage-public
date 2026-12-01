from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from xml.etree.ElementTree import fromstring

from inbox_view import JUMP_LABEL, PAGE
from native_desktops import DesktopError
from native_inbox import Inbox, seq_from_uri
from notify_store import Store, fetch_batch
from notify_windows import SCHEME, send_events, toast_xml
from pi_windows import PiJump


def event(seq, kind="ready", relates=None):
    result = {"seq": seq, "eventId": f"{seq:032x}", "kind": kind, "receivedAt": 1770000000000,
              "project": "example & work", "summary": "do not include me in the toast"}
    if relates:
        result["relatesTo"] = relates
    return result


def page(latest, events, oldest=1, more=False):
    return {"latestSeq": latest, "oldestSeq": oldest, "events": events, "hasMore": more}


class InboxStoreTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "inbox.sqlite3", crypt=lambda data, **_: data[::-1])
        self.store.initialize()

    def test_historical_messages_show_without_toast_and_read_is_persisted(self):
        first = {**event(1), "projectId": "a"*64, "sessionId": "b"*64}
        self.assertEqual([], self.store.sync(lambda _: page(1, [first])))
        self.assertEqual((1, 1, "", True, ""), self.store.status())
        cached = self.store.messages()[0]
        for key in ("summary", "projectId", "sessionId"):
            self.assertEqual(first[key], cached[key])
        self.assertEqual(first["eventId"], cached["event_id"])
        self.store.mark_read(1)
        self.assertEqual(0, self.store.status()[1])
        self.assertTrue(self.store.messages()[0]["read"])

    def test_new_events_alert_once_across_pagination_and_ignore_resolved_wait(self):
        self.store.sync(lambda _: page(1, [event(1)]))
        waiting, ready = event(2, "waiting"), event(4)
        resolved = event(3, "waiting_resolved", waiting["eventId"])
        feed = {1: page(4, [waiting], more=True), 2: page(4, [resolved, ready]), 4: page(4, [])}
        self.assertEqual([ready], self.store.sync(feed.__getitem__))
        self.assertEqual([], self.store.sync(feed.__getitem__))
        self.assertEqual(["ready", "waiting_resolved", "ready"], [e["kind"] for e in self.store.messages()])
        self.store.mark_read()
        self.assertEqual(0, self.store.status()[1])

    def test_muted_sync_and_reset_are_silent(self):
        self.store.sync(lambda _: page(5, [event(5)]))
        self.store.set("alerts", "off")
        self.assertEqual([], self.store.sync(lambda _: page(6, [event(6)])))
        self.assertEqual(2, self.store.status()[1])
        self.store.set("alerts", "on")
        self.assertEqual([], self.store.sync(lambda _: page(2, [event(2)])))
        self.assertEqual([2], [e["seq"] for e in self.store.messages()])

    def test_repairing_different_server_starts_a_new_local_history(self):
        self.store.sync(lambda _: page(1, [event(1)]), scope="synthetic-a")
        self.store.mark_read()
        calls = []
        def new_server(after):
            calls.append(after)
            return page(1, [{**event(1), "eventId": "f" * 32, "summary": "other server"}])
        self.assertEqual([], self.store.sync(new_server, scope="synthetic-b"))
        self.assertEqual([0], calls)
        self.assertEqual("other server", self.store.messages()[0]["summary"])
        self.assertFalse(self.store.messages()[0]["read"])

    def test_invalid_server_page_does_not_advance_cursor(self):
        self.store.sync(lambda _: page(1, [event(1)]))
        with self.assertRaisesRegex(ValueError, "invalid_response"):
            self.store.sync(lambda _: page(2, [event(1)]))
        self.assertEqual(1, self.store.cursor())
        with self.assertRaisesRegex(ValueError, "invalid_response"):
            fetch_batch(lambda _: page(2, [], more=True), 0)


@unittest.skipUnless(sys.platform == "win32", "requires Windows Tk")
class PaperInboxTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.errors = []
        self.root.report_callback_exception = lambda *error: self.errors.append(error)
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "inbox.sqlite3", crypt=lambda data, **_: data)
        self.store.initialize()
        ready = event(1)
        ready["project"] = "项目甲"
        ready["summary"] = "结论摘要：结果已更新。"
        waiting = event(2, "waiting")
        closed = event(3, "waiting")
        self.store.sync(lambda _: page(4, [ready, waiting, closed, event(4, "waiting_resolved", closed["eventId"])]))

    def test_web_style_overview_search_waiting_filter_and_read(self):
        inbox = Inbox(self.root, self.store)
        self.root.update_idletasks()
        self.assertEqual(PAGE, self.root.cget("bg"))
        self.assertEqual(["3", "1"], [item.value for item in inbox.view.metrics[:2]])
        inbox.set_filter("waiting")
        self.assertEqual([2], [row["seq"] for row in inbox.view.feed.rows])
        inbox.set_filter("all")
        inbox.search("结果已更新")
        self.assertEqual([1], [row["seq"] for row in inbox.view.feed.rows])
        inbox.choose(1)
        self.assertEqual("项目甲", inbox.view.project.cget("text"))
        self.assertIn("结论摘要", inbox.view.summary.get("1.0", "end"))
        self.assertEqual(2, self.store.status()[1])
        self.assertFalse(self.errors)

    def drain_jump(self, inbox):
        deadline = time.monotonic()+2
        while inbox.jump_seq is not None and time.monotonic() < deadline:
            self.root.update()
            time.sleep(.01)
        self.assertIsNone(inbox.jump_seq)

    def test_row_and_detail_jump_buttons_use_their_own_notification(self):
        inbox = Inbox(self.root, self.store)
        self.root.update_idletasks()
        feed = inbox.view.feed
        with (patch.object(feed.canvas, "winfo_width", return_value=800),
              patch("native_inbox.jump_message", return_value=PiJump("fake", True, True)) as jump):
            left, top, right, bottom = feed.jump_box(800)
            with patch.object(feed.canvas, "canvasy", side_effect=lambda y: y):
                feed.click(SimpleNamespace(x=(left+right)//2, y=(top+bottom)//2))
            self.drain_jump(inbox)
            self.assertEqual(3, jump.call_args.args[0]["seq"])
            self.assertEqual(3, self.store.status()[1])  # Jumping is not marking read.
            self.assertIsNone(inbox.selected)
            inbox.choose(1)
            self.assertEqual(JUMP_LABEL, inbox.view.detail_jump.cget("text"))
            jump.side_effect = DesktopError("session_not_running")
            inbox.view.detail_jump.invoke()
            self.drain_jump(inbox)
            self.assertEqual(1, jump.call_args.args[0]["seq"])
        self.assertIn("找不到这条消息", inbox.feedback)
        self.assertFalse(self.errors)

    def test_reused_window_focuses_and_selects_notification_when_it_arrives(self):
        inbox = Inbox(self.root, self.store, selected=1)
        self.root.update_idletasks()
        with patch("native_inbox.raise_window") as foreground:
            inbox.activate(None)
            self.assertEqual(1, inbox.selected)
            inbox.activate(5)
            self.assertIsNone(inbox.selected)
            self.assertEqual(5, inbox.pending_selection)
            self.assertEqual(2, foreground.call_count)
            foreground.assert_called_with(self.root)
        self.store.sync(lambda _: page(5, [event(5)]))
        inbox.refresh()
        self.assertEqual(5, inbox.selected)
        self.assertIsNone(inbox.pending_selection)
        self.assertTrue(inbox.view.has_detail)
        self.assertFalse(self.errors)

    def test_notification_selection_and_narrow_back(self):
        inbox = Inbox(self.root, self.store, selected=2)
        self.root.update_idletasks()
        self.assertTrue(inbox.view.has_detail)
        self.assertEqual(2, self.store.status()[1])
        inbox.view.resize(SimpleNamespace(widget=self.root, width=inbox.view.skin.px(555)))
        self.assertTrue(inbox.view.narrow)
        self.assertFalse(inbox.view.feed_col.grid_info())
        self.assertTrue(inbox.view.detail_col.grid_info())
        inbox.back()
        self.assertFalse(inbox.view.has_detail)
        self.assertTrue(inbox.view.feed_col.grid_info())
        self.assertFalse(inbox.view.detail_col.grid_info())
        self.assertFalse(self.errors)


class ToastTests(unittest.TestCase):
    def test_toast_only_exposes_project_and_routes_to_local_message(self):
        with patch("notify_windows.send") as send:
            send_events([event(7)])
            title, body, seq, _ = send.call_args.args
        xml = fromstring(toast_xml(title, body, seq))
        self.assertEqual("protocol", xml.get("activationType"))
        self.assertEqual(7, seq_from_uri(xml.get("launch")))
        self.assertEqual(["Tomato PiMessage · 本轮结束", "example & work"], [node.text for node in xml.findall(".//text")])
        self.assertIsNone(seq_from_uri(f"{SCHEME}:inbox"))
        for uri in (f"{SCHEME}:message/1&shell=foo", f"{SCHEME}:message/9999999999999999", "https://example.com"):
            with self.assertRaises(ValueError):
                seq_from_uri(uri)
