"""Exercise discovery through the command API against faculty websites we control."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from advisor.core import connect, put_record, run
from advisor.server import make_server


class Discovery(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, FAA_DB=str(Path(directory) / "db"),
                                     FAA_ALLOW_LOOPBACK="1", FAA_DELAY="0", FAA_MAIL_MCP=""))
        self.pages, self.seen = {}, []
        site = self

        class Faculty(BaseHTTPRequestHandler):
            def do_GET(self):
                site.seen.append(self.path)
                page = site.pages.get(self.path, 404)
                if isinstance(page, list):
                    page = page.pop(0) if len(page) > 1 else page[0]
                self.send_response(page if isinstance(page, int) else 200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                if isinstance(page, str):
                    self.wfile.write(page.encode())

            def log_message(self, *_):
                pass

        server = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), Faculty))
        self.addCleanup(server.shutdown)
        Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        self.url = f"http://127.0.0.1:{server.server_port}"
        self.unit = dict(school="江大", department="物理学院", url=self.url + "/faculty")
        self.plan = dict(directions=["类脑计算"], units=[self.unit])

    def test_d03_pending_research_and_keyword_lines_stay_out_of_the_student_record(self):
        profile = self.url + "/li"
        self.unit.update(snapshots={
            self.unit["url"]: '<a class="teacher" href="/li">李</a>',
            profile: '<p>网站导航 研究方向：脉冲神经网络 专业经历 林业局 论文目录 招生通知 页脚</p>',
        })
        run("discovery.import", self.plan)
        [teacher] = run("state", {})["teachers"]
        self.assertEqual(teacher["research"], "")
        self.assertEqual(teacher["pending"], ["类脑计算"])
        self.assertNotIn("专业经历", str(teacher))
        [pending] = run("discovery.read", {"pending": True})["items"]
        self.assertIn("专业经历", pending["sources"][profile])
        self.assertEqual(pending["research"], "")

    def test_d04_all_three_outcomes_have_independent_research_and_review_evidence(self):
        subjects = (
            ("脉冲神经网络、光学", "hit", "脉冲神经网络", "采用神经脉冲机制"),
            ("神经形态芯片", "hit", "神经形态芯片", "以硬件模拟神经系统"),
            ("忆阻阵列神经计算", "hit", "忆阻阵列模拟突触学习", "论文用忆阻器模拟突触"),
            ("地质测年", "miss", "同位素测年", "只研究地质年代"),
            ("", "unknown", "", "仅有职称，缺少研究介绍和论文"),
        )
        self.pages.update({
            "/faculty": "".join(f'<a class="teacher" href="/{i}">教师{i}</a>' for i in range(5)),
            "/0": "<p>研究方向：脉冲神经网络、光学</p>",
            "/1": "<p>专攻神经形态芯片</p>",
            "/2": "<h3>代表论文</h3><p>教师2. 忆阻阵列模拟突触学习</p>",
            "/3": "<p>研究岩石的同位素测年</p>",
            "/4": "<p>教授</p>",
        })
        run("discovery.crawl", self.plan)
        decisions = []
        for row, (research, result, quote, reason) in zip(
                run("discovery.read", {"pending": True})["items"], subjects, strict=True):
            source = row["url"] if quote else ""
            decisions.append(dict(id=row["id"], direction="类脑计算", research=research,
                                  research_quote=quote, research_source=source,
                                  match=result, source=source, quote=quote, reason=reason))
        [report] = run("discovery.review", {"reviews": decisions})["coverage"]
        self.assertEqual((report["hit"], report["miss"], report["unknown"], report["pending"]), (3, 1, 1, 0))
        for row, (research, result, quote, reason) in zip(run("state", {})["teachers"], subjects, strict=True):
            self.assertEqual((row["research"], row["match"]), (research, result))
            self.assertFalse(row["manual"])
            self.assertEqual(row["curated"]["research_quote"], quote)
            self.assertEqual(row["reviews"]["类脑计算"]["reason"], reason)
            self.assertIn(reason, str(row["evidence"]))

    def test_d04_requires_current_teacher_evidence_for_both_claims(self):
        profile = self.url + "/a"
        self.unit["snapshots"] = {
            self.unit["url"]: '<a class="teacher" href="/a">甲</a>',
            profile: "<p>研究方向：脉冲神经网络</p><p>近期工作涉及神经编码</p>",
        }
        run("discovery.import", self.plan)
        [row] = run("state", {})["teachers"]
        decision = dict(id=row["id"], direction="类脑计算", match="hit",
                        quote="神经编码", source=profile, reason="模拟神经系统编码")
        facts = dict(research="脉冲神经网络", research_source=profile, research_quote="脉冲神经网络")
        for fields in ({}, {"research": ""}, {"research": "脉冲神经网络"}, dict(facts, research_quote="虚构"),
                       dict(facts, research_source=self.unit["url"]), dict(facts, research=42),
                       dict(facts, source=self.url + "/other"), dict(facts, quote="虚构")):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                run("discovery.review", {"reviews": [{**decision, **fields}]})
        self.assertEqual(run("discovery.read", {"pending": True})["total"], 1)

    def test_d05_new_target_cannot_clear_an_already_confirmed_homepage(self):
        profile, home = self.url + "/li", self.url + "/home"
        self.unit.update(snapshots={
            self.unit["url"]: '<a class="teacher" href="/li">李艺</a>',
            profile: '<p>研究方向：神经形态芯片</p><a href="/home">个人主页</a>',
            home: "<p>李艺 li@example.edu</p>",
        })
        run("discovery.import", self.plan)
        teacher, = run("state", {})["teachers"]
        decision = dict(id=teacher["id"], direction="类脑计算", homepage=home, match="hit",
                        research="神经形态芯片", research_source=profile, research_quote="神经形态芯片",
                        source=profile, quote="神经形态芯片", reason="仿生硬件")
        run("discovery.review", {"reviews": [decision]})
        run("discovery.rematch", {"directions": ["光学"]})
        second = dict(id=teacher["id"], direction="光学", match="unknown", reason="未说明光学用途")
        with self.assertRaises(ValueError):
            run("discovery.review", {"reviews": [dict(second, homepage="")]})
        run("discovery.review", {"reviews": [second]})
        confirmed, = run("state", {})["teachers"]
        self.assertEqual((confirmed["homepage"], confirmed["email"]), (home, "li@example.edu"))
        run("discovery.review", {"reviews": [dict(decision, homepage="")]})
        corrected, = run("state", {})["teachers"]
        self.assertEqual((corrected["homepage"], corrected["email"]), (profile, ""))

    def test_d04_summary_can_be_cleared_only_if_all_reviews_end_unknown(self):
        profile = self.url + "/li"
        self.unit.update(snapshots={
            self.unit["url"]: '<a class="teacher" href="/li">李艺</a>',
            profile: '<p>神经形态芯片与电路</p>',
        })
        run("discovery.import", dict(self.plan, directions=["类脑计算", "电路"]))
        teacher, = run("state", {})["teachers"]
        decision = dict(id=teacher["id"], direction="类脑计算", match="hit", reason="仿生电路",
                        source=profile, quote="神经形态芯片与电路")
        run("discovery.review", {"reviews": [
            dict(decision, research="神经形态电路", research_source=profile, research_quote=decision["quote"]),
            dict(decision, direction="电路")]})
        clear = dict(id=teacher["id"], direction="类脑计算", research="", match="unknown",
                     reason="条目归属不明确")
        with self.assertRaises(ValueError):
            run("discovery.review", {"reviews": [clear]})
        unchanged, = run("state", {})["teachers"]
        self.assertEqual((unchanged["research"], unchanged["directions"]), ("神经形态电路", ["类脑计算", "电路"]))
        run("discovery.review", {"reviews": [clear, dict(clear, direction="电路")]})
        cleared, = run("state", {})["teachers"]
        self.assertEqual((cleared["research"], cleared["match"]), ("", "unknown"))

    def test_d05_reuse_teacher_summary_and_sources_across_targets_and_unchanged_recrawl(self):
        profile = self.url + "/a"
        self.pages.update({
            "/faculty": '<a class="teacher" href="/a">安</a>',
            "/a": "<p>研究方向：脉冲神经网络与脑机接口</p>",
        })
        run("discovery.crawl", self.plan)
        [teacher] = run("state", {})["teachers"]
        first = dict(id=teacher["id"], direction="类脑计算", match="hit", reason="用脉冲网络模拟神经元",
                     source=profile, quote="脉冲神经网络", research="脉冲神经网络、脑机接口",
                     research_source=profile, research_quote="脉冲神经网络与脑机接口")
        run("discovery.review", {"reviews": [first]})
        self.seen.clear()
        run("discovery.rematch", {"directions": ["脑机接口"]})
        [pending] = run("discovery.read", {"pending": True})["items"]
        self.assertEqual(pending["pending"], ["脑机接口"])
        self.assertEqual(pending["research"], first["research"])
        second = dict(id=teacher["id"], direction="脑机接口", match="hit",
                      reason="明确列为研究方向", source=profile, quote="脑机接口")
        with self.assertRaises(ValueError):
            narrowed = dict(second, research="脑机接口", research_quote="脑机接口", research_source=profile)
            run("discovery.review", {"reviews": [narrowed]})
        run("discovery.review", {"reviews": [second]})
        self.assertFalse(self.seen)
        run("discovery.crawl", dict(self.plan, refresh=True))
        [again] = run("state", {})["teachers"]
        self.assertEqual(again["research"], first["research"])
        self.assertEqual(again["curated"], pending["curated"])
        self.assertFalse(again["pending"])
        self.assertEqual(again["directions"], ["类脑计算", "脑机接口"])
        for review in (first, second):
            self.assertEqual(again["reviews"][review["direction"]]["quote"], review["quote"])

    def test_d06_only_visited_verified_site_replaces_detail_link_and_failed_refresh_falls_back(self):
        profile, personal = self.url + "/wang", self.url + "/site"
        self.pages.update({
            "/faculty": '<a class="teacher" href="/wang">王雅</a><a class="teacher" href="/xu">徐</a>',
            "/xu": "<p>研究方向：历史学</p>",
            "/wang": '<p>研究方向：神经形态芯片</p><a href="/news">动态</a>'
                     '<a href="/other">同名主页</a><a href="/dead">个人网站</a>'
                     '<a href="/site">个人主页</a>',
            "/news": "会议报道",
            "/other": "王雅 历史学院 other@example.org",
            "/dead": 404,
            "/site": "王雅 江大物理学院 wang@example.org",
        })
        self.unit.update(homepage_selector="a[href='/other'], a[href='/site'], a[href='/dead']")
        run("discovery.crawl", self.plan)
        self.assertIn("/site", self.seen)
        self.assertIn("/dead", self.seen)
        [wang, xu] = run("state", {})["teachers"]
        self.assertEqual((wang["homepage"], xu["homepage"]), (profile, self.url + "/xu"))
        self.assertEqual(wang["email"], "")
        decision = dict(id=wang["id"], direction="类脑计算", match="hit", reason="神经形态硬件",
                        quote="神经形态", source=profile, research="神经形态芯片",
                        research_source=profile, research_quote="神经形态芯片")
        for invalid in (self.url + "/dead", self.url + "/xu", "javascript:alert(1)"):
            with self.subTest(homepage=invalid), self.assertRaises(ValueError):
                run("discovery.review", {"reviews": [dict(decision, homepage=invalid)]})
        [report] = run("discovery.review", {"reviews": [dict(decision, homepage=personal)]})["coverage"]
        self.assertEqual((report["profiles_ok"], report["homepages_confirmed"]), (2, 1))
        [confirmed, _] = run("state", {})["teachers"]
        self.assertEqual((confirmed["url"], confirmed["homepage"]), (profile, personal))
        self.assertEqual(confirmed["homepages"], [personal])
        self.assertEqual(confirmed["email"], "wang@example.org")
        self.pages["/site"] = 404
        [report] = run("discovery.crawl", dict(self.plan, refresh=True))["coverage"]
        [failed, _] = run("state", {})["teachers"]
        self.assertEqual((failed["homepage"], report["homepages_confirmed"]), (profile, 0))
        self.assertFalse(failed["homepages"] or failed["email"])
        self.assertEqual(failed["pending"], ["类脑计算"])

    def test_d06_directory_rows_keep_individual_sources_and_identity(self):
        directory = self.unit["url"]
        self.unit.update(expected=4, profile_selector=".teacher")
        rows = [
            '<li><a class="teacher" href="/faculty#wang">王明</a> 教授 wang@example.edu</li>',
            '<li><a class="teacher" href="/faculty#li">李晓</a> 研究方向：光学</li>',
            '<li><a class="teacher" href="#other">王明</a> 讲师 other@example.edu</li>',
            '<li><span class="teacher">吴宁</span></li>',
        ]
        self.pages["/faculty"] = "<ul>" + "".join(rows) + "</ul>"
        report, = run("discovery.crawl", self.plan)["coverage"]
        self.assertEqual(self.seen, ["/faculty"])
        self.assertEqual((report["total"], report["profiles_ok"], report["complete"]), (4, 0, True))
        first, li, other, wu = run("discovery.read", {})["items"]
        self.assertEqual((first["email"], li["email"], other["email"], wu["email"]),
                         ("wang@example.edu", "", "other@example.edu", ""))
        self.assertEqual((first["title"], other["title"]), ("教授", "讲师"))
        self.assertIn("光学", li["sources"][directory])
        self.assertNotIn("光学", first["sources"][directory])
        for row in (first, li, other, wu):
            self.assertTrue(row["directory_only"])
            self.assertEqual(row["original"]["url"], directory)
            self.assertEqual(row["directory_url"], directory)
            self.assertFalse(row["url"] or row["homepage"] or row["homepage_candidates"])
            self.assertEqual([v["kind"] for v in row["visits"]], ["directory"])
        run("discovery.update", {"id": other["id"], "email": "edited@example.edu", "favorite": True})
        self.pages["/faculty"] = "<ul>" + "".join(reversed(rows)) + "</ul>"
        run("discovery.crawl", dict(self.plan, refresh=True))
        restored = run("discovery.update", {"id": other["id"], "reset": ["email"]})
        self.assertTrue(restored["favorite"])
        self.assertEqual((restored["email"], restored["url"], restored["directory_url"]),
                         ("other@example.edu", "", directory))
        self.assertEqual(run("discovery.read", {})["total"], 4)

    def test_d06_profile_counts_exclude_named_rows_but_keep_broken_link_gaps(self):
        self.unit.update(expected=3, snapshots={
            self.unit["url"]: '<a class="teacher">周琴</a><a class="teacher">周琴</a>'
                              '<a class="teacher" href="/xu">许同</a>'
                              '<a class="teacher" href="javascript:open()">待核实</a>',
            self.url + "/xu": '<h1>许同</h1>',
        })
        report, = run("discovery.import", self.plan)["coverage"]
        self.assertEqual((report["total"], report["profiles"], report["profiles_ok"]), (3, 1, 1))
        self.assertFalse(report["complete"])
        self.assertIn("待核实", str(report["gaps"]))
        first, second, xu = run("discovery.read", {})["items"]
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(xu["homepage"], self.url + "/xu")

    def test_d06_directory_only_source_is_not_a_homepage(self):
        run("discovery.add", {"name": "陈", "url": self.unit["url"]})
        [teacher] = run("state", {})["teachers"]
        self.assertTrue(teacher["directory_only"])
        self.assertEqual((teacher["url"], teacher["homepage"]), (self.unit["url"], ""))

    def test_d07_refresh_updates_curated_facts_behind_individual_student_overrides(self):
        profile = self.url + "/a"
        self.pages.update({
            "/faculty": '<a class="teacher" href="/a">陈</a>',
            "/a": "<p>研究方向：脉冲神经网络</p><p>old@example.edu</p>",
        })
        run("discovery.crawl", self.plan)
        [row] = run("state", {})["teachers"]

        def review(subject, reason):
            run("discovery.review", {"reviews": [dict(
                id=row["id"], direction="类脑计算", match="hit", reason=reason,
                quote=subject, source=profile, research=subject, research_quote=subject,
                research_source=profile)]})

        review("脉冲神经网络", "脉冲神经元模型")
        run("discovery.update", dict(id=row["id"], email="student@example.edu", favorite=True, note="待复查"))
        self.pages["/a"] = "<p>研究方向：神经形态处理器</p><p>new@example.edu</p>"
        run("discovery.crawl", dict(self.plan, refresh=True))
        [changed] = run("discovery.read", {"pending": True})["items"]
        self.assertEqual(changed["research"], "")
        self.assertFalse(changed.get("reviews"))
        review("神经形态处理器", "仿神经元硬件")
        [again] = run("state", {})["teachers"]
        self.assertEqual((again["email"], again["research"]), ("student@example.edu", "神经形态处理器"))
        self.assertEqual(again["manual"], {"email": "student@example.edu", "note": "待复查"})
        run("discovery.update", {"id": row["id"], "reset": ["email"]})
        [restored] = run("state", {})["teachers"]
        self.assertEqual((restored["email"], restored["research"]), ("new@example.edu", "神经形态处理器"))
        self.assertEqual(restored["manual"], {"note": "待复查"})
        self.assertTrue(restored["favorite"])

    def test_d08_reopened_legacy_edits_keep_later_topics_and_reviewed_evidence(self):
        profile = self.url + "/li"
        raw = "整行履历和导航，研究方向 CV"
        self.unit.update(snapshots={
            self.unit["url"]: '<a class="teacher" href="/li">李艺</a>',
            profile: f"<p>AI 与 ML</p><p>{raw}</p>",
        })
        run("discovery.import", dict(self.plan, directions=["AI", "ML", "CV"]))
        old, = run("state", {})["teachers"]
        # A pre-upgrade workspace had one edited target, then two new targets.
        del old["legacy_manual"], old["curated"]
        edits = dict(directions=["AI 理论"], evidence=["人工智能基础"])
        reviewed = f"ML · 机器学习 · ML · {profile}"
        old.update(manual=edits, manual_targets={"directions": ["AI"], "evidence": ["AI"]},
                   directions=["AI 理论", "ML", "CV"], evidence=["人工智能基础", reviewed, f"CV · {raw} · {profile}"],
                   reviews={"ML": dict(match="hit", reason="机器学习", quote="ML", source=profile)})
        old["automatic"]["evidence"] = [reviewed, f"CV · {raw} · {profile}"]
        with closing(connect()) as db, db:
            put_record(db, "teachers", old)
        for item in (run("state", {})["teachers"][0], run("discovery.update", {"id": old["id"], "favorite": True})):
            self.assertEqual(item["directions"], ["AI 理论", "ML", "CV"])
            self.assertEqual(item["legacy_manual"], edits)
            self.assertEqual(item["evidence"][:2], ["人工智能基础", reviewed])
            self.assertIn("CV", item["evidence"][2])
            self.assertNotIn(raw, str(item))

    def test_d08_legacy_uncertain_edits_survive_refresh_and_rematch_without_false_attribution(self):
        profile = self.url + "/a"
        self.unit["snapshots"] = {
            self.unit["url"]: '<a class="teacher" href="/a">乔</a>',
            profile: "<p>研究方向：类脑计算</p><p>j@example.edu</p>",
        }
        run("discovery.import", self.plan)
        [row] = run("state", {})["teachers"]
        # An old workspace is input to the public CLI. Its manual map did not
        # distinguish agent work from student corrections.
        edits = dict(email="corrected@example.edu", note="旧备注", match="miss")
        raw = "类脑计算 教育经历 导航等整页信息"
        original = dict(url=profile, name="乔", title="", research=raw, email="j@example.edu",
                        homepage=self.url + "/news")
        automatic = dict(match="hit", directions=["类脑计算"], evidence=[raw])
        old = dict(original, original=original, automatic=automatic, id=row["id"],
                   school="江大", department="物理学院", manual=edits, favorite=True, archived=False,
                   targets=["类脑计算"], pending=[], papers=[], directions=[], evidence=[raw],
                   reviews={"类脑计算": dict(match="hit", reason="仿神经计算", source=profile, quote="类脑计算")},
                   visits=[dict(kind="profile", url=profile, ok=True)], homepages=[self.url + "/news"])
        old.update(edits)
        with closing(connect()) as db, db:
            put_record(db, "teachers", old)

        cli = subprocess.run([sys.executable, "-S", "-m", "advisor", "state"],
                             capture_output=True, timeout=10, check=True)
        workspace = json.loads(cli.stdout)
        [legacy] = workspace["teachers"]
        self.assertEqual((legacy["manual"], legacy["legacy_manual"]), ({}, edits))
        self.assertEqual((legacy["homepage"], legacy["research"]), (profile, ""))
        self.assertNotIn(raw, str(legacy))
        [report] = workspace["coverage"]
        self.assertEqual((report["miss"], report["pending"]), (1, 1))
        self.assertEqual((report["missing"]["homepage"], report["missing"]["research"]), (0, 1))
        run("discovery.update", {"id": row["id"], "favorite": True})
        run("discovery.rematch", {"directions": ["类脑计算"]})
        [pending] = run("discovery.read", {"pending": True})["items"]
        self.assertEqual(pending["legacy_manual"], edits)
        self.assertEqual(pending["pending"], ["类脑计算"])
        self.unit["snapshots"][profile] = "<p>研究方向：神经形态芯片</p><p>new@example.edu</p>"
        run("discovery.import", dict(self.plan, refresh=True))
        run("discovery.rematch", {"directions": ["芯片"]})
        [again] = run("state", {})["teachers"]
        self.assertEqual((again["manual"], again["legacy_manual"]), ({}, edits))
        self.assertTrue(again["favorite"])
        self.assertEqual((again["email"], again["note"], again["match"]),
                         ("corrected@example.edu", "旧备注", "miss"))
        run("discovery.update", {"id": row["id"], "note": "学生自己的备注"})
        [student] = run("state", {})["teachers"]
        self.assertEqual(student["manual"], {"note": "学生自己的备注"})
        self.assertNotIn("note", student["legacy_manual"])
        run("discovery.update", {"id": row["id"], "reset": ["email"]})
        [restored] = run("state", {})["teachers"]
        self.assertEqual((restored["email"], restored["match"]), ("new@example.edu", "miss"))

    def test_t06_follow_categories_pagination_joint_profiles_and_all_homepages(self):
        self.pages.update({
            "/faculty": '<a class="category" href="/professors">教授</a>',
            "/professors": '<a class="teacher" href="/li">李晓</a><a href="/p2">下一页</a>',
            "/p2": '<a class="teacher" href="/chen">陈琪</a><a href="/professors">1</a>',
            "/center": '<a class="teacher" href="/li">李晓</a>',
            "/li": f'<h1>李晓</h1><a href="{self.url.replace("127.0.0.1", "localhost")}/li-site">个人主页</a>'
                   '<p>个人网站：<a href="/li-alt">点击访问</a></p>',
            "/chen": "<p>职称：副教授</p><p>研究方向：古典文学</p>",
            "/li-site": "<p>李晓 江大物理学院 联系邮箱：li@example.edu</p>"
                        "<h3>代表论文</h3><p>Spiking network design</p>",
            "/li-alt": "<p>研究方向：脉冲神经网络</p>",
        })
        self.unit.update(category_selector=".category", expected=2)
        self.plan["units"].append(dict(self.unit, department="交叉中心", expected=1, url=self.url + "/center"))
        run("discovery.crawl", self.plan)
        state = run("state", {})
        self.assertFalse(set(self.pages) - set(self.seen))
        self.assertCountEqual([("物理学院", "陈琪"), ("物理学院", "李晓"), ("交叉中心", "李晓")],
                              [(t["department"], t["name"]) for t in state["teachers"]])
        self.assertTrue(all(c["complete"] and c["homepages_ok"] == 2 for c in state["coverage"]))
        for t in state["teachers"]:
            if t["name"] == "李晓":
                self.assertEqual((t["email"], len(t["homepage_candidates"])), ("", 2))
                home = self.url.replace("127.0.0.1", "localhost") + "/li-site"
                work = self.url + "/li-alt"
                run("discovery.review", {"reviews": [dict(
                    id=t["id"], direction="类脑计算", match="hit", reason="脉冲网络",
                    source=work, quote="脉冲神经网络", homepage=home,
                    research="脉冲神经网络", research_source=work, research_quote="脉冲神经网络")]})
                [reviewed] = run("discovery.read", {"id": t["id"]})["items"]
                self.assertEqual(reviewed["email"], "li@example.edu")
                self.assertEqual(reviewed["papers"], ["Spiking network design"])

    def test_t06_dynamic_directory_collects_names_after_render_and_reports_unverified_total(self):
        self.pages.update({
            "/faculty": """<div id="directory"></div><script>
              setTimeout(() => document.querySelector('#directory').innerHTML =
              '<a href="/x"><span>王明</span></a>', 100);
            </script>""",
            "/x": "<div>王明 教授</div>",
        })
        self.unit.update(wait_for="#directory a", profile_selector="#directory a")
        report, = run("discovery.crawl", self.plan)["coverage"]
        self.assertIn("/x", self.seen)
        self.assertFalse(report["complete"])
        self.assertIn("总数", report["status"])
        self.assertEqual([self.url + "/faculty"], report["pages"])

    def test_t07_retry_then_resume_only_the_gaps(self):
        self.pages.update({
            "/faculty": '<a class="teacher" href="/a">甲</a><a class="teacher" href="/b">乙</a>'
                        '<a rel="next" href="/missing-page">2</a>',
            "/a": [503, '<p>研究方向：类脑计算</p><a href="/a-site">个人主页</a>'],
            "/b": 404,
            "/a-site": 503,
            "/missing-page": 503,
        })
        self.unit["expected"] = 3
        report, = run("discovery.crawl", self.plan)["coverage"]
        self.assertFalse(report["complete"])
        self.assertEqual(report["profiles_ok"], 1)
        self.assertEqual(self.seen.count("/a"), 2)
        self.assertEqual({(row["kind"], row["url"].removeprefix(self.url))
                          for row in report["failures"] if row["error"]},
                         {("profile", "/b"), ("homepage", "/a-site"), ("directory", "/missing-page")})
        self.pages.update({"/a-site": "甲 的主页", "/missing-page": '<a class="teacher" href="/c">丙</a>',
                           "/c": "<p>研究方向：光学</p>"})
        self.seen.clear()
        report, = run("discovery.crawl", self.plan)["coverage"]
        self.assertNotIn("/a", self.seen)
        self.assertEqual((report["total"], report["profiles_ok"], len(report["failures"])), (3, 2, 1))
        self.assertTrue(report["complete"])
        self.pages["/missing-page"] = 404
        report, = run("discovery.crawl", dict(self.plan, refresh=True))["coverage"]
        self.assertFalse(report["complete"])
        self.assertIn(self.url + "/missing-page", [f["url"] for f in report["failures"]])
        self.assertEqual(len(run("state", {})["teachers"]), 3)

    def test_t08_matches_evidence_not_rank_or_attendance(self):
        self.pages.update({
            "/faculty": ''.join(f'<a class="teacher" href="/{i}">{name}</a>' for i, name in
                                 enumerate(("李", "王", "张", "赵"))),
            "/0": '<p>研究方向：脉冲神经网络</p><a href="/dead">个人主页</a>',
            "/1": "<h3>代表论文</h3><ul><li>神经形态芯片测量方法</li></ul>",
            "/2": "<p>教授</p>",
            "/3": "<p>研究方向：古代汉语语法</p>",
        })
        report, = run("discovery.crawl", self.plan)["coverage"]
        self.assertEqual((report["hit"], report["unknown"], report["miss"]), (2, 1, 1))
        teachers = {t["name"]: t for t in run("state", {})["teachers"]}
        self.assertEqual(teachers["张"]["match"], "unknown")
        self.assertEqual(teachers["赵"]["match"], "miss")
        self.assertEqual(teachers["李"]["directions"], ["类脑计算"])
        self.assertIn("脉冲神经网络", str(teachers["李"]["evidence"]))
        self.assertFalse(teachers["李"]["visits"][-1]["ok"])
        self.assertIn("神经形态芯片测量方法", teachers["王"]["papers"])
        run("profile.update", {"gpa": "2.2", "attendance": "不坐班"})
        run("discovery.rematch", {"directions": ["类脑计算"]})
        self.assertEqual([t["match"] for t in run("state", {})["teachers"]],
                         [t["match"] for t in teachers.values()])

    def test_t09_preserve_manual_edit_and_evidence_across_local_rematch_and_new_school(self):
        self.pages["/faculty"] = "".join(f'<a class="teacher" href="/{i}">教师{i}</a>' for i in range(200))
        self.pages.update({f"/{i}": ("研究方向：脉冲神经网络" if i < 40 else
                                      "待补充" if i < 45 else "研究方向：射电天文学") for i in range(200)})
        self.unit["expected"] = 200
        report, = run("discovery.crawl", self.plan)["coverage"]
        self.assertEqual((report["total"], report["hit"], report["unknown"], report["miss"]), (200, 40, 5, 155))
        first = run("state", {})["teachers"][0]
        run("discovery.update", dict(id=first["id"], favorite=True, match="miss", evidence=["学生标记"]))
        self.seen.clear()
        report, = run("discovery.rematch", dict(directions=["天文观测"], aliases={"天文观测": ["射电天文学"]}))["coverage"]
        self.assertFalse(self.seen)
        self.assertEqual((report["hit"], report["miss"]), (194, 1))
        self.pages.update({"/new": '<a class="teacher" href="/x">教师0</a>', "/x": "研究方向：射电天文学"})
        run("discovery.crawl", dict(units=[dict(self.unit, school="海大", url=self.url + "/new", expected=1)],
                                    directions=["天文观测"]))
        again = run("state", {})
        self.assertEqual((len(again["teachers"]), len(again["coverage"])), (201, 2))
        updated = again["teachers"][0]
        self.assertEqual((updated["match"], updated["favorite"], updated["directions"]), ("miss", True, []))
        self.assertEqual(updated["evidence"], ["学生标记"])
        self.assertEqual(updated["automatic"]["evidence"], first["evidence"])

    def test_reset_clears_manual_note_and_keeps_favorite(self):
        self.pages.update({"/faculty": '<a class="teacher" href="/a">甲</a>', "/a": "类脑计算"})
        run("discovery.crawl", self.plan)
        [teacher] = run("state", {})["teachers"]
        run("discovery.update", {"id": teacher["id"], "note": "人工备注", "favorite": True})
        run("discovery.update", {"id": teacher["id"], "reset": True})
        [reset] = run("state", {})["teachers"]
        self.assertTrue(reset["favorite"])
        self.assertFalse(reset["manual"] or reset.get("note"))

    def test_new_matches_and_reviews_supplement_the_student_original_decision(self):
        self.pages.update({
            "/faculty": '<a class="teacher" href="/a">甲</a>',
            "/a": "研究方向：类脑计算、森林生态和树轮重建",
        })
        run("discovery.crawl", self.plan)
        [teacher] = run("state", {})["teachers"]
        run("discovery.update", {"id": teacher["id"], "match": "hit", "directions": ["学生补充"],
                                 "evidence": ["学生原判断"]})
        run("discovery.rematch", {"directions": ["森林生态", "古气候"]})
        [before] = run("state", {})["teachers"]
        self.assertEqual(before["directions"], ["学生补充", "森林生态"])
        run("discovery.review", {"reviews": [{
            "id": teacher["id"], "direction": "古气候", "match": "hit", "source": self.url + "/a",
            "quote": "树轮重建", "reason": "重建历史气候",
            "research": "类脑计算、森林生态、树轮重建", "research_source": self.url + "/a",
            "research_quote": "类脑计算、森林生态和树轮重建",
        }]})
        run("discovery.crawl", dict(self.plan, refresh=True))
        [after] = run("state", {})["teachers"]
        self.assertEqual(after["directions"], ["学生补充", "森林生态", "古气候"])
        self.assertEqual(after["evidence"][0], "学生原判断")
        self.assertIn("森林生态", after["evidence"][1])
        self.assertIn("重建历史气候", after["evidence"][2])
        run("discovery.update", {"id": teacher["id"], "match": "miss"})
        run("discovery.rematch", {"directions": ["树轮"]})
        [excluded] = run("state", {})["teachers"]
        self.assertEqual((excluded["match"], excluded["directions"]), ("miss", []))

    def test_explicit_miss_remains_effective_even_when_the_initial_filter_agreed(self):
        self.pages.update({
            "/faculty": '<a class="teacher" href="/a">甲</a><a class="teacher" href="/b">乙</a>',
            "/a": "研究方向：森林生态", "/b": "研究方向：森林生态",
        })
        run("discovery.crawl", self.plan)
        first, other = run("state", {})["teachers"]
        run("discovery.update", {"id": first["id"], "match": "miss"})
        run("discovery.update", {"id": other["id"], "note": "继续了解"})
        run("discovery.rematch", {"directions": ["森林生态"]})
        self.assertEqual([t["match"] for t in run("state", {})["teachers"]], ["miss", "hit"])

    def test_research_topic_can_be_named_token(self):
        profile = self.url + "/a"
        self.unit["snapshots"] = {
            self.unit["url"]: '<a class="teacher" href="/a">甲</a>', profile: "研究方向：子词切分",
        }
        run("discovery.import", dict(self.plan, directions=["Token"], aliases={"Token": ["子词"]}))
        [teacher] = run("state", {})["teachers"]
        self.assertEqual(teacher["directions"], ["Token"])
        run("discovery.review", {"reviews": [{
            "id": teacher["id"], "direction": "Token", "match": "hit", "reason": "研究分词",
            "source": profile, "quote": "子词切分",
            "research": "子词切分", "research_source": profile, "research_quote": "子词切分",
        }]})
        self.assertEqual(run("state", {})["teachers"][0]["reviews"]["Token"]["match"], "hit")

    def test_semantic_review_requires_source_and_reuses_full_text(self):
        self.pages.update({
            "/faculty": '<a class="teacher" href="/s">徐老师</a>',
            "/s": "<article>通过树木年轮重建过去三百年东亚季风降水变化。</article>",
        })
        self.plan["directions"] = ["古气候重建"]
        run("discovery.crawl", self.plan)
        found, = run("discovery.read", {"pending": True})["items"]
        self.assertIn("树木年轮", found["sources"][self.url + "/s"])
        review = {"id": found["id"], "direction": "古气候重建", "match": "hit",
                  "research": "树轮与东亚季风", "research_source": self.url + "/s", "research_quote": "树木年轮",
                  "reason": "树木年轮可以用于追溯历史降水变化", "source": self.url + "/s", "quote": "虚构依据"}
        with self.assertRaises(ValueError):
            run("discovery.review", {"reviews": [review]})
        review["quote"] = "通过树木年轮重建过去三百年东亚季风降水变化"
        run("discovery.review", {"reviews": [review]})
        self.assertFalse(run("discovery.read", {"pending": True})["items"])
        run("discovery.rematch", {"directions": ["森林生态"]})
        changed, = run("discovery.read", {"pending": True})["items"]
        self.assertEqual(changed["pending"], ["森林生态"])
        teacher, = run("state", {})["teachers"]
        self.assertEqual(teacher["directions"], ["古气候重建"])
        self.assertIn("历史降水变化", str(teacher["evidence"]))
        self.assertIn("通过树木年轮", str(teacher["evidence"]))

    def test_other_browser_snapshots_retain_unlinked_homepage_and_recover_missing_data(self):
        self.plan["units"][0]["expected"] = 1
        self.plan["units"][0]["snapshots"] = {
            self.url + "/faculty": '<a class="teacher" href="/s">徐老师</a>',
            self.url + "/s": f'<div>个人主页：{self.url}/home</div><a href="mailto:x@example.edu">邮箱</a>',
        }
        report, = run("discovery.import", self.plan)["coverage"]
        self.assertEqual((report["homepages"], report["homepages_ok"]), (1, 0))
        self.assertFalse(report["complete"])
        self.assertFalse(self.seen)
        del self.unit["snapshots"]
        self.pages["/home"] = '<p>学术兴趣：脉冲神经网络</p>'
        report, = run("discovery.crawl", self.plan)["coverage"]
        self.assertEqual(self.seen, ["/home"])
        teacher, = run("state", {})["teachers"]
        self.assertEqual((teacher["match"], teacher["email"]), ("hit", "x@example.edu"))
        self.assertEqual(report["homepages_ok"], 1)

    def test_t07_unresolved_dynamic_paging_never_counts_as_complete_or_accesses_other_schemes(self):
        self.pages["/faculty"] = ('<a class="teacher" href="/s">冯老师</a>'
                                  '<a class="next" href="javascript:nextPage()">下一页</a>')
        self.pages["/s"] = '<a href="file:///fake.html">个人主页</a>'
        self.unit["expected"] = 1
        report, = run("discovery.crawl", self.plan)["coverage"]
        self.assertFalse(report["complete"])
        self.assertIn("分页", str(report["gaps"]))
        self.assertIn("HTTP", str(report["failures"]))
        self.assertEqual(self.seen, ["/faculty", "/s"])

    def test_t07_shrinking_roster_retains_history_without_inflating_current_counts(self):
        self.pages.update({
            "/faculty": '<a class="teacher" href="/s">苏</a><a class="teacher" href="/w">吴</a>',
            "/s": "研究方向：类脑计算",
            "/w": "研究方向：类脑计算",
        })
        self.unit["expected"] = 2
        run("discovery.crawl", self.plan)
        teacher = run("state", {})["teachers"][-1]
        run("discovery.update", {"id": teacher["id"], "favorite": True})
        first = self.pages["/faculty"]
        self.pages["/faculty"] = '<a class="teacher" href="/s">苏</a>'
        report, = run("discovery.crawl", dict(self.plan, refresh=True))["coverage"]
        self.assertEqual((report["total"], report["hit"]), (1, 1))
        self.assertFalse(report["complete"])
        self.assertEqual(report["retained"], 1)
        saved = run("state", {})["teachers"][-1]
        self.assertTrue(saved["archived"] and saved["favorite"])
        self.pages["/faculty"] = first
        report, = run("discovery.crawl", dict(self.plan, refresh=True))["coverage"]
        self.assertTrue(report["complete"])
        self.assertEqual(report["retained"], 0)
        self.assertTrue(run("state", {})["teachers"][-1]["favorite"])

    def test_t07_hundred_failures_across_units_flag_overall_incomplete(self):
        self.plan["units"] = []
        for department in ["数院", "物院"]:
            page = f"/unit{len(self.plan['units'])}"
            self.pages[page] = "".join(f'<a class="teacher" href="{page}/{i}">老师{i}</a>' for i in range(51))
            self.pages[page + "/0"] = "研究方向：数学物理"
            self.plan["units"].append(dict(self.unit, department=department, url=self.url + page, expected=51))
        result = run("discovery.crawl", self.plan)
        self.assertEqual(result["failure_count"], 100)
        self.assertFalse(result["complete"])
        self.assertIn("100", result["status"])
        summary = run("state", {})["coverage_summary"]
        self.assertFalse(summary["complete"])
        self.assertEqual(summary["failure_count"], 100)

    def test_refresh_drops_detached_homepage_from_current_email_and_evidence(self):
        self.pages.update({
            "/faculty": '<a class="teacher" href="/a">Alex</a>',
            "/a": '<a href="/old">个人主页</a>',
            "/old": "研究方向：类脑计算 old@example.org",
        })
        run("discovery.crawl", self.plan)
        [pending] = run("discovery.read", {})["items"]
        old = self.url + "/old"
        run("discovery.review", {"reviews": [dict(
            id=pending["id"], direction="类脑计算", match="hit", reason="研究类脑计算",
            source=old, quote="类脑计算", homepage=old,
            research="类脑计算", research_source=old, research_quote="类脑计算")]})
        [original] = run("discovery.read", {})["items"]
        self.assertEqual(original["email"], "old@example.org")
        self.pages["/a"] = '<a href="/new">个人主页</a>'
        self.pages["/new"] = '研究方向：气象学'
        run("discovery.crawl", dict(self.plan, refresh=True))
        [current] = run("discovery.read", {})["items"]
        self.assertEqual(current["id"], original["id"])
        self.assertEqual((current["email"], current["match"]), ("", "miss"))
        self.assertNotIn(self.url + "/old", current["sources"])
        self.assertFalse(current["evidence"])

    def test_reassigned_profile_archives_old_person_and_blocks_their_outreach(self):
        profile = self.url + "/a"
        self.unit.update(expected=1, snapshots={
            self.unit["url"]: '<a class="teacher" href="/a">Alex</a>',
            profile: '<a href="/alex">个人主页</a>',
            self.url + "/alex": "研究方向：类脑计算 alex@example.org",
        })
        run("discovery.import", self.plan)
        [alex] = run("discovery.read", {})["items"]
        run("discovery.update", {"id": alex["id"], "favorite": True, "note": "学生备注"})
        run("discovery.review", {"reviews": [{
            "id": alex["id"], "direction": "类脑计算", "match": "hit", "reason": "研究方向",
            "source": self.url + "/alex", "quote": "类脑计算", "homepage": self.url + "/alex",
            "research": "类脑计算", "research_source": self.url + "/alex", "research_quote": "类脑计算",
        }]})
        from docx import Document

        supplied = Path(os.environ["FAA_DB"]).with_name("乔宁.docx")
        doc = Document()
        doc.add_paragraph("乔宁，自动化")
        doc.save(supplied)
        cv = run("materials.register", {"kind": "cv", "teacher_id": alex["id"], "path": str(supplied)})
        def finalize_template():
            item = run("mail.template", {"subject": "咨询科研", "body": "您好！想了解研究方向。",
                                         "attachments": [cv["id"]]})
            ref = {"template_id": item["id"], "revision": item["revision"]}
            run("mail.finalize", {**ref, "confirm": True})
            return ref

        [draft] = run("mail.prepare", {**finalize_template(), "scope": "hits"})["drafts"]
        selection = {"draft_ids": [draft["id"]]}
        approval = run("mail.review", selection)
        self.assertEqual(approval["eligible"], selection["draft_ids"])
        self.unit["snapshots"] = {
            self.unit["url"]: '<a class="teacher" href="/a">Sarah</a>', profile: "研究方向：类脑计算",
        }
        run("discovery.import", dict(self.plan, refresh=True))
        [sarah] = run("discovery.read", {})["items"]
        self.assertNotEqual(sarah["id"], alex["id"])
        self.assertEqual((sarah["name"], sarah["email"]), ("Sarah", ""))
        self.assertFalse(sarah["favorite"] or sarah["manual"] or sarah.get("reviews"))
        self.assertTrue(run("discovery.read", {"id": alex["id"]})["items"][0]["archived"])
        self.assertFalse(run("mail.review", selection)["eligible"])
        with self.assertRaises(ValueError):
            run("mail.send", {"review_id": approval["review_id"], "confirm": True})
        ref = finalize_template()
        with self.assertRaisesRegex(ValueError, "归档"):
            run("mail.prepare", {**ref, "teacher_ids": [alex["id"]]})
        with self.assertRaises(ValueError):
            run("materials.create", {"kind": "letter", "teacher_id": alex["id"]})
        with self.assertRaisesRegex(ValueError, "专属附件"):
            run("mail.prepare", {**ref, "scope": "hits"})
        self.assertEqual([d["teacher_id"] for d in run("state", {})["drafts"]], [alex["id"]])

    def test_reassigned_url_does_not_reuse_cached_owner_during_partial_import(self):
        self.unit["snapshots"] = {
            self.unit["url"]: '<a class="teacher" href="/a">Alex</a>',
            self.url + "/a": "类脑计算 alex@example.org",
        }
        run("discovery.import", self.plan)
        self.unit["snapshots"] = {self.unit["url"]: '<a class="teacher" href="/a">Sarah</a>'}
        for _ in range(2):
            run("discovery.import", self.plan)
            [current] = run("discovery.read", {})["items"]
            self.assertEqual((current["name"], current["email"], current["sources"]), ("Sarah", "", {}))

    def test_t07_never_accept_stale_cached_page_after_failed_refresh(self):
        self.pages["/faculty"] = '<a class="teacher" href="/s">苏</a>'
        self.pages["/s"] = "研究方向：类脑计算"
        self.unit["expected"] = 1
        run("discovery.crawl", self.plan)
        self.pages["/faculty"] = 404
        run("discovery.crawl", dict(self.plan, refresh=True))
        self.seen.clear()
        result = run("discovery.crawl", self.plan)
        self.assertFalse(result["complete"])
        self.assertEqual(self.seen, ["/faculty"])

    def test_manual_teacher_for_letter_stays_separate_from_official_count_and_hits(self):
        request = dict(name="何老师", school="江大", department="物理学院", note="学生提供")
        cli = subprocess.run([sys.executable, "-m", "advisor", "discovery.add"],
                             input=json.dumps(request).encode(), capture_output=True, timeout=10)
        self.assertEqual(cli.returncode, 0, cli.stdout)
        created = json.loads(cli.stdout)
        self.assertFalse(self.seen)
        self.assertEqual((created["match"], created["email"]), ("unknown", ""))
        self.assertFalse(run("state", {})["coverage"])
        run("discovery.update", {"id": created["id"], "email": "he@example.edu"})
        self.pages.update({"/faculty": '<a class="teacher" href="/official">何老师</a>',
                           "/official": "研究方向：脉冲神经网络"})
        self.unit["expected"] = 1
        run("discovery.crawl", self.plan)
        report, = run("discovery.rematch", {"directions": ["光学"]})["coverage"]
        self.assertTrue(report["complete"])
        self.assertEqual((report["total"], report["hit"], report["unknown"], report["retained"]), (1, 1, 0, 0))
        manual, official = run("state", {})["teachers"]
        self.assertNotEqual(manual["id"], official["id"])
        self.assertFalse(manual["archived"] or manual["visits"])
        self.assertEqual((manual["email"], manual["match"]), ("he@example.edu", "unknown"))
        with self.assertRaises(ValueError):
            run("discovery.add", {"name": " "})

    def test_panel_can_add_one_manual_hit_and_correct_the_department_without_a_search(self):
        server = self.enterContext(make_server(0))
        self.addCleanup(server.shutdown)
        Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        host = f"127.0.0.1:{server.server_port}"
        client = HTTPConnection(host, timeout=5)
        self.addCleanup(client.close)
        data = {"name": "林老师", "match": "hit", "directions": ["测绘"], "homepage": self.url + "/personal"}
        client.request("POST", "/api", json.dumps({"action": "discovery.add", "data": data}),
                       {"Content-Type": "application/json", "Origin": "http://" + host})
        response = client.getresponse()
        self.assertEqual(response.status, 200)
        created = json.loads(response.read())
        self.assertEqual((created["source"], created["match"], created["directions"]), ("manual", "hit", ["测绘"]))
        original, = run("state", {})["teachers"]
        self.assertEqual(original["id"], created["id"])
        self.assertNotIn("visits", created)
        run("discovery.update", {"id": created["id"], "department": "地学院"})
        client.request("GET", "/api/state")
        saved, = json.loads(client.getresponse().read())["teachers"]
        self.assertEqual(saved["department"], "地学院")
        self.assertFalse(self.seen)
        self.assertFalse(run("discovery.read", {"id": created["id"]})["items"][0]["sources"])
        self.assertEqual(run("discovery.update", {"id": created["id"], "reset": True}), original)

    def test_offline_import_reports_missing_directory_and_pagination_then_resumes_from_saved_pages(self):
        def ingest(snapshots):
            self.unit["snapshots"] = snapshots
            cli = subprocess.run([sys.executable, "-m", "advisor", "discovery.import"],
                                 input=json.dumps(self.plan).encode(), capture_output=True, timeout=10)
            self.assertEqual(cli.returncode, 0, cli.stdout.decode())
            report, = json.loads(cli.stdout)["coverage"]
            self.assertEqual(run("state", {})["coverage"], [report])
            return report

        self.unit["expected"] = 2
        directory, second = self.url + "/faculty", self.url + "/next"
        missing = ingest({})
        self.assertFalse(missing["complete"])
        self.assertEqual(missing["failures"][0]["url"], directory)
        partial = ingest({
            directory: '<a class="teacher" href="/li">李</a><a href="/next">下一页</a>',
            self.url + "/li": "研究方向：脉冲神经网络",
        })
        self.assertEqual((partial["total"], partial["hit"], partial["complete"]), (1, 1, False))
        failure, = partial["failures"]
        self.assertEqual((failure["kind"], failure["url"]), ("directory", second))
        self.assertIn("快照", failure["error"])
        self.assertIn(second, str(partial["gaps"]))
        final = ingest({second: '<a class="teacher" href="/su">苏</a>', self.url + "/su": "研究方向：光学"})
        self.assertEqual((final["total"], final["hit"], final["miss"]), (2, 1, 1))
        self.assertTrue(final["complete"])
        self.assertFalse(final["gaps"] or final["failures"] or self.seen)
        self.assertCountEqual(["李", "苏"], [t["name"] for t in run("state", {})["teachers"]])

    def test_offline_import_rejects_malformed_plan_before_replacing_saved_results(self):
        self.unit["snapshots"] = {self.unit["url"]: '<a class="teacher" href="/li">李</a>',
                                  self.url + "/li": "研究方向：脉冲神经网络"}
        run("discovery.import", self.plan)
        prior = run("state", {})
        for invalid in (
            {"units": []}, {"units": ["学院"]}, {"aliases": "同义词"},
            {"units": [dict(self.unit, snapshots=[])]},
            {"units": [dict(self.unit, snapshots={self.unit["url"]: 12})]},
            {"units": [dict(self.unit, snapshots={"relative": "网页"})]},
            {"units": [dict(self.unit, entries="not-a-list")]},
            {"units": [dict(self.unit, expected="三人")]},
            {"units": [dict(self.unit, profile_selector="a[")]},
            {"units": [dict(self.unit, school="另一所学校"), {"department": ""}]},
        ):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    run("discovery.import", {**self.plan, **invalid})
                self.assertEqual(run("state", {}), prior)
        self.assertFalse(self.seen)

    def test_offline_blank_profile_snapshot_is_a_gap_until_text_arrives(self):
        profile = self.url + "/wang"
        self.unit.update(expected=1, snapshots={
            self.unit["url"]: '<a class="teacher" href="/wang">王</a>',
            profile: "   \n  ",
        })
        partial, = run("discovery.import", self.plan)["coverage"]
        self.assertFalse(partial["complete"])
        self.assertEqual((partial["profiles_ok"], partial["unknown"]), (0, 1))
        self.assertEqual(partial["failures"][0]["url"], profile)
        self.unit["snapshots"] = {profile: "研究方向：类脑计算"}
        repaired, = run("discovery.import", self.plan)["coverage"]
        self.assertTrue(repaired["complete"])
        self.assertEqual((repaired["profiles_ok"], repaired["hit"]), (1, 1))

    def test_academic_outputs_preserve_numbered_papers_and_exclude_site_navigation(self):
        papers = [f"[{i}] Q. Li: Optical design {i}. Journal of Optics, 2013." for i in range(1, 11)]
        self.unit["snapshots"] = {
            self.unit["url"]: "".join(f'<a class="teacher" href="/{i}">教师{i}</a>' for i in range(3))
        }
        for i, footer in enumerate(("上一篇：周老师", "下一篇：汤老师", "页脚")):
            self.unit["snapshots"][self.url + f"/{i}"] = (
                "<h3>学术成果</h3>" + "\n\n".join(f"<p>{p}</p>" for p in papers)
                + f"<div>{footer}</div><div>学院地址和联系电话</div>"
            )
        run("discovery.import", self.plan)
        rows = run("state", {})["teachers"]
        self.assertEqual(len(rows), 3)
        for row in rows:
            self.assertEqual(row["papers"], papers)
