"""Exercise both capture paths through the command API and actual local sites."""

import os
import tempfile
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from advisor.core import run


class FacultyCapture(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, FAA_DB=str(Path(tmp) / "db"),
                                     FAA_ALLOW_LOOPBACK="1", FAA_DELAY="0", FAA_MAIL_MCP=""))

    def test_saved_profile_preserves_quotable_blocks_papers_and_their_links(self):
        root = "https://school.example"
        profile = root + "/li"
        html = """
            <nav>研究方向：网站导航</nav><h1>李艺</h1>
            <h2>研究方向</h2><p>研究<strong>脉冲</strong>神经网络。</p>
            <p>关注<i>低功耗</i>电路。<br>另研究光学成像。</p>
            <h3>代表论文</h3><ol>
              <li>Li Y. <a href="https://papers.example/a">Spiking networks</a> (2026).</li>
              <li>Li Y. <em>Optical design</em> (2025).</li>
            </ol>
            <h3>教学经历</h3><p>电路实验课</p>
            <footer>学院页脚</footer>"""
        run("discovery.import", dict(directions=["类脑计算"], units=[dict(
            school="江大", department="物理系", url=root, snapshots={
                root: '<a class="teacher" href="/li">李艺</a>', profile: html,
            })]))
        row, = run("discovery.read", {})["items"]
        text = row["sources"][profile]
        self.assertIn("## 研究方向\n研究脉冲神经网络。\n关注低功耗电路。\n另研究光学成像。", text)
        self.assertNotIn("网站导航", text)
        self.assertNotIn("学院页脚", text)
        self.assertIn("### 代表论文", text)
        self.assertIn("Li Y. Spiking networks (2026).", text)
        self.assertLess(text.index("https://papers.example/a"), text.index("Optical design"))
        self.assertEqual(row["papers"], ["Li Y. Spiking networks (2026).", "Li Y. Optical design (2025)."])

    def test_notices_after_publications_remain_only_in_the_source(self):
        root = "https://school.example"
        notices = ('<a href="/apply">招生公告及申请截止时间</a>', '<p>今年招收2人，申请截止时间为5月10日</p>')
        snapshots = {root: ''.join(f'<a class="teacher" href="/{i}">王明{i}</a>' for i in range(2))}
        for i, notice in enumerate(notices):
            snapshots[root + f"/{i}"] = '<h3>学术成果</h3><p>王明 论文甲</p>' + notice
        run("discovery.import", dict(directions=["类脑计算"], units=[dict(
            school="江大", department="物理系", url=root, snapshots=snapshots)]))
        for row in run("state", {})["teachers"]:
            self.assertEqual(row["papers"], ["王明 论文甲"])
            self.assertNotIn("申请截止时间", str(row))
        for row in run("discovery.read", {})["items"]:
            self.assertIn("申请截止时间", row["sources"][row["url"]])

    def test_contact_is_from_the_teacher_not_a_link_destination(self):
        root = "https://school.example"
        profile, site = root + "/li", "https://li.github.io/"
        html = """
            <a href="https://editor:private123@example.net/">个人主页</a>
            <a href="/news?email=editor@example.net">新闻</a>
            <p>邮件<a href="mailto:li@example.edu?subject=工作">li@example.edu</a></p>
            <a href="https://li.github.io/">个人主页</a>"""
        run("discovery.import", dict(directions=["类脑计算"], units=[dict(
            school="江大", department="物理系", url=root, snapshots={
                root: '<a class="teacher" href="/li">李艺</a>', profile: html,
                site: '<p>李艺 <a href="mailto:other@example.edu">邮箱</a></p>',
            })]))
        row, = run("discovery.read", {})["items"]
        self.assertEqual(row["email"], "li@example.edu")
        self.assertEqual(row["homepage_candidates"], [site])
        self.assertNotIn("private123", str(row))
        self.assertNotIn("private123", str(run("state", {})))
        run("discovery.review", {"reviews": [dict(
            id=row["id"], direction="类脑计算", research="", match="unknown",
            reason="缺研究主题", homepage=site)]})
        confirmed, = run("state", {})["teachers"]
        self.assertEqual(confirmed["email"], "li@example.edu")

    def test_plain_email_ignores_printed_urls_and_respects_inline_boundaries(self):
        root = "https://school.example"
        profile = root + "/li"
        html = """
            <p>个人主页：https://editor:private123@example.net/</p>
            <p>新闻链接 https://example.net/news?email=editor@example.net</p>
            <a href="/news?email=editor@example.net">新闻</a>
            <p>邮箱<span>li@example.edu</span></p>"""
        run("discovery.import", dict(directions=["类脑计算"], units=[dict(
            school="江大", department="物理系", url=root, snapshots={
                root: '<a class="teacher" href="/li">李艺</a>', profile: html,
            })]))
        row, = run("discovery.read", {})["items"]
        self.assertEqual(row["email"], "li@example.edu")
        self.assertNotIn("private123", str(row))

    def test_only_academic_homepage_candidates_are_visited_even_in_sidebars(self):
        seen = []
        pages = {"/index": '<a class="teacher" href="/li">李艺</a>'}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.path)
                self.send_response(200 if self.path in pages else 404)
                self.end_headers()
                self.wfile.write(pages.get(self.path, "").encode())

            def log_message(self, *_):
                pass

        server = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), Handler))
        self.addCleanup(server.shutdown)
        Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        site = f"http://127.0.0.1:{server.server_port}"
        other = f"http://localhost:{server.server_port}"
        pages.update({
            "/li": f"""
                <nav><a href="/">学院主页</a></nav>
                <p><a href="/news/123">个人主页上线新闻</a></p>
                <a href="/apply">招生主页</a>
                <a class="pick" href="/open">实习机会主页</a>
                <a class="pick" href="/opportunities">Internship website</a>
                <a class="pick" href="/internships">个人主页</a>
                <p>物理学院 <a href="{other}/work">李老师个人主页</a></p>
                <a class="pick" href="/profile">计算机学院个人主页</a>
                <p>个人主页：<a href="/group">实验室主页</a></p>
                <a href="/papers">Publications website</a>
                <aside><p><span>个人主页：</span> <a href="{other}/person">访问</a></p>
                <a aria-label="Academic website" href="/second">English</a></aside>
                <a href="/news/666">个人主页</a>
                <footer><a href="/footer">学校主页</a></footer>""",
            "/person": "<h1>李艺，江大</h1>",
            "/work": "<h1>李艺，研究工作</h1>",
        })
        coverage, = run("discovery.crawl", dict(directions=["类脑计算"], units=[dict(
            school="江大", department="物理系", url=site + "/index", expected=1,
            homepage_selector="a.pick")]))["coverage"]
        self.assertCountEqual(seen, ["/index", "/li", "/work", "/profile", "/person", "/second"])
        self.assertEqual((coverage["profiles_ok"], coverage["homepages"], coverage["homepages_ok"]), (1, 4, 2))
        row, = run("discovery.read", {})["items"]
        self.assertIn(other + "/person", row["sources"])
        self.assertIn(site + "/second", row["homepage_candidates"])
        self.assertEqual(row["homepage"], site + "/li")
        self.assertEqual(row["homepages"], [])

    def test_campus_template_with_nested_headings_and_sidebar_text(self):
        root = "https://school.example"
        profile = root + "/x"
        html = """<!DOCTYPE html>
            <div class="head-box"><a href="/">重复导航</a></div>
            <h4><p>研究领域</p></h4><p>类脑计算</p>
            <aside><b>个人主页：</b> https://li.example/</aside>
            <h4><p>学术成果</p></h4><p>Li. Neural chips.</p>
            <h4><p>学术兼职</p></h4><p>IEEE Member</p>"""
        run("discovery.import", dict(directions=["类脑计算"], units=[dict(
            school="江大", department="物理系", url=root, snapshots={
                root: '<a class="teacher" href="/x">李艺</a>', profile: html,
            })]))
        row, = run("discovery.read", {})["items"]
        self.assertTrue(row["sources"][profile].startswith("#### 研究领域\n类脑计算"))
        self.assertEqual(row["homepage_candidates"], ["https://li.example/"])
        self.assertEqual(row["papers"], ["Li. Neural chips."])

    def test_bad_link_does_not_discard_remaining_official_evidence(self):
        root = "https://school.example"
        profile = root + "/x"
        html = """
            <nav><a href="/">Website</a></nav>
            <a href="https://[broken">个人主页</a>
            <p>课题组主页：<a href="/another">Homepage</a></p>
            <p>个人主页：<a href="https://x.github.io/">GitHub Pages</a></p>
            <p>研究方向：类脑计算</p>"""
        run("discovery.import", dict(directions=["类脑计算"], units=[dict(
            school="江大", department="物理系", url=root, snapshots={
                root: '<a class="teacher" href="/x">李艺</a>', profile: html,
            })]))
        row, = run("discovery.read", {})["items"]
        self.assertIn("类脑计算", row["sources"][profile])
        self.assertEqual(row["homepage_candidates"], ["https://x.github.io/"])
