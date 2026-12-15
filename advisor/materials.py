"""Explicit material handoff for the main agent. Nothing here sends email."""
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from contextlib import closing

from .core import connect, get_record, put_record, delete_record
from .upstreams import BASE, notice, skill

BACKGROUND = "name school major grade gpa rank courses skills honors language".split()
PROJECT = ("name type role contribution method methods difficulty solution "
           "result results outcome date start end period").split()


def _facts(obj, fields):
    result = {}
    for key in fields:
        value = obj.get(key)
        if isinstance(value, list):
            value = [v for v in value if type(v) in (str, int, float)]
        if type(value) in (str, int, float, list) and value not in ("", []):
            result[key] = value
    return result


def _student(db, kind):
    profile = get_record(db, "profile", "me") or {}
    fields = BACKGROUND + (["email", "phone"] if kind == "cv" else [])
    student = _facts(profile, fields)
    projects = profile.get("projects") or []
    student["projects"] = [
        _facts(project, PROJECT) for project in projects
        if isinstance(project, dict) and project.get("confirmed") is not False and not project.get("inferred")
    ]
    return student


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


def _check_projects(root, folder, student, sections):
    evidence = folder / "evidence.txt"
    evidence.write_text(json.dumps(student["projects"], ensure_ascii=False), encoding="utf-8")
    checks = []
    for heading, entries in sections.items():
        if not any(tag in heading.lower() for tag in ("项目", "科研", "竞赛", "project", "research")):
            continue
        for line in entries:
            item = folder / "entry.txt"
            item.write_text(line, encoding="utf-8")
            report = _run(root, "check_entry.py", "--entry", item, "--material", evidence)
            if "[FAIL]" in report or "[WARN] 数字溯源" in report:
                raise ValueError(f"{heading} 条目未通过核查，请核实原始材料。\n{report}")
            checks.extend(row for row in report.splitlines() if "[WARN]" in row)
    return {"warnings": checks} if checks else {}


def _cv(root, folder, task, result):
    student = task["student"]
    name = _text(result.get("name", student.get("name")), "name")
    sections = result.get("sections")
    if not sections or not isinstance(sections, dict):
        raise ValueError("CV 需要非空 sections")
    lines = []
    for heading, entries in sections.items():
        if not isinstance(entries, list) or not entries:
            raise ValueError("各节需要非空的条目列表")
        lines.append(f"**{_text(heading, 'heading')}**")
        lines.extend(_text(line, "entry") for line in entries)
    diagnostic = _check_projects(root, folder, student, sections)
    if task["format"] == "pdf":
        source = folder / "resume.yaml"
        payload = {
            "cv": {"name": name, "sections": sections},
            "locale": {"language": "english" if task["language"] == "en" else "mandarin_chinese"},
        }
        source.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        from rendercv.renderer.pdf_png import generate_pdf, get_package_path
        from rendercv.renderer.typst import generate_typst
        from rendercv.schema.models.rendercv_model import RenderCVModel

        # RenderCV ships its Typst package but otherwise downloads this transitive import.
        fonts = get_package_path() / "preview" / "fontawesome" / "0.6.0"
        shutil.copytree(BASE / "typst-fontawesome", fonts, dirs_exist_ok=True)
        model = RenderCVModel.model_validate({
            **payload,
            "settings": {"render_command": {
                "typst_path": folder / "resume.typ", "pdf_path": folder / "resume.pdf",
            }},
        })
        return generate_pdf(model, generate_typst(model)), diagnostic
    source = folder / "resume.md"
    source.write_text("\n".join(lines), encoding="utf-8")
    path = folder / "resume.docx"
    title = "Curriculum Vitae" if task["language"] == "en" else "个人简历"
    _run(root, "build_resume_docx.py", source, "--out", path, "--title", title, "--author", name)
    return path, diagnostic


def _ppt(root, folder, task, result):
    workspace = Path(task["workspace"])
    quick = ["--quick-generate"] if result.get("quick") or "slides" in result else []
    flags = []
    if "slides" in result:
        slides = result["slides"]
        if not isinstance(slides, list) or not slides:
            raise ValueError("需要非空 SVG 页面列表")
        _run(root, "project_manager.py", "init", "report", "--dir", folder, *quick)
        project = next(folder.glob("report_*"))
        for n, slide in enumerate(slides, 1):
            dest = project / "svg_output" / f"{n:02d}_report.svg"
            dest.write_text(_text(slide, "SVG"), encoding="utf-8")
        flags = ["--no-notes", "--no-animations"]
    else:
        project = (workspace / _text(result.get("project"), "project")).resolve()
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
    path = folder / "report.pptx"
    _run(root, "svg_to_pptx.py", project, *quick, *flags, "-o", path)
    return path, {}


def _target(db, kind, teacher_id):
    if not teacher_id and kind != "letter":
        return {}
    teacher = get_record(db, "teachers", _text(teacher_id, "teacher_id"))
    if not teacher:
        raise ValueError("未找到指定导师")
    fields = "name school department title research evidence homepage url".split()
    return {"teacher_id": teacher_id, "teacher": _facts(teacher, fields)}


def _letter(root, folder, task, result):
    student = task["student"]
    if all(student.get(k) for k in ("grade", "major", "school")):
        profile = folder / "profile.json"
        profile.write_text(json.dumps({**student, "year": student["grade"]},
                                      ensure_ascii=False), encoding="utf-8")
        _run(root, "validate_profile.py", profile)
    else:
        _run(root, "validate_skill.py")
    subject = _text(result.get("subject"), "subject")
    salutation = _text(result.get("salutation"), "salutation")
    body = _text(result.get("body"), "body")
    if len(subject.splitlines()) != 1 or "\n" in subject or "\r" in subject:
        raise ValueError("邮件主题只能有一行")
    if not body.startswith(salutation):
        raise ValueError("正文开头须与审核称谓相符")
    path = folder / "letter.txt"
    path.write_text(f"{subject}\n\n{body}", encoding="utf-8", newline="")
    return path, {"subject": subject, "salutation": salutation, "body": body}


def _workspace():
    base = Path(os.environ.get("FAA_DB") or Path.home() / ".find-an-advisor" / "advisor.sqlite3")
    folder = base.expanduser().resolve().parent / "materials" / uuid4().hex
    # Exporters add long nested staging paths on Windows.
    if os.name == "nt" and len(str(folder)) > 120 and not str(folder).startswith("\\\\"):
        folder = Path("\\\\?\\" + str(folder))
    folder.mkdir(parents=True, mode=0o700)
    return folder


def _finish(db, data):
    task_id = _text(data.get("task_id"), "task_id")
    task = get_record(db, "material_tasks", task_id)
    if not task:
        raise ValueError("未找到待完成的材料，请重新发起制作")
    result = data.get("result")
    if not isinstance(result, dict):
        raise ValueError("需要该技能撰写的 result")
    kind = task["kind"]
    root = Path(skill(kind)["root"])
    folder = Path(task["workspace"]) / uuid4().hex[:10]
    folder.mkdir(mode=0o700)
    render = {"cv": _cv, "ppt": _ppt, "letter": _letter}[kind]
    path, extra = render(root, folder, task, result)
    if not path.is_file() or not path.stat().st_size:
        raise ValueError("未生成有效文件")
    db.execute("BEGIN IMMEDIATE")
    if get_record(db, "material_tasks", task_id) != task or _student(db, kind) != task["student"]:
        raise ValueError("任务已完成或画像已更新，请基于最新事实重新制作")
    if "teacher_id" in task:
        target = _target(db, kind, task["teacher_id"])
        if target["teacher"] != task["teacher"]:
            raise ValueError("导师信息已更新，请重新核对并制作")
        extra["teacher_id"] = task["teacher_id"]
    delete_record(db, "material_tasks", task_id)
    return put_record(db, "materials", {
        "kind": kind, "language": task["language"], "path": str(path),
        "created": datetime.now(timezone.utc).isoformat(), **extra,
    })


def _provided_bytes(source, kind):
    from io import BytesIO
    from zipfile import ZipFile

    suffix = source.suffix.lower()
    allowed = (".docx", ".pdf") if kind == "cv" else (".pptx", ".pdf")
    if suffix not in allowed or any(c in source.name for c in "\r\n:"):
        raise ValueError("简历仅支持 DOCX 或 PDF，汇报仅支持 PPTX 或 PDF")
    if source.drive.startswith("\\\\") or source.is_symlink() or not source.is_file():
        raise ValueError("请选择本地常规文件")
    raw = source.read_bytes()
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
        else:
            with ZipFile(BytesIO(raw)) as package:
                if not raw.startswith(b"PK") or any(
                    "vbaproject" in name.lower() or "activex/" in name.lower()
                    for name in package.namelist()
                ):
                    raise ValueError("不支持宏或活动控件")
                if b"macroEnabled" in package.read("[Content_Types].xml"):
                    raise ValueError("不支持带宏的文件")
            if suffix == ".docx":
                from docx import Document

                Document(BytesIO(raw))
            else:
                from pptx import Presentation

                if not len(Presentation(BytesIO(raw)).slides):
                    raise ValueError("PPTX 无页面")
    except Exception as exc:
        raise ValueError("附件内容不符合所选格式，或含不支持的加密、嵌入附件或活动内容") from exc
    return raw


def _register(db, data):
    kind = data.get("kind")
    if kind not in ("cv", "ppt"):
        raise ValueError("附件类型须为 cv 或 ppt")
    target = _target(db, kind, data.get("teacher_id"))
    source = Path(_text(data.get("path"), "path")).expanduser()
    content = _provided_bytes(source, kind)
    dest = _workspace() / source.name
    dest.write_bytes(content)
    record = {"kind": kind, "provided": True, "path": str(dest),
              "created": datetime.now(timezone.utc).isoformat()}
    if target:
        record["teacher_id"] = target["teacher_id"]
    return put_record(db, "materials", record)


def handle(action, data):
    if action == "materials.register":
        with closing(connect()) as db, db:
            return _register(db, data)
    kind = data.get("kind")
    if action == "materials.consult":
        return {"status": "discussion"}
    if action == "materials.skill":
        return skill(kind)
    if action != "materials.create":
        raise ValueError("未知材料操作")
    with closing(connect()) as db, db:
        if "task_id" in data:
            return _finish(db, data)
        if kind not in ("cv", "letter", "ppt"):
            raise ValueError("制作类型须为 cv、letter 或 ppt")
        target = _target(db, kind, data.get("teacher_id"))
        info = skill(kind)
        sources = data.get("sources", [])
        if not isinstance(sources, list) or not all(isinstance(s, str) for s in sources):
            raise ValueError("sources 须为授权材料路径列表")
        if kind == "ppt":
            _run(Path(info["root"]), "attribution_guard.py")
        fmt = data.get("format", "docx") if kind == "cv" else None
        if kind == "cv" and fmt not in ("docx", "pdf"):
            raise ValueError("CV 格式须为 docx 或 pdf")
        if fmt == "pdf":
            info["notice"] = info["notice"].rstrip("。") + "，并" + notice("pdf")
        task = put_record(db, "material_tasks", {
            **target, "format": fmt,
            "sources": sources, "workspace": str(_workspace()),
            "kind": kind, "student": _student(db, kind),
            "requirements": data.get("requirements", ""), "language": data.get("language", "zh"),
        })
        task_id = task.pop("id")
        return {**info, **task, "task_id": task_id, "status": "awaiting_content"}
