"""Guard delivery scope and confirmation using an isolated mailbox."""
import csv
import json
import os
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from advisor.core import connect, put_record, run


def version(t):
    return {"template_id": t["id"], "revision": t["revision"]}


def finalize(template):
    return version(run("mail.finalize", {**version(template), "confirm": True}))


def prepare_batch(*, attachments=None, **scope):
    template = run("mail.template", {"subject": "咨询科研机会", "body": "您好！\n想请教能否参与研究。\n方萍",
                                     "attachments": attachments or []})
    return run("mail.prepare", {**finalize(template), **scope})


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

    def letter(self, content, attachments=None, **options):
        task = run("materials.create", {"kind": "letter", "attachments": attachments or [],
                                        "requirements": "咨询参与科研的机会", **options})
        return {"task_id": task["task_id"], "result": content}

    def cv(self, teacher_id):
        from docx import Document

        supplied = self.folder / "student_copy.docx"
        doc = Document()
        doc.add_paragraph("方萍")
        doc.save(supplied)
        return run("materials.register", {"kind": "cv", "teacher_id": teacher_id, "path": str(supplied)})

    def test_school_department_and_roster_address_changes_expire_approval(self):
        teacher = run("discovery.add", {"name": "王晨", "match": "hit", "email": "wang@example.org"})
        [draft] = prepare_batch(scope="hits")["drafts"]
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
        cv = self.cv("1")
        draft, = prepare_batch(scope="hits", attachments=[cv["id"]])["drafts"]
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

    def test_confirm_only_eligible_reviewed_drafts_once(self):
        import hashlib
        self.enable_mailbox()
        for i in range(6):
            self.teacher(i)
        self.teacher(6, email="")
        self.teacher(7, department="数据系", email="lin0@example.org")
        cv = self.cv(None)
        private = self.cv("0")
        content = {"subject": "咨询参与科研的机会",
                   "body": "您好！我是方萍，想请教能否加入贵组参与研究。随信附上简历。\n\n祝好，\n方萍"}
        letter = self.letter(content, [cv["id"]])
        ref = finalize(run("mail.template", {"letter": letter}))
        drafts = run("mail.prepare", {"scope": "hits", **ref})["drafts"]
        self.assertEqual(len([m for m in run("state", {})["materials"] if m["kind"] == "letter"]), 1)
        run("mail.update", {"id": drafts[1]["id"], "attachments": [private["id"]]})
        run("mail.update", {"id": drafts[2]["id"], "salutation": "王老师您好"})
        selection = {"draft_ids": [d["id"] for d in drafts if d["teacher_id"] not in {"3", "4"}]}
        review = run("mail.review", selection)
        self.assertEqual(2, len(review["eligible"]))
        approval = {"review_id": review["review_id"]}
        for bad in ({}, approval, dict(approval, confirm="true"), {"confirm": True}):
            with self.assertRaises(ValueError):
                run("mail.send", bad)
        self.assertFalse(self.mailbox.exists())
        result = run("mail.send", dict(approval, confirm=True))
        self.assertEqual(2, result["sent"], result["drafts"][0])
        with self.assertRaises(ValueError):
            run("mail.send", dict(approval, confirm=True))
        messages = self.delivered()
        self.assertCountEqual(["lin0@example.org", "lin5@example.org"],
                              [m["to"] for m in messages])
        path = Path(cv["path"])
        for i, message in zip([0, 5], messages, strict=True):
            self.assertEqual(message["to"], f"lin{i}@example.org")
            self.assertEqual(message["subject"], content["subject"])
            self.assertEqual(message["body"], f"尊敬的林{i}老师：\n\n" + content["body"])
            self.assertEqual({path.name: hashlib.sha256(path.read_bytes()).hexdigest()}, message["files"])
        self.assertEqual(2, sum(d["status"] == "sent" for d in run("state", {})["drafts"]))

    def test_retry_only_confirmed_failures_after_fresh_review(self):
        self.enable_mailbox()
        for user in ["ok", "fail", "lost", "copy"]:
            self.teacher(user, email=f"{user}@example.org")
        drafts = prepare_batch(scope="hits")["drafts"]
        ids = {"draft_ids": [d["id"] for d in drafts]}
        review = run("mail.review", ids)
        other_window = run("mail.review", ids)
        result = run("mail.send", {"review_id": review["review_id"], "confirm": True})
        self.assertEqual((2, 1, 1), (result["sent"], result["failed"], result["uncertain"]))
        ledger, = (self.folder / "email_drafts").glob("*/记录表.csv")
        with ledger.open(encoding="utf-8-sig", newline="") as f:
            header, *sent = csv.reader(f)
        self.assertEqual(header, ["姓名", "院系", "邮箱"])
        self.assertEqual([row[2] for row in sent], ["ok@example.org", "copy@example.org"])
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
        new_batch = prepare_batch(scope="hits")["drafts"]
        self.assertTrue(all(d["issues"] for d in new_batch))
        self.assertEqual(3, len(run("state", {})["contacts"]))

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

        self.assertEqual(400, post("prepare", scope="hits", letter={})[0])
        self.assertEqual(400, post("prepare", scope="hits")[0])
        self.assertEqual(400, post("template", letter={})[0])
        _, template = post("template", subject="咨询科研", body="您好！\n请问有机会参与科研吗？")
        self.assertEqual(400, post("prepare", scope="hits", **version(template))[0])
        self.assertEqual(200, post("finalize", **version(template), confirm=True)[0])
        _, batch = post("prepare", scope="hits", **version(template))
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

    def test_delete_template_and_prune_manually_removed_email_drafts(self):
        import shutil
        from advisor.core import list_records

        cv = self.cv(None)
        first_letter = self.letter({"subject": "第一版模板", "body": "您好！\n想了解课题组方向。\n方萍"}, [cv["id"]])
        first = run("mail.template", {"letter": first_letter})
        second = run("mail.template", {"subject": "第二版模板", "body": "您好！\n想咨询推免研究机会。\n方萍",
                                       "attachments": [cv["id"]]})
        standalone_task = run("materials.create", {"kind": "letter", "requirements": "单写一封备用信"})
        standalone = run("materials.create", {"task_id": standalone_task["task_id"], "result": {
            "subject": "备用套磁信", "body": "您好！\n希望了解近期课题。\n方萍",
        }})

        # Simulate user manually deleting first template's folder and standalone letter's folder on disk.
        shutil.rmtree(self.folder / "email_drafts" / first["mail_dir"])
        shutil.rmtree(Path(standalone["path"]).parent)

        snapshot = run("state", {})
        self.assertEqual([t["id"] for t in snapshot["mail_templates"]], [second["id"]])
        self.assertEqual([m["id"] for m in snapshot["materials"]], [cv["id"]])
        with closing(connect()) as db:
            self.assertEqual([t["id"] for t in list_records(db, "material_tasks")], [])

        # Deleting an active template via mail.delete_template removes DB record and batch folder,
        # while keeping the registered CV attachment intact.
        with self.assertRaisesRegex(ValueError, "版本已变化"):
            run("mail.delete_template", {"template_id": second["id"], "revision": second["revision"] + 1})
        second_dir = self.folder / "email_drafts" / second["mail_dir"]
        self.assertTrue(second_dir.is_dir())
        deleted = run("mail.delete_template", version(second))
        self.assertEqual(deleted, {"deleted": second["id"]})
        self.assertFalse(second_dir.exists())
        self.assertTrue(Path(cv["path"]).is_file())
        self.assertEqual(run("state", {})["mail_templates"], [])
