"""Local Tomato PiMessage inbox, using the read-only subscription paired on this PC."""

from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[1] / "scripts"))  # Same checkout, no external project.
import web_inbox
KINDS = {"ready": "本轮结束", "failed": "本轮出错", "cancelled": "已取消", "waiting": "需要你操作",
         "waiting_resolved": "等待已解除"}
EVENT_ID = re.compile(r"[a-f0-9]{32,64}")
HASH_ID = re.compile(r"[a-f0-9]{64}")
MAX_SEQ = (1 << 53) - 1


def protect(data, *, decrypt=False):
    return web_inbox.Credential.protect(data, decrypt=decrypt)


def data_path():
    return Path(os.environ["LOCALAPPDATA"]) / "TomatoPiMessage" / "desktop-inbox.sqlite3"


def int_in(value, low, high):
    return type(value) is int and low <= value <= high


def valid_event(item, oldest, latest):
    return (isinstance(item, dict) and isinstance(item.get("eventId"), str) and EVENT_ID.fullmatch(item["eventId"])
            and isinstance(item.get("kind"), str) and item["kind"] in KINDS
            and int_in(item.get("seq"), oldest, latest) and int_in(item.get("receivedAt"), 0, 253402214399999)
            and all(isinstance(item.get(k), str) and len(item[k]) <= 2048 for k in ("project", "summary"))
            and (item["kind"] != "waiting_resolved" or isinstance(item.get("relatesTo"), str)
                 and EVENT_ID.fullmatch(item["relatesTo"])))


def event_origin(event):
    project, session = event.get("projectId"), event.get("sessionId")
    if all(isinstance(value, str) and HASH_ID.fullmatch(value) for value in (project, session)):
        return {"projectId": project, "sessionId": session}
    return {}


def fetch_batch(fetch, previous):
    cursor, reset, events = previous or 0, False, []
    for i in range(15):
        page = fetch(cursor)
        if not isinstance(page, dict):
            raise ValueError("invalid_response")
        latest, oldest, items = page.get("latestSeq"), page.get("oldestSeq"), page.get("events")
        if not (int_in(latest, 0, MAX_SEQ) and int_in(oldest, 1, latest + 1) and type(page.get("hasMore")) is bool
                and isinstance(items, list) and len(items) <= 100 and all(valid_event(e, oldest, latest) for e in items)):
            raise ValueError("invalid_response")
        if latest < cursor:
            if i:
                raise ValueError("invalid_response")
            cursor, reset = 0, True
        for item in items:
            if item["seq"] <= cursor:
                raise ValueError("invalid_response")
            cursor = item["seq"]
            events.append(item)
        if not page["hasMore"]:
            return latest, oldest, reset, [event for event in events if event["seq"] >= oldest]
        if not items:
            raise ValueError("invalid_response")
    raise ValueError("invalid_response")


class Store:
    def __init__(self, path=None, crypt=protect):
        self.path = data_path() if path is None else Path(path)
        self.crypt = crypt

    @contextmanager
    def connection(self, readonly=False):
        if readonly:
            address = self.path.resolve().as_uri() + "?mode=ro"
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            address = str(self.path)
        with closing(sqlite3.connect(address, timeout=0.2, uri=readonly)) as db:
            db.row_factory = sqlite3.Row
            with db:
                yield db

    def initialize(self):
        with self.connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS events (
                    id TEXT PRIMARY KEY, seq INTEGER UNIQUE NOT NULL, kind TEXT NOT NULL,
                    relates TEXT, received INTEGER NOT NULL, read INTEGER NOT NULL DEFAULT 0, content BLOB NOT NULL
                );
                CREATE INDEX IF NOT EXISTS resolution ON events(relates) WHERE relates IS NOT NULL;
            """)

    @staticmethod
    def get(db, key, fallback=None):
        row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else fallback

    @staticmethod
    def put(db, key, value):
        db.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))

    def set(self, key, value):
        with self.connection() as db:
            self.put(db, key, value)

    @staticmethod
    def db_cursor(db):
        value = Store.get(db, "cursor")
        return int(value) if value is not None else None

    def cursor(self):
        with self.connection(readonly=True) as db:
            return self.db_cursor(db)

    def status(self):
        with self.connection(readonly=True) as db:
            unread = db.execute("SELECT COUNT(*) FROM events WHERE read=0 AND kind!='waiting_resolved'").fetchone()[0]
            return (self.db_cursor(db), unread, self.get(db, "error", ""), self.get(db, "alerts", "on") == "on",
                    self.get(db, "toast_error", ""))

    def reset_scope(self, scope):
        """Use a new timeline when the URL or paired credential changes."""
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if self.get(db, "scope") != scope:
                db.execute("DELETE FROM events")
                db.execute("DELETE FROM meta WHERE key='cursor'")
                self.put(db, "scope", scope)

    def sync(self, fetch, scope=None):
        if scope is not None:
            self.reset_scope(scope)
        previous = self.cursor()
        latest, oldest, reset, events = fetch_batch(fetch, previous)
        # Encrypt message contents on this Windows user's behalf, keeping only
        # delivery metadata and read flags unencrypted. No summary in logs/toasts.
        rows = [(e["eventId"], e["seq"], e["kind"], e.get("relatesTo") if e["kind"] == "waiting_resolved" else None,
                 e["receivedAt"], self.crypt(json.dumps({"project": e["project"], "summary": e["summary"],
                                                        **event_origin(e)}).encode("utf-8")))
                for e in events]
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if self.db_cursor(db) != previous or (scope is not None and self.get(db, "scope") != scope):
                return []  # Another consumer already committed this range or changed the server.
            if reset:
                db.execute("DELETE FROM events")
            db.execute("DELETE FROM events WHERE seq < ?", (oldest,))
            db.executemany("INSERT OR IGNORE INTO events(id,seq,kind,relates,received,content) VALUES(?,?,?,?,?,?)", rows)
            self.put(db, "cursor", latest)
            self.put(db, "error", "")
            if previous is None or reset or self.get(db, "alerts", "on") != "on":
                return []  # First sync and replaced server histories are silent.
            resolved = {row[0] for row in db.execute("SELECT relates FROM events WHERE relates IS NOT NULL")}
            return [e for e in events if e["seq"] > previous and e["kind"] != "waiting_resolved"
                    and not (e["kind"] == "waiting" and e["eventId"] in resolved)]

    def messages(self, limit=80, unread_only=False, selected=None):
        with self.connection(readonly=True) as db:
            rows = db.execute("""
                SELECT e.*, CASE WHEN e.kind='waiting' AND EXISTS (SELECT 1 FROM events r WHERE r.relates=e.id)
                   THEN 'waiting_resolved' ELSE e.kind END AS display_kind
                FROM events e WHERE e.kind!='waiting_resolved' AND ((?=0 OR e.read=0) OR e.seq=?)
                ORDER BY (e.seq=?) DESC, e.seq DESC LIMIT ?
            """, (unread_only, selected, selected, limit)).fetchall()
        result = []
        for row in rows:
            info = json.loads(self.crypt(row["content"], decrypt=True))
            result.append({**info, "event_id": row["id"], "seq": row["seq"], "kind": row["display_kind"],
                           "read": bool(row["read"]), "received": row["received"]})
        return sorted(result, key=lambda row: row["seq"], reverse=True)

    def mark_read(self, seq=None):
        with self.connection() as db:
            db.execute("UPDATE events SET read=1 WHERE kind!='waiting_resolved' AND read=0 AND (? IS NULL OR seq=?)", (seq, seq))


def unread_badge():
    try:
        return Store().status()[1]
    except (sqlite3.Error, KeyError, OSError, ValueError):
        return 0
