"""User-facing paths and mail records with a real, isolated current directory."""
import csv
from contextlib import chdir
from datetime import date
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from advisor.core import run


class Workspace(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, FAA_DB="", FAA_MAIL_MCP=""))
        self.enterContext(chdir(self.root))
        self.today = date.today().strftime("%Y%m%d")
        self.mail = self.root / "email_drafts" / self.today

    def test_cwd_is_the_workspace_and_workflows_resume_without_renaming(self):
        run("profile.update", {"name": "林舟"})
        self.assertTrue((self.root / "advisor.sqlite3").is_file())
        for i in ("", "_2"):
            cv = run("materials.create", {"kind": "cv", "project_name": "光学/简历"})
            workspace = self.root / "CV" / f"光学 简历{i}_{self.today}"
            self.assertEqual(Path(cv["workspace"]), workspace)
            self.assertEqual({p.name for p in workspace.iterdir()}, {"input", "work", "output"})
        exp = run("experience.update", {"direction": "光学", "project_name": "衍射实验"})
        folder = self.root / "experience" / f"衍射实验_{self.today}"
        self.assertEqual(Path(exp["workspace"]), folder)
        self.assertTrue(folder.is_dir())
        updated = run("experience.update", {"id": exp["id"], "workspace": "../override", "status": "completed"})
        self.assertEqual(updated["workspace"], str(folder))
        self.assertFalse((self.root / "materials").exists())
        self.assertFalse((self.root / ".find-an-advisor").exists())
        other = self.root / "另一个工作区"
        other.mkdir()
        with chdir(other):
            self.assertFalse(run("context", {})["profile"])

    def test_ledger_tracks_only_manual_sends_and_keeps_unrelated_batches_separate(self):
        teachers = [run("discovery.add", {"name": name, "department": "光学系", "email": f"person{i}@example.org"})
                    for i, name in enumerate(["李平", "李平", "林舟"])]
        msg = {"subject": "研究咨询", "body": "您好！\n\n科研咨询。"}
        initial = run("mail.template", msg)
        self.assertEqual({p.name for p in self.mail.iterdir()}, {"模板.txt", "附件", "记录表.csv"})
        reference = {"template_id": initial["id"], "revision": initial["revision"]}
        txt = self.mail / "模板.txt"
        txt.write_text("改过的主题\n\n您好！\n\n改过的正文。", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "本地模板"):
            run("mail.finalize", dict(reference, confirm=True))
        edited = run("mail.template", dict(reference, from_file=True))
        reference["revision"] = edited["revision"]
        run("mail.finalize", dict(reference, confirm=True))
        batch = run("mail.prepare", dict(reference, teacher_ids=[t["id"] for t in teachers]))
        ids = [d["id"] for d in batch["drafts"]]
        result = run("mail.export", {"draft_ids": ids})
        self.assertEqual(result["exported"], 3)
        self.assertEqual(len(list((self.mail / "导出").glob("*.eml"))), 3)
        self.assertTrue(all(d["subject"] == "改过的主题" for d in result["drafts"]))
        self.assertFalse((self.root / "outbox").exists())
        log = self.mail / "记录表.csv"
        self.assertEqual(log.read_text(encoding="utf-8-sig").splitlines(), ["姓名,院系,邮箱"])
        for i in [0, 2]:
            run("contact.update", {"draft_id": ids[i]})
        with log.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream))
        self.assertEqual(rows[1:], [["李平", "光学系", "person0@example.org"], ["林舟", "光学系", "person2@example.org"]])
        run("mail.template", msg)
        self.assertTrue(self.mail.with_name(self.today + "_2").is_dir())
        run("mail.sync", {})
        self.assertEqual(len(log.read_text(encoding="utf-8-sig").splitlines()), 3)

    def test_html_escapes_untrusted_text_and_only_exports_the_requested_scope(self):
        run("discovery.add", {"name": "<script>test()</script>", "school": "甲校", "department": "物理系"})
        run("discovery.add", {"name": "乙校老师", "school": "乙校"})
        result = run("discovery.report", {"title": "../../甲校", "units": [{"school": "甲校"}]})
        page = Path(result["path"])
        self.assertEqual(page.parent, self.root / "advisors_info")
        text = page.read_text(encoding="utf-8")
        self.assertIn("&lt;script&gt;", text)
        self.assertNotIn("<script>test()", text)
        self.assertNotIn("乙校老师", text)
        self.assertEqual(result["total"], 1)
