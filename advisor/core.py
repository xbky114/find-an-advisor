"""Shared records and student-facing actions."""

import json
import sqlite3
from contextlib import closing
from datetime import date, datetime, timezone
from importlib import import_module
from uuid import uuid4

from .coverage import coverage_summary
from .workspace import database_path, project, record_workspace


COLLECTIONS = (
    "preferences", "interests", "experiences", "teachers", "coverage",
    "materials", "mail_templates", "drafts", "contacts", "notes",
)

CREDENTIAL_FIELDS = {
    "password", "passwd", "pwd", "passphrase", "apppassword", "smtppassword", "imappassword",
    "token", "accesstoken", "refreshtoken", "authtoken", "apitoken", "bearertoken", "idtoken",
    "apikey", "secret", "clientsecret", "apisecret", "privatekey", "authorization",
    "密码", "授权码", "令牌", "密钥",
}


def _check_credentials(value, *, kind=None, redact=False, labels=()):
    """Refuse credential fields on write, omit them from pre-existing JSON on read."""
    if isinstance(value, dict):
        for key in list(value):
            field = str(key).casefold().replace("_", "").replace("-", "").strip()
            if field in CREDENTIAL_FIELDS and key not in labels:
                if not redact:
                    raise ValueError("请移除密码、令牌或密钥等凭据字段")
                del value[key]
            else:
                # In these maps, keys are research topics (e.g. "Token"), not field names.
                topics = (kind, key) in (("coverage", "aliases"), ("teachers", "reviews"))
                _check_credentials(value[key], redact=redact, labels=value.get("targets", ()) if topics else ())
    elif isinstance(value, (list, tuple)):
        for item in value:
            _check_credentials(item, redact=redact)
    return value


def connect() -> sqlite3.Connection:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS records (
        kind TEXT NOT NULL, id TEXT NOT NULL, body TEXT NOT NULL,
        PRIMARY KEY (kind, id)
    )""")
    try:
        record_workspace(path.parent)
    except OSError:
        pass
    return db


def review_evidence(target, review):
    return " · ".join(filter(None, (target, review["reason"], review.get("quote"), review.get("source"))))


def apply_teacher_edits(teacher, directions, evidence, prior_targets):
    edits = {**teacher["legacy_manual"], **teacher["manual"]}
    teacher.update(edits)
    if teacher["match"] != "hit":
        teacher["directions"] = []
        return
    # A list edited for previously considered topics must not hide later matches.
    for field, by_target in (("directions", {d: d for d in directions}), ("evidence", evidence)):
        if field in edits:
            scope = teacher.setdefault("manual_targets", {}).setdefault(field, prior_targets)
            additions = [item for target, item in by_target.items() if target not in scope]
            teacher[field] = list(dict.fromkeys(edits[field] + additions))


def _read_record(row, kind):
    record = _check_credentials(json.loads(row["body"]), kind=kind, redact=True)
    if kind == "teachers" and "manual" in record and "legacy_manual" not in record:
        # The old editor stored student edits and agent overrides in one map.
        # Adapt the in-memory view only; never rewrite a workspace on open.
        record["legacy_manual"] = record["manual"]
        record["manual"] = {}
        if record.get("source") == "manual":
            record["directory_only"] = bool(record.get("url") and not record.get("homepage"))
        else:
            original = record["original"]
            profile = original["url"]
            usable = any(v.get("kind") == "profile" and v.get("url") == profile and v.get("ok")
                         for v in record.get("visits", []))
            record["research_hint"] = bool(original.get("research"))
            original.update(research="", homepage=profile if usable else "")
            record.update(curated={}, research="", homepage=original["homepage"],
                          homepage_candidates=record.get("homepages", []), homepages=[],
                          pending=record.get("targets", []), evidence=[])
            automatic = record.get("automatic", {})
            evidence = {}
            # Legacy keyword evidence included an entire line of raw page text.
            for item in automatic.get("evidence", []):
                target, _, text = item.partition(" · ")
                source = text.rpartition(" · ")[2]
                if target in record["pending"] and source.startswith(("http://", "https://")):
                    evidence[target] = f"{target} · {source}"
            for target, review in record.get("reviews", {}).items():
                evidence[target] = review_evidence(target, review)
            automatic["evidence"] = record["evidence"] = list(evidence.values())
            directions = automatic.get("directions", record.get("directions", []))
            apply_teacher_edits(record, directions, evidence, record["pending"])
    return record


def list_records(db, kind) -> list[dict]:
    rows = db.execute("SELECT body FROM records WHERE kind=? ORDER BY rowid", (kind,))
    return [_read_record(row, kind) for row in rows]


def get_record(db, kind, id) -> dict | None:
    if id is not None and not isinstance(id, str):
        raise ValueError("id 须为字符串")
    row = db.execute("SELECT body FROM records WHERE kind=? AND id=?", (kind, id)).fetchone()
    return _read_record(row, kind) if row else None


def put_record(db, kind, record) -> dict:
    _check_credentials(record, kind=kind)
    if "id" in record and not isinstance(record["id"], str):
        raise ValueError("id 须为字符串")
    record = {**record, "id": record.get("id") or str(uuid4())}
    db.execute(
        """INSERT INTO records (kind, id, body) VALUES (?, ?, ?)
           ON CONFLICT(kind, id) DO UPDATE SET body=excluded.body""",
        (kind, record["id"], json.dumps(record, ensure_ascii=False, allow_nan=False)),
    )
    return record


def delete_record(db, kind, id):
    db.execute("DELETE FROM records WHERE kind=? AND id=?", (kind, id))


def _save(db, kind, data, required=(), *, history=False):
    previous = {}
    if data.get("id"):
        previous = _require(db, kind, data["id"])
    record = {**previous, **data}
    record["updated_at"] = datetime.now(timezone.utc).isoformat()
    for key in required:
        if not isinstance(record.get(key), str) or not record[key].strip():
            raise ValueError(f"{key} 不能为空")
    if history:
        old = previous.pop("history", [])
        record["history"] = old + ([previous] if previous else [])
    return put_record(db, kind, record)


def _require(db, kind, id):
    if isinstance(id, str) and (record := get_record(db, kind, id)):
        return record
    raise ValueError(f"找不到 {kind} 记录，请从 state 获取有效 id")


def _preference(db, data):
    old = _require(db, "preferences", data["id"]) if data.get("id") else {}
    origin = data.get("origin", old.get("origin", "direct"))
    strength = data.get("strength", old.get("strength", "undecided"))
    if origin not in ("direct", "scenario", "experience", "simulation", "inference"):
        raise ValueError("请说明偏好依据 origin")
    if strength not in ("must", "avoid", "prefer", "undecided"):
        raise ValueError("请检查偏好类型 strength")
    confirmed = data.get("confirmed", old.get("confirmed", origin == "direct"))
    if origin != "direct" and "confirmed" not in data and set(data) - {"id"}:
        confirmed = False
    if not isinstance(confirmed, bool):
        raise ValueError("confirmed 须为布尔值")
    changes = dict(data, strength=strength, origin=origin, confirmed=confirmed)
    return _save(db, "preferences", changes, ("dimension",), history=True)


def _contact(db, data):
    fields = {k: v for k, v in data.items() if k not in ("replies", "mail_dir", "draft_id")}
    if data.get("draft_id"):
        draft = _require(db, "drafts", data["draft_id"])
        if (not draft.get("export_path") or not draft.get("mail_dir") or draft["status"] != "draft"
                or fields.get("teacher_id", draft["teacher_id"]) != draft["teacher_id"]
                or fields.get("email", draft["to"]) != draft["to"] or fields.get("id")
                or fields.get("status", "contacted") != "contacted"):
            raise ValueError("请核对实际手动发出的那一份导出草稿")
        fields.update(teacher_id=draft["teacher_id"], email=draft["to"], draft_id=draft["id"],
                      mail_dir=draft["mail_dir"])
        put_record(db, "drafts", dict(draft, status="sent", manual_send=True,
                                       sent_at=datetime.now(timezone.utc).isoformat()))
    if fields.get("teacher_id"):
        teacher = _require(db, "teachers", fields["teacher_id"])
        for key in ("name", "email", "school", "department"):
            fields.setdefault(key, teacher.get(key, ""))
    if not fields.get("id"):
        fields.setdefault("status", "contacted")
    return _save(db, "contacts", fields, ("name",))


def _reply(db, data):
    sentiment = data.get("sentiment", "unclear")
    if sentiment not in ("positive", "unclear", "negative"):
        raise ValueError("回复类型须为 positive、unclear 或 negative")
    if not isinstance(data.get("text"), str) or not data["text"].strip():
        raise ValueError("请保留回复原文 text")
    contact = None
    if data.get("contact_id"):
        contact = _require(db, "contacts", data["contact_id"])
    elif data.get("teacher_id"):
        linked = [c for c in list_records(db, "contacts") if c.get("teacher_id") == data["teacher_id"]]
        if len(linked) > 1:
            raise ValueError("该导师有多条联系记录，请指定 contact_id")
        if linked:
            contact = linked[0]
    if contact is None:
        contact = _contact(db, {k: data[k] for k in ("teacher_id", "name", "email") if k in data})
    reply = {
        "sentiment": sentiment, "text": data["text"],
        "source": data.get("source") or "学生提供", "date": data.get("date") or date.today().isoformat(),
    }
    changes = {"id": contact["id"], "replies": [*contact.get("replies", []), reply]}
    if sentiment == "positive" and contact.get("status", "contacted") == "contacted":
        changes["status"] = "following"
    return _save(db, "contacts", changes)


def _note(db, data):
    old = _require(db, "notes", data["id"]) if data.get("id") else {}
    _require(db, "contacts", data.get("contact_id", old.get("contact_id")))
    fields = {"date": old.get("date") or date.today().isoformat(), **data}
    if fields.get("kind", old.get("kind")) not in ("fact", "intention", "promise", "inference"):
        raise ValueError("请区分事实、意向、承诺和推断")
    if not isinstance(fields.get("conflict", False), bool):
        raise ValueError("conflict 须为布尔值")
    return _save(db, "notes", fields, ("dimension", "source", "text", "date"), history=True)


def _strings(values, name):
    if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
        raise ValueError(f"{name} 须为非空字符串组成的数组")
    return list(dict.fromkeys(values))


def _compare(db, profile, data):
    contacts = list_records(db, "contacts")
    if "contact_ids" in data:
        ids = _strings(data["contact_ids"], "contact_ids")
        contacts = [_require(db, "contacts", key) for key in ids]
    selected = {c["id"] for c in contacts}
    notes = [n for n in list_records(db, "notes") if n["contact_id"] in selected]
    preferences = [p for p in list_records(db, "preferences") if p["confirmed"]]
    dimensions = data.get("dimensions", profile.get("compare_dimensions")) or [
        r["dimension"] for r in preferences + notes
    ]
    rows = []
    for dimension in _strings(dimensions, "dimensions"):
        cells = []
        for contact in contacts:
            items = [n for n in notes if n["contact_id"] == contact["id"] and n["dimension"] == dimension]
            cells.append({
                "contact_id": contact["id"], "notes": items, "unknown": not items,
                "conflict": any(n.get("conflict") for n in items),
                "needs_review": len({n["text"].strip() for n in items}) > 1,
            })
        rows.append({
            "dimension": dimension, "cells": cells,
            "preferences": [p for p in preferences if p["dimension"] == dimension],
        })
    return {"contacts": contacts, "rows": rows}


def _interview(db, data):
    contact = _require(db, "contacts", data.get("contact_id"))
    query = {"contact_ids": [contact["id"]]}
    if "dimensions" in data:
        query["dimensions"] = data["dimensions"]
    items = []
    for row in _compare(db, {}, query)["rows"]:
        cell = row["cells"][0]
        if cell["conflict"] or cell["needs_review"]:
            reason = "核实冲突"
        elif cell["unknown"]:
            reason = "尚未了解"
        elif not any(n["kind"] in ("fact", "promise") for n in cell["notes"]):
            reason = "核实意向或推断"
        else:
            continue
        items.append({
            "dimension": row["dimension"], "reason": reason,
            "preferences": row["preferences"], "notes": cell["notes"],
        })
    return {"contact": contact, "items": items}


def teacher_counts(rows):
    """Use the same effective fields in saved reports and read-only legacy views."""
    active = [t for t in rows if not t.get("archived")]
    counts = {result: sum(t.get("match") == result for t in active) for result in ("hit", "miss", "unknown")}
    counts["retained"] = len(rows) - len(active)
    counts["homepages_confirmed"] = sum(bool(t.get("curated", {}).get("homepage")) for t in active)
    counts["pending"] = sum(bool(t.get("pending")) for t in active)
    counts["missing"] = {key: sum(not t.get(key) for t in active)
                         for key in ("name", "title", "research", "email", "homepage")}
    return counts


def run(action: str, data: dict) -> dict:
    if not isinstance(action, str) or not isinstance(data, dict):
        raise ValueError("action 须为字符串，data 须为对象")
    module = action.partition(".")[0]
    if module in {"discovery", "materials", "mail"}:
        return import_module("." + module, __package__).handle(action, data)

    with closing(connect()) as db, db:
        db.execute("BEGIN" if action in {"context", "state", "compare", "interview.prepare"} else "BEGIN IMMEDIATE")
        profile = get_record(db, "profile", "me") or {}
        if action == "state":
            records = {key: list_records(db, key) for key in COLLECTIONS}
            from .mail import has_stale_mail_files, prune_deleted_mail_files
            if has_stale_mail_files(records):
                db.commit()
                db.execute("BEGIN IMMEDIATE")
                prune_deleted_mail_files(db)
                records["mail_templates"] = list_records(db, "mail_templates")
                records["materials"] = list_records(db, "materials")
            departments = {}
            for row in records["teachers"]:
                if row.get("source") != "manual":
                    departments.setdefault((row.get("school"), row.get("department")), []).append(row)
            for report in records["coverage"]:
                unit = (report.get("school"), report.get("department"))
                report.update(teacher_counts(departments.get(unit, [])))
            return {"profile": profile, **records, "coverage_summary": coverage_summary(records["coverage"])}
        if action == "context":
            result = {"profile": profile}
            for kind in ("preferences", "interests"):
                result[kind] = list_records(db, kind)
                for row in result[kind]:
                    row.pop("history", None)
            return result
        if action == "profile.update":
            if "expected_updated_at" in data:
                data = data.copy()
                if data.pop("expected_updated_at") != profile.get("updated_at"):
                    raise ValueError("档案已在其他位置更新，请刷新数据并重新核对经历。")
            if "compare_dimensions" in data:
                _strings(data["compare_dimensions"], "compare_dimensions")
            projects = data.get("projects", [])
            if not isinstance(projects, list) or not all(isinstance(p, dict) for p in projects):
                raise ValueError("projects 须为项目对象数组")
            return put_record(db, "profile", {
                **profile, **data, "id": "me", "updated_at": datetime.now(timezone.utc).isoformat()
            })
        if action == "preference.update":
            return _preference(db, data)
        if action == "interest.update":
            return _save(db, "interests", data, ("direction",))
        if action == "experience.update":
            if data.get("interest_id"):
                _require(db, "interests", data["interest_id"])
            row = _save(db, "experiences", {k: v for k, v in data.items() if k != "workspace"}, ("direction",))
            if not row.get("workspace"):
                label = row.get("project_name") or row.get("route") or row["direction"]
                row["workspace"] = str(project("experience", str(label)[:28]))
                put_record(db, "experiences", row)
            return row
        if action == "contact.update":
            contact = _contact(db, data)
            if contact.get("mail_dir"):
                from .mail import sync_ledger
                sync_ledger(db, contact["mail_dir"])
            return contact
        if action == "contact.reply":
            return _reply(db, data)
        if action == "note.update":
            return _note(db, data)
        if action == "compare":
            return _compare(db, profile, data)
        if action == "interview.prepare":
            return _interview(db, data)
        raise ValueError(f"不支持的操作 {action}")
