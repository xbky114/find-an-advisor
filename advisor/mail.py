"""Draft and review one-person messages before authorizing any delivery."""
import asyncio
import hashlib
import json
import mimetypes
import os
import re
from email.message import EmailMessage
from email.policy import SMTP
from uuid import uuid4
from collections import deque
from contextlib import closing
from datetime import datetime, timezone
from tempfile import TemporaryDirectory
from pathlib import Path

from .core import connect, database_path, delete_record, get_record, list_records, put_record


def _ids(values):
    if not isinstance(values, list) or not all(isinstance(i, str) and i for i in values):
        raise ValueError("请提供有效的记录 ID 数组")
    return list(dict.fromkeys(values))


def _get(db, kind, key):
    if isinstance(key, str) and (row := get_record(db, kind, key)):
        return row
    raise ValueError(f"找不到 {kind} 记录，请刷新后重试")


def _letter(db, key):
    letter = _get(db, "materials", key)
    if letter.get("kind") != "letter":
        raise ValueError("请选择已制作的套磁信")
    return letter["teacher_id"], {k: letter[k] for k in ("salutation", "subject", "body")}


def _identity(teacher, address):
    # Cross appointments may share a mailbox or a personal site. Names alone never suffice.
    keys = {"id:" + teacher["id"]}
    for email in (address, teacher.get("email")):
        if isinstance(email, str) and email:
            keys.add("mail:" + email.strip().casefold())
    for page in (teacher.get("homepage"), teacher.get("url"), *teacher.get("homepages", [])):
        if isinstance(page, str) and page.startswith(("https://", "http://")):
            keys.add("page:" + page.split("://")[1].rstrip("/"))
    return keys


_TITLE = r"(?:老师|副?教授|博士|副?研究员|院士)"


def _greeting(name):
    name = name.strip()
    return name + ("您好！" if re.search(_TITLE + "$", name) else "老师您好！")


def _greeting_matches(greeting, name):
    name = re.sub(_TITLE + "$", "", name.strip()).strip()
    if not name or not greeting.strip() or len(greeting.splitlines()) != 1:
        return False
    if greeting == _greeting(name):
        return True
    if re.match(r"[\u3400-\u9fff]", name):
        title = re.escape(name) + "|" + re.escape(name[0])
        return bool(re.fullmatch(fr"(?:尊敬的)?(?:{title}){_TITLE}[，, ]*(?:您好|你好)?[!！。,:：， ]*", greeting))
    full = re.sub(r"^(?:professor|prof\.?|dr\.?)\s+", "", name, flags=re.I)
    names = re.escape(full) + "|" + re.escape(full.split()[-1])
    return bool(re.fullmatch(
        fr"(?:(?:dear|hello|hi)\s+)?(?:(?:professor|prof\.?|dr\.?)\s+)?(?:{names})[,!: ]*",
        greeting.strip(), re.I,
    ))


def _check(db, drafts):
    contacts = set()
    for item in list_records(db, "contacts"):
        teacher = get_record(db, "teachers", item.get("teacher_id")) or {"id": ""}
        contacts.update(_identity(teacher, item.get("email")))
    reserved = set()
    for prior in list_records(db, "drafts"):
        if prior["status"] in {"sending", "sent", "uncertain"}:
            reserved.update(prior.get("delivery_keys", []))
    seen = set()
    for draft in drafts:
        teacher = _get(db, "teachers", draft["teacher_id"])
        address = draft["to"]
        keys = _identity(teacher, address)
        issues = []
        if teacher.get("archived"):
            issues.append("导师已归档，请在当前名单核实身份并重新准备草稿")
        if not re.fullmatch(r"[\w%+'-]+(?:\.[\w%+'-]+)*@[\w-]+(?:\.[\w-]+)+", address):
            issues.append("邮箱缺失或无效，请核实单一地址")
        elif (teacher.get("email") or "").strip().casefold() != address.casefold():
            issues.append("名单邮箱缺失或与草稿不符，请先在导师名单核实并补正邮箱，再核对草稿")
        if not _greeting_matches(draft["salutation"], teacher["name"]) or not draft["body"].startswith(draft["salutation"]):
            issues.append("称谓与导师或正文不符")
        if not draft["subject"].strip() or re.search(r"[\r\n\x00]", draft["subject"]) or not draft["body"].strip():
            issues.append("请核对主题和正文")
        for i in draft["attachments"]:
            material = _get(db, "materials", i)
            path = Path(material["path"])
            if material["kind"] not in ("cv", "ppt") or material.get("teacher_id") not in (None, teacher["id"]):
                issues.append("附件类型或所属导师不符")
            elif not path.is_file() or not path.stat().st_size:
                issues.append("附件缺失或为空")
        if draft["status"] in {"sending", "sent", "uncertain"} or keys & reserved:
            issues.append("已发送、正在发送或结果待核实，禁止重复投递")
        if keys & contacts:
            issues.append("已有联系记录")
        if keys & seen:
            issues.append("本批次收件人可能重复，请核对邮箱与个人网址")
        if not issues:
            seen.update(keys)
        draft["issues"] = issues
        put_record(db, "drafts", draft)
    return drafts


def _edit(db, data):
    draft = _get(db, "drafts", data.get("id"))
    if draft["status"] not in {"draft", "failed"}:
        raise ValueError("这封邮件已提交，请先核实投递状态")
    if "letter_id" in data:
        teacher_id, text = _letter(db, data["letter_id"])
        if draft["teacher_id"] != teacher_id:
            raise ValueError("套磁信与导师不匹配")
        draft.update(text)
    for field in ("to", "salutation", "subject", "body"):
        if field in data:
            if not isinstance(data[field], str):
                raise ValueError("邮件内容须为文本")
            draft[field] = data[field]
    if "attachments" in data:
        draft["attachments"] = _ids(data["attachments"])
    draft.pop("export_path", None)
    draft["revision"] = draft.get("revision", 0) + 1
    return _check(db, [draft])[0]


def _prepare(db, data):
    if "teacher_ids" in data and "scope" not in data:
        teachers = [_get(db, "teachers", i) for i in _ids(data["teacher_ids"])]
        if any(t.get("archived") for t in teachers):
            raise ValueError("所选导师已归档，请核对当前名单")
    elif data.get("scope") == "hits" and "teacher_ids" not in data:
        teachers = [t for t in list_records(db, "teachers")
                    if t.get("match") == "hit" and not t.get("archived")]
    else:
        raise ValueError("请指定本次要联系的 teacher_ids，或用 scope=hits 选择全部命中者")
    profile = get_record(db, "profile", "me") or {}
    letters = {}
    for key in _ids(data.get("letter_ids", [])):
        target, text = _letter(db, key)
        if target in letters or target not in {t["id"] for t in teachers}:
            raise ValueError("请为入选导师每人指定至多一封套磁信")
        letters[target] = text
    drafts = []
    for teacher in teachers:
        greeting = _greeting(teacher["name"])
        body = (f"{greeting}\n\n想请教您，组里近期是否有适合本科生参与的科研工作？"
                f"如果方便，也想了解入门需要做哪些准备。感谢您的时间！\n\n{profile.get('name', '')}")
        address = teacher.get("email") or ""
        draft = dict(teacher_id=teacher["id"], to=address, salutation=greeting, body=body,
                     subject="咨询本科生参与科研的机会", attachments=_ids(data.get("attachments", [])), status="draft")
        draft.update(letters.get(teacher["id"], {}))
        drafts.append(put_record(db, "drafts", draft))
    return {"drafts": _check(db, drafts)}


def _batch(db, values):
    ids = _ids(values)
    if not ids:
        raise ValueError("请选择要审核的草稿")
    drafts = _check(db, [_get(db, "drafts", i) for i in ids])
    # One read per material, shared across this operation. These same bytes are
    # used for export or delivery, even if the original changes after comparison.
    files = {}
    teachers = {}
    materials = {}
    for draft in drafts:
        teacher = _get(db, "teachers", draft["teacher_id"])
        teachers[teacher["id"]] = {k: teacher.get(k, "") for k in
                                    ("name", "school", "department", "email", "url", "homepage", "homepages")}
        for key in draft["attachments"]:
            if key not in materials:
                item = _get(db, "materials", key)
                materials[key] = {k: item.get(k) for k in ("kind", "path", "teacher_id")}
            if not draft["issues"] and key not in files:
                path = Path(materials[key]["path"])
                files[key] = (path, path.read_bytes())
    config = os.getenv("FAA_MAIL_MCP", "")
    batch = {"drafts": drafts, "eligible": [d["id"] for d in drafts if not d["issues"]],
             "teachers": teachers, "materials": materials, "configured": bool(config)}
    signatures = {key: (str(path), hashlib.sha256(raw).hexdigest()) for key, (path, raw) in files.items()}
    payload = json.dumps([batch, signatures, config], sort_keys=True)
    return batch, files, hashlib.sha256(payload.encode()).hexdigest()


def _export(db, draft, files):
    message = EmailMessage(policy=SMTP)
    message["X-Unsent"] = "1"
    message["To"] = draft["to"]
    message["Subject"] = draft["subject"]
    message.set_content(draft["body"])
    for key in draft["attachments"]:
        path, raw = files[key]
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        kind, subtype = mime.split("/", 1)
        message.add_attachment(raw, maintype=kind, subtype=subtype, filename=path.name)
    folder = database_path().parent / "outbox"
    folder.mkdir(exist_ok=True, mode=0o700)
    output = folder / (uuid4().hex + ".eml")
    with output.open("xb") as stream:
        stream.write(message.as_bytes())
    draft["export_path"] = str(output)
    put_record(db, "drafts", draft)


def _outcome(response, address):
    """Wh1isper 1.20.2 can report a failed SMTP delivery with MCP isError=false."""
    line = response.content[0].text if len(response.content) == 1 and response.content[0].type == "text" else ""
    target = re.escape(address)
    if not response.is_error:
        if re.fullmatch(fr"Email sent successfully to {target}(?: with \d+ attachment\(s\))?(?:\. Message-Id: <[^>]+>)?", line):
            return "sent"
        # A failed Sent copy never reverses a successful SMTP submission.
        if line.startswith(f"Email delivery [succeeded: {address}; "):
            return "sent"
        if re.match(fr"Email delivery \[failed: {target}(?: \([a-z-]+\))?; sent-copy:", line):
            return "failed"
    elif "Recipient(s) not in allowlist" in line:
        return "failed"
    return "uncertain"


def _record(db, draft, status):
    draft["status"] = status
    draft.pop("error", None)
    if status == "sent":
        draft["sent_at"] = datetime.now(timezone.utc).isoformat()
        teacher = _get(db, "teachers", draft["teacher_id"])
        put_record(db, "contacts", {
            "teacher_id": teacher["id"], "name": teacher["name"], "email": draft["to"],
            "school": teacher.get("school", ""), "department": teacher.get("department", ""),
            "status": "contacted", "draft_id": draft["id"], "updated_at": draft["sent_at"],
        })
    elif status == "failed":
        draft["error"] = "发送被拒，请核实邮箱、发件权限及收件人白名单"
    else:
        draft["error"] = "投递结果不明，请查发件箱或联系服务商，不要直接重发"
    put_record(db, "drafts", draft)
    db.commit()


async def _deliver(db, result, pending, files):
    from mcp import ClientSession, StdioServerParameters, stdio_client

    config = json.loads(os.environ["FAA_MAIL_MCP"])
    account = config["account_name"]
    if not isinstance(account, str) or not account.strip():
        raise ValueError("请在本机选择发件账户")
    server = StdioServerParameters(command=config["command"], args=config["args"])
    with TemporaryDirectory() as temp, open(os.devnull, "w") as errlog:
        paths = {}
        for key, (source, content) in files.items():
            directory = Path(temp) / uuid4().hex
            directory.mkdir()
            copy = directory / source.name
            copy.write_bytes(content)
            paths[key] = str(copy)
        async with stdio_client(server, errlog=errlog) as streams:
            async with ClientSession(*streams, read_timeout_seconds=60) as client:
                await client.initialize()
                catalog = await client.list_tools()
                required = {"account_name", "recipients", "subject", "body", "attachments"}
                if not any(t.name == "send_email" and required <= set(t.input_schema.get("properties", {}))
                           for t in catalog.tools):
                    raise ValueError("所选服务没有兼容的 send_email 工具")
                if any(t.name == "list_available_accounts" for t in catalog.tools):
                    accounts = await client.call_tool("list_available_accounts", {})
                    rows = accounts.structured_content
                    if isinstance(rows, dict):
                        rows = rows.get("result")
                    if accounts.is_error or not isinstance(rows, list) or not any(
                        row.get("account_name") == account and row.get("can_send") is True for row in rows
                    ):
                        raise ValueError("发件账户不可用")
                while pending:
                    draft = pending.popleft()
                    response = await client.call_tool("send_email", {
                        "account_name": account, "recipients": [draft["to"]],
                        "subject": draft["subject"], "body": draft["body"],
                        "attachments": [paths[key] for key in draft["attachments"]],
                    })
                    status = _outcome(response, draft["to"])
                    _record(db, draft, status)
                    result[status] += 1


def _finish(db, batch, files, send=False):
    result = dict(sent=0, failed=0, uncertain=0, exported=0, drafts=batch["drafts"])
    outgoing = [d for d in batch["drafts"] if d["id"] in batch["eligible"]]
    if outgoing and send and batch["configured"]:
        for draft in outgoing:
            teacher = _get(db, "teachers", draft["teacher_id"])
            draft["delivery_keys"] = sorted(_identity(teacher, draft["to"]))
            # A fresh attempt invalidates other approvals even after an identical rejection.
            draft["revision"] = draft.get("revision", 0) + 1
            draft["status"] = "sending"
            put_record(db, "drafts", draft)
        db.commit()
        pending = deque(outgoing)
        try:
            asyncio.run(_deliver(db, result, pending, files))
        except Exception:
            # Any request lacking a receipt may already have been accepted.
            # Only untouched recipients are safe to export as unsent drafts.
            for draft in outgoing:
                if draft["status"] == "sending" and draft not in pending:
                    _record(db, draft, "uncertain")
                    result["uncertain"] += 1
            for draft in pending:
                draft["status"] = "draft"
                draft.pop("delivery_keys", None)
                draft["error"] = "邮件服务不可用，已导出未发送草稿"
        outgoing = pending
    for draft in outgoing:
        _export(db, draft, files)
        result["exported"] += 1
    return result


_FIELDS = {
    "mail.prepare": {"scope", "teacher_ids", "attachments", "letter_ids"},
    "mail.update": {"id", "letter_id", "to", "salutation", "subject", "body", "attachments"},
    "mail.review": {"draft_ids"},
    "mail.export": {"draft_ids"},
    "mail.send": {"review_id", "confirm"},
}


def handle(action, data):
    if action not in _FIELDS or data.keys() - _FIELDS[action]:
        raise ValueError("不支持的邮件操作或参数")
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if action == "mail.prepare":
            return _prepare(db, data)
        if action == "mail.update":
            return _edit(db, data)
        if action == "mail.review":
            batch, _, version = _batch(db, data.get("draft_ids"))
            review = put_record(db, "mail_reviews", {"draft_ids": data["draft_ids"], "version": version})
            return {**batch, "review_id": review["id"]}
        if action == "mail.export":
            batch, files, _ = _batch(db, data.get("draft_ids"))
            return _finish(db, batch, files)
        if action == "mail.send":
            if data.get("confirm") is not True:
                raise ValueError("仅在学生明确确认本批次后才能发送")
            review = _get(db, "mail_reviews", data.get("review_id"))
            batch, files, version = _batch(db, review["draft_ids"])
            if version != review["version"]:
                raise ValueError("草稿、导师、附件或发送配置已变更，请重新审核确认")
            delete_record(db, "mail_reviews", review["id"])
            return _finish(db, batch, files, send=True)
        raise ValueError("不支持的邮件操作")


handle_web = handle
