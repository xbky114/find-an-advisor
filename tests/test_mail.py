"""T11–12. Review the same drafts the panel sees and deliver only to a test mailbox."""
import json
import os
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from advisor.core import connect, put_record, run


class MailWorkflow(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, FAA_DB=str(self.folder / "student.db"), FAA_MAIL_MCP=""))
        run("profile.update", {"name": "方萍", "preferences": ["不打卡"], "goals": "联系王老师"})

    def teacher(self, i, **fields):
        record = {"id": str(i), "name": f"林{i}", "email": f"lin{i}@example.org",
                  "match": "hit", "department": "控制系", **fields}
        with closing(connect()) as db, db:
            return put_record(db, "teachers", record)

    def test_t11_scope_keeps_all_80_active_hits_and_highlights_missing_mail(self):
        for i in range(79):
            self.teacher(i)
        self.teacher(79, email="", evidence=[])
        self.teacher(80, archived=True)
        self.teacher(81, match="unknown")
        with self.assertRaises(ValueError):
            run("mail.prepare", {})
        batch = run("mail.prepare", {"scope": "hits"})["drafts"]
        self.assertEqual([str(i) for i in range(80)], [d["teacher_id"] for d in batch])
        self.assertFalse(batch[-1]["to"])
        self.assertIn("邮箱", str(batch[-1]["issues"]))
        self.assertIn("方萍", batch[-1]["body"])
        for unsupported in ("不打卡", "王老师", "论文", "项目"):
            self.assertNotIn(unsupported, batch[-1]["body"])
        chosen = run("mail.prepare", {"teacher_ids": ["1", "81"]})
        self.assertEqual(["1", "81"], [d["teacher_id"] for d in chosen["drafts"]])
        self.assertTrue(all(d["status"] == "draft" for d in run("state", {})["drafts"]))

    def material(self, kind, teacher_id, content):
        task = run("materials.create", {"kind": kind, "teacher_id": teacher_id,
                                        "requirements": "逐人核对研究方向"})
        return run("materials.create", {"task_id": task["task_id"], "result": content})

    def test_letters_only_apply_to_their_named_recipient_and_current_scope(self):
        self.teacher(1, name="林诺", research="轨迹评估")
        self.teacher(2, name="李昕")
        text = {"salutation": "林老师您好！", "subject": "了解轨迹评估",
                "body": "林老师您好！\n想请教需要做哪些准备才能参与轨迹评估研究。\n方萍"}
        letter = self.material("letter", "1", text)
        first, second = run("mail.prepare", {"scope": "hits", "letter_ids": [letter["id"]]})["drafts"]
        self.assertEqual(first["body"], text["body"])
        self.assertNotIn("轨迹", second["body"])
        with self.assertRaises(ValueError):
            run("mail.update", {"id": second["id"], "letter_id": letter["id"]})
        with self.assertRaises(ValueError):
            run("mail.prepare", {"teacher_ids": ["2"], "letter_ids": [letter["id"]]})
        plain, = run("mail.prepare", {"teacher_ids": ["1"]})["drafts"]
        self.assertNotIn("轨迹", plain["body"])
        edited = run("mail.update", {"id": plain["id"], "letter_id": letter["id"]})
        self.assertEqual(edited["body"], text["body"])

    def test_joint_appointment_sharing_only_a_second_site_is_flagged(self):
        shared = "https://example.org/faculty/lin"
        for index, site in enumerate((shared, shared + "/", shared + "2")):
            main = f"https://faculty{index}.example.org/lin"
            self.teacher(index, name="林诺", homepage=main, homepages=[main, site])
        drafts = run("mail.prepare", {"scope": "hits"})["drafts"]
        ids = [d["id"] for d in drafts]
        review = run("mail.review", {"draft_ids": ids})
        self.assertEqual(review["eligible"], [ids[0], ids[2]])
        self.assertIn("重复", str(review["drafts"][1]["issues"]))
        run("contact.update", {"teacher_id": "1"})
        self.assertFalse(run("mail.review", {"draft_ids": [ids[0]]})["eligible"])

    def test_existing_chinese_title_is_used_once(self):
        self.teacher(1, name="何老师")
        self.teacher(2, name="王教授")
        he, wang = run("mail.prepare", {"scope": "hits"})["drafts"]
        self.assertEqual([he["salutation"], wang["salutation"]], ["何老师您好！", "王教授您好！"])
        self.assertFalse(he["issues"] or wang["issues"])
        typo = "何老师老师您好！"
        bad = run("mail.update", {"id": he["id"], "salutation": typo, "body": typo + "请教您一个问题"})
        self.assertIn("称谓", str(bad["issues"]))

    def test_english_greeting_accepts_surname_or_matching_full_name(self):
        self.teacher(1, name="John Li")
        [draft] = run("mail.prepare", {"scope": "hits"})["drafts"]
        for name, valid in (("Anne Li", False), ("Li", True), ("John Li", True)):
            greeting = f"Dear Professor {name},"
            run("mail.update", {"id": draft["id"], "salutation": greeting, "body": greeting + "\nHello!"})
            review = run("mail.review", {"draft_ids": [draft["id"]]})
            self.assertEqual(bool(review["eligible"]), valid, greeting)

    def test_t11_review_filters_changed_greetings_wrong_cv_and_duplicate_contacts(self):
        self.teacher(1, name="林诺", homepage="https://example.org/lin/")
        self.teacher(2, name="林诺", department="计算系", homepage="https://example.org/lin")
        self.teacher(3, name="林诺")
        self.teacher(4, name="李军", email="LIN3@example.org")
        self.teacher(5, name="乔峰")
        self.teacher(6, name="乔风")
        self.teacher(7)
        self.teacher(8, email="")
        self.teacher(9)
        run("contact.update", {"teacher_id": "7"})
        cv = self.material("cv", "1", {"sections": {"个人介绍": ["方萍"]}})
        drafts = run("mail.prepare", {"scope": "hits"})["drafts"]
        ids = [d["id"] for d in drafts]
        run("mail.update", {"id": ids[0], "attachments": [cv["id"]]})
        run("mail.update", {"id": ids[4], "attachments": [cv["id"]]})
        run("mail.update", {"id": ids[5], "salutation": "乔峰老师您好！", "body": "乔峰老师您好！\n咨询"})
        run("mail.update", {"id": ids[8], "to": "lin9@example.org,other@example.org"})
        review = run("mail.review", {"draft_ids": ids})
        self.assertEqual([ids[0], ids[2]], review["eligible"])
        for n, reason in [(1, "重复"), (3, "重复"), (4, "附件"), (5, "称谓"), (6, "联系"), (7, "邮箱"), (8, "邮箱")]:
            self.assertIn(reason, str(review["drafts"][n]["issues"]))
        reselected = run("mail.review", {"draft_ids": [ids[1]]})
        self.assertEqual([ids[1]], reselected["eligible"])
        self.assertEqual([], reselected["drafts"][0]["issues"])

    def test_t12_manual_teacher_without_service_exports_reviewed_editable_message(self):
        from email import policy
        from email.parser import BytesParser

        teacher = run("discovery.add", {"name": "陈依", "email": "chen@example.org"})
        content = {"subject": "咨询参与课题的准备工作", "salutation": "陈老师您好！",
                   "body": "陈老师您好！\n想了解申请本科科研需要哪些准备。\n方萍"}
        letter = self.material("letter", teacher["id"], content)
        cv = self.material("cv", teacher["id"], {"sections": {"个人介绍": ["方萍"]}})
        draft, = run("mail.prepare", {"teacher_ids": [teacher["id"]], "letter_ids": [letter["id"]],
                                      "attachments": [cv["id"]]})["drafts"]
        selection = {"draft_ids": [draft["id"]]}
        review = run("mail.review", selection)
        self.assertFalse(review["configured"])
        result = run("mail.send", {"review_id": review["review_id"], "confirm": True})
        self.assertEqual((0, 1), (result["sent"], result["exported"]))
        current, = run("state", {})["drafts"]
        self.assertEqual(current["status"], "draft")
        self.assertEqual([], run("state", {})["contacts"])
        message = BytesParser(policy=policy.default).parsebytes(Path(current["export_path"]).read_bytes())
        self.assertEqual("1", message["X-Unsent"])
        self.assertEqual("chen@example.org", message["To"])
        self.assertEqual(content["subject"], message["Subject"])
        self.assertEqual(content["body"], message.get_body().get_content().replace("\r\n", "\n").rstrip())
        part, = message.iter_attachments()
        self.assertEqual(Path(cv["path"]).read_bytes(), part.get_payload(decode=True))
        self.assertEqual(1, run("mail.export", selection)["exported"])

    def test_school_department_and_roster_address_changes_expire_approval(self):
        teacher = run("discovery.add", {"name": "王晨", "match": "hit", "email": "wang@example.org"})
        [draft] = run("mail.prepare", {"scope": "hits"})["drafts"]
        selection = {"draft_ids": [draft["id"]]}
        for change in ({"school": "江大"}, {"department": "自动化系"}, {"email": ""}):
            review = run("mail.review", selection)
            self.assertEqual(review["eligible"], selection["draft_ids"])
            run("discovery.update", {"id": teacher["id"], **change})
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "重新审核"):
                run("mail.send", {"review_id": review["review_id"], "confirm": True})
        self.assertFalse(run("mail.review", selection)["eligible"])
        self.assertEqual(run("mail.export", selection)["exported"], 0)
        run("discovery.update", {"id": teacher["id"], "email": "wang@example.org"})
        self.assertEqual(run("mail.review", selection)["eligible"], selection["draft_ids"])

    def test_review_expires_after_edits_file_replacement_or_changed_sender(self):
        self.teacher(1)
        cv = self.material("cv", "1", {"sections": {"个人介绍": ["方萍"]}})
        draft, = run("mail.prepare", {"scope": "hits", "attachments": [cv["id"]]})["drafts"]
        selection = {"draft_ids": [draft["id"]]}

        def authorize():
            return {"review_id": run("mail.review", selection)["review_id"], "confirm": True}

        original = authorize()
        run("mail.update", {"id": draft["id"], "subject": "需要核实的改动"})
        run("mail.update", {"id": draft["id"], "subject": draft["subject"]})
        with self.assertRaises(ValueError):
            run("mail.send", original)
        changed = authorize()
        Path(cv["path"]).write_bytes(b"replacement attachment")
        with self.assertRaises(ValueError):
            run("mail.send", changed)
        changed = authorize()
        os.environ["FAA_MAIL_MCP"] = '{"command":"nonexistent","args":[],"account_name":"other"}'
        with self.assertRaises(ValueError):
            run("mail.send", changed)
        self.assertNotIn("export_path", run("state", {})["drafts"][0])
        self.assertEqual([], run("state", {})["contacts"])

    def enable_mailbox(self):
        self.mailbox = self.folder / "mailbox.jsonl"
        server = Path(__file__).with_name("mailbox_stdio.py")
        os.environ["FAA_MAIL_MCP"] = json.dumps({
            "command": sys.executable, "args": ["-B", "-X", "utf8", str(server), str(self.mailbox)],
            "account_name": "controlled",
        })

    def delivered(self):
        return [json.loads(line) for line in self.mailbox.read_text(encoding="utf-8").splitlines()]

    def test_t11_confirm_only_eligible_reviewed_subset_of_80_once(self):
        import hashlib
        self.enable_mailbox()
        for i in range(78):
            self.teacher(i)
        self.teacher(78, email="")
        self.teacher(79, department="数据系", email="lin0@example.org")
        cv = self.material("cv", "0", {"sections": {"个人介绍": ["方萍"]}})
        drafts = run("mail.prepare", {"scope": "hits"})["drafts"]
        for d in drafts[:2]:
            run("mail.update", {"id": d["id"], "attachments": [cv["id"]]})
        run("mail.update", {"id": drafts[2]["id"], "salutation": "王老师您好"})
        selection = {"draft_ids": [d["id"] for d in drafts if d["teacher_id"] not in {"3", "4"}]}
        review = run("mail.review", selection)
        self.assertEqual(74, len(review["eligible"]))
        approval = {"review_id": review["review_id"]}
        for bad in ({}, approval, dict(approval, confirm="true"), {"confirm": True}):
            with self.assertRaises(ValueError):
                run("mail.send", bad)
        self.assertFalse(self.mailbox.exists())
        result = run("mail.send", dict(approval, confirm=True))
        self.assertEqual(74, result["sent"], result["drafts"][0])
        with self.assertRaises(ValueError):
            run("mail.send", dict(approval, confirm=True))
        messages = self.delivered()
        self.assertCountEqual(["lin0@example.org"] + [f"lin{i}@example.org" for i in range(5, 78)],
                              [m["to"] for m in messages])
        self.assertEqual(drafts[0]["body"], messages[0]["body"])
        path = Path(cv["path"])
        self.assertEqual({path.name: hashlib.sha256(path.read_bytes()).hexdigest()}, messages[0]["files"])
        self.assertEqual(74, sum(d["status"] == "sent" for d in run("state", {})["drafts"]))

    def test_t12_retry_only_confirmed_failures_after_fresh_review(self):
        self.enable_mailbox()
        for user in ["ok", "fail", "lost", "copy"]:
            self.teacher(user, email=f"{user}@example.org")
        drafts = run("mail.prepare", {"scope": "hits"})["drafts"]
        ids = {"draft_ids": [d["id"] for d in drafts]}
        review = run("mail.review", ids)
        other_window = run("mail.review", ids)
        result = run("mail.send", {"review_id": review["review_id"], "confirm": True})
        self.assertEqual((2, 1, 1), (result["sent"], result["failed"], result["uncertain"]))
        self.assertEqual(["sent", "failed", "uncertain", "sent"], [d["status"] for d in result["drafts"]])
        self.assertTrue(result["drafts"][1]["error"])
        with self.assertRaises(ValueError):
            run("mail.send", {"review_id": other_window["review_id"], "confirm": True})
        with self.assertRaises(ValueError):
            run("mail.update", {"id": drafts[0]["id"], "subject": "改动已发记录"})
        retry = run("mail.review", ids)
        self.assertEqual([drafts[1]["id"]], retry["eligible"])
        run("mail.send", {"review_id": retry["review_id"], "confirm": True})
        self.assertCountEqual(["ok@example.org", "fail@example.org", "lost@example.org", "copy@example.org"],
                              [m["to"] for m in self.delivered()])
        self.teacher(5, email="LOST@example.org")
        new_batch = run("mail.prepare", {"scope": "hits"})["drafts"]
        self.assertTrue(all(d["issues"] for d in new_batch))
        self.assertEqual(3, len(run("state", {})["contacts"]))

    def test_stopped_service_exports_unsent_without_claiming_delivery(self):
        os.environ["FAA_MAIL_MCP"] = json.dumps({
            "command": sys.executable, "args": ["-c", "raise SystemExit(1)"], "account_name": "controlled",
        })
        self.teacher(1)
        draft, = run("mail.prepare", {"scope": "hits"})["drafts"]
        review = run("mail.review", {"draft_ids": [draft["id"]]})
        result = run("mail.send", {"review_id": review["review_id"], "confirm": True})
        self.assertEqual((1, 0), (result["exported"], result["sent"]))
        current, = run("state", {})["drafts"]
        self.assertEqual("draft", current["status"])
        self.assertTrue(Path(current["export_path"]).is_file())
        self.assertEqual([], run("state", {})["contacts"])

    def test_browser_has_no_command_path_or_recipient_override_at_confirmation(self):
        from http.client import HTTPConnection
        from threading import Thread
        from advisor.server import make_server

        self.enable_mailbox()
        self.teacher(1)
        server = self.enterContext(make_server(0))
        self.addCleanup(server.shutdown)
        Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()

        def post(action, **data):
            host = f"127.0.0.1:{server.server_port}"
            with closing(HTTPConnection(host, timeout=10)) as client:
                client.request("POST", "/api", json.dumps({"action": f"mail.{action}", "data": data}),
                               {"Content-Type": "application/json", "Origin": "http://" + host})
                response = client.getresponse()
                return response.status, json.loads(response.read())

        _, batch = post("prepare", scope="hits")
        key = batch["drafts"][0]["id"]
        self.assertEqual(400, post("update", id=key, attachments=[str(self.folder / "student.db")])[0])
        self.assertEqual(400, post("export", draft_ids=[key], path=str(self.folder))[0])
        _, review = post("review", draft_ids=[key])
        self.assertNotIn(str(self.mailbox), str(review))
        approval = {"confirm": True, "review_id": review["review_id"]}
        for extra in (dict(command="run"), dict(to="different@example.org"), dict(account_name="another")):
            self.assertEqual(400, post("send", **approval, **extra)[0])
        self.assertFalse(self.mailbox.exists())
        self.assertEqual(1, post("send", **approval)[1]["sent"])
        self.assertEqual(["lin1@example.org"], [m["to"] for m in self.delivered()])

    def test_unconfigured_account_falls_back_before_calling_send_email(self):
        self.enable_mailbox()
        config = json.loads(os.environ["FAA_MAIL_MCP"])
        os.environ["FAA_MAIL_MCP"] = json.dumps({**config, "account_name": "not-configured"})
        self.teacher(1)
        draft, = run("mail.prepare", {"scope": "hits"})["drafts"]
        review = run("mail.review", {"draft_ids": [draft["id"]]})
        result = run("mail.send", {"review_id": review["review_id"], "confirm": True})
        self.assertEqual((1, 0), (result["exported"], result["uncertain"]))
        self.assertFalse(self.mailbox.exists())

    def test_manually_supplied_english_teacher_and_registered_cv_are_reviewable(self):
        professor = run("discovery.add", {"name": "Alex Li", "email": "alex@example.org"})
        existing = self.material("cv", professor["id"], {"sections": {"个人介绍": ["方萍"]}})
        supplied = self.folder / "student_copy.docx"
        supplied.write_bytes(Path(existing["path"]).read_bytes())
        cv = run("materials.register", {"kind": "cv", "teacher_id": professor["id"], "path": str(supplied)})
        draft, = run("mail.prepare", {"teacher_ids": [professor["id"]], "attachments": [cv["id"]]})["drafts"]
        self.assertEqual([], draft["issues"])
        self.assertEqual([draft["id"]], run("mail.review", {"draft_ids": [draft["id"]]})["eligible"])
        edited = run("mail.update", {"id": draft["id"], "salutation": "Dear Professor Li,",
                                     "body": "Dear Professor Li,\nMay I ask about your group?"})
        self.assertEqual([], edited["issues"])

    def test_second_failed_attempt_also_expires_other_windows_confirmation(self):
        self.enable_mailbox()
        self.teacher(1, email="fail@example.org")
        draft, = run("mail.prepare", {"scope": "hits"})["drafts"]
        selection = {"draft_ids": [draft["id"]]}

        def approval():
            return {"review_id": run("mail.review", selection)["review_id"], "confirm": True}

        self.assertEqual(1, run("mail.send", approval())["failed"])
        self.mailbox.with_suffix(".retry").unlink()  # Simulate the same refusal again.
        stale = approval()
        self.assertEqual(1, run("mail.send", approval())["failed"])
        with self.assertRaises(ValueError):
            run("mail.send", stale)
        self.assertFalse(self.mailbox.exists())
