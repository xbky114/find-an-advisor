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

from . import mail_files, mail_service
from .core import connect, delete_record, get_record, list_records, put_record
from .workspace import project
from .materials import (ATTACHMENT_FORMATS, attachment_selection, finish_batch_letter,
                        letter_text, preview_batch_letter)


def _ids(values):
    if not isinstance(values, list) or not all(isinstance(i, str) and i for i in values):
        raise ValueError("请提供有效的记录 ID 数组")
    return list(dict.fromkeys(values))


def _get(db, kind, key):
    if isinstance(key, str) and (row := get_record(db, kind, key)):
        return row
    raise ValueError(f"找不到 {kind} 记录，请刷新后重试")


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


def _greeting(name, language=None):
    name = name.strip()
    if language == "en":
        return f"Dear {name},"
    title = name if re.search(_TITLE + "$", name) else name + "老师"
    return f"尊敬的{title}：" if language == "zh" else title + "您好！"


def _greeting_matches(greeting, name):
    if not name.strip() or not greeting.strip() or len(greeting.splitlines()) != 1:
        return False
    if any(greeting == _greeting(name, language) for language in (None, "zh", "en")):
        return True
    name = re.sub(_TITLE + "$", "", name.strip()).strip()
    if not name:
        return False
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
        if not mail_service.ADDRESS.fullmatch(address):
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
            if material["kind"] not in ATTACHMENT_FORMATS or material.get("teacher_id") not in (None, teacher["id"]):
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


def _editable(db, key):
    draft = _get(db, "drafts", key)
    if draft["status"] not in {"draft", "failed"}:
        raise ValueError("这封邮件已提交，请先核实投递状态")
    draft.pop("export_path", None)
    draft["revision"] = draft.get("revision", 0) + 1
    return draft


def _edit(db, data):
    draft = _editable(db, data.get("id"))
    for field in ("to", "salutation", "subject", "body"):
        if field in data:
            if not isinstance(data[field], str):
                raise ValueError("邮件内容须为文本")
            draft[field] = data[field]
    if "attachments" in data:
        draft["attachments"] = list(attachment_selection(db, data["attachments"]))
    return _check(db, [draft])[0]


def _set_attachments(db, data):
    drafts = [_editable(db, key) for key in _ids(data.get("draft_ids"))]
    if not drafts:
        raise ValueError("请勾选要统一设置附件的草稿")
    files = attachment_selection(db, data.get("attachments"), shared=len(drafts) > 1)
    for draft in drafts:
        draft["attachments"] = list(files)
    return {"drafts": _check(db, drafts)}


def _current_template(db, data):
    template = get_record(db, "mail_templates", data.get("template_id"))
    if not template:
        raise ValueError("请先保存本批邮件模板。已生成群发数据的模板不能重复使用")
    if type(data.get("revision")) is not int or data["revision"] != template["revision"]:
        raise ValueError("模板版本已变化，请重新查看最新版")
    return template


def _template_files(db, template):
    files = attachment_selection(db, template["attachments"])
    owners = {m["teacher_id"] for m in files.values() if m.get("teacher_id")}
    if template.get("teacher_id"):
        owners.add(template["teacher_id"])
    if len(owners) > 1:
        raise ValueError("请核对导师专属附件，群发只能用通用附件")
    copies = {}
    for key, item in files.items():
        path = Path(item["path"])
        if not path.is_file() or not path.stat().st_size:
            raise ValueError("模板附件缺失或为空，请重新选择")
        copies[key] = (path, path.read_bytes())
    return copies, owners


def _hashes(files):
    return {key: hashlib.sha256(raw).hexdigest() for key, (_, raw) in files.items()}


def _save_template(db, data):
    previous = None
    if "letter" in data:
        if set(data) != {"letter"}:
            raise ValueError("首次提交只需提供写作任务和模板内容")
        task, text = preview_batch_letter(db, data["letter"])
        if get_record(db, "mail_templates", task["id"]):
            raise ValueError("该任务已有模板，请按最新版本修改")
        template = dict(text, id=task["id"], task_id=task["id"], attachments=task["attachment_ids"])
        template["mail_dir"] = Path(task["workspace"]).name
        if task.get("teacher_id"):
            template["teacher_id"] = task["teacher_id"]
    else:
        if "template_id" in data or "revision" in data:
            template = _current_template(db, data)
            previous = template["attachment_hashes"]
            if data.get("from_file") is True:
                template.update(mail_files.read_template(template["mail_dir"]))
        else:
            template = {"attachments": [], "primary_language": "zh"}
        for key in ("subject", "body", "attachments"):
            if key in data:
                template[key] = data[key]
        template.update(letter_text(template, template["primary_language"]))
    files, _ = _template_files(db, template)
    if not template.get("mail_dir"):
        template["mail_dir"] = project("email_drafts").name
    mail_files.write(template["mail_dir"], template, files, previous)
    template.update(attachments=list(files), attachment_hashes=_hashes(files),
                    status="editing", revision=template.get("revision", 0) + 1)
    return put_record(db, "mail_templates", template)


def _validate_template(db, template):
    if template.get("task_id"):
        preview_batch_letter(db, {"task_id": template["task_id"], "result": template})
    files, owners = _template_files(db, template)
    if _hashes(files) != template["attachment_hashes"]:
        raise ValueError("模板附件内容已变化，请核对文件后重新保存并定稿")
    if template.get("mail_dir"):
        mail_files.validate(template)
    return owners


def _finalize(db, data):
    template = _current_template(db, data)
    if data.get("confirm") is not True:
        raise ValueError("请先和学生核对完整模板，明确同意后再定稿")
    _validate_template(db, template)
    template["status"] = "finalized"
    return put_record(db, "mail_templates", template)


def has_stale_mail_files(records):
    return (
        any(t.get("mail_dir") and not mail_files.template_exists(t["mail_dir"])
            for t in records.get("mail_templates", ()))
        or any(m.get("kind") == "letter" and m.get("path") and not Path(m["path"]).is_file()
               for m in records.get("materials", ()))
    )


def prune_deleted_mail_files(db):
    removed = 0
    for template in list_records(db, "mail_templates"):
        if template.get("mail_dir") and not mail_files.template_exists(template["mail_dir"]):
            delete_record(db, "mail_templates", template["id"])
            if template.get("task_id"):
                delete_record(db, "material_tasks", template["task_id"])
            removed += 1
    for task in list_records(db, "material_tasks"):
        if task.get("kind") == "letter" and task.get("workspace") and not Path(task["workspace"]).is_dir():
            delete_record(db, "material_tasks", task["id"])
    for item in list_records(db, "materials"):
        if item.get("kind") == "letter" and item.get("path") and not Path(item["path"]).is_file():
            delete_record(db, "materials", item["id"])
            removed += 1
    return removed


def _mail_dir_in_use(db, name):
    return (
        any(t.get("mail_dir") == name for t in list_records(db, "mail_templates"))
        or any(d.get("mail_dir") == name for d in list_records(db, "drafts"))
        or any(c.get("mail_dir") == name for c in list_records(db, "contacts"))
        or any(m.get("kind") == "letter" and Path(m.get("path", "")).parent.name == name
               and Path(m.get("path", "")).is_file()
               for m in list_records(db, "materials"))
    )


def _delete_template(db, data):
    template = get_record(db, "mail_templates", data.get("template_id"))
    if not template:
        raise ValueError("找不到该邮件模板，可能已删除或已生成群发数据")
    if "revision" in data and (type(data["revision"]) is not int or data["revision"] != template["revision"]):
        raise ValueError("模板版本已变化，请刷新后重试")
    delete_record(db, "mail_templates", template["id"])
    if template.get("task_id"):
        delete_record(db, "material_tasks", template["task_id"])
    if (name := template.get("mail_dir")) and not _mail_dir_in_use(db, name):
        mail_files.remove_template(name, template.get("attachment_hashes"))
    return {"deleted": template["id"]}


def _prepare(db, data):
    template = _current_template(db, data)
    if template["status"] != "finalized":
        raise ValueError("请先确认当前版本的模板并定稿，再生成群发数据")
    if "teacher_ids" in data and "scope" not in data:
        teachers = [_get(db, "teachers", i) for i in _ids(data["teacher_ids"])]
        if any(t.get("archived") for t in teachers):
            raise ValueError("所选导师已归档，请核对当前名单")
    elif data.get("scope") == "hits" and "teacher_ids" not in data:
        teachers = [t for t in list_records(db, "teachers")
                    if t.get("match") == "hit" and not t.get("archived")]
    else:
        raise ValueError("请指定本次要联系的 teacher_ids，或用 scope=hits 选择全部命中者")
    if not teachers:
        raise ValueError("请先选择至少一位收件人，已定稿模板仍可使用")
    owners = _validate_template(db, template)
    if owners and owners != {t["id"] for t in teachers}:
        raise ValueError("单人任务或专属附件只能用于指定导师，群发请使用通用附件")
    if not template.get("mail_dir"):
        raise ValueError("请重新保存旧版模板，再定稿")
    if template.get("task_id"):
        finish_batch_letter(db, template)
    batch_id = uuid4().hex
    drafts = []
    for teacher in teachers:
        greeting = _greeting(teacher["name"], template["primary_language"])
        draft = dict(batch_id=batch_id, mail_dir=template["mail_dir"], teacher_id=teacher["id"], to=teacher.get("email") or "",
                     template_id=template["id"], template_revision=template["revision"],
                     attachments=template["attachments"], status="draft", salutation=greeting,
                     subject=template["subject"], body=f"{greeting}\n\n{template['body']}")
        drafts.append(put_record(db, "drafts", draft))
    delete_record(db, "mail_templates", template["id"])
    return {"batch_id": batch_id, "drafts": _check(db, drafts)}


def _batch(db, values):
    ids = _ids(values)
    if not ids:
        raise ValueError("请选择要审核的草稿")
    drafts = _check(db, [_get(db, "drafts", i) for i in ids])
    outgoing = [d for d in drafts if not d["issues"]]
    if len({frozenset(d["attachments"]) for d in outgoing}) > 1:
        raise ValueError("本批次附件不一致，请先统一设置附件或分批处理，再重新审核")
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
    batch = {"drafts": drafts, "eligible": [d["id"] for d in outgoing],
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
    output = mail_files.export_path(draft, _get(db, "teachers", draft["teacher_id"]))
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
            "mail_dir": draft["mail_dir"],
        })
    elif status == "failed":
        draft["error"] = "发送被拒，请核实邮箱、发件权限及收件人白名单"
    else:
        draft["error"] = "投递结果不明，请查发件箱或联系服务商，不要直接重发"
    put_record(db, "drafts", draft)
    db.commit()
    if status == "sent":
        try:
            sync_ledger(db, draft["mail_dir"])
        except (OSError, ValueError) as exc:
            draft["error"] = f"已发送，记录表暂未更新，关闭占用文件后执行 mail.sync。{exc}"
            put_record(db, "drafts", draft)
            db.commit()


def sync_ledger(db, name):
    contacts = [c for c in list_records(db, "contacts") if c.get("mail_dir") == name]
    mail_files.ledger(name, contacts)


async def _deliver(db, result, pending, files):
    config = mail_service.service_config()
    account = config["account_name"]
    with TemporaryDirectory() as temp:
        paths = {}
        for key, (source, content) in files.items():
            directory = Path(temp) / uuid4().hex
            directory.mkdir()
            copy = directory / source.name
            copy.write_bytes(content)
            paths[key] = str(copy)
        async with mail_service.session(config) as client:
            tools = await mail_service.send_tools(client)
            if "send_email" not in tools:
                raise ValueError("所选服务没有兼容的 send_email 工具")
            if "list_available_accounts" in tools:
                row = await mail_service.selected_account(client, account)
                if not row or row.get("can_send") is not True:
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
    mail_files.prepare_delivery(outgoing, files)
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
    "mail.template": {"letter", "template_id", "revision", "subject", "body", "attachments", "from_file"},
    "mail.delete_template": {"template_id", "revision"},
    "mail.sync": set(),
    "mail.finalize": {"template_id", "revision", "confirm"},
    "mail.prepare": {"scope", "teacher_ids", "template_id", "revision"},
    "mail.update": {"id", "to", "salutation", "subject", "body", "attachments"},
    "mail.attachments": {"draft_ids", "attachments"},
    "mail.review": {"draft_ids"},
    "mail.export": {"draft_ids"},
    "mail.send": {"review_id", "confirm"},
}


def handle(action, data):
    if action == "mail.check":
        return mail_service.check(data)
    if action not in _FIELDS or data.keys() - _FIELDS[action]:
        raise ValueError("不支持的邮件操作或参数")
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if action == "mail.sync":
            prune_deleted_mail_files(db)
            names = set()
            for contact in list_records(db, "contacts"):
                if name := contact.get("mail_dir"):
                    try:
                        mail_files.folder(name)
                    except ValueError:
                        continue
                    names.add(name)
            for name in names:
                sync_ledger(db, name)
            for draft in list_records(db, "drafts"):
                if draft["status"] == "sent" and draft.get("error", "").startswith("已发送，记录表暂未更新"):
                    draft.pop("error")
                    put_record(db, "drafts", draft)
            return {"updated": len(names)}
        if action == "mail.template":
            return _save_template(db, data)
        if action == "mail.delete_template":
            return _delete_template(db, data)
        if action == "mail.finalize":
            return _finalize(db, data)
        if action == "mail.prepare":
            return _prepare(db, data)
        if action == "mail.update":
            return _edit(db, data)
        if action == "mail.attachments":
            return _set_attachments(db, data)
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


def handle_web(action, data):
    if action == "mail.check":
        raise ValueError("请从本机命令行运行邮件配置检查")
    if action == "mail.template" and "letter" in data:
        raise ValueError("请从本机命令行提交套磁信写作任务")
    return handle(action, data)
