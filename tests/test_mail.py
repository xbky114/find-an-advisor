"""T11–12. Review the same drafts the panel sees and deliver only to a test mailbox."""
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

    def test_t11_scope_keeps_all_80_active_hits_and_highlights_missing_mail(self):
        for i in range(79):
            self.teacher(i)
        self.teacher(79, email="", evidence=[])
        self.teacher(80, archived=True)
        self.teacher(81, match="unknown")
        with self.assertRaises(ValueError):
            run("mail.prepare", {})
        batch = prepare_batch(scope="hits")["drafts"]
        self.assertEqual([str(i) for i in range(80)], [d["teacher_id"] for d in batch])
        self.assertFalse(batch[-1]["to"])
        self.assertIn("邮箱", str(batch[-1]["issues"]))
        self.assertIn("方萍", batch[-1]["body"])
        for unsupported in ("不打卡", "王老师", "论文", "项目"):
            self.assertNotIn(unsupported, batch[-1]["body"])
        chosen = prepare_batch(teacher_ids=["1", "81"])
        self.assertEqual(["1", "81"], [d["teacher_id"] for d in chosen["drafts"]])
        self.assertTrue(all(d["status"] == "draft" for d in run("state", {})["drafts"]))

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

    def test_discuss_revise_finalize_then_generate_without_sending(self):
        self.enable_mailbox()
        initial = self.letter({"subject": "咨询科研机会", "body": "您好！\n想参加科研。\n方萍"})
        t = run("mail.template", {"letter": initial})
        self.assertEqual(t["status"], "editing")
        self.assertEqual(run("state", {})["mail_templates"], [t])
        self.assertFalse(run("state", {})["teachers"])
        self.teacher(1)
        self.teacher(2)
        for incomplete in ({}, {"letter": initial}, version(t)):
            with self.assertRaises(ValueError):
                run("mail.prepare", {"scope": "hits", **incomplete})
        for wrong in (None, "true", 1, False):
            with self.assertRaises(ValueError):
                run("mail.finalize", {**version(t), "confirm": wrong})
        with self.assertRaises(ValueError):
            run("materials.create", initial)
        revised = run("mail.template", {**version(t), "subject": "咨询暑期科研"})
        with self.assertRaisesRegex(ValueError, "版本"):
            finalize(t)
        first_final = finalize(revised)
        cv = self.cv(None)
        last = run("mail.template", {**first_final, "body": "您好！\n想请教暑期科研机会。附上简历。\n方萍",
                                     "attachments": [cv["id"]]})
        self.assertEqual(last["status"], "editing")
        self.assertEqual(last["revision"], 3)
        for ref in (first_final, version(last)):
            with self.assertRaises(ValueError):
                run("mail.prepare", {**ref, "scope": "hits"})
        ref = finalize(last)
        self.assertEqual(run("state", {})["drafts"], [])
        self.assertEqual(run("state", {})["materials"], [cv])
        with self.assertRaises(ValueError):
            run("mail.send", {"review_id": ref["template_id"], "confirm": True})
        batch = run("mail.prepare", {**ref, "scope": "hits"})
        self.assertEqual(len(batch["drafts"]), 2)
        for d in batch["drafts"]:
            self.assertEqual((d["subject"], d["body"]), (last["subject"], d["salutation"] + "\n\n" + last["body"]))
            self.assertEqual(d["attachments"], [cv["id"]])
            self.assertEqual(d["batch_id"], batch["batch_id"])
            self.assertEqual(d["template_revision"], 3)
        state = run("state", {})
        self.assertEqual(state["mail_templates"], [])
        self.assertEqual(state["contacts"], [])
        self.assertFalse(self.mailbox.exists())
        self.assertEqual(state["materials"][-1]["body"], last["body"])

    def test_one_new_letter_per_batch_only_the_greeting_and_address_vary(self):
        text = {"subject": "咨询科研机会", "body": "您好！\n请问可以参与组内科研吗？\n方萍"}
        submission = self.letter(text)
        ref = finalize(run("mail.template", {"letter": submission}))
        # The letter can be written even before the recipient list exists.
        with self.assertRaises(ValueError):
            run("mail.prepare", {"scope": "hits", **ref})
        self.teacher(1, name="林诺", research="轨迹评估")
        self.teacher(2, name="李教授", research="诗歌史")
        self.assertEqual(run("state", {})["materials"], [])
        batch = {"scope": "hits", **ref}
        first, second = run("mail.prepare", batch)["drafts"]
        self.assertEqual(first["batch_id"], second["batch_id"])
        self.assertNotEqual(first["to"], second["to"])
        saved, = run("state", {})["materials"]
        self.assertNotIn("teacher_id", saved)
        self.assertEqual(Path(saved["path"]).read_text(encoding="utf-8"), text["subject"] + "\n\n" + text["body"])
        for draft, greeting in [(first, "尊敬的林诺老师："), (second, "尊敬的李教授：")]:
            self.assertEqual(draft["salutation"], greeting)
            self.assertEqual(draft["body"], greeting + "\n\n" + text["body"])
            self.assertEqual(draft["subject"], text["subject"])
            self.assertFalse(draft["issues"])
        with self.assertRaises(ValueError):
            run("mail.prepare", batch)
        with self.assertRaises(ValueError):
            run("mail.update", {"id": first["id"], "letter_id": saved["id"]})
        with self.assertRaises(ValueError):
            run("mail.prepare", {"teacher_ids": ["1"], "letter_ids": [saved["id"]]})
        plain, = prepare_batch(teacher_ids=["1"])["drafts"]
        self.assertNotIn("参与组内科研", plain["body"])

    def test_shared_draft_requires_current_facts_and_the_same_attachment_ids(self):
        self.teacher(1, name="林诺")
        cv = self.cv(None)
        other = self.cv(None)
        text = {"subject": "申请科研实习", "body": "您好！\n随信附上简历。"}
        submission = self.letter(text, [cv["id"]])
        batch = {"teacher_ids": ["1"], **finalize(run("mail.template", {"letter": submission}))}
        with self.assertRaises(ValueError):
            run("mail.prepare", dict(batch, attachments=[other["id"]]))
        original = Path(cv["path"]).read_bytes()
        Path(cv["path"]).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "附件"):
            run("mail.prepare", batch)
        Path(cv["path"]).write_bytes(original)
        run("profile.update", {"grade":"大三"})
        with self.assertRaisesRegex(ValueError, "画像"):
            run("mail.prepare", batch)
        self.assertEqual(run("state", {})["drafts"], [])

    def test_english_batch_uses_one_body_and_does_not_expose_recipient_names(self):
        self.teacher(1, name="Alex Li")
        self.teacher(2, name="Dr. Rose Hill")
        text = {"subject": "Research inquiry", "body": "May I join your group?\nPing Fang"}
        for lang in ("en", "bilingual"):
            content = dict(text, primary_language="en") if lang == "bilingual" else text
            submission = self.letter(content, language=lang)
            ref = finalize(run("mail.template", {"letter": submission}))
            drafts = run("mail.prepare", {"scope": "hits", **ref})["drafts"]
            for draft, name in zip(drafts, ["Alex Li", "Dr. Rose Hill"], strict=True):
                self.assertFalse(draft["issues"])
                self.assertEqual(draft["body"], f"Dear {name},\n\n" + text["body"])

    def test_single_recipient_attachment_and_task_stay_scoped(self):
        self.teacher(1, name="林诺")
        self.teacher(2, name="李昕")
        cv = self.cv("1")
        text = {"subject": "咨询科研机会", "body": "您好！\n随信附上简历。"}
        with self.assertRaisesRegex(ValueError, "通用附件"):
            self.letter(text, [cv["id"]])
        submission = self.letter(text, [cv["id"]], teacher_id="1")
        ref = finalize(run("mail.template", {"letter": submission}))
        with self.assertRaisesRegex(ValueError, "指定导师"):
            run("mail.prepare", {"teacher_ids": ["2"], **ref})
        self.teacher(1, name="赵青")
        with self.assertRaisesRegex(ValueError, "导师信息"):
            run("mail.prepare", {"teacher_ids": ["1"], **ref})
        self.assertEqual(run("state", {})["drafts"], [])

    def test_joint_appointment_sharing_only_a_second_site_is_flagged(self):
        shared = "https://example.org/faculty/lin"
        for index, site in enumerate((shared, shared + "/", shared + "2")):
            main = f"https://faculty{index}.example.org/lin"
            self.teacher(index, name="林诺", homepage=main, homepages=[main, site])
        drafts = prepare_batch(scope="hits")["drafts"]
        ids = [d["id"] for d in drafts]
        review = run("mail.review", {"draft_ids": ids})
        self.assertEqual(review["eligible"], [ids[0], ids[2]])
        self.assertIn("重复", str(review["drafts"][1]["issues"]))
        run("contact.update", {"teacher_id": "1"})
        self.assertFalse(run("mail.review", {"draft_ids": [ids[0]]})["eligible"])

    def test_existing_chinese_title_is_used_once(self):
        self.teacher(1, name="何老师")
        self.teacher(2, name="王教授")
        he, wang = prepare_batch(scope="hits")["drafts"]
        self.assertEqual([he["salutation"], wang["salutation"]], ["尊敬的何老师：", "尊敬的王教授："])
        self.assertFalse(he["issues"] or wang["issues"])
        typo = "何老师老师您好！"
        bad = run("mail.update", {"id": he["id"], "salutation": typo, "body": typo + "请教您一个问题"})
        self.assertIn("称谓", str(bad["issues"]))

    def test_english_greeting_accepts_surname_or_matching_full_name(self):
        self.teacher(1, name="John Li")
        [draft] = prepare_batch(scope="hits")["drafts"]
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
        cv = self.cv("1")
        drafts = prepare_batch(scope="hits")["drafts"]
        ids = [d["id"] for d in drafts]
        run("mail.update", {"id": ids[0], "attachments": [cv["id"]]})
        with self.assertRaisesRegex(ValueError, "附件不一致"):
            run("mail.review", {"draft_ids": ids})
        run("mail.update", {"id": ids[0], "attachments": []})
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
        content = {"subject": "咨询参与课题的准备工作", "body": "您好！\n想了解申请本科科研需要哪些准备。\n方萍"}
        cv = self.cv(teacher["id"])
        letter = self.letter(content, [cv["id"]], teacher_id=teacher["id"])
        ref = finalize(run("mail.template", {"letter": letter}))
        draft, = run("mail.prepare", {"teacher_ids": [teacher["id"]], **ref})["drafts"]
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
        self.assertEqual("尊敬的陈依老师：\n\n" + content["body"], message.get_body().get_content().replace("\r\n", "\n").rstrip())
        part, = message.iter_attachments()
        self.assertEqual(Path(cv["path"]).read_bytes(), part.get_payload(decode=True))
        self.assertEqual(1, run("mail.export", selection)["exported"])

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

    def test_t11_confirm_only_eligible_reviewed_subset_of_80_once(self):
        import hashlib
        self.enable_mailbox()
        for i in range(78):
            self.teacher(i)
        self.teacher(78, email="")
        self.teacher(79, department="数据系", email="lin0@example.org")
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
        path = Path(cv["path"])
        for i, message in zip([0, *range(5, 78)], messages, strict=True):
            self.assertEqual(message["to"], f"lin{i}@example.org")
            self.assertEqual(message["subject"], content["subject"])
            self.assertEqual(message["body"], f"尊敬的林{i}老师：\n\n" + content["body"])
            self.assertEqual({path.name: hashlib.sha256(path.read_bytes()).hexdigest()}, message["files"])
        self.assertEqual(74, sum(d["status"] == "sent" for d in run("state", {})["drafts"]))

    def test_one_attachment_choice_per_send_and_no_implicit_reuse(self):
        import hashlib
        from email import policy
        from email.parser import BytesParser
        from pypdf import PdfWriter

        self.enable_mailbox()
        for i in range(4):
            self.teacher(i)
        cv = self.cv(None)
        materials = [cv]
        for kind, name in (("transcript", "成绩单.pdf"), ("other", "研究摘要.pdf")):
            path = self.folder / name
            pdf = PdfWriter()
            pdf.add_blank_page(width=595, height=842)
            pdf.write(path)
            materials.append(run("materials.register", {"kind": kind, "path": str(path)}))
        files = [m["id"] for m in materials]
        first = prepare_batch(teacher_ids=["0", "1"], attachments=[cv["id"]])["drafts"]
        second = prepare_batch(teacher_ids=["2", "3"])["drafts"]
        self.assertEqual([d["attachments"] for d in second], [[], []])
        batch = {"draft_ids": [d["id"] for d in second]}
        stale = run("mail.review", batch)
        with self.assertRaisesRegex(ValueError, "通用附件"):
            run("mail.attachments", dict(batch, attachments=[self.cv("2")["id"]]))
        with self.assertRaisesRegex(ValueError, "通用附件"):
            prepare_batch(scope="hits", attachments=[self.cv("2")["id"]])
        with self.assertRaises(ValueError):
            run("mail.attachments", dict(batch, attachments=[cv["id"], "missing"]))
        self.assertEqual(run("state", {})["drafts"], first + second)
        replaced = run("mail.attachments", dict(batch, attachments=files + files))["drafts"]
        self.assertEqual([d["attachments"] for d in replaced], [files, files])
        with self.assertRaisesRegex(ValueError, "重新审核"):
            run("mail.send", {"review_id": stale["review_id"], "confirm": True})
        with self.assertRaisesRegex(ValueError, "附件不一致"):
            run("mail.export", {"draft_ids": [first[0]["id"], second[0]["id"]]})
        expected = {Path(m["path"]).name: Path(m["path"]).read_bytes() for m in materials}
        for draft in run("mail.export", batch)["drafts"]:
            message = BytesParser(policy=policy.default).parsebytes(Path(draft["export_path"]).read_bytes())
            self.assertEqual({a.get_filename(): a.get_payload(decode=True) for a in message.iter_attachments()}, expected)
        self.assertFalse(self.mailbox.exists())
        for drafts in (first, second):
            review = run("mail.review", {"draft_ids": [d["id"] for d in drafts]})
            result = run("mail.send", {"review_id": review["review_id"], "confirm": True})
            self.assertEqual(result["sent"], 2)
        sent = self.delivered()
        self.assertEqual(len(sent), 4)
        for i, message in enumerate(sent):
            self.assertEqual(message["files"], {k: hashlib.sha256(v).hexdigest() for k, v in expected.items()
                                                 if i >= 2 or k == Path(cv["path"]).name})
        with self.assertRaisesRegex(ValueError, "已提交"):
            run("mail.attachments", dict(batch, attachments=[]))

    def test_t12_retry_only_confirmed_failures_after_fresh_review(self):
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

    def test_stopped_service_exports_unsent_without_claiming_delivery(self):
        os.environ["FAA_MAIL_MCP"] = json.dumps({
            "command": sys.executable, "args": ["-c", "raise SystemExit(1)"], "account_name": "controlled",
        })
        self.teacher(1)
        draft, = prepare_batch(scope="hits")["drafts"]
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

    def test_unconfigured_account_falls_back_before_calling_send_email(self):
        self.enable_mailbox()
        config = json.loads(os.environ["FAA_MAIL_MCP"])
        os.environ["FAA_MAIL_MCP"] = json.dumps({**config, "account_name": "not-configured"})
        self.teacher(1)
        draft, = prepare_batch(scope="hits")["drafts"]
        review = run("mail.review", {"draft_ids": [draft["id"]]})
        result = run("mail.send", {"review_id": review["review_id"], "confirm": True})
        self.assertEqual((1, 0), (result["exported"], result["uncertain"]))
        self.assertFalse(self.mailbox.exists())

    def test_manually_supplied_english_teacher_and_registered_cv_are_reviewable(self):
        professor = run("discovery.add", {"name": "Alex Li", "email": "alex@example.org"})
        cv = self.cv(professor["id"])
        draft, = prepare_batch(teacher_ids=[professor["id"]], attachments=[cv["id"]])["drafts"]
        self.assertEqual([], draft["issues"])
        self.assertEqual([draft["id"]], run("mail.review", {"draft_ids": [draft["id"]]})["eligible"])
        edited = run("mail.update", {"id": draft["id"], "salutation": "Dear Professor Li,",
                                     "body": "Dear Professor Li,\nMay I ask about your group?"})
        self.assertEqual([], edited["issues"])

    def test_second_failed_attempt_also_expires_other_windows_confirmation(self):
        self.enable_mailbox()
        self.teacher(1, email="fail@example.org")
        draft, = prepare_batch(scope="hits")["drafts"]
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
