"""SQLite: nhãn gán trên web, lịch sử kiểm chứng, hàng đợi duyệt phép ghi, tác vụ nền.

Không thay thế các file benchmark/nhãn hiện có (Excel, *.jsonl); chỉ thêm dữ liệu mới của hệ thống.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS labels (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,              -- traversal | construction
  item_id TEXT NOT NULL,
  annotator TEXT NOT NULL,
  label TEXT NOT NULL,
  note TEXT,
  source TEXT NOT NULL DEFAULT 'web',   -- web | review
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(kind, item_id, annotator)
);
CREATE TABLE IF NOT EXISTS verify_calls (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,              -- traversal | construction
  critic TEXT NOT NULL,
  client TEXT,
  request TEXT NOT NULL,
  verdict TEXT,
  reason TEXT,
  reason_code TEXT,
  error TEXT,
  latency_ms INTEGER,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS review (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source TEXT NOT NULL,            -- offline (benchmark) | verify (dịch vụ) | agent
  ref TEXT NOT NULL,               -- id phép ghi trong benchmark, hoặc id lời gọi kiểm chứng
  critic TEXT NOT NULL,
  critic_verdict TEXT,
  critic_reason_code TEXT,
  critic_reason TEXT,
  payload TEXT NOT NULL,           -- {write, evidence, provenance, question}
  status TEXT NOT NULL DEFAULT 'pending',   -- pending | approved | rejected
  decision_label TEXT,             -- SUPPORTED | UNSUPPORTED | WRONG
  reviewer TEXT,
  note TEXT,
  applied_edge TEXT,
  created_at TEXT NOT NULL,
  decided_at TEXT,
  UNIQUE(source, ref, critic)
);
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,              -- eval | agent
  params TEXT NOT NULL,
  status TEXT NOT NULL,            -- queued | running | done | error
  message TEXT,
  result TEXT,
  log TEXT,
  created_at TEXT NOT NULL,
  finished_at TEXT
);
"""


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class DB:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        with self.lock:
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    def execute(self, sql: str, params=()) -> sqlite3.Cursor:
        with self.lock:
            cur = self.conn.execute(sql, params)
            self.conn.commit()
            return cur

    def query(self, sql: str, params=()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def one(self, sql: str, params=()) -> dict | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    # ---------- nhãn ----------
    def upsert_label(self, kind, item_id, annotator, label, note=None, source="web"):
        t = now()
        self.execute(
            """INSERT INTO labels(kind, item_id, annotator, label, note, source, created_at, updated_at)
               VALUES(?,?,?,?,?,?,?,?)
               ON CONFLICT(kind, item_id, annotator) DO UPDATE SET label=excluded.label, note=excluded.note,
                 source=excluded.source, updated_at=excluded.updated_at""",
            (kind, item_id, annotator, label, note, source, t, t))

    def delete_label(self, kind, item_id, annotator):
        self.execute("DELETE FROM labels WHERE kind=? AND item_id=? AND annotator=?", (kind, item_id, annotator))

    def labels_of(self, kind, annotator) -> dict:
        return {r["item_id"]: r for r in self.query(
            "SELECT * FROM labels WHERE kind=? AND annotator=?", (kind, annotator))}

    def annotators(self, kind=None) -> list[str]:
        if kind:
            rows = self.query("SELECT DISTINCT annotator FROM labels WHERE kind=? ORDER BY annotator", (kind,))
        else:
            rows = self.query("SELECT DISTINCT annotator FROM labels ORDER BY annotator")
        return [r["annotator"] for r in rows]


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def loads(text):
    return json.loads(text) if text else None
