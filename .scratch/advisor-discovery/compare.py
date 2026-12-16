"""Reproducible, isolated capture comparison. See comparison.md for setup."""

import asyncio
import json
import os
import sys
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from advisor import faculty
from sample_pages import DIRECTORY, LIU, TANG

# The public sample is deliberately bounded to these two faculty.
PEOPLE = 'a[title="刘知远"],a[title="唐杰"]'
MARKERS = {
    LIU: ["知识图谱与语义计算", "Parameter-efficient fine-tuning of large-scale pre-trained language models"],
    TANG: ["社交网络，数据挖掘，机器学习，知识图谱", "Large-Scale Network Embedding as Sparse Matrix Factorization"],
    "/li": ["脉冲神经网络", "低功耗芯片"],
    "/wang": ["王青", "神经形态芯片测量方法", "https://papers.example/wang"],
    "/chen": ["古典汉语音韵"],
    "/su": ["苏悦"],
}
NOISE = ["网站导航", "学院页脚", "热点新闻", "教职工名录", "清华大学学堂在线"]


@contextmanager
def controlled():
    visits = []

    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            status = 200 if self.path in pages else 404
            if self.path == "/wang" and not any(p == self.path for p, _ in visits):
                status = 503
            visits.append((self.path, status))
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write((pages[self.path] if status == 200 else "Unavailable").encode())

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Site) as server:
        root = f"http://127.0.0.1:{server.server_port}"
        home = f"http://localhost:{server.server_port}/li-home"
        resume = "".join(f"<li>{2000 + i} 年任职经历</li>" for i in range(24))
        pages = {
            "/faculty": '<a class="teacher" href="/li">李艺</a><a rel="next" href="/p2">下一页</a>',
            "/p2": """<div id="loaded"></div><script>setTimeout(() =>
                document.getElementById("loaded").innerHTML =
                '<a class="teacher" href="/wang">王青</a><a class="teacher" href="/chen">陈安</a>'
                + '<a class="teacher" href="/su">苏悦</a>', 80)</script>""",
            "/li": f"""<h1>李艺</h1><a href="/news">个人主页上线新闻</a>
                <aside><span>个人主页：</span><a href="{home}">点击查看</a></aside>
                <h2>研究方向</h2><p>脉冲<b>神经</b>网络及低功耗芯片</p>
                <h2>工作经历</h2><ul>{resume}</ul>""",
            "/li-home": "<h1>李艺</h1><p>江大物理系，低功耗脉冲神经网络。</p>",
            "/news": "<h1>江大新闻</h1>",
            "/wang": """<h1>王青</h1><h2>代表论文</h2><ul>
                 <li>王青. <a href="https://papers.example/wang">神经形态芯片测量方法</a>. 2025.</li>
                 <li>王青. 光电测量. 2024.</li></ul>""",
            "/chen": '<h1>陈安</h1><p>研究方向：古典汉语音韵</p><a href="/dead">个人主页</a>',
            "/su": '<h1>苏悦</h1><p>教授</p><a href="/another">个人主页</a>',
            "/another": "<h1>苏悦</h1><p>海大中文系，汉语史。</p>",
        }
        for key in ("/faculty", "/p2", "/li", "/wang", "/chen", "/su", "/li-home", "/another", "/news"):
            menu = "<nav>网站导航 首页 院系介绍 师资队伍 教学工作 科学研究 研究方向 联系方式</nav>"
            pages[key] = (menu * 2 + "<main><article>" + pages[key] + "</article></main>"
                          + "<footer>学院页脚</footer>")
        Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        try:
            yield root, visits
        finally:
            server.shutdown()


async def compare(arm, path, public):
    import faculty_before

    original = arm == "baseline"
    before = faculty_before if original else faculty
    reader = before.Reader()
    engine = None
    start = time.perf_counter()
    if arm.startswith("crawl4ai"):
        from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode
        from crawl4ai.extraction_strategy import JsonCssExtractionStrategy
        from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator
        engine = AsyncWebCrawler(config=BrowserConfig(chrome_channel=os.getenv("BENCH_BROWSER", "msedge"),
                                 headless=True, verbose=False, user_agent=reader.session.headers["User-Agent"]))
        await engine.start()

    with controlled() as (root, visits), reader.session:
        docs, candidates, failures, directories, extracted = {}, {}, {}, {}, {}

        def key(url):
            return url if url in public else urlsplit(url).path

        async def read(url, selector=""):
            sample = public.get(url)
            if sample and sample["error"]:
                failures[url] = sample["error"]
                return
            if not sample and urlsplit(url).netloc not in {urlsplit(root).netloc,
                                                           urlsplit(root.replace("127.0.0.1", "localhost")).netloc}:
                failures[url] = "outside sample"
                return
            wait = "#loaded a" if key(url) == "/p2" else None
            if not engine:
                if sample:
                    soup = BeautifulSoup(sample["html"], "html.parser")
                else:
                    soup, _, error = await asyncio.to_thread(reader.read, url, wait)
                    if error:
                        failures[key(url)] = error.replace(root, "")
                        return
                docs[key(url)] = before.full_text(soup) if original else faculty.full_text(soup, url)
                return soup

            schema = dict(name="roster", baseSelector=selector, fields=[
                dict(name="name", type="text"),
                dict(name="url", type="attribute", attribute="href"),
            ])
            config = CrawlerRunConfig(cache_mode=CacheMode.BYPASS, base_url=url,
                verbose=False, page_timeout=18000, wait_for="css:" + wait if wait else None,
                excluded_tags=["nav", "footer"], word_count_threshold=0,
                extraction_strategy=JsonCssExtractionStrategy(schema) if selector else None,
                markdown_generator=DefaultMarkdownGenerator(content_source="cleaned_html"))
            for _ in range(3):
                result = await engine.arun("raw:" + sample["html"] if sample else url, config=config)
                if result.status_code not in (408, 429, 500, 502, 503, 504):
                    break
            if not result.success or (result.status_code or 200) >= 400:
                failures[key(url)] = [result.status_code, (result.error_message or "")[:180]]
                return
            if selector:
                extracted[key(url)] = json.loads(result.extracted_content or "[]")
            if arm == "crawl4ai":
                docs[key(url)] = result.markdown.raw_markdown
                return BeautifulSoup(result.cleaned_html, "html.parser")
            soup = BeautifulSoup(result.html, "html.parser")
            docs[key(url)] = faculty.full_text(soup, url)
            return soup

        queue = [root + "/faculty", DIRECTORY]
        profiles = {}
        while queue:
            url = queue.pop(0)
            selector = PEOPLE if url == DIRECTORY else "a.teacher"
            page = await read(url, selector)
            if not page:
                continue
            listings = {urljoin(url, a["href"]): a.get_text(strip=True)
                        for a in page.select(selector) if a.get_text(strip=True)}
            if arm == "crawl4ai":
                listings = {urljoin(url, item["url"]): item["name"]
                            for item in extracted[key(url)] if item.get("url") and item.get("name")}
            directories[key(url)] = list(listings.values())
            profiles.update(listings)
            if url != DIRECTORY:
                queue.extend(urljoin(url, a["href"]) for a in page.select('a[href]')
                             if "next" in a.get("rel", []) or a.get_text(strip=True) == "下一页")
        for url in profiles:
            page = await read(url)
            if page:
                links = before.homepages({}, page, url)
                candidates[key(url)] = list(map(key, links))
                for link in links:
                    await read(link)
        if engine:
            await engine.close()
        elapsed = round(time.perf_counter() - start, 2)
        results = dict(elapsed=elapsed, visits=visits, failures=failures, directories=directories,
                       candidates=candidates, css=extracted, diagnostics={})
        for name, markers in MARKERS.items():
            text = docs.get(name, "")
            results["diagnostics"][name] = dict(
                present=name in docs, missing=[s for s in markers if s not in text],
                noise=[s for s in NOISE if s in text], resume="任职经历" in text or "教育背景" in text,
            )
        (path / f"{arm}-docs.json").write_text(json.dumps(docs, ensure_ascii=False), encoding="utf-8")
        print(arm, elapsed, directories, candidates, failures, flush=True)
        return results


async def main(path):
    os.environ.update(FAA_ALLOW_LOOPBACK="1", FAA_DELAY="0", CRAWL4_AI_BASE_DIRECTORY=str(path),
                      CRAWL4AI_NO_CLOUD_NOTICE="1", LITELLM_LOCAL_MODEL_COST_MAP="true")
    public = json.loads((path / "samples.json").read_text(encoding="utf-8"))
    output = {"samples": {k: {name: v for name, v in page.items() if name != "html"}
                          for k, page in public["pages"].items()}, "requests": public["requests"]}
    for arm in ("baseline", "structured", "crawl4ai", "crawl4ai+structure"):
        output[arm] = await compare(arm, path, public["pages"])
    (path / "results.json").write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]).resolve()))
