"""A visible template, copies of the selected files and a sent-only ledger."""
import csv
import hashlib
import io
import re
from pathlib import Path

from .workspace import atomic_write, available, database_path, directory, project, safe_name

TEMPLATE = "模板.txt"
LEDGER = "记录表.csv"


def template_exists(name):
    if not isinstance(name, str) or not re.fullmatch(r"\d{8}(?:_\d+)?", name):
        return False
    root = database_path().parent / "email_drafts"
    base = root / name
    txt = base / TEMPLATE
    return (not root.is_symlink() and not base.is_symlink() and not txt.is_symlink()
            and txt.is_file())


def remove_template(name, attachment_hashes=None):
    if not isinstance(name, str) or not re.fullmatch(r"\d{8}(?:_\d+)?", name):
        return
    root = database_path().parent / "email_drafts"
    if not root.exists() or root.is_symlink() or root.resolve() != root:
        return
    base = root / name
    if not base.exists() or base.is_symlink() or base.resolve() != base or not base.is_dir():
        return
    copies = base / "附件"
    allowed = set((attachment_hashes or {}).values())
    if copies.exists() and not copies.is_symlink() and copies.resolve() == copies and copies.is_dir():
        for item in list(copies.iterdir()):
            if (not item.is_symlink() and item.resolve() == item and item.is_file()
                    and hashlib.sha256(item.read_bytes()).hexdigest() in allowed):
                item.unlink(missing_ok=True)
        try:
            copies.rmdir()
        except OSError:
            pass
    txt = base / TEMPLATE
    if txt.exists() and not txt.is_symlink() and txt.resolve() == txt and txt.is_file():
        txt.unlink(missing_ok=True)
    log = base / LEDGER
    if log.exists() and not log.is_symlink() and log.resolve() == log and log.is_file():
        lines = log.read_text(encoding="utf-8-sig").splitlines()
        if lines in ([], ["姓名,院系,邮箱"]):
            log.unlink(missing_ok=True)
    try:
        base.rmdir()
    except OSError:
        pass


def folder(name):
    if not re.fullmatch(r"\d{8}(?:_\d+)?", name):
        raise ValueError("邮件批次目录无效")
    path = directory("email_drafts") / name
    if path.resolve() != path or not path.is_dir() or (path / "附件").resolve() != path / "附件":
        raise ValueError("请检查邮件批次目录与附件目录")
    return path


def render(text):
    return f"{text['subject']}\n\n{text['body']}".encode("utf-8")


def read_template(name):
    path = folder(name) / TEMPLATE
    if path.resolve() != path:
        raise ValueError("模板不能是文件链接")
    subject, sep, body = path.read_text(encoding="utf-8-sig").partition("\n\n")
    if not sep:
        raise ValueError("模板首行写主题，空一行后写正文")
    return {"subject": subject, "body": body}


def _signature(text, files):
    body = render(text).replace(b"\r\n", b"\n")
    return (body, tuple(sorted((p.name, hashlib.sha256(raw).digest()) for p, raw in files.values())))


def _copies(path):
    if not path.is_dir():
        return {}
    result = {}
    for file in path.iterdir():
        if file.resolve() != file or not file.is_file():
            raise ValueError("请检查附件目录，不支持子目录或文件链接")
        result[file.name] = (file, file.read_bytes())
    return result


def write(name, text, files, previous=None):
    base = folder(name)
    copies = base / "附件"
    copies.mkdir(exist_ok=True)
    existing = _copies(copies)
    if len({p.name.casefold() for p, _ in files.values()}) != len(files):
        raise ValueError("附件重名，请先为附件设置不同的文件名")
    # Never remove or overwrite an unregistered file that someone dropped here.
    if existing and (not previous or sorted(hashlib.sha256(raw).hexdigest() for _, raw in existing.values())
                     != sorted(previous.values())):
        raise ValueError("附件副本有改动，请将改动的文件另存并重新登记附件")
    wanted = {p.name: raw for p, raw in files.values()}
    for filename, raw in wanted.items():
        if filename not in existing or existing[filename][1] != raw:
            atomic_write(copies / filename, raw)
    for filename in existing.keys() - wanted.keys():
        (copies / filename).unlink()
    atomic_write(base / TEMPLATE, render(text))
    if not (base / LEDGER).exists():
        ledger(name, [])
    return base / TEMPLATE


def validate(template):
    name = template["mail_dir"]
    if render(read_template(name)) != render(template).replace(b"\r\n", b"\n"):
        raise ValueError("本地模板已修改，请用 mail.template 的 from_file 重新读入并确认")
    copies = _copies(folder(name) / "附件")
    if sorted(hashlib.sha256(raw).hexdigest() for _, raw in copies.values()) != sorted(template["attachment_hashes"].values()):
        raise ValueError("附件副本有改动，请核对后重新选择附件")


def prepare_delivery(drafts, files):
    """A subset edited after expansion must not be logged against another version."""
    groups = {}
    for draft in drafts:
        selected = {k: files[k] for k in draft["attachments"]}
        text = {"subject": draft["subject"], "body": draft["body"].removeprefix(draft["salutation"]).removeprefix("\n\n")}
        name = draft.get("mail_dir")
        key = (draft["batch_id"], name, text["subject"], text["body"], tuple(sorted(selected)))
        if key not in groups:
            if not name or _signature(read_template(name), _copies(folder(name) / "附件")) != _signature(text, selected):
                name = project("email_drafts").name
                write(name, text, selected)
            groups[key] = name
        draft["mail_dir"] = groups[key]


def export_path(draft, teacher):
    parent = folder(draft["mail_dir"]) / "导出"
    if parent.resolve() != parent:
        raise ValueError("请使用批次内的导出目录")
    parent.mkdir(exist_ok=True)
    label = "_".join(filter(None, (teacher["name"], teacher.get("department"))))
    return available(parent, safe_name(label, "邮件"), ".eml")


def ledger(name, recipients):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["姓名", "院系", "邮箱"])
    seen = set()
    for row in recipients:
        address = str(row.get("email") or "").strip().casefold()
        if address in seen:
            continue
        seen.add(address)
        fields = [str(row.get(k) or "") for k in ("name", "department", "email")]
        writer.writerow(["'" + v if v.lstrip().startswith(("=", "+", "-", "@")) else v for v in fields])
    atomic_write(folder(name) / LEDGER, stream.getvalue().encode("utf-8-sig"))
