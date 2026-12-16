"""One active listing per department and profile URL. Keep past occupants separate."""

from contextlib import closing
from datetime import datetime, timezone
from urllib.parse import urlsplit
from uuid import uuid5, NAMESPACE_URL

import soupsieve
from bs4 import BeautifulSoup

from .core import (apply_teacher_edits, connect, delete_record, get_record, list_records,
                   put_record, review_evidence, teacher_counts)
from .coverage import FAILURE_LIMIT, coverage_summary
from .faculty import Reader, fields, full_text, homepages, roster


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def uid(*parts):
    return str(uuid5(NAMESPACE_URL, repr(parts)))


SYNONYMS = {
    "类脑计算": ["类脑", "脉冲神经网络", "神经形态", "neuromorphic", "spiking neural", "brain-inspired"],
    "机器人": ["机械臂", "灵巧手", "具身智能", "robotics", "robot manipulation"],
    "自然语言处理": ["语言模型", "机器翻译", "文本生成", "natural language processing", "NLP"],
    "计算机视觉": ["图像分割", "目标检测", "三维重建", "computer vision"],
}


def match(teacher, docs, criteria):
    evidence, directions, pending = {}, [], []
    uncertain = False
    for target in criteria["targets"]:
        review = teacher.get("reviews", {}).get(target)
        if review:
            if not teacher.get("curated"):
                pending.append(target)
            if review["match"] == "hit":
                directions.append(target)
            uncertain |= review["match"] == "unknown"
            evidence[target] = review_evidence(target, review)
            continue
        pending.append(target)
        terms = [target, *SYNONYMS.get(target, []), *criteria["aliases"].get(target, [])]
        for url, text in docs.items():
            folded = text.casefold()
            keyword = next((term for term in terms if term.casefold() in folded), None)
            if keyword:
                directions.append(target)
                evidence[target] = f"{target} · {keyword} · {url}"
                break
    sufficient = teacher.get("research_hint") or teacher["papers"]
    result = "hit" if directions else "unknown" if uncertain or (pending and not sufficient) else "miss"
    automatic = dict(match=result, directions=directions, evidence=list(evidence.values()))
    prior_targets = teacher.get("targets", [])
    teacher.update(automatic=automatic, pending=pending, targets=criteria["targets"])
    teacher.update(automatic)
    curated = teacher.get("curated", {})
    teacher["research"] = curated.get("research", "")
    personal = curated.get("homepage")
    teacher["homepage"] = personal or teacher["original"]["homepage"]
    teacher["homepages"] = [personal] if personal else []
    # Other candidates can be labs or namesakes. Never borrow their contact details.
    profile = teacher["original"]["url"]
    # A shared directory is a citation, never a personal address.
    teacher["url"] = "" if teacher.get("directory_only") else profile
    trusted = {url: docs[url] for url in (profile, personal) if url in docs}
    details = fields(trusted)
    for key in ("title", "email", "papers"):
        teacher[key] = details[key]
    apply_teacher_edits(teacher, directions, evidence, prior_targets)


def strings(value, field):
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise ValueError(field + " 须为非空字符串组成的数组")
    return [s.strip() for s in value]


MANUAL_FIELDS = ("name", "school", "department", "title", "research", "email", "homepage", "url", "note")


def add(db, data):
    if set(data).difference(MANUAL_FIELDS, {"match", "directions"}):
        raise ValueError("手动录入只接受教师资料与判断")
    if any(not isinstance(data.get(k, ""), str) for k in MANUAL_FIELDS):
        raise ValueError("教师资料须为文字")
    original = {k: data.get(k, "").strip() for k in MANUAL_FIELDS}
    if not original["name"]:
        raise ValueError("请填写导师姓名")
    result = data.get("match", "unknown")
    if result not in ("hit", "miss", "unknown"):
        raise ValueError("无效匹配结果")
    original.update(match=result, directions=strings(data.get("directions", []), "directions"), evidence=[])
    row = dict(original, source="manual", original=original, manual={}, legacy_manual={}, favorite=False, archived=False,
               visits=[], collected_at=now(), automatic={}, papers=[], targets=[], pending=[], homepages=[])
    return save_entered(db, row)


def save_entered(db, row):
    row["homepages"] = [row["homepage"]] if row["homepage"] else []
    row["directory_only"] = bool(row["url"] and not row["homepage"])
    return put_record(db, "teachers", row)


def update(db, data):
    row = get_record(db, "teachers", data.get("id"))
    if not row:
        raise ValueError("教师不存在")
    entered = row.get("source") == "manual"
    reset = data.get("reset", False)
    if reset is not False:
        editable = {*MANUAL_FIELDS, "directions", "evidence", "match"}
        remove = editable if reset is True else set(strings(reset, "reset"))
        if remove - editable:
            raise ValueError("请指定可撤销的修改字段")
        for key in remove:
            row["manual"].pop(key, None)
            row["legacy_manual"].pop(key, None)
            row.get("manual_targets", {}).pop(key, None)
        if "note" in remove:
            row.pop("note", None)
    for key, value in data.items():
        if key in ("id", "reset"):
            continue
        if key == "favorite" and isinstance(value, bool):
            row[key] = value
            continue
        if key in ("directions", "evidence"):
            value = strings(value, key)
        elif key == "match":
            if value not in ("hit", "miss", "unknown"):
                raise ValueError("无效匹配结果")
        elif (key not in MANUAL_FIELDS or not isinstance(value, str)
              or (key in ("school", "department") and not entered)):
            raise ValueError(f"字段或类型无效 {key}")
        elif key == "name" and not value.strip():
            raise ValueError("请填写导师姓名")
        if key == "match" or row.get(key) != value:
            row["legacy_manual"].pop(key, None)
            row["manual"][key] = value
            if not entered and key in ("directions", "evidence"):
                row.setdefault("manual_targets", {})[key] = row["targets"]
    row.update(row["original"])
    if entered:
        row.update(row["legacy_manual"])
        row.update(row["manual"])
        return save_entered(db, row)
    report = get_record(db, "coverage", uid(row["school"], row["department"]))
    match(row, get_record(db, "documents", row["id"])["sources"], report)
    put_record(db, "teachers", row)
    recount(db, report)
    return row


def read(db, data):
    start, count = data.get("offset", 0), data.get("limit", 5)
    if any(type(n) is not int or n < 0 for n in (start, count)):
        raise ValueError("offset 和 limit 须为非负整数")
    rows = [t for t in list_records(db, "teachers") if in_scope(t, data)
            and (not t.get("archived") or "id" in data)
            and (not data.get("pending") or t.get("pending"))
            and ("id" not in data or t["id"] == data["id"])]
    items = rows[start:start+count]
    for item in items:
        item["sources"] = (get_record(db, "documents", item["id"]) or {}).get("sources", {})
    return {"items": items, "total": len(rows)}


def check_evidence(docs, source, quote, required):
    if not isinstance(source, str) or not isinstance(quote, str):
        raise ValueError("来源和引文须为文字")
    if required or source or quote:
        if not quote.strip() or quote not in docs.get(source, ""):
            raise ValueError("引用须来自该教师已保存网页的原文")


def curate(teacher, decision, docs):
    curated = teacher.get("curated", {})
    new_target = decision["direction"] not in teacher.get("reviews", {})
    if "research" in decision:
        research = decision["research"]
        if not isinstance(research, str):
            raise ValueError("研究方向摘要须为文字")
        source, quote = decision.get("research_source", ""), decision.get("research_quote", "")
        check_evidence(docs, source, quote, bool(research.strip()))
        if curated.get("research") and new_target:
            if research.strip() != curated["research"]:
                raise ValueError("新增方向请复用现有研究摘要。如需更正，请重新复核原方向")
        else:
            curated.update(research=research.strip(), research_quote=quote, research_source=source, date=now())
    if "research" not in curated or (not curated["research"] and decision["match"] != "unknown"):
        raise ValueError("请一并整理 research 及原文依据，资料不足时明确留空并说明缺口")
    if "homepage" in decision:
        personal = decision["homepage"]
        if not isinstance(personal, str) or (personal and (
                personal not in teacher["homepage_candidates"] or not docs.get(personal, "").strip())):
            raise ValueError("请从该教师已成功读取的候选网站中核实本人主页")
        if new_target and "homepage" in curated and personal != curated["homepage"]:
            raise ValueError("新增方向请复用已核实的主页。如需更正，请重新复核原方向")
        curated["homepage"] = personal
    teacher["curated"] = curated


def review(db, data):
    reports = {}
    missing_summary = set()
    decisions = data.get("reviews")
    if not isinstance(decisions, list) or not all(isinstance(d, dict) for d in decisions):
        raise ValueError("reviews 须为判断对象数组")
    for decision in decisions:
        teacher = get_record(db, "teachers", decision.get("id"))
        direction = decision.get("direction")
        if not teacher or direction not in teacher["targets"]:
            raise ValueError("请核对教师和目标方向")
        docs = get_record(db, "documents", teacher["id"])["sources"]
        source, quote = decision.get("source", ""), decision.get("quote", "")
        result = decision.get("match")
        reason = decision.get("reason", "")
        if result not in ("hit", "miss", "unknown") or not isinstance(reason, str) or not reason.strip():
            raise ValueError("请记录命中、未命中或信息不足及判断理由")
        check_evidence(docs, source, quote, result != "unknown")
        curate(teacher, decision, docs)
        teacher.setdefault("reviews", {})[direction] = dict(
            match=result, source=source, quote=quote, reason=decision["reason"], date=now())
        # Validate the final result so a batch can retract several decisions together.
        if not teacher["curated"]["research"] and any(r["match"] != "unknown" for r in teacher["reviews"].values()):
            missing_summary.add(teacher["id"])
        else:
            missing_summary.discard(teacher["id"])
        key = uid(teacher["school"], teacher["department"])
        if key not in reports:
            reports[key] = get_record(db, "coverage", key)
        match(teacher, docs, reports[key])
        put_record(db, "teachers", teacher)
    if missing_summary:
        raise ValueError("仍有命中或未命中的方向，须保留研究方向摘要和原文依据")
    return summary([recount(db, report) for report in reports.values()])


def criteria(old, data):
    targets = strings(data.get("directions"), "directions")
    if not targets:
        raise ValueError("请提供目标方向")
    targets = list(dict.fromkeys(old.get("targets", []) + targets))
    aliases = old.get("aliases", {})
    if not isinstance(data.get("aliases", {}), dict):
        raise ValueError("aliases 须为方向到词组数组的映射")
    for target, terms in data.get("aliases", {}).items():
        aliases[target] = list(dict.fromkeys(aliases.get(target, []) + strings(terms, target)))
    return dict(targets=targets, aliases=aliases)


def in_scope(row, data):
    return all(k not in data or data[k] == row[k] for k in ("school", "department"))


def directory_rows(db, report):
    return [t for t in list_records(db, "teachers") if t.get("source") != "manual" and in_scope(t, report)]


def recount(db, report):
    report.update(teacher_counts(directory_rows(db, report)))
    return put_record(db, "coverage", report)


def rematch(db, data):
    updated = []
    for report in list_records(db, "coverage"):
        if in_scope(report, data):
            report.update(criteria(report, data))
            for row in directory_rows(db, report):
                if row.get("archived"):
                    continue
                match(row, get_record(db, "documents", row["id"])["sources"], report)
                put_record(db, "teachers", row)
            updated.append(recount(db, report))
    return summary(updated)


def validate_units(db, units):
    """Validate the entire plan before replacing any prior coverage report."""
    if not isinstance(units, list) or not units:
        raise ValueError("units 须为非空的院系列表")
    for unit in units:
        if not isinstance(unit, dict) or any(not isinstance(unit.get(k), str) or not unit[k].strip()
                                             for k in ("school", "department")):
            raise ValueError("请为每个单位填写 school 和 department")
        expected = unit.get("expected")
        if expected is not None and (type(expected) is not int or expected < 0):
            raise ValueError("expected 须为非负整数，总数未知时请省略")
        snapshots = unit.get("snapshots", {})
        if not isinstance(snapshots, dict) or not all(isinstance(v, str) for v in snapshots.values()):
            raise ValueError("snapshots 须为绝对网址到网页文本的映射")
        entries = strings(unit.get("entries", []), "entries")
        if "url" in unit:
            entries.extend(strings([unit["url"]], "url"))
        if not entries:
            previous = get_record(db, "coverage", uid(unit["school"], unit["department"]))
            if not previous or not previous.get("entries"):
                raise ValueError("请提供目录 url 或 entries")
        for url in [*entries, *snapshots]:
            parsed = urlsplit(url)
            if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None:
                raise ValueError("目录与快照须使用无凭证的 HTTP(S) 绝对网址")
        for key in ("profile_selector", "category_selector", "page_selector", "homepage_selector"):
            if key in unit:
                try:
                    soupsieve.compile(unit[key])
                except (TypeError, soupsieve.SelectorSyntaxError, NotImplementedError) as exc:
                    raise ValueError(f"请检查 {key} 的 CSS 选择器") from exc


def crawl_unit(db, reader, data, unit):
    identity = {"school": unit["school"], "department": unit["department"]}
    key = uid(*identity.values())
    old = get_record(db, "coverage", key) or {}
    entries = list(dict.fromkeys(old.get("entries", []) + unit.get("entries", []) +
                                 ([unit["url"]] if unit.get("url") else [])))
    expected = unit.get("expected", old.get("expected"))
    report = dict(identity, id=key, expected=expected, entries=entries, complete=False, status="采集中", **criteria(old, data))
    with db:
        put_record(db, "coverage", {**old, **report})

    visits = {}

    def visit(kind, url, owner=None):
        wait = unit.get("wait_for" if kind == "directory" else kind + "_wait_for")
        page_id = uid(owner or key, url, wait)
        saved = get_record(db, "web_cache", page_id)
        snapshot = unit.get("snapshots", {}).get(url)
        if snapshot is not None and not snapshot.strip():
            soup, base, error = None, url, "网页快照为空"
        elif snapshot:
            soup, base, error = BeautifulSoup(snapshot, "html.parser"), url, ""
            with db:
                saved = put_record(db, "web_cache", dict(id=page_id, html=snapshot, base=base, date=now()))
        elif saved and (not data.get("refresh") or (kind, url) in visits):
            soup, base, error = BeautifulSoup(saved["html"], "html.parser"), saved["base"], ""
        elif data["offline"]:
            soup, base, error = None, url, "缺少网页快照"
        else:
            soup, base, error = reader.read(url, wait)
            if soup:
                with db:
                    saved = put_record(db, "web_cache", dict(id=page_id, html=str(soup), base=base, date=now()))
        if not soup and saved:
            with db:
                delete_record(db, "web_cache", page_id)
        visits[kind, url] = dict(kind=kind, url=url, ok=not error, error=error,
                                 date=saved["date"] if saved and not error else now())
        return soup, base

    profiles, pages, gaps = roster(dict(unit, entries=entries), visit)
    # Use roster fields before manual edits. Keep stable IDs for unchanged and returning
    # faculty, including records from versions that keyed a listing only by URL.
    prior_ids = {}
    with db:
        db.execute("BEGIN IMMEDIATE")
        for row in directory_rows(db, report):
            original = row.get("original", row)
            url, name = original["url"], original["name"]
            listing = url, row.get("directory_key", "")
            prior_ids[listing, name] = row["id"]
            if listing not in profiles or profiles[listing][0] != name:
                if not row.get("archived"):
                    put_record(db, "teachers", dict(row, archived=True))
                if listing not in profiles and not unit.get("confirmed_removed"):
                    gaps.append(f"本次目录未见此前的 {row['name']} · {url}")
    for (url, member), (name, row) in profiles.items():
        teacher_id = prior_ids.get(((url, member), name)) or (
            uid(key, url, name, member) if member else uid(key, url, name))
        original_docs = (get_record(db, "documents", teacher_id) or {}).get("sources", {})
        docs = {}
        if member:
            soup, base = row, url
            history = [visits["directory", url]]
        else:
            soup, base = visit("profile", url, teacher_id)
            history = [visits["profile", url]]
        homes = []
        if soup:
            docs[url] = full_text(soup, base)
            homes = [h for h in homepages(unit, soup, base) if h != url and h not in pages]
        for home in homes:
            page, home_base = visit("homepage", home, teacher_id)
            if page:
                docs[home] = full_text(page, home_base)
        history.extend(visits["homepage", home] for home in homes)
        extracted = fields({url: docs[url]} if url in docs else {})
        # A prefilter signal is enough. Keep unreviewed text only in documents.
        clue = fields(docs)["research"] if homes else extracted["research"]
        hint = clue not in ("", "暂无", "无", "待更新")
        del extracted["research"]
        teacher = dict(identity, id=teacher_id, research="", research_hint=hint,
                       url=url, name=name, homepage_candidates=homes, curated={},
                       directory_only=bool(member), homepage=url if soup and not member else "",
                       collected_at=max(v["date"] for v in history),
                       archived=False, visits=history, favorite=False, manual={}, legacy_manual={}, **extracted)
        if member:
            teacher.update(directory_key=member, directory_url=url)
        teacher["original"] = {k: teacher[k] for k in ("name", "title", "research", "email", "homepage", "url")}
        with db:
            db.execute("BEGIN IMMEDIATE")
            previous = get_record(db, "teachers", teacher_id)
            if previous:
                teacher.update(favorite=previous["favorite"], manual=previous["manual"],
                               legacy_manual=previous["legacy_manual"],
                               manual_targets=previous.get("manual_targets", {}), targets=previous["targets"])
                if docs == original_docs:
                    teacher["curated"] = previous.get("curated", {})
                    teacher["reviews"] = previous.get("reviews", {})
            match(teacher, docs, report)
            put_record(db, "documents", {"id": teacher_id, "sources": docs})
            put_record(db, "teachers", teacher)

    for page, urls in pages.items():
        if urls and not any(visits["profile", url]["ok"] for url in urls):
            gaps.append("该目录下全部介绍页无法访问 " + page)
    failures = [v for v in visits.values() if not v["ok"]]
    if data["offline"]:
        gaps.extend("尚未访问或导入 " + v["url"] for v in failures if v["kind"] != "directory")
    if not profiles:
        gaps.append("未取得教师名单")
    if expected is not None and len(profiles) != expected:
        gaps.append(f"目录应有 {expected} 人，实际识别 {len(profiles)} 人")
    if len(failures) >= FAILURE_LIMIT:
        gaps.append(f"仍有至少 {FAILURE_LIMIT} 个访问失败项")
    if gaps:
        status = "未完成"
    elif expected is None:
        status = "已遍历已知目录，总数未知"
    else:
        status = "目录人数已核对" + ("，仍有零散访问失败" if failures else "")
    details = [v for v in visits.values() if v["kind"] == "profile"]
    homes = [v for v in visits.values() if v["kind"] == "homepage"]
    report.update(total=len(profiles), pages=list(pages), failures=failures, gaps=gaps,
                  profiles=len(details), profiles_ok=sum(v["ok"] for v in details),
                  homepages=len(homes), homepages_ok=sum(v["ok"] for v in homes),
                  status=status, complete=not gaps and expected is not None)
    with db:
        return recount(db, report)


def summary(reports):
    return dict(coverage=reports, **coverage_summary(reports))


def handle(action, data):
    with closing(connect()) as db:
        if action == "discovery.report":
            from .report import report
            db.execute("BEGIN")
            return report(list_records(db, "teachers"), list_records(db, "coverage"), data)
        if action in ("discovery.crawl", "discovery.import"):
            validate_units(db, data.get("units"))
            data = dict(data, offline=action == "discovery.import")
            reader = Reader()
            with reader.session:
                return summary([crawl_unit(db, reader, data, unit) for unit in data["units"]])
        local = {"discovery.rematch": rematch, "discovery.update": update, "discovery.add": add,
                 "discovery.read": read, "discovery.review": review}
        if action in local:
            with db:
                db.execute("BEGIN IMMEDIATE")
                return local[action](db, data)
        raise ValueError("未知检索操作")
