"""Local, single-user SQLite store shared by the HTTP service and CLI."""

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

DEFAULT_DB = Path(__file__).with_name("practice.sqlite3")
QUIZ_FILE = Path(__file__).with_name("quiz_records.json")


@contextmanager
def database(*, write=False):
    db = sqlite3.connect(os.getenv("QUIZ_DB", str(DEFAULT_DB)), timeout=5)
    db.row_factory = sqlite3.Row
    try:
        with db:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
    finally:
        db.close()


def initialize():
    with database() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
            CREATE TABLE IF NOT EXISTS sessions (
                quiz_id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                question TEXT NOT NULL,
                source_hash TEXT NOT NULL,
                mode TEXT NOT NULL,
                line_number INTEGER,
                expires REAL NOT NULL,
                owner TEXT,
                lease_until REAL,
                response TEXT
            );
            CREATE INDEX IF NOT EXISTS session_expiry ON sessions(expires);
            CREATE TABLE IF NOT EXISTS attempts (
                id INTEGER PRIMARY KEY,
                quiz_id TEXT UNIQUE,
                payload TEXT NOT NULL
            );
        """)


def insert_record(db, record):
    saved = {**record, "created_at": datetime.now(UTC).isoformat(timespec="seconds")}
    db.execute(
        "INSERT INTO attempts(quiz_id, payload) VALUES (?, ?)",
        (record.get("quiz_id"), json.dumps(saved, ensure_ascii=False)),
    )


def save_quiz_record(record: dict) -> None:
    initialize()
    with database(write=True) as db:
        insert_record(db, record)


def latest() -> dict | None:
    with database() as db:
        row = db.execute("SELECT payload FROM attempts ORDER BY id DESC LIMIT 1").fetchone()
    return json.loads(row["payload"]) if row else None


def load_latest_quiz_record() -> dict | None:
    """CLI can still display the old local history before the first new attempt."""
    initialize()
    record = latest()
    if record or "QUIZ_DB" in os.environ or not QUIZ_FILE.exists():
        return record
    records = json.loads(QUIZ_FILE.read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise TypeError("练习记录文件内容必须是列表")
    return records[-1] if records else None
