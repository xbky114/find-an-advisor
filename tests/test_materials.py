"""T10. Exercise the same actions used by the agent and reopen delivered files."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from advisor.core import run
from advisor.upstreams import SOURCES, skill


def build_cv(brief, name, heading, entry, evidence):
    """Simulate the agent's authoring step and run both real cv-skill builds."""
    workspace = Path(brief["workspace"])
    work = workspace / "work"
    output = workspace / "output"
    template = Path(brief["template"]).read_text(encoding="utf-8")
    preamble = template.split(r"\begin{document}")[0]
    (work / "extracted.md").write_text(evidence, encoding="utf-8")
    (work / "requirements-summary.md").write_text(
        f"{brief['requirements']}\n{brief['template']}\n{brief['root']}", encoding="utf-8")
    (work / "claim-source-map.md").write_text(
        "| Claim | Source artifact | Source locator | Raw wording or user confirmation | State | Final handling |\n"
        "|---|---|---|---|---|---|\n"
        f"| {name} | test confirmation | display name | {name} | resolved | use |\n"
        f"| {entry} | input/student.json | student | {evidence} | resolved | use |\n", encoding="utf-8")
    (work / "resume.tex").write_text(preamble + rf"""\begin{{document}}
\resumeName{{{name}}}
\resumeSection{{{heading}}}
{entry}
\end{{document}}
""", encoding="utf-8")
    for directory in (work, output):
        if directory == output:
            shutil.copytree(work / "common", output / "common")
            shutil.copyfile(work / "resume.tex", output / "resume.tex")
        proc = subprocess.run(["xelatex", "-no-shell-escape", "-interaction=nonstopmode",
                               "-halt-on-error", "resume.tex"], cwd=directory,
                              capture_output=True, timeout=90)
        if proc.returncode:
            raise AssertionError((proc.stdout + proc.stderr).decode("utf-8", "replace")[-1500:])
    (work / "review.md").write_text("核对了姓名、项目和排版。", encoding="utf-8")


def deliver(brief):
    return run("materials.create", {"task_id": brief["task_id"], "result": {"reviewed": True}})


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
        self.assertIn("Li-Baichuan-James/cv-skill", brief["notice"])
        self.assertRegex(brief["notice"], r"GitHub.*\d+.*\d{4}-\d\d-\d\d")
        self.assertEqual(brief["format"], "pdf")
        root = Path(brief["root"])
        self.assertEqual(brief["CV_SKILL_ROOT"], str(root))
        self.assertEqual(Path(brief["entry"]), root / "skills/resume-crafter/SKILL.md")
        self.assertEqual(Path(brief["template"]), root / "templates/zh/standard/resume.tex")
        profile = Path(brief["workspace"]) / "input/student.json"
        self.assertEqual(json.loads(profile.read_text(encoding="utf-8")), brief["student"])
        self.assertEqual(brief["student"]["projects"], [{"name": "小车", "contribution": "复核了轨迹"}])
        for private in ["不想打卡", "内部笔记", "考虑留校", "周老师"]:
            self.assertNotIn(private, str(brief))

    def test_offline_cv_install_and_caches_are_bound_to_the_right_repository(self):
        with patch.dict(os.environ, FAA_SKILLS=str(self.folder)):
            (self.folder / "cv.json").write_text('{"stars": 123456, "verified": "2026-01-01"}')
            info = skill("cv")
            self.assertNotIn("123456", info["notice"])
            self.assertIn("resume-crafter", Path(info["entry"]).read_text(encoding="utf-8"))
            for path in SOURCES["cv"]["required"]:
                self.assertTrue((Path(info["root"]) / path).is_file())
            (Path(info["root"]) / "templates/common/resume.cls").unlink()
            with self.assertRaisesRegex(ValueError, "resume.cls"):
                skill("cv")
            with self.assertRaisesRegex(ValueError, "未知"):
                skill("pdf")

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

    def test_skip_is_explicit_versioned_and_never_changes_project_status(self):
        projects = [
            {"name": "简历明示", "source": "我的简历"},
            {"name": "待核实项目", "confirmed": False, "confirmation_reason": "核对分工"},
            {"name": "推断项目", "inferred": True},
            {"name": "已确认项目", "confirmed": True},
        ]
        run("profile.update", {"projects": projects})
        review = run("materials.create", {"kind": "cv"})
        self.assertEqual([p["index"] for p in review["pending_projects"]], [1, 2])
        self.assertEqual(review["pending_projects"][0]["reason"], "核对分工")
        skip = {"kind": "cv", "skip_pending_projects": True}
        self.assertEqual(run("materials.create", skip), review)
        skip["expected_updated_at"] = review["profile_updated_at"]
        brief = run("materials.create", skip)
        self.assertIn("跳过 2 段待确认经历", brief["notice"])
        self.assertEqual(brief["student"]["projects"], [{"name": "简历明示"}, {"name": "已确认项目"}])
        for private in ("待核实项目", "推断项目", "核对分工"):
            self.assertNotIn(private, str(brief))
        self.assertEqual(run("context", {})["profile"]["projects"], projects)
        self.assertEqual(run("materials.create", {"kind": "cv"}), review)
        projects[1]["confirmed"] = True
        run("profile.update", {"projects": projects})
        with self.assertRaisesRegex(ValueError, "画像"):
            deliver(brief)
        remaining = run("materials.create", skip)
        self.assertEqual(remaining["status"], "awaiting_project_confirmation")
        self.assertEqual([p["index"] for p in remaining["pending_projects"]], [2])
        revised = run("materials.create", dict(skip, expected_updated_at=remaining["profile_updated_at"]))
        self.assertIn("跳过 1 段待确认经历", revised["notice"])
        self.assertIn({"name": "待核实项目"}, revised["student"]["projects"])
        self.assertNotIn("核对分工", str(revised))
        projects[2] = {"name": "核对后的项目", "confirmed": True}
        run("profile.update", {"projects": projects})
        complete = run("materials.create", {"kind": "cv"})
        self.assertEqual(complete["status"], "awaiting_content")
        self.assertEqual(len(complete["student"]["projects"]), 4)
        self.assertNotIn("skipped_projects_at", complete)

    def test_new_pending_project_during_writing_requires_review_before_delivery(self):
        brief = run("materials.create", {"kind": "cv"})
        projects = run("context", {})["profile"]["projects"]
        run("profile.update", {"projects": projects + [{"name": "新增", "confirmed": False}]})
        with self.assertRaisesRegex(ValueError, "画像"):
            deliver(brief)
        self.assertEqual(run("materials.create", {"kind": "cv"})["status"], "awaiting_project_confirmation")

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

    def test_project_details_reach_the_writer_and_corrections_expire_the_task(self):
        facts = {"name": "小车", "type": "科研", "period": "大一", "difficulty": "漂移", "solution": "校准"}
        run("profile.update", {"projects": [dict(facts, reflection="喜欢", notes="私密", source="旧简历")]})
        task = run("materials.create", {"kind": "cv"})
        self.assertEqual(task["student"]["projects"], [facts])
        run("profile.update", {"projects": [dict(facts, solution="重采数据")]})
        with self.assertRaisesRegex(ValueError, "画像"):
            deliver(task)
        self.assertFalse(run("state", {})["materials"])

    def test_chinese_cv_uses_current_contribution_and_survives_reopen(self):
        from pypdf import PdfReader

        brief = run("materials.create", {"kind": "cv", "requirements": "中文，保留原始数据"})
        self.assertEqual(run("state", {})["materials"], [])
        build_cv(brief, "方萍", "项目经历", "小车，复核了轨迹", "小车，复核了轨迹")
        record = deliver(brief)
        self.assertEqual(run("state", {})["materials"], [record])
        output = Path(brief["workspace"]) / "output"
        self.assertEqual(Path(record["path"]), output / "resume.pdf")
        (Path(brief["workspace"]) / "work/resume.pdf").write_bytes(b"post-review edit")
        content = PdfReader(record["path"]).pages[0].extract_text()
        self.assertIn("方萍", content)
        self.assertIn("项目经历", content)
        self.assertIn("小车，复核了轨迹", content)
        self.assertNotIn("原始数据", content)
        self.assertNotIn("Last updated", content)
        self.assertEqual(Path(record["class_path"]).read_bytes(), (output / "common/resume.cls").read_bytes())
        self.assertEqual(Path(record["tex_path"]).read_bytes(), (output / "resume.tex").read_bytes())
        with self.assertRaisesRegex(ValueError, "未找到"):
            deliver(brief)

    def test_ppt_handoff_keeps_verbatim_instructions_and_exports_editable_deck(self):
        from pptx import Presentation

        request = "直接从 SVG 快速生成一页静态 PPT，白底。\n标题原样用「轨迹复核」，不要演讲稿。  "
        brief = run("materials.create", {"kind": "ppt", "project_name": "轨迹复核", "quick": True,
                                         "requirements": request, "sources": ["项目说明.md"]})
        self.assertEqual(Path(brief["workspace"]).parent, self.folder.resolve() / "PPT")
        self.assertRegex(Path(brief["workspace"]).name, r"^轨迹复核_\d{8}$")
        self.assertEqual(brief["requirements"], request)
        self.assertEqual(brief["sources"], ["项目说明.md"])
        self.assertEqual(brief["student"]["projects"][0]["contribution"], "复核了轨迹")
        self.assertIn("hugohe3/ppt-master", brief["notice"])
        slide = """<svg xmlns="http://www.w3.org/2000/svg" lang="zh-CN" data-pptx-page-role="cover" width="1280" height="720" viewBox="0 0 1280 720">
        <rect x="0" y="0" width="1280" height="720" fill="#FFFFFF"/>
        <text x="90" y="185" font-family="Microsoft YaHei" font-size="54" fill="#132544">轨迹复核</text>
        </svg>"""
        record = run("materials.create", {"task_id": brief["task_id"], "result": {"slides": [slide]}})
        self.assertEqual(Path(record["path"]).parent, Path(brief["workspace"]) / "exports")
        deck = Presentation(record["path"])
        self.assertEqual(len(deck.slides), 1)
        self.assertIn("轨迹复核", [s.text for s in deck.slides[0].shapes if s.has_text_frame])

    def test_english_pdf_reopens_with_verified_english_spelling(self):
        from email import policy
        from email.parser import BytesParser
        from pypdf import PdfReader

        teacher = run("discovery.add", {"name": "何真", "email": "he@example.org"})
        brief = run("materials.create", {
            "kind": "cv", "language": "en", "format": "pdf",
            "teacher_id": teacher["id"],
            "requirements": "单页英文 PDF，姓名使用 Ping Fang",
        })
        self.assertEqual(Path(brief["template"]), Path(brief["root"]) / "templates/research/ats/resume.tex")
        self.assertEqual(brief["notice"], skill("cv")["notice"])
        build_cv(brief, "Ping Fang", "Projects", "Checked rover trajectories.", "小车，复核了轨迹")
        record = deliver(brief)
        pdf = PdfReader(record["path"])
        self.assertEqual(len(pdf.pages), 1)
        text = pdf.pages[0].extract_text()
        self.assertIn("Ping Fang", text)
        self.assertIn("Checked rover trajectories.", text)
        self.assertEqual(record["teacher_id"], teacher["id"])
        template = run("mail.template", {"subject": "Research inquiry", "body": "Please see my CV.",
                                         "attachments": [record["id"]]})
        ref = {"template_id": template["id"], "revision": template["revision"]}
        run("mail.finalize", {**ref, "confirm": True})
        draft, = run("mail.prepare", {"teacher_ids": [teacher["id"]], **ref})["drafts"]
        run("mail.export", {"draft_ids": [draft["id"]]})
        eml = Path(run("state", {})["drafts"][0]["export_path"])
        message = BytesParser(policy=policy.default).parsebytes(eml.read_bytes())
        attachment, = message.iter_attachments()
        self.assertEqual(attachment.get_filename(), "resume.pdf")
        self.assertEqual(attachment.get_payload(decode=True), Path(record["path"]).read_bytes())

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

    def test_letter_only_passes_chosen_filenames_and_never_writes_to_the_template(self):
        from pypdf import PdfWriter

        template = Path(run("materials.skill", {"kind": "letter"})["template"])
        original = template.read_bytes()
        request = {"kind": "letter"}
        source = self.folder / "成绩单.pdf"
        writer = PdfWriter()
        writer.add_blank_page(width=595, height=842)
        writer.write(source)
        saved = run("materials.register", {"kind": "transcript", "path": str(source)})
        en = run("materials.create", dict(request, language="en", attachments=[saved["id"]]))
        self.assertEqual(en["attachments"], [{"kind": "transcript", "name": "成绩单.pdf"}])
        self.assertNotIn(saved["path"], str(en))
        self.assertEqual(en["language"], "en")
        self.assertNotIn(saved["id"], str(en))
        both = run("materials.create", dict(request, language="bilingual"))
        self.assertEqual(both["attachments"], [])
        self.assertNotEqual(en["workspace"], both["workspace"])
        self.assertEqual(both["language"], "bilingual")
        self.assertEqual(template.read_bytes(), original)
        with self.assertRaisesRegex(ValueError, "语言"):
            run("materials.create", dict(request, language="en\ninvalid"))

    def test_letter_uses_current_project_context_and_checks_template_before_delivery(self):
        facts = {"name": "地方志整理", "institution": "市图书馆", "lab": "古籍部",
                 "advisor": "郭老师", "research": "地方史", "contribution": "核对地名"}
        run("profile.update", {"projects": [dict(facts, notes="不对外的备注")]})
        request = {"kind": "letter"}
        template = self.folder / "sample.md"
        self.enterContext(patch("advisor.materials.LETTER_TEMPLATE", template))
        with self.assertRaisesRegex(ValueError, "模板"):
            run("materials.create", request)
        template.write_text("# 简述经历\n示例署名", encoding="utf-8")
        brief = run("materials.create", request)
        self.assertEqual(brief["student"]["projects"], [facts])
        self.assertNotIn("示例署名", str(brief))
        text = {"subject": "地方史研究咨询", "body": "您好！我希望参与地方史研究。"}
        for change in ({"subject": "标题\n下一行"}, {"salutation": "陈老师您好"},
                       {"body": "尊敬的杨老师：\n您好！"}, {"body": "林老师您好！"},
                       {"body": text["body"] + "\n  ## 简述经历"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                run("materials.create", {"task_id": brief["task_id"], "result": dict(text, **change)})
        template.write_text("# 说明来意", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "模板"):
            run("materials.create", {"task_id": brief["task_id"], "result": text})
        self.assertEqual(run("state", {})["materials"], [])

    def test_cv_rejects_unsubstantiated_project_metrics_before_delivery(self):
        brief = run("materials.create", {"kind": "cv", "requirements": "如实说明改进幅度"})
        build_cv(brief, "方萍", "项目经历", r"复核轨迹后，精度提高了 95\%。", "复核了轨迹")
        with self.assertRaisesRegex(ValueError, "数字"):
            deliver(brief)
        self.assertEqual(run("state", {})["materials"], [])

    def test_cv_requires_a_reviewed_self_contained_build(self):
        brief = run("materials.create", {"kind": "cv", "language": "en"})
        with self.assertRaisesRegex(ValueError, "extracted"):
            deliver(brief)
        build_cv(brief, "Ping Fang", "Education", "Automation", "自动化")
        work = Path(brief["workspace"]) / "work"
        claims = work / "claim-source-map.md"
        original = claims.read_text(encoding="utf-8")
        claims.write_text(original.replace("resolved", "missing-blocking"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "待确认"):
            deliver(brief)
        claims.write_text(original, encoding="utf-8")
        (work / "resume.tex").write_text("changed")
        with self.assertRaisesRegex(ValueError, "重新打包"):
            deliver(brief)
        self.assertEqual(run("state", {})["materials"], [])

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
