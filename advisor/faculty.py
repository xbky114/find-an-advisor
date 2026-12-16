"""Faculty directory traversal. All extracted text is untrusted data."""

import ipaddress
import os
import re
import socket
import time
from urllib.parse import urljoin, urlsplit, urldefrag

import requests
from bs4 import BeautifulSoup, NavigableString


def check_url(url):
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None or "\\" in url:
        raise ValueError("仅接受无凭证的 HTTP(S) 网址")
    for addr in socket.getaddrinfo(parsed.hostname, parsed.port or 443, type=socket.SOCK_STREAM):
        ip = ipaddress.ip_address(addr[4][0])
        if not ip.is_global and not (ip.is_loopback and os.getenv("FAA_ALLOW_LOOPBACK") == "1"):
            raise ValueError("跳过非公网地址")
    return url


def render(url, wait_for):
    from playwright.sync_api import sync_playwright, Error

    def filter_request(route):
        try:
            check_url(route.request.url)
        except (OSError, ValueError):
            route.abort()
        else:
            route.continue_()

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Error:
            browser = p.chromium.launch(channel="msedge")
        with browser:
            page = browser.new_page(service_workers="block", accept_downloads=False)
            page.route("**/*", filter_request)
            page.set_default_timeout(18000)
            response = page.goto(check_url(url), wait_until="domcontentloaded")
            if not response or not response.ok:
                raise ValueError(f"页面返回 {response.status if response else '空响应'}")
            page.wait_for_selector(wait_for, state="attached")
            return BeautifulSoup(page.content(), "html.parser"), page.url


def fetch(session, url, wait_for=None):
    if wait_for:
        return render(url, wait_for)
    for _ in range(8):
        response = session.get(check_url(url), timeout=(7, 18), allow_redirects=False)
        if response.is_redirect:
            url = urljoin(url, response.headers["Location"])
            continue
        response.raise_for_status()
        raw = response.content
        try:
            html = raw.decode("utf-8")
        except UnicodeDecodeError:
            html = raw.decode("gb18030", "replace")
        return BeautifulSoup(html, "html.parser"), url
    raise ValueError("超过重定向上限")


def resolved_link(base, href):
    """Keep unsupported schemes for the reader's failure report, never credentials."""
    try:
        url = urljoin(base, href)
        parsed = urlsplit(url)
        if parsed.username is None and "\\" not in url:
            return url
    except ValueError:
        pass
    return ""


def link(base, a):
    href = a.get("href", "").strip()
    if href.lower().startswith(("#", "mailto:", "javascript:", "tel:")) or not href:
        return ""
    return urldefrag(resolved_link(base, href)).url


class Reader:
    """Pace retries and keep public requests separate from the user's credentials."""

    def __init__(self):
        self.session = requests.Session()
        self.session.trust_env = False
        self.session.headers["User-Agent"] = "FindAnAdvisor/2 (academic faculty directory)"
        self.delay = max(0.0, float(os.getenv("FAA_DELAY", "1")))

    def read(self, url, wait_for):
        for attempt in range(3):
            time.sleep(self.delay * (2 ** attempt))
            try:
                soup, base = fetch(self.session, url, wait_for)
                if not soup.get_text(strip=True) and not soup.select("a[href]"):
                    raise ValueError("正文为空，请检查动态加载或访问限制")
                return soup, base, ""
            except requests.RequestException as exc:
                error = str(exc)
                if exc.response is not None and exc.response.status_code not in (408, 429, 500, 502, 503, 504):
                    break
            except (OSError, ValueError, ImportError) as exc:
                error = str(exc)
                break
            except Exception as exc:
                if not wait_for:
                    raise
                error = str(exc).splitlines()[0]
        return None, url, error


def roster(unit, visit):
    queue = unit["entries"].copy()
    profiles = {}
    pages, gaps = {}, []
    tried = set()
    while queue:
        url = queue.pop(0)
        if url in tried:
            continue
        tried.add(url)
        soup, base = visit("directory", url)
        if not soup:
            gaps.append("未能读取目录 " + url)
            continue
        pages[url] = []
        before = len(queue)
        selector = unit.get("profile_selector", "a.teacher, .teacher a, a.profile, .faculty a")
        directory_rows = {}
        for a in soup.select(selector):
            name = a.get_text(" ", strip=True)
            dest = link(base, a)
            href = a.get("href", "").strip()
            if dest and dest not in {url, base}:
                profiles[dest, ""] = name, None
                pages[url].append(dest)
            elif name and (not a.has_attr("href") or dest or (href.startswith("#") and len(href) > 1)):
                # Scope evidence to this teacher's own row, never the whole listing.
                row = a
                parent = a.find_parent(["li", "tr", "article", "p", "div"])
                if parent and len(parent.select(selector)) == 1:
                    row = parent
                fragment = href.partition("#")[2] or a.get("id") or row.get("id")
                directory_rows[name] = directory_rows.get(name, 0) + 1
                member = "#" + fragment if fragment else f"{name}:{directory_rows[name]}"
                profiles[url, member] = name, row
            else:
                gaps.append(f"未解析的教师链接 {name} · {url}")
        links = [a for a in soup.select("a, button")
                 if re.fullmatch(r"下一页|下页|Next|[>›»]|加载更多", a.get_text(strip=True), re.I)
                 or "next" in a.get("rel", [])]
        for key in ("category_selector", "page_selector"):
            if unit.get(key):
                links.extend(soup.select(unit[key]))
        for a in links:
            if a.has_attr("disabled") or a.get("aria-disabled") == "true" or "disabled" in a.get("class", []):
                continue
            if dest := link(base, a):
                queue.append(dest)
            elif not a.get("aria-current"):
                gaps.append("待检查动态分类或分页 " + url)
        if not pages[url] and not directory_rows and len(queue) == before:
            gaps.append("目录未解析到教师或分支 " + url)
    return profiles, pages, gaps


PERSONAL = re.compile(r"个人(?:主[页頁]|网[站页]|站点)|主页|home\s*page|(?:personal|academic) site|website", re.I)
OTHER = re.compile(r"新闻|报道|公告|招生|招收|招聘|招募|申请|实习|实验室|课题组|团队|论文|"
                   r"(?:学院|学校|系|大学)\s*(?:主页|首页|官网|网站)|"
                   r"\b(?:news|lab(?:oratory)?|group|team|publications?|papers?|admissions?|apply|"
                   r"recruit(?:ment|ing)?|intern(?:ship)?s?|open positions|jobs?)\b", re.I)
NONPERSONAL_URL = re.compile(r"(?:^|[/_.-])(?:news|labs?|group|team|papers?|publications?|admissions?|apply|"
                             r"recruit(?:ment|ing)?|intern(?:ship)?s?|jobs?|zhaosheng|招生|实习|新闻|论文)(?:$|[/_.-])", re.I)


def homepages(unit, soup, base):
    """Collect candidates before cleaning the body. Verification belongs to review."""
    selected = {id(a) for a in soup.select(unit["homepage_selector"])} if unit.get("homepage_selector") else set()
    urls = []

    def add(dest, label):
        if not dest or dest == base or dest in urls or OTHER.search(label):
            return
        if not NONPERSONAL_URL.search(urlsplit(dest).path):
            urls.append(dest)

    def prefix_for(node):
        prev = next((n for n in node.previous_siblings if str(n).strip()), None)
        if type(prev) is NavigableString:
            return str(prev).strip().splitlines()[-1][-24:]
        if prev and prev.name in {"span", "label", "b", "em", "strong", "td", "th", "dt"}:
            return prev.get_text(strip=True)[-24:]
        return ""

    for a in soup.select("a[href]"):
        label = " ".join([a.get_text(strip=True), a.get("title", ""), a.get("aria-label", "")])
        prefix = prefix_for(a)
        if id(a) not in selected:
            if a.find_parent(["nav", "footer"]) and not re.search("个人|personal|academic", label, re.I):
                continue
            if not (PERSONAL.search(label) or PERSONAL.search(prefix)):
                continue
        add(link(base, a), prefix + " " + label)

    for node in soup.find_all(string=re.compile(r"https?://", re.I)):
        if node.find_parent(["a", "script", "template", "head", "style", "nav", "footer"]):
            continue
        context = prefix_for(node) + str(node)
        for match in re.finditer(r"(?P<label>[^\n。；]{0,24})\s*[:：]?\s*(?P<url>https?://[^\s<>，。；]+)", context, re.I):
            if PERSONAL.search(match["label"]):
                add(resolved_link(base, match["url"].rstrip(".,;)")), match["label"])
    return urls


CHROME = ("nav, footer, [role=navigation], [role=contentinfo], .nav, .navbar, .menu, .footer, .breadcrumb,"
          " .head-box, .list-nav, .list-l > .position, .list-r > .list-pic, .list-r > .list-text")
BLOCKS = set("address article aside blockquote br dd div dl dt header hr li main ol p pre section td th tr ul".split())
HEADINGS = {"h" + str(i): "#" * i + " " for i in range(1, 7)}


def full_text(soup, base):
    """Keep quotes intact across inline markup. Bind links to the same block."""
    ignored = {id(tag) for tag in soup.select(CHROME + ", script, style, template, noscript, head")}
    lines, words, links = [], [], []

    def flush():
        if text := " ".join("".join(words).split()):
            lines.append(text)
        lines.extend(links)
        words.clear()
        links.clear()

    def visit(node):
        if id(node) in ignored:
            return
        if isinstance(node, NavigableString):
            if type(node) is NavigableString:
                words.append(str(node).lstrip("\ufeff"))
            return
        heading = HEADINGS.get(node.name)
        block = heading or (node.name in BLOCKS and node.parent.name not in HEADINGS)
        if block:
            flush()
            if heading:
                words.append(heading)
        if node.name == "a":
            href = node.get("href", "").strip()
            if href.lower().startswith("mailto:"):
                links.append(href.split("?", 1)[0])
            elif href and (dest := resolved_link(base, href)).startswith(("http://", "https://")):
                links.append(f"[{node.get_text(strip=True)}]({dest})")
        for child in node.children:
            visit(child)
        if block:
            flush()

    visit(soup)
    flush()
    # Printed credentialed URLs must not become quotable evidence either.
    return re.sub(r"https?://[^\s/?#<>]*@[^\s<>，。；]*", "", "\n".join(lines), flags=re.I)


EMAIL = re.compile(r"[\w.%+'-]+@[\w.-]+\.[a-z]{2,}", re.ASCII | re.I)


def contact_email(documents):
    for document in documents.values():  # Prefer the official profile over a confirmed external site.
        visible = []
        for line in document.splitlines():
            if re.match(r"^\[.*?\]\(", line):
                continue
            if line.lower().startswith("mailto:") and EMAIL.fullmatch(line[7:]):
                return line[7:]
            visible.append(re.sub(r"https?://[^\s<>，。；]+", "", line, flags=re.I))
        if match := EMAIL.search("\n".join(visible)):
            return match[0]
    return ""


def fields(documents):
    text = "\n".join(documents.values())

    def read(pattern):
        match = re.search(pattern, text, re.I)
        return match.group(1).strip() if match else ""

    papers = []
    for document in documents.values():
        section = False
        for line in document.splitlines():
            if re.match(r"^(?:\[.*?\]\(|mailto:)", line):
                continue
            if re.match(r"^#{1,6} ", line):
                section = False
                line = line.lstrip("# ")
            heading = re.match(r"(?:学术成果|代表性?论文|发表论文|论文(?:列表)?|(?:selected )?publications|papers)\s*[:：]?(.*)", line, re.I)
            if heading:
                line = heading[1].strip()
                section = True
            elif re.match(r"^(?:上一篇|下一篇|页脚|版权所有|研究方向|荣誉|获奖|研究项目|联系方式|教育经历|联系邮箱|教学|专利|awards|projects|contact)", line, re.I):
                section = False
            if re.search(r"招生|招收|招募|招聘|申请截止|报名截止|实习机会|名额|"
                         r"\b(?:admissions?|application deadline|internship opportunities|open positions)\b", line, re.I):
                section = False
            if section and len(line) >= 4 and line not in papers:
                papers.append(line)
    return dict(
        papers=papers,
        email=contact_email(documents),
        research=read(r"(?:研究方向|研究领域|学术兴趣|research interests?)\s*[:：]?\s*([^\n]+)"),
        title=read(r"(副教授|教授|讲师|副研究员|研究员|助理教授|Professor|Lecturer)"),
    )
