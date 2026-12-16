"""Standalone snapshot of reviewed faculty. No student records or external assets."""
from collections import Counter
from datetime import date
from html import escape
from urllib.parse import urlsplit

from .workspace import available, directory, safe_name


def _link(url, title):
    if not isinstance(url, str):
        return ""
    try:
        parts = urlsplit(url)
        if parts.scheme not in ("https", "http") or not parts.hostname or parts.username or parts.password:
            return ""
    except (ValueError, TypeError):
        return ""
    return f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">{escape(title)}</a>'


LABELS = {"hit": "命中", "miss": "未命中", "unknown": "信息不足"}


def _card(person):
    state = person.get("match", "unknown")
    title = " · ".join(escape(person.get(k) or "") for k in ("school", "department", "title") if person.get(k))
    links = [_link(person.get("homepage"), "个人主页" if person.get("homepages") else "教师主页"),
             _link(person.get("url") or person.get("directory_url"), "院系来源")]
    reviews = []
    for topic, review in person.get("reviews", {}).items():
        citation = _link(review.get("source"), "查看依据")
        reviews.append(f'<li><b>{escape(topic)}</b> · {LABELS.get(review.get("match"), "待核对")}　'
                       f'{escape(review.get("reason") or "")} {citation}</li>')
    details = '<details><summary>方向判断与来源</summary><ul>' + "".join(reviews) + '</ul></details>' if reviews else ""
    return (f'<article data-match="{escape(state)}"><small>{LABELS.get(state, "信息不足")}</small>'
            f'<h2>{escape(person["name"])}</h2><div>{title}</div><p>{escape(person.get("research") or "研究内容待核实")}</p>'
            f'<footer>{escape(person.get("email") or "")} {" ".join(links)}</footer>{details}</article>')


def report(teachers, coverage, data):
    units = data.get("units", [data])
    if not isinstance(units, list) or not units or not all(isinstance(u, dict) for u in units):
        raise ValueError("请提供检索范围")
    def selected(row):
        return any(all(k not in u or u[k] == row.get(k) for k in ("school", "department")) for u in units)

    rows = [t for t in teachers if not t.get("archived") and selected(t)]
    if not rows:
        raise ValueError("所选范围没有在用导师记录")
    counts = Counter(t.get("match", "unknown") for t in rows)
    day = date.today()
    label = safe_name(data.get("title"), "导师检索")
    path = available(directory("advisors_info"), f"{label}_{day:%Y%m%d}", ".html")
    overview = []
    for c in coverage:
        if selected(c):
            unit = " · ".join(escape(c.get(k) or "") for k in ("school", "department", "status"))
            gaps = "；".join(escape(str(x)) for x in c.get("gaps", []))
            overview.append(f'<p>{unit}　识别 {int(c.get("total") or 0)} 人　{gaps}</p>')
    filters = "".join(f'<option value="{k}">{v} {counts[k]}</option>' for k,v in LABELS.items())
    cards = "".join(_card(t) for t in sorted(rows, key=lambda t: t.get("match") != "hit"))
    with path.open("x", encoding="utf-8") as out:
        out.write(f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><title>{escape(label)}</title>
<style>
*{{box-sizing:border-box}} body{{margin:auto;max-width:960px;padding:4vw;background:#f6f7f3;color:#183632;font:16px/1.65 system-ui}}
h1,h2,p{{margin:.3em 0}} header,footer,div{{color:#4b645e;font-size:14px}} a{{color:#086960;margin-right:12px}}
nav{{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:24px 0}} input,select,article{{border:1px solid #dce4df;border-radius:10px;background:white;padding:12px;font:inherit}}
input{{min-width:160px;flex:1}} article{{margin:12px 0;padding:22px;overflow-wrap:anywhere}}
small{{float:right;border-radius:6px;background:#f0f1ed;padding:3px 10px}}[data-match=hit] small{{background:#d8f4e9;color:#065940}}
summary{{cursor:pointer;color:#106359}}details{{margin-top:12px;font-size:14px}}li{{margin:8px 0}}
</style><header>寻师手册　/　{day.isoformat()}</header><h1>{escape(label)}</h1>
<details><summary>院系覆盖情况</summary>{''.join(overview) or '暂无覆盖记录'}</details>
<nav><input type="search" placeholder="搜索姓名、院系、研究方向" aria-label="搜索导师">
<select aria-label="方向判断"><option value="">全部 {len(rows)}</option>{filters}</select><output></output></nav>
<main>{cards}</main><script>
const q=document.querySelector('input'), f=document.querySelector('select');
function filter(){{let n=0;for(const el of document.querySelectorAll('article')){{
el.hidden=!!((f.value&&f.value!==el.dataset.match)||!el.textContent.toLowerCase().includes(q.value.trim().toLowerCase()));
if(!el.hidden)n++;}}document.querySelector('output').textContent='显示 '+n+' 人';}}
q.oninput=f.onchange=filter;filter();
</script></html>""")
    return {"path": str(path), "total": len(rows), **{key: counts[key] for key in LABELS}}
