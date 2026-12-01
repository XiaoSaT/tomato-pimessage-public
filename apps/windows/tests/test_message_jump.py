from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from message_jump import Presence, digest, jump_message, local_match, presence_record, resolve_target
from native_desktops import DesktopError
from pi_windows import PiTarget, PiWindows


HERE = Presence(11, "instance-a", "a"*64, "b"*64, digest("项目 A"))
ORIGIN = HERE.project, HERE.session


class MessageJumpTests(unittest.TestCase):
    def test_presence_rejects_stale_or_reused_process(self):
        record = {"version": 1, "pid": 11, "projectId": HERE.project, "sessionId": HERE.session,
                  "labelHash": HERE.label_hash, "instanceId": HERE.instance, "updatedAt": 20000}
        self.assertEqual(HERE, presence_record(record, 11, 22000, 10000))
        self.assertIsNone(presence_record({**record, "labelHash": "raw title"}, 11, 22000, 10000))
        self.assertIsNone(presence_record(record, 11, 40000, 10000))
        self.assertIsNone(presence_record(record, 11, 22000, 21000))
        self.assertIsNone(presence_record(record, 12, 22000, 10000))

    def test_same_project_or_same_label_is_not_enough(self):
        other = replace(HERE, pid=12, session="c"*64)
        with self.assertRaisesRegex(DesktopError, "session_not_running"):
            local_match(ORIGIN, [other])
        with self.assertRaisesRegex(DesktopError, "session_ambiguous"):
            local_match(ORIGIN, [HERE, other])
        self.assertEqual(HERE, local_match(ORIGIN, [HERE, replace(other, label_hash=digest("另一个标题"))]))

    def test_rechecks_identity_after_finding_terminal(self):
        term = PiTarget(21, 39, "desktop-guid", "π - 项目 A", (10,))
        desktops = Mock(); desktops.snapshot.return_value = {"desktops": [{"id": "desktop-guid"}]}
        pi = Mock(); pi.find.return_value = [term]
        self.assertEqual(replace(term, strict_title=True), resolve_target(ORIGIN, desktops, pi, lambda: [HERE]))
        pi.find.assert_called_with({"desktop-guid"})
        with self.assertRaisesRegex(DesktopError, "session_not_running"):
            resolve_target(ORIGIN, desktops, pi, Mock(side_effect=[[HERE], []]))
        pi.find.return_value = [term, replace(term, hwnd=22)]
        with self.assertRaisesRegex(DesktopError, "session_ambiguous"):
            resolve_target(ORIGIN, desktops, pi, lambda: [HERE])
        desktops.switch_to.assert_not_called()

    def test_strict_identity_rejects_reused_tab_title(self):
        backend = PiWindows.__new__(PiWindows)
        backend.automation = lambda: nullcontext("uia")
        backend.tab_roots = lambda _: [21]
        backend.tab_elements = lambda *_: nullcontext([nullcontext("element")])
        backend.tab_title = Mock(return_value="π - 其他会话")
        backend.tab_id = Mock(return_value=(10,))
        self.assertFalse(backend.find_tab(PiTarget(21, 39, "desktop-guid", "π - 项目 A", (10,), True)))
        backend.tab_id.assert_not_called()

    def test_never_switches_without_local_origin(self):
        desktop, pi = Mock(), Mock()
        with self.assertRaisesRegex(DesktopError, "origin_missing"):
            jump_message({"project": "项目 A"}, desktops=desktop, pi=pi)
        desktop.switch_to.assert_not_called()
        pi.jump.assert_not_called()
