"""Keep student edits and teacher identity intact across directory updates."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from advisor.core import run


class Discovery(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, FAA_DB=str(Path(directory) / "db"), FAA_MAIL_MCP=""))
        self.url = "https://faculty.example.edu"
        self.unit = dict(school="江大", department="物理学院", url=self.url + "/faculty")
        self.plan = dict(directions=["类脑计算"], units=[self.unit])

    def test_requires_current_teacher_evidence_for_both_claims(self):
        profile = self.url + "/a"
        self.unit["snapshots"] = {
            self.unit["url"]: '<a class="teacher" href="/a">甲</a>',
            profile: "<p>研究方向：脉冲神经网络</p><p>近期工作涉及神经编码</p>",
        }
        run("discovery.import", self.plan)
        [row] = run("state", {})["teachers"]
        decision = dict(id=row["id"], direction="类脑计算", match="hit",
                        quote="神经编码", source=profile, reason="模拟神经系统编码")
        facts = dict(research="脉冲神经网络", research_source=profile, research_quote="脉冲神经网络")
        for fields in ({}, {"research": ""}, {"research": "脉冲神经网络"}, dict(facts, research_quote="虚构"),
                       dict(facts, research_source=self.unit["url"]), dict(facts, research=42),
                       dict(facts, source=self.url + "/other"), dict(facts, quote="虚构")):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                run("discovery.review", {"reviews": [{**decision, **fields}]})
        self.assertEqual(run("discovery.read", {"pending": True})["total"], 1)

    def test_refresh_updates_curated_facts_behind_individual_student_overrides(self):
        profile = self.url + "/a"
        self.unit["snapshots"] = {
            self.unit["url"]: '<a class="teacher" href="/a">陈</a>',
            profile: "<p>研究方向：脉冲神经网络</p><p>old@example.edu</p>",
        }
        run("discovery.import", self.plan)
        [row] = run("state", {})["teachers"]

        def review(subject, reason):
            run("discovery.review", {"reviews": [dict(
                id=row["id"], direction="类脑计算", match="hit", reason=reason,
                quote=subject, source=profile, research=subject, research_quote=subject,
                research_source=profile)]})

        review("脉冲神经网络", "脉冲神经元模型")
        run("discovery.update", dict(id=row["id"], email="student@example.edu", favorite=True, note="待复查"))
        self.unit["snapshots"][profile] = "<p>研究方向：神经形态处理器</p><p>new@example.edu</p>"
        run("discovery.import", dict(self.plan, refresh=True))
        [changed] = run("discovery.read", {"pending": True})["items"]
        self.assertEqual(changed["research"], "")
        self.assertFalse(changed.get("reviews"))
        review("神经形态处理器", "仿神经元硬件")
        [again] = run("state", {})["teachers"]
        self.assertEqual((again["email"], again["research"]), ("student@example.edu", "神经形态处理器"))
        self.assertEqual(again["manual"], {"email": "student@example.edu", "note": "待复查"})
        run("discovery.update", {"id": row["id"], "reset": ["email"]})
        [restored] = run("state", {})["teachers"]
        self.assertEqual((restored["email"], restored["research"]), ("new@example.edu", "神经形态处理器"))
        self.assertEqual(restored["manual"], {"note": "待复查"})
        self.assertTrue(restored["favorite"])

    def test_reassigned_profile_archives_old_person_and_blocks_their_outreach(self):
        profile = self.url + "/a"
        self.unit.update(expected=1, snapshots={
            self.unit["url"]: '<a class="teacher" href="/a">Alex</a>',
            profile: '<a href="/alex">个人主页</a>',
            self.url + "/alex": "研究方向：类脑计算 alex@example.org",
        })
        run("discovery.import", self.plan)
        [alex] = run("discovery.read", {})["items"]
        run("discovery.update", {"id": alex["id"], "favorite": True, "note": "学生备注"})
        run("discovery.review", {"reviews": [{
            "id": alex["id"], "direction": "类脑计算", "match": "hit", "reason": "研究方向",
            "source": self.url + "/alex", "quote": "类脑计算", "homepage": self.url + "/alex",
            "research": "类脑计算", "research_source": self.url + "/alex", "research_quote": "类脑计算",
        }]})
        from docx import Document

        supplied = Path(os.environ["FAA_DB"]).with_name("乔宁.docx")
        doc = Document()
        doc.add_paragraph("乔宁，自动化")
        doc.save(supplied)
        cv = run("materials.register", {"kind": "cv", "teacher_id": alex["id"], "path": str(supplied)})
        def finalize_template():
            item = run("mail.template", {"subject": "咨询科研", "body": "您好！想了解研究方向。",
                                         "attachments": [cv["id"]]})
            ref = {"template_id": item["id"], "revision": item["revision"]}
            run("mail.finalize", {**ref, "confirm": True})
            return ref

        [draft] = run("mail.prepare", {**finalize_template(), "scope": "hits"})["drafts"]
        selection = {"draft_ids": [draft["id"]]}
        approval = run("mail.review", selection)
        self.assertEqual(approval["eligible"], selection["draft_ids"])
        self.unit["snapshots"] = {
            self.unit["url"]: '<a class="teacher" href="/a">Sarah</a>', profile: "研究方向：类脑计算",
        }
        run("discovery.import", dict(self.plan, refresh=True))
        [sarah] = run("discovery.read", {})["items"]
        self.assertNotEqual(sarah["id"], alex["id"])
        self.assertEqual((sarah["name"], sarah["email"]), ("Sarah", ""))
        self.assertFalse(sarah["favorite"] or sarah["manual"] or sarah.get("reviews"))
        self.assertTrue(run("discovery.read", {"id": alex["id"]})["items"][0]["archived"])
        self.assertFalse(run("mail.review", selection)["eligible"])
        with self.assertRaises(ValueError):
            run("mail.send", {"review_id": approval["review_id"], "confirm": True})
        ref = finalize_template()
        with self.assertRaisesRegex(ValueError, "归档"):
            run("mail.prepare", {**ref, "teacher_ids": [alex["id"]]})
        with self.assertRaises(ValueError):
            run("materials.create", {"kind": "letter", "teacher_id": alex["id"]})
        with self.assertRaisesRegex(ValueError, "专属附件"):
            run("mail.prepare", {**ref, "scope": "hits"})
        self.assertEqual([d["teacher_id"] for d in run("state", {})["drafts"]], [alex["id"]])
