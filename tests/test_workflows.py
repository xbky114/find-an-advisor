"""Replay student turns through the public CLI and a separate local panel.

The action payloads represent a fixture agent. Language understanding, evidence
quality and the wording of replies are evaluated separately in acceptance.md.
"""
import json
import os
from http.client import HTTPConnection
from pathlib import Path
from queue import Queue
import subprocess
import sys
import tempfile
from threading import Thread
import unittest
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]

class StudentJourney(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = dict(os.environ, FAA_DB=str(self.folder / "我的资料.db"), FAA_MAIL_MCP="")

    def cli(self, action, **data):
        command = [sys.executable, str(ROOT / "run.py"), action]
        if data:
            payload = self.folder / "当前 请求.json"
            payload.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            command.append(payload.name)
        response = subprocess.run(
            command, cwd=self.folder, env=self.env, capture_output=True, encoding="utf-8", timeout=20
        )
        self.assertEqual(response.returncode, 0, response.stderr or response.stdout)
        return json.loads(response.stdout)

    def test_t01_old_cv_and_correction_from_another_session(self):
        self.cli("profile.update", name="乔宁", grade="大二", source="校内简历 2025 年春")
        self.cli("profile.update", grade="大三")
        latest = self.cli("state")
        self.assertEqual(latest["profile"]["grade"], "大三")
        self.assertEqual(latest["profile"]["source"], "校内简历 2025 年春")
        self.assertFalse(latest["profile"].get("goals"))
        for field in ("teachers", "materials", "mail_templates", "drafts", "contacts"):
            self.assertEqual(latest[field], [])

    def test_t10b_resume_template_discussion_before_building_a_batch(self):
        self.cli("profile.update", name="乔宁")
        task = self.cli("materials.create", kind="letter", requirements="暑期科研")
        self.cli("mail.template", letter={"task_id": task["task_id"], "result": {
            "subject": "咨询科研", "body": "您好！\n想参加科研。\n乔宁"}})
        first, = self.cli("state")["mail_templates"]
        second = self.cli("mail.template", template_id=first["id"], revision=first["revision"],
                          subject="咨询暑期科研", body="您好！\n请问暑期能否参与研究？\n乔宁")
        ref = {"template_id": second["id"], "revision": second["revision"]}
        self.cli("mail.finalize", **ref, confirm=True)
        state = self.cli("state")
        self.assertEqual(state["mail_templates"][0]["status"], "finalized")
        self.assertFalse(state["teachers"] or state["drafts"] or state["contacts"])
        for name, email in [("江宇", "jiang@example.org"), ("林青", "lin@example.org")]:
            self.cli("discovery.add", name=name, email=email, match="hit")
        result = self.cli("mail.prepare", **ref, scope="hits")
        self.assertEqual([d["to"] for d in result["drafts"]], ["jiang@example.org", "lin@example.org"])
        self.assertTrue(all(d["body"].endswith(second["body"]) for d in result["drafts"]))
        self.assertEqual([d["status"] for d in result["drafts"]], ["draft", "draft"])
        self.assertEqual(self.cli("state")["contacts"], [])

    def test_t02_t03_spoken_background_skips_survey_then_exports_reviewed_faculty(self):
        self.cli("profile.update", major="地理", skip_preferences=True, target_schools=["南城大学"])
        self.assertTrue(self.cli("context")["profile"]["skip_preferences"])
        cache = self.folder / "第三方"
        self.env["FAA_SKILLS"] = str(cache)
        listing = "https://example.edu/faculty"
        profile = listing + "/zhao"
        second = listing + "/lin"
        personal = "https://zhao.example.org/"
        self.cli("discovery.import", directions=["古气候重建"], units=[{
            "school": "南城大学", "department": "地学系", "url": listing, "expected": 2,
            "snapshots": {
                listing: '<a class="teacher" href="/faculty/zhao">赵欣</a>'
                         '<a class="teacher" href="/faculty/lin">林老师</a>',
                profile: '<p>研究方向：树轮记录揭示百年降水变化</p><p>邮箱：zhao@example.edu</p>'
                         f'<a href="{personal}">个人主页</a>',
                personal: "<h1>赵欣 · 南城大学地学系</h1>",
                second: "<p>利用冰芯记录重建古气温</p>",
            },
        }])
        pending = {t["name"]:t["id"] for t in self.cli("discovery.read", pending=True)["items"]}
        self.cli("discovery.review", reviews=[{
            "id": pending["赵欣"], "direction": "古气候重建", "match": "hit", "homepage": personal,
            "research": "树轮与降水变化", "research_quote": "树轮记录揭示百年降水变化", "research_source": profile,
            "reason": "根据树轮重建过去的降水", "source": profile, "quote": "树轮记录揭示百年降水变化",
        }, {
            "id": pending["林老师"], "direction": "古气候重建", "match": "hit",
            "research": "冰芯与古气温", "research_quote": "利用冰芯记录重建古气温", "research_source": second,
            "reason": "利用冰芯重建历史温度", "source": second, "quote": "冰芯记录重建古气温",
        }])
        panel = self.panel()
        pref = panel("preference.update", dimension="出勤", condition="不接受每日坐班",
                     exceptions="集中实验可以", strength="avoid", confirmed=True)
        self.cli("preference.update", id=pref["id"], stage="在校学期")
        current = self.cli("state")
        self.assertEqual(current["profile"]["major"], "地理")
        self.assertEqual([p["dimension"] for p in current["preferences"]], ["出勤"])
        self.assertEqual(current["preferences"][0]["exceptions"], "集中实验可以")
        self.assertEqual(self.cli("discovery.read", pending=True)["total"], 0)
        roster = {t["name"]:t for t in panel("state")["teachers"]}
        self.assertEqual(set(roster), {"赵欣", "林老师"})
        self.assertEqual(roster["赵欣"]["match"], "hit")
        self.assertEqual(roster["赵欣"]["homepage"], personal)
        self.assertEqual(roster["林老师"]["homepage"], second)
        self.assertFalse(cache.exists())

        # Snapshot the same scoped, effective records as the panel.
        result = self.cli("discovery.report", school="南城大学", title="古气候重建")
        path = Path(result["path"])
        self.assertEqual(path.parent, self.folder.resolve() / "advisors_info")
        self.assertEqual((result["total"], result["hit"]), (2, 2))
        html = path.read_text(encoding="utf-8")
        for item in ("赵欣", "林老师", "树轮与降水变化", personal, profile, second):
            self.assertIn(item, html)
        self.assertNotIn("不接受每日坐班", html)
        self.assertFalse(list(self.folder.rglob("*.xlsx")))
        self.assertFalse(cache.exists())
        self.assertEqual({t["name"]:t for t in panel("state")["teachers"]}, roster)
        self.assertEqual(self.cli("state")["teachers"], current["teachers"])
        teachers = {t["name"]: t for t in current["teachers"]}
        for t in roster.values():
            self.assertTrue({"visits", "papers", "automatic", "homepage_candidates"}.isdisjoint(t))
            self.assertEqual(t["homepage"], teachers[t["name"]]["homepage"])

    def test_t04_t05_resume_from_a_panel_edit_and_revisit_the_same_observations(self):
        self.cli("profile.update", major="统计")
        self.assertEqual(self.cli("context")["interests"], [])
        interest = self.cli("interest.update", direction="观测数据", attitude="有兴趣")
        self.assertEqual(self.cli("state")["experiences"], [])
        data = "https://raw.githubusercontent.com/vincentarelbundock/Rdatasets/master/csv/datasets/faithful.csv"
        trial = self.cli(
            "experience.update", direction="观测数据", route="重复测量", interest_id=interest["id"],
            sources=[data], duration="10 分钟", plan="先比较两行，可选分组实操",
            cycle="核实单位、反复分组、等待复核和汇报", status="active",
            steps=[{"choice": "保留第 1、8 行", "feedback": "等待 79、85 分钟，相差 6 分钟"}],
        )
        panel = self.panel()
        panel("experience.update", id=trial["id"], status="paused", reflection="还想看合并后的表")
        paused, = self.cli("state")["experiences"]
        self.assertEqual(paused["status"], "paused")
        self.assertEqual(paused["sources"], [data])
        self.cli("experience.update", id=paused["id"], status="completed", delegated="计算均值",
                 omitted="等同伴复核", unknown="长期维护", steps=[
                     *paused["steps"], {"choice": "请助手合并", "feedback": "均值 82 分钟，未显示范围"},
                 ])
        reopened = panel("state")
        result, = reopened["experiences"]
        self.assertEqual(result["reflection"], "还想看合并后的表")
        self.assertTrue({"sources", "steps", "delegated", "cycle", "plan", "omitted", "unknown"}.isdisjoint(result))
        saved, = self.cli("state")["experiences"]
        self.assertEqual(saved["delegated"], "计算均值")
        self.assertEqual([s["feedback"] for s in saved["steps"]],
                         ["等待 79、85 分钟，相差 6 分钟", "均值 82 分钟，未显示范围"])
        self.assertEqual(reopened["preferences"], [])
        self.assertEqual(reopened["interests"][0]["attitude"], "有兴趣")

    @unittest.skipUnless(os.name == "nt", "Windows launcher")
    def test_windows_launcher_uses_selected_environment_outside_skill(self):
        student = self.folder / "我的 档案.json"
        student.write_text('{"grade":"大二"}', encoding="utf-8")
        saved = subprocess.run(
            [str(ROOT / "advisor.cmd"), "profile.update", student.name],
            cwd=self.folder, env=dict(self.env, FAA_PYTHON=sys.executable),
            capture_output=True, encoding="utf-8", timeout=10,
        )
        self.assertEqual(saved.returncode, 0, saved.stderr)
        self.assertEqual(self.cli("context")["profile"]["grade"], "大二")

    def panel(self):
        # No arguments is the dashboard launcher. Redirected stdout suppresses GUI.
        proc = subprocess.Popen(
            [sys.executable, str(ROOT / "run.py")], cwd=self.folder, env=self.env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8",
        )
        self.addCleanup(proc.communicate, timeout=5)
        self.addCleanup(proc.terminate)
        lines = Queue()
        Thread(target=lambda: lines.put(proc.stdout.readline()), daemon=True).start()
        url = urlsplit(lines.get(timeout=10).split(" ")[0])
        self.assertEqual(url.hostname, "127.0.0.1")

        def request(action, **data):
            http = HTTPConnection(url.hostname, url.port, timeout=5)
            self.addCleanup(http.close)
            http.request("POST", "/api", json.dumps({"action": action, "data": data}),
                         {"Content-Type": "application/json"})
            result = http.getresponse()
            self.assertEqual(result.status, 200)
            return json.loads(result.read())

        return request

    def test_t13_t14_panel_updates_after_agent_exit_and_reopens_for_comparison(self):
        self.cli("preference.update", dimension="出勤", condition="每天坐班不行",
                 exceptions="集中实验那几天可以", strength="avoid")
        first = self.cli("contact.reply", name="齐老师", sentiment="positive", text="周三过来聊聊。")
        self.assertEqual(first["status"], "following")
        self.cli("note.update", contact_id=first["id"], source="导师", dimension="出勤",
                 kind="intention", text="希望能让大家自己安排")

        panel = self.panel()
        second = panel("contact.update", name="顾老师")
        panel("note.update", contact_id=first["id"], source="组员", dimension="出勤",
              kind="fact", text="本学期实验期外也要每天到", conflict=True)
        panel("profile.update", compare_dimensions=["出勤", "独立选题"])

        unresolved, = self.cli("interview.prepare", contact_id=first["id"])["items"]
        self.assertEqual(unresolved["reason"], "核实冲突")
        self.assertEqual(unresolved["preferences"][0]["exceptions"], "集中实验那几天可以")
        rows = self.cli("compare", contact_ids=[first["id"], second["id"]])["rows"]
        self.assertEqual([row["dimension"] for row in rows], ["出勤", "独立选题"])
        debate, unasked = rows[0]["cells"]
        self.assertTrue(debate["conflict"] and debate["needs_review"])
        self.assertTrue(unasked["unknown"])
        self.assertEqual([(n["source"], n["kind"]) for n in debate["notes"]],
                         [("导师", "intention"), ("组员", "fact")])
