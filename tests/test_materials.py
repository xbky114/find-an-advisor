"""Protect student facts and private files when preparing materials."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from advisor.core import run
from advisor.upstreams import SOURCES


class Materials(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, FAA_DB=str(self.folder / "test.db")))
        run("profile.update", {
            "name": "方萍", "school": "南城大学", "major": "自动化", "grade": "大二",
            "projects": [{"name": "小车", "contribution": "复核了轨迹", "notes": "内部笔记"}],
            "preferences": ["不想打卡"], "inferred": "考虑留校", "goals": "联系周老师",
        })

    def test_project_review_precedes_all_writers_and_does_not_start_a_task(self):
        teacher = run("discovery.add", {"name": "何真", "email": "he@example.org"})
        profile = run("profile.update", {"projects": [{"name": "旧简历", "confirmed": False}]})
        with patch("advisor.upstreams.skill") as launch:
            for request in ({"kind": "cv"}, {"kind": "letter", "teacher_id": teacher["id"]}, {"kind": "ppt"}):
                with self.subTest(kind=request["kind"]):
                    review = run("materials.create", request)
                    self.assertEqual(review["status"], "awaiting_project_confirmation")
                    self.assertEqual(review["pending_projects"][0]["name"], "旧简历")
                    self.assertEqual(review["profile_updated_at"], profile["updated_at"])
                    for field in ("entry", "template", "workspace", "student", "task_id"):
                        self.assertNotIn(field, review)
            launch.assert_not_called()
        self.assertFalse((self.folder / "materials").exists())
        self.assertEqual(run("context", {})["profile"], profile)
        self.assertEqual(run("materials.consult", {"kind": "cv"})["status"], "discussion")

    def test_letter_can_finish_after_skipping_without_inheriting_the_decision(self):
        profile = run("profile.update", {"projects": [{"name": "存疑的项目", "confirmed": False}]})
        request = {"kind": "letter"}
        review = run("materials.create", request)
        task = run("materials.create", dict(request, skip_pending_projects=True,
                                           expected_updated_at=review["profile_updated_at"]))
        self.assertIn("跳过 1 段待确认经历", task["notice"])
        self.assertNotIn("存疑的项目", str(task))
        record = run("materials.create", {"task_id": task["task_id"], "result": {
            "subject": "科研咨询", "body": "您好！我想了解课题组。"
        }})
        self.assertEqual(record["kind"], "letter")
        self.assertEqual(run("context", {})["profile"], profile)
        self.assertEqual(run("materials.create", request), review)

    def test_shared_letter_excludes_recipient_details_and_creates_no_outgoing_mail(self):
        from contextlib import closing
        from advisor.core import connect, put_record

        with closing(connect()) as db, db:
            put_record(db, "teachers", {"id": "t", "name": "林望", "research": "轨迹评估",
                                         "notes": "组内消息", "email": "lin@example.org"})
            put_record(db, "teachers", {"id": "other", "name": "王青", "research": "医学影像"})
        self.assertNotIn("letter", SOURCES)
        self.enterContext(patch("advisor.upstreams.skill", side_effect=AssertionError("unexpected upstream")))
        info = run("materials.skill", {"kind": "letter"})
        self.assertEqual(Path(info["template"]), Path(__file__).resolve().parents[1] / "references/email-template.md")
        request = "用项目里的复核经验。\n只咨询本科科研，不问名额。"
        brief = run("materials.create", {"kind": "letter", "requirements": request})
        self.assertEqual(brief["template"], info["template"])
        self.assertEqual(brief["language"], "zh")
        self.assertEqual(brief["requirements"], request)
        self.assertEqual(brief["student"], {
            "name": "方萍", "school": "南城大学", "major": "自动化", "grade": "大二",
            "projects": [{"name": "小车", "contribution": "复核了轨迹"}],
        })
        for key in ("entry", "root", "memory", "notice", "teacher_id", "teacher"):
            self.assertNotIn(key, brief)
        for private in ("王青", "林望", "轨迹评估", "不想打卡", "内部笔记", "组内消息", "联系周老师"):
            self.assertNotIn(private, str(brief))
        body = "您好！\n我在小车项目中复核过轨迹，想了解能否参与组里的科研工作。\n方萍"
        record = run("materials.create", {"task_id": brief["task_id"], "result": {
            "subject": "咨询参与科研的机会", "body": body,
        }})
        self.assertNotIn("teacher_id", record)
        self.assertEqual(record["writer"], "find-an-advisor")
        self.assertEqual(record["body"], body)
        self.assertEqual(Path(record["path"]).read_text(encoding="utf-8"), record["subject"] + "\n\n" + body)
        self.assertEqual(run("state", {})["drafts"], [])

    def test_register_validates_document_contents_and_kind_before_exposing_a_copy(self):
        from pypdf import PdfWriter
        from pptx import Presentation

        fake = self.folder / "cover.pdf"
        fake.write_bytes(b"%PDF-1.5\nprivate notes\n%%EOF")
        bad_doc = self.folder / "cover.docx"
        bad_doc.write_bytes(b"private notes")
        deck = Presentation()
        deck.slides.add_slide(deck.slide_layouts[0])
        ppt = self.folder / "talk.pptx"
        deck.save(ppt)
        for kind, path in [("cv", fake), ("cv", bad_doc), ("cv", ppt), ("ppt", bad_doc),
                           ("letter", ppt), ("cv", self.folder / "test.db")]:
            with self.subTest(path=path.name, kind=kind), self.assertRaises(ValueError):
                run("materials.register", {"kind": kind, "path": str(path)})
        self.assertEqual(run("state", {})["materials"], [])
        pdf = self.folder / "talk.pdf"
        writer = PdfWriter()
        writer.add_blank_page(width=595, height=842)
        writer.write(pdf)
        for kind, path in [("cv", pdf), ("ppt", pdf), ("ppt", ppt)]:
            record = run("materials.register", {"kind": kind, "path": str(path)})
            self.assertEqual(Path(record["path"]).read_bytes(), path.read_bytes())
            self.assertNotIn("teacher_id", record)
