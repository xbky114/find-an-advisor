"""Faculty directory traversal. All extracted text is untrusted data."""

import ipaddress
import os
import re
import socket
import time
from urllib.parse import urljoin, urlsplit, urldefrag

import requests
from bs4 import BeautifulSoup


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


def link(base, a):
    href = a.get("href", "").strip()
    if href.lower().startswith(("#", "mailto:", "javascript:", "tel:")) or not href:
        return ""
    return urldefrag(urljoin(base, href)).url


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
        for a in soup.select(unit.get("profile_selector", "a.teacher, .teacher a, a.profile, .faculty a")):
            if dest := link(base, a):
                profiles[dest] = a.get_text(" ", strip=True)
                pages[url].append(dest)
            else:
                gaps.append(f"未解析的教师链接 {a.get_text(strip=True)} · {url}")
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
        if not pages[url] and len(queue) == before:
            gaps.append("目录未解析到教师或分支 " + url)
    return profiles, pages, gaps


def homepages(unit, soup, base):
    pattern = re.compile(r"个人(主[页頁]|网[站页])|主页|个人站点|home\s*page|personal (site|website)|website", re.I)
    selected = soup.select(unit["homepage_selector"]) if unit.get("homepage_selector") else []
    urls = []
    for a in soup.select("a[href]"):
        label = a.get_text(strip=True) + str(a.get("title", ""))
        previous = a.find_previous_sibling(string=True)
        if a in selected or pattern.search(label) or (previous and pattern.search(str(previous)[-24:])):
            if (dest := link(base, a)) and dest not in urls and dest != base:
                urls.append(dest)
    text = soup.get_text(" ", strip=True)
    for match in re.finditer("(?:" + pattern.pattern + r")\s*[:：]?\s*(?P<url>https?://[^\s<>，。；]+)", text, re.I):
        dest = match["url"].rstrip(".,;)")
        if dest != base and dest not in urls:
            urls.append(dest)
    return urls


def full_text(soup):
    parts = [soup.get_text("\n", strip=True)]
    for a in soup.select('a[href^="mailto:"]'):
        parts.append(a["href"].split("?", 1)[0])
    return "\n".join(parts)


def fields(documents):
    text = "\n".join(documents.values())

    def read(pattern):
        match = re.search(pattern, text, re.I)
        return match.group(1).strip() if match else ""

    papers = []
    section = False
    for line in text.splitlines():
        heading = re.match(r"(?:学术成果|代表性?论文|发表论文|论文(?:列表)?|(?:selected )?publications|papers)\s*[:：]?(.*)", line, re.I)
        if heading:
            line = heading[1].strip()
            section = True
        elif re.match(r"^(?:上一篇|下一篇|页脚|版权所有|研究方向|荣誉|获奖|研究项目|联系方式|教育经历|联系邮箱|教学|专利|awards|projects|contact)", line, re.I):
            section = False
        if section and len(line) >= 4 and line not in papers:
            papers.append(line)
    return dict(
        papers=papers,
        email=read(r"([\w.+-]+@[\w.-]+\.[a-z]{2,})"),
        research=read(r"(?:研究方向|研究领域|学术兴趣|research interests?)\s*[:：]?\s*([^\n]+)"),
        title=read(r"(副教授|教授|讲师|副研究员|研究员|助理教授|Professor|Lecturer)"),
    )
