"""Shared records and student-facing actions."""

import json
import os
import sqlite3
from contextlib import closing
from importlib import import_module
from pathlib import Path
from uuid import uuid4


COLLECTIONS = (
    "preferences", "interests", "experiences", "teachers", "coverage",
    "materials", "drafts", "contacts", "notes",
)


def connect() -> sqlite3.Connection:
    path = Path(os.getenv("FAA_DB") or Path.home() / ".find-an-advisor" / "advisor.sqlite3").expanduser()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS records (
        kind TEXT NOT NULL, id TEXT NOT NULL, body TEXT NOT NULL,
        PRIMARY KEY (kind, id)
    )""")
    return db


def list_records(db, kind) -> list[dict]:
    rows = db.execute("SELECT body FROM records WHERE kind=? ORDER BY rowid", (kind,))
    return [json.loads(row["body"]) for row in rows]


def get_record(db, kind, id) -> dict | None:
    row = db.execute("SELECT body FROM records WHERE kind=? AND id=?", (kind, id)).fetchone()
    return json.loads(row["body"]) if row else None


def put_record(db, kind, record) -> dict:
    record = {**record, "id": record.get("id") or str(uuid4())}
    if not isinstance(record["id"], str):
        raise ValueError("id 须为字符串")
    db.execute(
        """INSERT INTO records (kind, id, body) VALUES (?, ?, ?)
           ON CONFLICT(kind, id) DO UPDATE SET body=excluded.body""",
        (kind, record["id"], json.dumps(record, ensure_ascii=False, allow_nan=False)),
    )
    return record


def delete_record(db, kind, id):
    db.execute("DELETE FROM records WHERE kind=? AND id=?", (kind, id))


def run(action: str, data: dict) -> dict:
    if not isinstance(action, str) or not isinstance(data, dict):
        raise ValueError("action 须为字符串，data 须为对象")
    module = action.partition(".")[0]
    if module in {"discovery", "materials", "mail"}:
        return import_module("." + module, __package__).handle(action, data)

    with closing(connect()) as db, db:
        db.execute("BEGIN" if action == "state" else "BEGIN IMMEDIATE")
        profile = get_record(db, "profile", "me") or {}
        if action == "state":
            return {"profile": profile, **{key: list_records(db, key) for key in COLLECTIONS}}
        if action == "profile.update":
            return put_record(db, "profile", {**profile, **data, "id": "me"})
        raise ValueError(f"不支持的操作 {action}")

