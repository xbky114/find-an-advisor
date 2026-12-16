import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from advisor.core import run
from advisor.server import make_server


class StudentWorkflows(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, FAA_DB=str(Path(directory) / "data.db")))

    def test_correct_older_cv_without_triggering_other_tasks(self):
        run("profile.update", {"school": "江南大学", "grade": "大二", "source": "旧简历"})
        run("profile.update", {"grade": "大三"})
        state = run("state", {})
        self.assertEqual((state["profile"]["school"], state["profile"]["grade"]), ("江南大学", "大三"))
        self.assertFalse(state["teachers"] or state["drafts"] or state["materials"])

    def test_reuse_spoken_background_and_add_only_explicit_interests(self):
        run("profile.update", {"major": "计算机", "goals": "本科科研", "skip_preferences": True})
        self.assertEqual(run("context", {})["interests"], [])
        interest = run("interest.update", {"direction": "机器人", "reason": "喜欢控制"})
        context = run("context", {})
        self.assertTrue(context["profile"]["skip_preferences"])
        self.assertEqual(context["interests"], [interest])
        self.assertNotIn("teachers", context)
        self.assertEqual(run("state", {})["experiences"], [])

    def test_credential_fields_cannot_enter_the_student_profile(self):
        project = {"name": "token 计数", "token_count": 30}
        run("profile.update", {"projects": [project]})
        for fields in ({"password": "private"}, {"projects": [{"extra": {"token": "private"}}]},
                       {"apiKey": "private"}, {"mail": {"access_token": "private"}}):
            with self.subTest(fields=fields):
                with self.assertRaises(ValueError) as error:
                    run("profile.update", fields)
                self.assertNotIn("private", str(error.exception))
        for action in ("context", "state"):
            result = run(action, {})
            self.assertEqual(result["profile"]["projects"], [project])
            self.assertNotIn("private", str(result))

    def test_invalid_action_inputs_use_the_same_user_error_contract(self):
        for action, data in (
            ("discovery.update", {"id": []}), ("discovery.read", {"limit": None}),
            ("discovery.review", {"reviews": [None]}), ("materials.skill", {"kind": []}),
        ):
            with self.subTest(action=action), self.assertRaises(ValueError):
                run(action, data)

    def test_preferences_keep_exceptions_sources_and_past_positions(self):
        old = run("preference.update", {
            "dimension": "出勤", "condition": "不能坐班", "source": "学生自述", "strength": "avoid",
        })
        updated = run("preference.update", {
            "id": old["id"], "condition": "不能每天坐班", "exceptions": "集中实验时可以",
        })
        run("preference.update", {"dimension": "投入强度", "origin": "inference"})
        attendance, intensity = run("state", {})["preferences"]
        self.assertEqual(attendance["history"][0]["condition"], "不能坐班")
        self.assertEqual(attendance["history"][0]["source"], "学生自述")
        self.assertIn("updated_at", attendance["history"][0])
        self.assertEqual(updated["exceptions"], "集中实验时可以")
        self.assertFalse(intensity["confirmed"])
        self.assertNotIn("history", run("context", {})["preferences"][0])

    def test_two_routes_and_delegated_steps_do_not_change_interests(self):
        interest = run("interest.update", {"direction": "机器人", "attitude": "感兴趣"})
        for choice, result in (("重调参数", "误差降低"), ("重复采集", "噪声依旧")):
            trial = run("experience.update", {
                "direction": "机器人", "interest_id": interest["id"], "sources": ["公开样本"],
                "plan": "15 分钟观察", "steps": [{"choice": choice, "feedback": result}],
            })
            run("experience.update", {
                "id": trial["id"], "reflection": "暂不喜欢标定", "delegated": "部署",
                "omitted": "上机", "unknown": "长期感受",
            })
        state = run("state", {})
        self.assertEqual([t["steps"][0]["feedback"] for t in state["experiences"]], ["误差降低", "噪声依旧"])
        self.assertEqual(state["experiences"][1]["delegated"], "部署")
        self.assertEqual(state["interests"], [interest])
        self.assertEqual(state["preferences"], [])

    def test_cli_reads_utf8_and_reports_input_errors_without_losing_data(self):
        def cli(action, data=None):
            process = subprocess.run(
                [sys.executable, "-m", "advisor", action], input=data, capture_output=True,
                encoding="utf-8", timeout=5,
            )
            return process.returncode, json.loads(process.stdout)

        status, profile = cli("profile.update", '{"school":"南大"}')
        self.assertEqual((status, profile["school"]), (0, "南大"))
        status, error = cli("profile.update", "[]")
        self.assertNotEqual(status, 0)
        self.assertIn("error", error)
        self.assertEqual(cli("context")[1]["profile"]["school"], "南大")

    def test_piped_compare_honors_filters_without_filename(self):
        first = run("contact.update", {"name": "陈老师"})
        run("contact.update", {"name": "周老师"})
        query = {"contact_ids": [first["id"]], "dimensions": ["工位"]}
        process = subprocess.run(
            [sys.executable, "-m", "advisor", "compare"], input=json.dumps(query),
            capture_output=True, encoding="utf-8", timeout=5, check=True,
        )
        result = json.loads(process.stdout)
        self.assertEqual(result["contacts"], [first])
        self.assertEqual([row["dimension"] for row in result["rows"]], ["工位"])

    def test_cli_help_is_legible_on_non_utf8_windows_pipes(self):
        result = subprocess.run(
            [sys.executable, "-m", "advisor", "--help"], capture_output=True, timeout=5,
            env={**os.environ, "PYTHONIOENCODING": "ascii"}, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("python -m advisor", result.stdout)
        self.assertIn("档案", result.stdout)

    def test_unclear_reply_remains_verbatim_and_positive_reply_starts_followup(self):
        contact = run("contact.reply", {"name": "周老师", "text": "之后再说"})
        self.assertEqual(contact["status"], "contacted")
        run("contact.reply", {"contact_id": contact["id"], "sentiment": "positive", "text": "下周面试"})
        run("contact.update", {"id": contact["id"], "interview_at": "周三", "next_step": "准备汇报"})
        [current] = run("state", {})["contacts"]
        self.assertEqual(current["status"], "following")
        self.assertEqual(current["replies"][0]["text"], "之后再说")
        self.assertEqual(current["interview_at"], "周三")

    def test_reply_by_teacher_continues_the_same_interview(self):
        teacher = run("discovery.add", {"name": "王师"})
        linked = {"teacher_id": teacher["id"]}
        contact = run("contact.update", {**linked, "status": "scheduled", "interview_at": "周一"})
        run("contact.reply", {**linked, "sentiment": "positive", "text": "周一见"})
        [current] = run("state", {})["contacts"]
        self.assertEqual(current["id"], contact["id"])
        self.assertEqual(current["replies"][0]["text"], "周一见")
        self.assertEqual((current["status"], current["interview_at"]), ("scheduled", "周一"))

    def test_reply_to_ambiguous_teacher_requires_an_explicit_contact(self):
        teacher = run("discovery.add", {"name": "王师"})
        linked = {"teacher_id": teacher["id"]}
        first = run("contact.update", linked)
        run("contact.update", linked)
        reply = {**linked, "sentiment": "positive", "text": "有空聊聊"}
        with self.assertRaisesRegex(ValueError, "contact_id"):
            run("contact.reply", reply)
        run("contact.reply", {**reply, "contact_id": first["id"]})
        self.assertEqual([c["status"] for c in run("state", {})["contacts"]], ["following", "contacted"])

    def test_compare_uses_custom_dimensions_and_preserves_disagreement_and_unknowns(self):
        run("profile.update", {"compare_dimensions": ["出勤", "选题"]})
        run("preference.update", {"dimension": "出勤", "condition": "避免每天坐班"})
        run("preference.update", {"dimension": "选题", "origin": "inference"})
        first = run("contact.update", {"name": "陈老师"})
        run("contact.update", {"name": "第二组"})
        topic = {"contact_id": first["id"], "dimension": "出勤"}
        run("note.update", {**topic, "kind": "intention", "source": "导师", "text": "尽量自由"})
        run("note.update", {
            **topic, "kind": "fact", "source": "组员", "text": "每天打卡", "conflict": True,
        })
        attendance, topic = run("compare", {})["rows"]
        self.assertEqual(attendance["preferences"][0]["condition"], "避免每天坐班")
        first_cell, other = attendance["cells"]
        self.assertTrue(first_cell["conflict"] and first_cell["needs_review"])
        self.assertEqual([n["source"] for n in first_cell["notes"]], ["导师", "组员"])
        self.assertTrue(other["unknown"])
        self.assertEqual(topic["preferences"], [])

    def test_interview_lists_unresolved_issues_without_assuming_promises(self):
        contact = run("contact.reply", {"name": "李老师", "sentiment": "positive", "text": "可以聊聊"})
        run("preference.update", {"dimension": "出勤", "condition": "考试周请假"})
        run("preference.update", {"dimension": "补贴", "origin": "inference"})
        run("note.update", {
            "contact_id": contact["id"], "dimension": "选题", "kind": "intention",
            "source": "导师", "text": "以后可能独立做课题",
        })
        items = run("interview.prepare", {"contact_id": contact["id"]})["items"]
        self.assertEqual([i["dimension"] for i in items], ["出勤", "选题"])
        self.assertEqual(items[1]["notes"][0]["kind"], "intention")



class LocalPanel(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, FAA_DB=str(Path(directory) / "data.db")))
        root = Path(directory) / "www"
        root.mkdir()
        (root / "index.html").write_text("面板", encoding="utf-8")
        (root / "app.js").write_text("app", encoding="utf-8")
        (root.parent / "private").write_text("private", encoding="utf-8")
        server = self.enterContext(make_server(0, web_root=root))
        self.host = f"127.0.0.1:{server.server_port}"
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(server.shutdown)

    def request(self, path, payload=None, **headers):
        client = HTTPConnection(self.host, timeout=5)
        self.addCleanup(client.close)
        if payload is None:
            client.request("GET", path, headers=headers)
        else:
            headers.setdefault("Content-Type", "application/json")
            headers.setdefault("Origin", "http://" + self.host)
            client.request("POST", path, payload if isinstance(payload, bytes) else json.dumps(payload), headers)
        response = client.getresponse()
        return response.status, response.read()

    def test_panel_and_cli_share_the_latest_profile(self):
        run("profile.update", {"grade": "大一", "school": "工大"})
        status, body = self.request("/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["profile"]["school"], "工大")
        status, body = self.request("/api", {"action": "profile.update", "data": {"grade": "大二"}})
        self.assertEqual(status, 200)
        self.assertEqual(run("context", {})["profile"]["grade"], "大二")

    def test_panel_excludes_internal_records_on_read_and_after_edits(self):
        evidence = "private-record"
        course = {"name":"控制原理", "source":evidence}
        project = {"name":"测量", "source":evidence, "contribution":{"text":"读数", "file":evidence}}
        profile = run("profile.update", {"source":evidence, "courses":[course], "projects":[project]})
        trial = run("experience.update", {"direction":"观测", "plan":evidence, "sources":[evidence],
                                           "steps":[{"feedback":evidence}], "extra":evidence})
        pref = run("preference.update", {"dimension":"出勤", "source":evidence, "condition":"每周三天"})
        contact = run("contact.update", {"name":"王老师"})
        note = run("note.update", {"contact_id":contact["id"], "dimension":"出勤", "source":"导师",
                                   "kind":"intention", "text":evidence})
        run("note.update", {"id":note["id"], "text":"每周两天"})
        for action, data in (
            ("context", {}), ("state", {}), ("profile.update", {"grade":"大三"}),
            ("experience.update", {"id":trial["id"], "reflection":"试过了"}),
            ("preference.update", {"id":pref["id"], "confirmed":True}),
            ("compare", {}), ("interview.prepare", {"contact_id":contact["id"]}),
        ):
            with self.subTest(action=action):
                status, body = self.request("/api", {"action":action, "data":data})
                self.assertEqual(status, 200)
                self.assertNotIn(evidence.encode(), body)
        view = json.loads(self.request("/api/state")[1])["profile"]
        self.assertEqual(view["courses"], ["控制原理"])
        self.assertEqual(view["projects"][0]["contribution"], "读数")
        self.assertEqual(self.request("/api", {"action":"profile.update","data":{"projects":[]}})[0],400)
        for revision, expected in ((profile["updated_at"], 400), (view["updated_at"], 200)):
            status, body = self.request("/api", {"action":"project.update", "data":{
                "expected_updated_at":revision, "index":0, "period":"暑假"}})
            self.assertEqual(status, expected)
            self.assertNotIn(evidence.encode(), body)
        self.assertEqual(run("context", {})["profile"]["projects"], [{**project, "period":"暑假"}])

    def test_download_only_registered_final_files_inside_materials(self):
        from contextlib import closing
        from advisor.core import connect, database_path, put_record
        root = database_path().parent / "materials"
        root.mkdir()
        for file in (root/"简历.pdf", root/"resume.tex", root/"resume.cls", root.parent/"outside.pdf"):
            file.write_bytes(b"test")
            with closing(connect()) as db, db:
                row = put_record(db, "materials", {"kind":"cv", "path":str(file), "tex_path":"private.tex",
                                                    "class_path":"private.cls"})
            url = "/api/materials/" + row["id"]
            self.assertEqual(self.request(url, Origin="https://example.org")[0],403)
            if file.name == "简历.pdf":
                self.assertEqual(self.request(url),(200,b"test"))
            else:
                self.assertEqual(self.request(url)[0],404)
        self.assertEqual(self.request("/api/materials/resume.tex")[0],404)
        body = self.request("/api/state")[1]
        for text in (b"private.", b".tex", b".cls"):
            self.assertNotIn(text, body)

    def test_cross_origin_and_non_json_forms_cannot_change_student_data(self):
        update = {"action": "profile.update", "data": {"name": "forged"}}
        self.assertEqual(self.request("/api", update, Origin="https://example.org")[0], 403)
        self.assertEqual(self.request("/api/state", Host="example.org")[0], 403)
        self.assertEqual(self.request("/api", update, **{"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.request("/api", {"action": "materials.create"})[0], 403)
        self.assertEqual(self.request("/api", {"action": "discovery.crawl"})[0], 403)
        self.assertEqual(run("context", {})["profile"], {})

    def test_uploads_accept_only_same_origin_file_bytes_and_plain_filenames(self):
        from io import BytesIO
        from urllib.parse import quote
        from PIL import Image

        file = BytesIO()
        Image.new("RGB", (2, 2)).save(file, format="PNG")
        headers = {"Content-Type": "application/octet-stream", "X-Attachment-Kind": "transcript",
                   "X-Attachment-Name": quote("成绩单.png")}
        url = "/api/attachments"
        for name in ("../outside.png", r"..\outside.png", "C:/path/file.png", "NUL.png", "f:extra.png",
                     "x\r\n.png", "renamed.pdf", "renamed.jpg", "x.exe"):
            with self.subTest(name=name):
                bad = {**headers, "X-Attachment-Name": quote(name, safe="")}
                self.assertEqual(self.request(url, file.getvalue(), **bad)[0], 400)
        self.assertEqual(self.request(url, file.getvalue(), Origin="https://example.org", **headers)[0], 403)
        self.assertEqual(self.request(url, file.getvalue(), **{**headers, "X-Attachment-Kind": "letter"})[0], 400)
        self.assertEqual(self.request(url, {"path": "secret.png"})[0], 415)
        self.assertEqual(self.request("/api", {"action": "materials.register", "data": {"path": "secret.png"}})[0], 403)
        self.assertEqual(self.request(url, b"", **headers)[0], 413)
        self.assertEqual(run("state", {})["materials"], [])
        status, body = self.request(url, file.getvalue(), **headers)
        self.assertEqual(status, 200)
        stored = Path(json.loads(body)["path"])
        self.assertEqual(stored.name, "成绩单.png")
        self.assertEqual(stored.read_bytes(), file.getvalue())

    def test_panel_serves_only_its_public_folder(self):
        self.assertEqual(self.request("/"), (200, "面板".encode()))
        self.assertEqual(self.request("/app.js?v=1"), (200, b"app"))
        self.assertEqual(self.request("/%2e%2e/private")[0], 404)
        self.assertEqual(self.request("/%2e%2e%5cprivate")[0], 404)
