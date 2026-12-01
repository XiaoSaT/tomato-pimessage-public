"""Native Tomato PiMessage message window and hidden Windows notification listener."""

import argparse
from datetime import datetime
from hashlib import sha256
import logging
from logging.handlers import RotatingFileHandler
import os
import re
import sqlite3
import threading
import time
import tkinter as tk
from queue import Empty, Queue

from inbox_view import InboxView
from message_jump import JUMP_ERRORS, jump_message
from native_desktops import DesktopError
from notify_store import KINDS, MAX_SEQ, Store, data_path, web_inbox
from notify_windows import SCHEME, ensure_watcher, register_toasts, send, send_events, set_app_identity, single_watcher
from panel_view import enable_dpi_awareness
from window_activation import Activation, raise_window, window_owner

SYNC_INTERVAL = 12
ERROR_TEXT = {
    "not_paired": "尚未配对。请先运行 scripts/web_inbox.py pair。",
    "authorization_rejected": "订阅凭据已失效，请重新配对。",
    "credential_unavailable": "无法解密配对凭据，请使用完成配对的 Windows 用户。",
    "upstream_unavailable": "暂时无法连接 Tomato PiMessage，后台会自动重试。",
    "rate_limited": "服务暂时限流，稍后会重试。",
    "toast_disabled": "Windows 已禁用 Tomato PiMessage 通知。请检查「设置 → 系统 → 通知」。",
    "toast_unavailable": "Windows 未接受通知。请检查通知设置，或发送一条测试提醒。",
}


def log_to_file():
    path = data_path().with_name("desktop-inbox.log")
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(path, maxBytes=100_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])


def watch():
    with single_watcher() as owner:
        if not owner:
            return
        log_to_file()
        store = Store()
        store.initialize()
        store.set("watch_pid", os.getpid())
        logging.info("Native inbox listener started (PID %d)", os.getpid())
        last_error = None
        while True:
            try:
                credential = web_inbox.Credential.load()
                scope = sha256((credential.base + "\0" + credential.token).encode()).hexdigest()
                events = store.sync(lambda after: web_inbox.fetch_history(credential, after), scope=scope)
                if last_error:
                    logging.info("Inbox sync recovered")
                last_error = None
            except Exception as exc:
                code = getattr(exc, "code", "")
                code = code if code in ERROR_TEXT else "sync_failed"
                if code != last_error:
                    logging.warning("Inbox sync failed: %s", code)
                    store.set("error", code)
                last_error = code
                events = []
            if events and store.status()[3]:
                try:
                    register_toasts()
                    error = send_events(events)
                except (OSError, RuntimeError):
                    error = "toast_unavailable"
                store.set("toast_error", error)
                if error:
                    logging.warning("Native notification failed: %s", error)
            time.sleep(SYNC_INTERVAL)


def format_time(ms, pattern="%m-%d %H:%M"):
    try:
        return datetime.fromtimestamp(ms / 1000).strftime(pattern) if ms else "—"
    except (OSError, OverflowError, ValueError):
        return "—"


def seq_from_uri(uri):
    match = re.fullmatch(re.escape(SCHEME) + r":(?:inbox|message/([1-9][0-9]{0,15}))", uri, re.IGNORECASE)
    if not match or (match[1] and int(match[1]) > MAX_SEQ):
        raise ValueError("invalid notification link")
    return int(match[1]) if match[1] else None


class Inbox:
    """Point the paper-style window at the existing local cache and notification settings."""

    STEP = 60

    def __init__(self, root, store, selected=None):
        self.root, self.store, self.selected = root, store, selected
        self.pending_selection = selected
        self.state = (None, 0, "", True, "")
        self.data_key = None
        self.messages = []
        self.filter_name = "all"
        self.query = ""
        self.limit = self.STEP
        self.feedback = ""
        self.test_result, self.jump_result = Queue(), Queue()
        self.jump_seq = None
        self.timer = self.test_timer = self.jump_timer = None
        self.view = InboxView(root, self)
        root.bind("<F5>", lambda _: self.refresh(force=True))
        root.bind("<Destroy>", self.close, add="+")
        self.refresh(force=True)
        self.timer = root.after(1800, self.tick)

    def close(self, event):
        if event.widget is self.root:
            for timer in (self.timer, self.test_timer, self.jump_timer):
                if timer is not None:
                    self.root.after_cancel(timer)

    def tick(self):
        self.refresh()
        self.timer = self.root.after(1800, self.tick)

    def refresh(self, force=False):
        try:
            state = self.store.status()
            if not force and state == self.state:
                return
            cursor, unread, *_ = state
            data_key = (cursor, unread)
            if force or self.data_key != data_key:
                messages = self.store.messages(limit=1000)
                self.messages = [{
                    **row,
                    "display_time": format_time(row["received"]),
                    "full_time": format_time(row["received"], "%Y/%m/%d %H:%M"),
                    "query_text": " ".join((row["project"], row["summary"], KINDS[row["kind"]])).casefold(),
                } for row in messages]
                self.data_key = data_key
            self.state = state
        except (sqlite3.Error, OSError, ValueError):
            self.render()
            return
        if self.pending_selection is not None:
            seq = self.pending_selection
            if self.find(seq) is not None:
                self.pending_selection = None
                self.feedback = ""
                self.choose(seq)
                return
            self.selected = None
            if self.state[0] is not None and seq <= self.state[0]:
                self.pending_selection = None
                self.feedback = "该消息已不在本机保留范围内。"
            else:
                self.feedback = "正在同步这条提醒…"
        self.render()

    def activate(self, seq):
        if seq is not None:
            self.pending_selection = seq
            self.refresh(force=True)
        raise_window(self.root)

    def find(self, seq):
        return next((row for row in self.messages if row["seq"] == seq), None)

    def render(self, reveal=False):
        cursor, unread, error, alerts, toast_error = self.state
        waiting = sum(row["kind"] == "waiting" for row in self.messages)
        stamp = format_time(self.messages[0]["received"], "%H:%M") if self.messages else "—"
        self.view.overview(cursor is not None, unread, waiting, stamp, len(self.messages), error, alerts)
        notice = self.feedback or ERROR_TEXT.get(error, "同步失败，后台将自动重试。" if error else "")
        if not notice:
            notice = ERROR_TEXT.get(toast_error, "") if alerts else "已暂停系统通知，消息仍会同步。"
        self.view.feedback(notice)
        rows = [row for row in self.messages if (self.filter_name != "unread" or not row["read"])
                and (self.filter_name != "waiting" or row["kind"] == "waiting") and self.query in row["query_text"]]
        if cursor is None:
            empty = ("暂不可用", "连接恢复后会自动检查消息。") if error else ("正在同步", "请稍等，正在检查 Tomato PiMessage 收件箱。")
        elif self.query:
            empty = ("没有匹配的消息", "换一个关键词试试。")
        elif self.filter_name == "unread":
            empty = ("没有未读消息", "可以到「全部」查看历史消息。")
        elif self.filter_name == "waiting":
            empty = ("没有待处理事项", "Pi 需要你操作时，提醒会出现在这里。")
        else:
            empty = ("收件箱暂时为空", "Pi 发出新提醒后会自动显示在这里。")
        self.view.render_rows(rows[:self.limit], self.selected, self.filter_name, empty, len(rows) > self.limit, reveal)
        self.view.render_detail(self.find(self.selected))
        self.view.set_jump(self.jump_seq)

    def jump(self, seq):
        row = self.find(seq)
        if self.jump_seq is not None or row is None:
            return
        self.jump_seq = seq
        self.feedback = "正在定位发出这条消息的 Pi 会话…"
        self.render()

        def run():
            try:
                result = jump_message(row)
                if not result.tab_selected:
                    message = "Windows 已切换桌面，但未能确认终端标签，请检查原会话。"
                elif not result.focused:
                    message = "已到原会话所在桌面，Windows 未将终端置顶。"
                else:
                    message = "已跳转到发出这条消息的 Pi 会话。"
            except DesktopError as exc:
                message = JUMP_ERRORS.get(exc.code, "Windows 暂时无法切换到这条消息对应的会话。")
            except Exception:
                message = "暂时无法完成桌面跳转，请稍后重试。"
            self.jump_result.put(message)

        threading.Thread(target=run, daemon=True, name="message-desktop-jump").start()
        self.jump_timer = self.root.after(60, self.jump_done)

    def jump_done(self):
        try:
            self.feedback = self.jump_result.get_nowait()
        except Empty:
            self.jump_timer = self.root.after(60, self.jump_done)
            return
        self.jump_timer = self.jump_seq = None
        self.render()

    def choose(self, seq):
        row = self.find(seq)
        if row is None:
            return
        self.selected = seq
        if not row["read"]:
            try:
                self.store.mark_read(seq)
                row["read"] = True
            except (OSError, sqlite3.Error):
                self.feedback = "暂时无法保存已读状态，请稍后再试。"
            else:
                self.refresh()
        self.render(reveal=True)

    def back(self):
        self.selected = None
        self.render()
        self.view.feed.canvas.focus_set()

    def mark_all(self):
        try:
            self.store.mark_read()
        except (OSError, sqlite3.Error):
            self.feedback = "暂时无法保存已读状态，请稍后再试。"
            self.render()
        else:
            self.feedback = ""
            self.refresh(force=True)

    def set_filter(self, name):
        self.filter_name, self.selected, self.limit = name, None, self.STEP
        self.render()
        self.view.feed.canvas.yview_moveto(0)

    def search(self, query):
        self.query = query.strip().casefold()
        self.limit = self.STEP
        self.render()
        self.view.feed.canvas.yview_moveto(0)

    def load_more(self):
        self.limit += self.STEP
        self.render()

    def toggle_alerts(self):
        try:
            enabled = self.store.status()[3]
            self.store.set("alerts", "off" if enabled else "on")
            self.store.set("toast_error", "")
        except (OSError, sqlite3.Error):
            self.feedback = "暂时无法保存通知设置，请稍后再试。"
            self.render()
        else:
            self.feedback = ""
            self.refresh(force=True)

    def test(self):
        self.view.hero.test.state(["disabled"])
        self.feedback = "正在发送本机测试提醒…"
        self.render()

        def run():
            try:
                register_toasts()
                result = send("Tomato PiMessage · 测试提醒", "这是一条本机提醒，不会访问通知服务器。")
            except Exception:
                result = "toast_unavailable"
            self.test_result.put(result)

        threading.Thread(target=run, daemon=True).start()
        self.test_timer = self.root.after(120, self.test_done)

    def test_done(self):
        try:
            result = self.test_result.get_nowait()
        except Empty:
            self.test_timer = self.root.after(120, self.test_done)
            return
        self.test_timer = None
        self.view.hero.test.state(["!disabled"])
        self.feedback = ERROR_TEXT.get(result, "Windows 已接收测试通知。若没有横幅，请查看通知中心或勿扰设置。")
        self.render()

def run_window(activation, selected):
    with activation.registered():
        store = Store()
        store.initialize()
        ensure_watcher()
        set_app_identity()
        enable_dpi_awareness()
        root = tk.Tk()
        inbox = Inbox(root, store, selected)

        def receive_activation():
            present, seq = activation.take()
            if present:
                inbox.activate(seq)
            root.after(200, receive_activation)

        root.after(0, receive_activation)
        root.mainloop()
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--watch", action="store_true")
    modes.add_argument("--inbox", action="store_true")
    modes.add_argument("--uri")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("Windows is required")
    if args.watch:
        try:
            watch()
        except Exception as exc:
            logging.error("Native inbox listener stopped: %s", type(exc).__name__)
            return 1
        return 0
    try:
        selected = seq_from_uri(args.uri) if args.uri else None
    except ValueError:
        return
    activation = Activation.for_session()
    with window_owner() as owner:
        if owner:
            return run_window(activation, selected)
        activation.post(selected)
    # If the other process closes just after receiving the launch, the new
    # process can take over. The mutex still prevents a second live window.
    for _ in range(6):
        if not activation.request.exists():
            break
        with window_owner() as owner:
            if owner:
                return run_window(activation, None)
        time.sleep(.05)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
