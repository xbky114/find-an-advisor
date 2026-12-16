import json
import os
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
