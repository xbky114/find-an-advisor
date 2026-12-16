"""Student views of local records. The CLI keeps the full working records."""

from collections import Counter
from pathlib import Path

from .core import run
from .materials import ATTACHMENT_FORMATS


def is_document(item):
    kind = item.get("kind")
    formats = (".txt",) if kind == "letter" else ATTACHMENT_FORMATS.get(kind, ())
    return Path(item.get("path") or "").suffix.lower() in formats


def _pick(row, keys):
    return {key: row[key] for key in keys.split() if key in row}


def _fact(value):
    # Older profiles can embed evidence and file paths inside individual facts.
    if isinstance(value, list):
        return [_fact(item) for item in value]
    if isinstance(value, dict):
        fields = _pick(value, "name title text value score scale unit level grade rank total date")
        return " · ".join(str(_fact(v)) for v in fields.values() if v is not None)
    return value


PROJECT_FIELDS = ("name title type period contribution methods difficulty solution result reflection "
                  "role method results institution lab advisor research outcome date start end")


def _profile(row):
    fields = _pick(row, "name school major grade email phone gpa rank language courses skills honors "
                        "goals schedule target_schools compare_dimensions updated_at")
    result = {k: _fact(v) for k, v in fields.items()}
    if "projects" in row:
        result["projects"] = []
        for project in row["projects"]:
            visible = _pick(project, PROJECT_FIELDS + " confirmed confirmation_reason")
            if project.get("inferred"):
                visible["inferred"] = True
            result["projects"].append({k: _fact(v) for k, v in visible.items()})
    return result


def update_project(data):
    """Merge one edit against the full record, guarded by profile.update's version check."""
    projects = run("context", {})["profile"].get("projects", [])
    index = data.get("index")
    if type(index) is not int or not 0 <= index <= len(projects):
        raise ValueError("请刷新数据并重新核对经历。")
    if index == len(projects):
        if not str(data.get("name", "")).strip():
            raise ValueError("请填写经历名称。")
        projects.append({})
    project = projects[index]
    project.update(_pick(data, PROJECT_FIELDS))
    if "confirmed" in data:
        if type(data["confirmed"]) is not bool:
            raise ValueError("请选择是否确认经历。")
        project["confirmed"] = data["confirmed"]
        if data["confirmed"]:
            project.pop("inferred", None)
            project.pop("confirmation_reason", None)
    return run("profile.update", {"projects": projects, "expected_updated_at": data.get("expected_updated_at")})


def _teacher(row):
    result = _pick(row, "id name school department title email research homepage url directory_url directory_only "
                        "directions match note source archived favorite manual legacy_manual pending")
    result["original"] = _pick(row.get("original", {}), "url")
    if "curated" in row:
        result["curated"] = _pick(row["curated"], "homepage research")
    result["reviews"] = {key: _pick(review, "match reason") for key, review in row.get("reviews", {}).items()}
    # Keep an on-demand way to verify a judgment without repeating each source per direction.
    citations = {}
    curated = row.get("curated", {})
    pairs = [(curated.get("research_source"), curated.get("research_quote"))]
    pairs.extend((r.get("source"), r.get("quote")) for r in row.get("reviews", {}).values())
    for url, quote in pairs:
        if url and quote:
            quotes = citations.setdefault(url, [])
            if quote not in quotes:
                quotes.append(quote)
    result["citations"] = citations
    return result


def _coverage(row):
    report = _pick(row, "school department status complete total expected profiles profiles_ok homepages_confirmed "
                        "hit miss unknown pending retained targets missing")
    report["failure_count"] = len(row.get("failures", []))
    reasons = Counter()
    for gap in row.get("gaps", []):
        reason = gap.partition(" · ")[0].partition(" http")[0]
        if reason.startswith("本次目录未见此前的"):
            reason = "本次目录未见此前收录的教师"
        elif reason.startswith("未解析的教师链接"):
            reason = "未解析的教师链接"
        reasons[reason] += 1
    report["gaps"] = [reason if count == 1 else f"{reason}（{count} 处）" for reason, count in reasons.items()]
    return report


def _preference(row):
    return _pick(row, "id dimension stage strength condition exceptions confirmed")


def _note(row):
    return _pick(row, "id contact_id dimension kind source date text remarks conflict")


def _template(row):
    return _pick(row, "id teacher_id revision status subject body attachments")


def _draft(row):
    return _pick(row, "id batch_id teacher_id to subject salutation body attachments issues status error export_path")


def _contact(row):
    return _pick(row, "id teacher_id name school department email status interview_at next_step remarks replies")


VIEWS = {
    "preferences": _preference,
    "interests": lambda r: _pick(r, "id direction route familiarity attitude reason"),
    "experiences": lambda r: _pick(r, "id direction route status duration reflection updated_at"),
    "teachers": _teacher,
    "coverage": _coverage,
    "materials": lambda r: _pick(r, "id teacher_id kind language path created subject"),
    "mail_templates": _template,
    "contacts": _contact,
    "drafts": _draft,
    "notes": _note,
}


def panel_result(action, result):
    if action in ("profile.update", "project.update"):
        return _profile(result)
    if action in ("discovery.add", "discovery.update"):
        return _teacher(result)
    if action in ("mail.template", "mail.finalize"):
        return _template(result)
    if action == "mail.update":
        return _draft(result)
    if action == "contact.reply":
        return _contact(result)
    if action.endswith(".update"):
        return VIEWS[action.partition(".")[0] + "s"](result)

    if action in ("state", "context"):
        result["profile"] = _profile(result["profile"])
    if action == "mail.review":
        result["teachers"] = {key: _pick(t, "name school department email")
                              for key, t in result["teachers"].items()}
    if action == "state":
        result["materials"] = [item for item in result["materials"] if is_document(item)]
    if action in ("compare", "interview.prepare"):
        if "contact" in result:
            result["contact"] = _contact(result["contact"])
        for row in result.get("rows", result.get("items", [])):
            row["preferences"] = [_preference(p) for p in row["preferences"]]
            for cell in row.get("cells", [row]):
                cell["notes"] = [_note(n) for n in cell["notes"]]
    # Mail review uses maps keyed by ID for the teacher and material snapshots.
    for key, view in VIEWS.items():
        if isinstance(result.get(key), list):
            result[key] = [view(row) for row in result[key]]
    return result
