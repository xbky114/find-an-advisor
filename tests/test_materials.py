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

    def test_project_details_reach_the_writer_and_corrections_expire_the_task(self):
        facts = {"name": "小车", "type": "科研", "period": "大一", "difficulty": "漂移", "solution": "校准"}
        run("profile.update", {"projects": [dict(facts, reflection="喜欢", notes="私密", source="旧简历")]})
        task = run("materials.create", {"kind": "cv"})
        self.assertEqual(task["student"]["projects"], [facts])
        run("profile.update", {"projects": [dict(facts, solution="重采数据")]})
        with self.assertRaisesRegex(ValueError, "画像"):
            run("materials.create", {"task_id": task["task_id"], "result": {"sections": {"经历": ["小车"]}}})
        self.assertFalse(run("state", {})["materials"])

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

    def test_project_notes_are_split_and_embedded_before_export(self):
        from pptx import Presentation

        brief = run("materials.create", {"kind": "ppt", "requirements": "两页静态，逐页附讲稿"})
        project = Path(brief["workspace"]) / "talk"
        (project / "svg_output").mkdir(parents=True)
        (project / "notes").mkdir()
        for i, title in enumerate(["轨迹检查", "时间对齐"], 1):
            svg = f"""<svg xmlns="http://www.w3.org/2000/svg" lang="zh-CN" data-pptx-page-role="content"
                           width="1280" height="720" viewBox="0 0 1280 720">
            <text x="90" y="170" font-family="Microsoft YaHei" font-size="54" fill="#132544">{title}</text>
            </svg>"""
            (project / "svg_output" / f"{i:02d}_slide.svg").write_text(svg, encoding="utf-8")
        (project / "notes" / "total.md").write_text(
            "# 01_slide\n\n复核原始记录。\n\n---\n\n# 02_slide\n\n对齐共同起点。", encoding="utf-8")
        saved = run("materials.create", {"task_id": brief["task_id"], "result": {
            "project": "talk", "quick": True, "static": True, "notes": True,
        }})
        deck = Presentation(saved["path"])
        self.assertEqual([s.notes_slide.notes_text_frame.text.strip() for s in deck.slides],
                         ["复核原始记录。", "对齐共同起点。"])


    def test_explicit_register_copies_a_supplied_cv_for_the_selected_teacher(self):
        from docx import Document

        source = self.folder / "已核对的简历.docx"
        doc = Document()
        doc.add_paragraph("这是核对过的版本。")
        doc.save(source)
        run("profile.update", {"source": str(source)})
        self.assertEqual(run("state", {})["materials"], [])
        teacher = run("discovery.add", {"name": "何老师", "school": "南城大学", "department": "自动化"})
        saved = run("materials.register", {"kind": "cv", "teacher_id": teacher["id"], "path": str(source)})
        source.write_bytes(b"local changes")
        self.assertTrue(saved["provided"])
        self.assertEqual(saved["teacher_id"], teacher["id"])
        self.assertEqual(Document(saved["path"]).paragraphs[0].text, "这是核对过的版本。")
        self.assertEqual(run("state", {})["materials"], [saved])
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
