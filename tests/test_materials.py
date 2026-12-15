"""T10. Exercise the same actions used by the agent and reopen delivered files."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from advisor.core import run


class Materials(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, FAA_DB=str(self.folder / "test.db")))
        run("profile.update", {
            "name": "方萍", "school": "南城大学", "major": "自动化", "grade": "大二",
            "projects": [{"name": "小车", "contribution": "复核了轨迹", "notes": "内部笔记"}],
            "preferences": ["不想打卡"], "inferred": "考虑留校", "goals": "联系周老师",
        })

    def test_cv_discussion_then_explicit_creation(self):
        self.assertEqual(run("materials.consult", {"kind": "cv"})["status"], "discussion")
        self.assertEqual(run("state", {})["materials"], [])
        brief = run("materials.create", {"kind": "cv", "requirements": "一页中文，突出我的贡献"})
        self.assertIn("baoyan-resume-writing", brief["notice"])
        self.assertRegex(brief["notice"], r"GitHub.*\d+.*\d{4}-\d\d-\d\d")
        self.assertTrue(Path(brief["entry"]).is_file())
        self.assertEqual(brief["student"]["projects"], [{"name": "小车", "contribution": "复核了轨迹"}])
        for private in ["不想打卡", "内部笔记", "考虑留校", "周老师"]:
            self.assertNotIn(private, str(brief))

    def test_chinese_cv_uses_current_contribution_and_survives_reopen(self):
        from docx import Document

        brief = run("materials.create", {"kind": "cv", "requirements": "中文，保留原始数据"})
        self.assertEqual(run("state", {})["materials"], [])
        record = run("materials.create", {"task_id": brief["task_id"],
                     "result": {"sections": {"项目经历": ["小车，复核了轨迹"]}}})
        self.assertEqual(run("state", {})["materials"], [record])
        doc = Document(record["path"])
        content = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("方萍", content)
        self.assertIn("项目经历\n小车，复核了轨迹", content)
        self.assertNotIn("原始数据", content)

    def test_ppt_handoff_keeps_verbatim_instructions_and_exports_editable_deck(self):
        from pptx import Presentation

        request = "直接从 SVG 快速生成一页静态 PPT，白底。\n标题原样用「轨迹复核」，不要演讲稿。  "
        brief = run("materials.create", {"kind": "ppt", "requirements": request, "sources": ["项目说明.md"]})
        self.assertEqual(brief["requirements"], request)
        self.assertEqual(brief["sources"], ["项目说明.md"])
        self.assertEqual(brief["student"]["projects"][0]["contribution"], "复核了轨迹")
        self.assertIn("hugohe3/ppt-master", brief["notice"])
        slide = """<svg xmlns="http://www.w3.org/2000/svg" lang="zh-CN" data-pptx-page-role="cover" width="1280" height="720" viewBox="0 0 1280 720">
        <rect x="0" y="0" width="1280" height="720" fill="#FFFFFF"/>
        <text x="90" y="185" font-family="Microsoft YaHei" font-size="54" fill="#132544">轨迹复核</text>
        </svg>"""
        record = run("materials.create", {"task_id": brief["task_id"], "result": {"slides": [slide]}})
        deck = Presentation(record["path"])
        self.assertEqual(len(deck.slides), 1)
        self.assertIn("轨迹复核", [s.text for s in deck.slides[0].shapes if s.has_text_frame])

    def test_english_pdf_reopens_with_verified_english_spelling(self):
        from pypdf import PdfReader

        brief = run("materials.create", {
            "kind": "cv", "language": "en", "format": "pdf",
            "requirements": "单页英文 PDF，姓名使用 Ping Fang",
        })
        self.assertIn("rendercv/rendercv", brief["notice"])
        record = run("materials.create", {"task_id": brief["task_id"], "result": {
            "name": "Ping Fang", "sections": {"Projects": ["Checked rover trajectories."]},
        }})
        pdf = PdfReader(record["path"])
        self.assertEqual(len(pdf.pages), 1)
        text = pdf.pages[0].extract_text()
        self.assertIn("Ping Fang", text)
        self.assertIn("Checked rover trajectories.", text)

    def test_letter_uses_one_teacher_only_and_creates_no_outgoing_mail(self):
        from contextlib import closing
        from advisor.core import connect, put_record

        with closing(connect()) as db, db:
            put_record(db, "teachers", {"id": "t", "name": "林望", "research": "轨迹评估",
                                         "notes": "组内消息", "email": "lin@example.org"})
            put_record(db, "teachers", {"id": "other", "name": "王青", "research": "医学影像"})
        brief = run("materials.create", {"kind": "letter", "teacher_id": "t",
                                          "requirements": "用项目里的复核经验"})
        self.assertIn("undergrad-taoci", brief["notice"])
        self.assertEqual(brief["teacher"], {"name": "林望", "research": "轨迹评估"})
        self.assertNotIn("王青", str(brief))
        body = "林老师您好！\n我在小车项目中复核过轨迹，想了解能否来组里学习轨迹评估。\n方萍"
        record = run("materials.create", {"task_id": brief["task_id"], "result": {
            "subject": "咨询轨迹评估研究", "salutation": "林老师您好！", "body": body,
        }})
        self.assertEqual(record["teacher_id"], "t")
        self.assertEqual(record["body"], body)
        self.assertIn(body, Path(record["path"]).read_text(encoding="utf-8"))
        self.assertEqual(run("state", {})["drafts"], [])

    def test_cv_rejects_unsubstantiated_project_metrics_before_delivery(self):
        brief = run("materials.create", {"kind": "cv", "requirements": "如实说明改进幅度"})
        with self.assertRaises(ValueError):
            run("materials.create", {"task_id": brief["task_id"], "result": {
                "sections": {"项目经历": ["复核轨迹后，精度提高了 95%。"]},
            }})
        self.assertEqual(run("state", {})["materials"], [])

    def test_chinese_pdf_does_not_add_unrequested_english_text(self):
        from pypdf import PdfReader

        brief = run("materials.create", {"kind": "cv", "language": "zh", "format": "pdf"})
        record = run("materials.create", {"task_id": brief["task_id"], "result": {
            "sections": {"教育经历": ["南城大学 自动化"]},
        }})
        content = PdfReader(record["path"]).pages[0].extract_text()
        self.assertIn("南城大学", content)
        self.assertNotIn("Last updated", content)
