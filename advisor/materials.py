"""Explicit material handoff for the main agent. Nothing here sends email."""
import hashlib
import os
import re
import subprocess
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath

from . import cv, mail_files
from .core import connect, get_record, put_record, delete_record
from .workspace import available, directory, project

LETTER_TEMPLATE = Path(__file__).resolve().parents[1] / "references" / "email-template.md"
BACKGROUND = "name school major grade gpa rank courses skills honors language".split()
PROJECT = ("name type role contribution method methods difficulty solution "
           "result results outcome date start end period").split()
LETTER_PROJECT = PROJECT + "institution lab advisor research".split()
ATTACHMENT_FORMATS = {
    "cv": (".pdf", ".docx"),
    "ppt": (".pdf", ".pptx"),
    "transcript": (".pdf", ".docx", ".xlsx", ".jpg", ".jpeg", ".png"),
    "other": (".pdf", ".docx", ".pptx", ".xlsx", ".jpg", ".jpeg", ".png"),
}


def _facts(obj, fields):
    result = {}
    for key in fields:
        value = obj.get(key)
        if isinstance(value, list):
            value = [v for v in value if type(v) in (str, int, float)]
        if type(value) in (str, int, float, list) and value not in ("", []):
            result[key] = value
    return result


def _student_input(db, kind):
    profile = get_record(db, "profile", "me") or {}
    fields = BACKGROUND + (["email", "phone"] if kind == "cv" else [])
    student = _facts(profile, fields)
    student["projects"] = []
    pending = []
    for i, project in enumerate(profile.get("projects") or []):
        if not isinstance(project, dict):
            continue
        if project.get("confirmed") is False or project.get("inferred"):
            pending.append({
                "index": i, "name": project.get("name") or project.get("title") or f"经历 {i + 1}",
                "reason": project.get("confirmation_reason") or (
                    "含推断，请核对" if project.get("inferred") else "未记录具体疑点，请核对经历内容"
                ),
            })
        else:
            student["projects"].append(_facts(project, LETTER_PROJECT if kind == "letter" else PROJECT))
    return student, pending, profile.get("updated_at") if pending else None


def _student_matches(db, task):
    student, pending, revision = _student_input(db, task["kind"])
    return (student == task["student"] and
            bool(pending) == ("skipped_projects_at" in task) and
            revision == task.get("skipped_projects_at"))


def _run(root, script, *args):
    return _invoke(script, root / "scripts" / script, *args)


def _invoke(script, *args):
    try:
        process = subprocess.run(
            [sys.executable, *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=180, env={**os.environ, "PYTHONUTF8": "1"},
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"{script} 超时，未交付") from exc
    if process.returncode:
        raise ValueError(f"{script} 失败，未交付。" + (process.stderr or process.stdout)[-1800:])
    return process.stdout


def _text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"缺少 {field}")
    return value


def _ppt(root, task, result):
    workspace = Path(task["workspace"])
    quick = ["--quick-generate"] if result.get("quick") or "slides" in result else []
    flags = []
    if "slides" in result:
        slides = result["slides"]
        if not isinstance(slides, list) or not slides:
            raise ValueError("需要非空 SVG 页面列表")
        project = workspace
        for n, slide in enumerate(slides, 1):
            dest = project / "svg_output" / f"{n:02d}_report.svg"
            dest.write_text(_text(slide, "SVG"), encoding="utf-8")
        flags = ["--no-notes", "--no-animations"]
    else:
        project = (workspace / _text(result.get("project", "."), "project")).resolve()
        if not project.is_relative_to(workspace) or not (project / "svg_output").is_dir():
            raise ValueError("需提供本次工作目录内的 PPT Master 项目")
        if result.get("notes") is False:
            flags.append("--no-notes")
        if result.get("static"):
            flags.append("--no-animations")
    _run(root, "svg_quality_checker.py", project, *quick, "--canonical-authoring", "--stage", "final", "--json")
    if "--no-notes" not in flags and (project / "notes" / "total.md").is_file():
        _run(root, "total_md_split.py", project)
    if not quick:
        _run(root, "finalize_svg.py", project)
    exports = project / "exports"
    exports.mkdir(exist_ok=True)
    path = available(exports, workspace.name, ".pptx")
    # PPT Master expands OOXML under the export directory. Its deep staging
    # paths can exceed Win32 MAX_PATH even with a short project name.
    target = str(path)
    if os.name == "nt" and not target.startswith("\\\\"):
        target = "\\\\?\\" + target
    _run(root, "svg_to_pptx.py", project, *quick, *flags, "-o", target)
    return path, {}


def _target(db, kind, teacher_id):
    if not teacher_id:
        return {}
    teacher = get_record(db, "teachers", _text(teacher_id, "teacher_id"))
    if not teacher or teacher.get("archived"):
        raise ValueError("未找到指定导师或该导师已归档，请核对当前名单")
    fields = ["name"] if kind == "letter" else "name school department title research evidence homepage url".split()
    return {"teacher_id": teacher_id, "teacher": _facts(teacher, fields)}


def _writing_info(kind):
    if kind != "letter":
        from .upstreams import skill
        return skill(kind)
    # The guide includes an example, never merge it into student facts.
    try:
        template = LETTER_TEMPLATE.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise ValueError(f"请检查套磁信模板 {LETTER_TEMPLATE} 是否存在且为 UTF-8") from exc
    if not template.strip():
        raise ValueError(f"套磁信模板为空，请检查 {LETTER_TEMPLATE}")
    return {"writer": "find-an-advisor", "template": str(LETTER_TEMPLATE),
            "writer_revision": hashlib.sha256(template.encode("utf-8")).hexdigest()}


def _letter_text(task, result):
    if task.get("writer_revision") != _writing_info("letter")["writer_revision"]:
        raise ValueError("套磁信模板已更新，请重新发起制作")
    return letter_text(result, task["language"])


def letter_text(result, language):
    subject = _text(result.get("subject"), "subject")
    body = _text(result.get("body"), "body")
    if len(subject.splitlines()) != 1 or any(c in subject for c in "\n\r\x00"):
        raise ValueError("邮件主题只能有一行")
    if "salutation" in result or re.match(
            r"^\s*(?:尊敬的|Dear\s|[\u3400-\u9fff]{1,6}(?:老师|教授|博士|研究员|院士)[，, ]*(?:您好|你好|[：:]))",
            body, re.I):
        raise ValueError("通用正文请省去收件人称谓，生成草稿时自动添加")
    if any(re.match(r"^\s*#{1,6}\s", line) for line in body.splitlines()):
        raise ValueError("请移除模板中的 Markdown 标题")
    if language == "bilingual":
        language = result.get("primary_language", "zh")
        if language not in ("zh", "en"):
            raise ValueError("双语套磁信的主语言须为 zh 或 en")
    return {"subject": subject, "body": body, "primary_language": language}


def _workspace(kind, data, info):
    if kind == "letter":
        return project("email_drafts")
    if kind == "cv":
        label = "英文简历" if data.get("language") == "en" else "中文简历"
        return project("CV", data.get("project_name") or label)
    folder = project("PPT", data.get("project_name") or "科研汇报", create=False)
    flags = ["--quick-generate"] if data.get("quick") else []
    _run(Path(info["root"]), "project_manager.py", "init", folder.name, "--dir", folder.parent, *flags)
    return folder


def _submission(db, data):
    if not isinstance(data, dict):
        raise ValueError("请提交本次的 task_id 和 result")
    task_id = _text(data.get("task_id"), "task_id")
    task = get_record(db, "material_tasks", task_id)
    if not task:
        raise ValueError("未找到待完成的材料，请重新发起制作")
    result = data.get("result")
    if not isinstance(result, dict):
        raise ValueError("请提交本次撰写的 result")
    if not _student_matches(db, task):
        raise ValueError("画像已更新，请基于最新事实重新制作")
    if "teacher_id" in task:
        target = _target(db, task["kind"], task["teacher_id"])
        if target["teacher"] != task["teacher"]:
            raise ValueError("导师信息已更新，请重新核对并制作")
    return task, result


def _save(db, task, path, extra):
    if not path.is_file() or not path.stat().st_size:
        raise ValueError("未生成有效文件")
    if "teacher_id" in task:
        extra = {**extra, "teacher_id": task["teacher_id"]}
    delete_record(db, "material_tasks", task["id"])
    return put_record(db, "materials", {
        "kind": task["kind"], "language": task["language"], "path": str(path),
        "created": datetime.now(timezone.utc).isoformat(), **extra,
    })


def _save_letter(db, task, result):
    text = _letter_text(task, result)
    workspace = Path(task["workspace"])
    if "mail_dir" in result and get_record(db, "mail_templates", task["id"]):
        path = mail_files.folder(result["mail_dir"]) / mail_files.TEMPLATE
    else:
        chosen = attachment_selection(db, task["attachment_ids"])
        paths = {key: Path(m["path"]) for key, m in chosen.items()}
        path = mail_files.write(workspace.name, text, {k: (p, p.read_bytes()) for k, p in paths.items()})
    return _save(db, task, path, {**text, "writer": task["writer"], "writer_revision": task["writer_revision"]})


def preview_batch_letter(db, submission):
    """Validate the writer's proposal without consuming the task."""
    task, result = _submission(db, submission)
    if task["kind"] != "letter":
        raise ValueError("请提交本次套磁信写作任务")
    return task, _letter_text(task, result)


def finish_batch_letter(db, template):
    """Consume the writing task only when the finalized batch is generated."""
    task, result = _submission(db, {"task_id": template["task_id"], "result": template})
    return _save_letter(db, task, result)


def _finish(db, data):
    db.execute("BEGIN IMMEDIATE")
    task, result = _submission(db, data)
    kind = task["kind"]
    if kind == "letter":
        if get_record(db, "mail_templates", task["id"]):
            raise ValueError("该任务已有邮件模板，请继续修改或定稿，不要重复提交材料")
        return _save_letter(db, task, result)
    # Let other sessions work during the potentially slow CV and presentation render.
    db.commit()
    root = Path(_writing_info(kind)["root"])
    if kind == "cv":
        path, extra = cv.collect(root, task, result, _validate_document)
    else:
        path, extra = _ppt(root, task, result)
    # Recheck under the write lock before publishing the file.
    db.execute("BEGIN IMMEDIATE")
    if _submission(db, data)[0] != task:
        raise ValueError("任务已完成或画像已更新，请基于最新事实重新制作")
    return _save(db, task, path, extra)


def _attachment_suffix(kind, name):
    if not isinstance(kind, str) or kind not in ATTACHMENT_FORMATS:
        raise ValueError("附件类型须为 cv、transcript、ppt 或 other")
    if (not name or name.startswith(".") or len(name.encode("utf-8")) > 255
            or any(ord(c) < 32 or c in '<>:"/\\|?*' for c in name)
            or (os.path.isreserved(name) if hasattr(os.path, "isreserved") else PureWindowsPath(name).is_reserved())):
        raise ValueError("请提供有效的附件文件名，不能含路径")
    suffix = Path(name).suffix.lower()
    if suffix not in ATTACHMENT_FORMATS[kind]:
        raise ValueError("该类附件仅支持 " + "、".join(ATTACHMENT_FORMATS[kind]))
    return suffix


def _validate_document(raw, suffix):
    from io import BytesIO
    from zipfile import ZipFile

    try:
        if suffix == ".pdf":
            from pypdf import PdfReader

            pdf = PdfReader(BytesIO(raw), strict=True)
            if not raw.startswith(b"%PDF-") or not raw.rstrip().endswith(b"%%EOF"):
                raise ValueError("PDF 结构错误")
            if pdf.is_encrypted or not pdf.pages or pdf.attachments:
                raise ValueError("PDF 已加密、无页面或内含附件")
            if b"/JavaScript" in raw or b"/Launch" in raw:
                raise ValueError("PDF 含脚本或启动动作")
            return pdf
        elif suffix in (".jpg", ".jpeg", ".png"):
            from PIL import Image

            with Image.open(BytesIO(raw), formats=["PNG" if suffix == ".png" else "JPEG"]) as scan:
                scan.verify()
        else:
            with ZipFile(BytesIO(raw)) as package:
                if not raw.startswith(b"PK") or any(
                    "vbaproject" in name.lower() or "activex/" in name.lower()
                    for name in package.namelist()
                ):
                    raise ValueError("不支持宏或活动控件")
                if sum(item.file_size for item in package.infolist()) > 256 * 1024 * 1024:
                    raise ValueError("解压后文件过大")
                if b"macroEnabled" in package.read("[Content_Types].xml"):
                    raise ValueError("不支持带宏的文件")
            if suffix == ".docx":
                from docx import Document

                Document(BytesIO(raw))
            elif suffix == ".xlsx":
                from openpyxl import load_workbook

                with closing(load_workbook(BytesIO(raw), read_only=True, keep_links=False)) as book:
                    if not book.worksheets:
                        raise ValueError("XLSX 无工作表")
            else:
                from pptx import Presentation

                if not len(Presentation(BytesIO(raw)).slides):
                    raise ValueError("PPTX 无页面")
    except Exception as exc:
        raise ValueError("附件内容不符合所选格式，或含不支持的加密、嵌入附件或活动内容") from exc


def _store_attachment(db, kind, name, content, teacher_id=None):
    _validate_document(content, _attachment_suffix(kind, name))
    parent = directory({"cv": "CV", "ppt": "PPT"}.get(kind, "附件库"))
    dest = available(parent, Path(name).stem, Path(name).suffix)
    with dest.open("xb") as output:
        output.write(content)
    record = {"kind": kind, "provided": True, "path": str(dest),
              "created": datetime.now(timezone.utc).isoformat()}
    if teacher_id:
        record["teacher_id"] = teacher_id
    return put_record(db, "materials", record)


def upload_attachment(kind, name, content):
    """Web uploads are bytes only. Never resolve a path supplied by the browser."""
    with closing(connect()) as db, db:
        return _store_attachment(db, kind, name, content)


def attachment_selection(db, ids, *, shared=False):
    """Resolve an explicit file list, retaining the user's order without duplicates."""
    if not isinstance(ids, list) or not all(isinstance(key, str) and key for key in ids):
        raise ValueError("请提供附件 ID 列表，不附文件请传 []")
    files = {}
    for key in dict.fromkeys(ids):
        item = get_record(db, "materials", key)
        if not item or item["kind"] not in ATTACHMENT_FORMATS:
            raise ValueError("请选择已登记的附件，套磁信正文不能作为附件")
        if shared and item.get("teacher_id"):
            raise ValueError("群发只能选择通用附件，导师专属材料请单独发送")
        files[key] = item
    return files


def _register(db, data):
    kind = data.get("kind")
    source = Path(_text(data.get("path"), "path")).expanduser()
    _attachment_suffix(kind, source.name)
    target = _target(db, kind, data.get("teacher_id"))
    if source.drive.startswith("\\\\") or source.is_symlink() or not source.is_file():
        raise ValueError("请选择本地常规文件")
    return _store_attachment(db, kind, source.name, source.read_bytes(), target.get("teacher_id"))


def handle(action, data):
    if action == "materials.register":
        with closing(connect()) as db, db:
            return _register(db, data)
    kind = data.get("kind")
    if action == "materials.consult":
        return {"status": "discussion"}
    if action == "materials.skill":
        return _writing_info(kind)
    if action != "materials.create":
        raise ValueError("未知材料操作")
    with closing(connect()) as db, db:
        if "task_id" in data:
            return _finish(db, data)
        if kind not in ("cv", "letter", "ppt"):
            raise ValueError("制作类型须为 cv、letter 或 ppt")
        target = _target(db, kind, data.get("teacher_id"))
        sources = data.get("sources", [])
        if not isinstance(sources, list) or not all(isinstance(s, str) for s in sources):
            raise ValueError("sources 须为授权材料路径列表")
        fmt = data.get("format", "pdf") if kind == "cv" else None
        if kind == "cv" and fmt != "pdf":
            raise ValueError("cv-skill 制作 PDF 和 LaTeX 源码，已有 DOCX 附件可用 materials.register 登记")
        language = data.get("language", "zh")
        student, pending, revision = _student_input(db, kind)
        if pending and not (data.get("skip_pending_projects") is True
                            and "expected_updated_at" in data and data["expected_updated_at"] == revision):
            return {
                "status": "awaiting_project_confirmation", "pending_projects": pending,
                "profile_updated_at": revision,
                "message": "请先列出待确认经历，询问学生要确认、修正还是本次跳过。未答复时等待，不启动制作。",
            }
        info = _writing_info(kind)
        if pending:
            target["skipped_projects_at"] = revision
            skipped = f"按本次选择跳过 {len(pending)} 段待确认经历，档案状态不变。"
            info["notice"] = (info.get("notice", "") + " " + skipped).strip()
        if kind == "ppt":
            _run(Path(info["root"]), "attribution_guard.py")
        if kind == "letter":
            if language not in ("zh", "en", "bilingual"):
                raise ValueError("套磁信语言须为 zh、en 或 bilingual")
            files = attachment_selection(db, data.get("attachments", []), shared="teacher_id" not in target)
            if any(m.get("teacher_id") not in (None, target.get("teacher_id")) for m in files.values()):
                raise ValueError("附件所属导师不符")
            target["attachments"] = [{"kind": m["kind"], "name": Path(m["path"]).name}
                                     for m in files.values()]
            target["attachment_ids"] = list(files)
            target["writer"] = info["writer"]
            target["writer_revision"] = info["writer_revision"]
        workspace = _workspace(kind, data, info)
        if kind == "cv":
            info.update(cv.prepare(Path(info["root"]), workspace, student, language))
        task = put_record(db, "material_tasks", {
            **target, "format": fmt,
            "sources": sources, "workspace": str(workspace),
            "kind": kind, "student": student,
            "requirements": data.get("requirements", ""), "language": language,
        })
        task_id = task.pop("id")
        task.pop("attachment_ids", None)
        return {**info, **task, "task_id": task_id, "status": "awaiting_content"}
