"""Browser acceptance tests. Run with Playwright and Edge (or FAA_TEST_BROWSER=chromium)."""

import os
import tempfile
import threading
import unittest
from unittest.mock import patch

from advisor.core import run
from advisor.server import make_server

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "Install Playwright to run browser tests")
class Dashboard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        engine = sync_playwright().start()
        cls.addClassCleanup(engine.stop)
        cls.browser = engine.chromium.launch(channel=os.environ.get("FAA_TEST_BROWSER", "msedge" if os.name == "nt" else None))
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        files = tempfile.TemporaryDirectory()
        self.addCleanup(files.cleanup)
        env = patch.dict(os.environ, FAA_DB=os.path.join(files.name, "student.sqlite"))
        env.start()
        self.addCleanup(env.stop)
        server = make_server(0)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(server.shutdown)
        self.base = f"http://127.0.0.1:{server.server_port}/"
        self.page = self.browser.new_page(viewport={"width": 1366, "height": 900})
        self.addCleanup(self.page.close)
        self.page.set_default_timeout(2500)
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def button(self, name):
        return self.page.get_by_role("button", name=name, exact=True)

    def link(self, name):
        return self.page.get_by_role("link", name=name, exact=True).first

    def fill(self, name, value):
        self.page.get_by_label(name, exact=True).fill(value)

    def save(self):
        self.button("保存").click()
        expect(self.page.get_by_role("dialog")).to_have_count(0, timeout=2500)

    def test_grade_correction_survives_reopening_without_other_actions(self):
        run("profile.update", {"name": "小林", "grade": "大二", "source": "旧简历"})
        self.page.goto(self.base)
        self.link("个人档案").click()
        self.button("编辑资料").click()
        self.fill("年级", "大三")
        self.save()
        self.page.reload()
        expect(self.page.get_by_role("main").get_by_text("大三", exact=True)).to_be_visible()
        snapshot = run("state", {})
        self.assertEqual(snapshot["profile"]["source"], "旧简历")
        self.assertFalse(snapshot["teachers"] or snapshot["materials"] or snapshot["drafts"])

    def test_new_student_on_mobile_records_project_and_attendance_exception(self):
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.page.goto(self.base)
        self.link("建立档案").click()
        self.button("编辑资料").click()
        self.fill("姓名", "郁同学")
        self.fill("当前目标", "本科科研")
        self.save()
        self.button("添加经历").click()
        self.fill("经历名称", "芯片课题")
        self.fill("本人贡献", "测试")
        self.save()
        self.button("添加偏好").click()
        self.fill("关注事项", "出勤")
        self.fill("具体条件", "每天坐班不行")
        self.fill("例外", "集中实验可以")
        self.page.get_by_label("我确认这是我的想法").check()
        self.save()
        self.page.reload()
        expect(self.page.get_by_text("集中实验可以")).to_be_visible()
        expect(self.page.get_by_text("芯片课题")).to_be_visible()
        self.assertTrue(self.page.evaluate("document.body.scrollWidth <= innerWidth"))

    def test_record_experience_without_assuming_preferences(self):
        self.page.goto(self.base)
        self.link("研究探索").click()
        self.button("添加兴趣").click()
        self.fill("研究方向", "机器人")
        self.fill("研究路线", "机械臂")
        self.save()
        self.button("记录体验").click()
        self.fill("自己的感受", "标定很费心")
        self.fill("助手代劳", "安装驱动")
        self.fill("暂未体验", "实机操作")
        self.button("添加步骤").click()
        self.fill("我的操作", "更换传感器")
        self.fill("观察到的反馈", "噪声降低")
        self.save()
        self.page.reload()
        expect(self.page.get_by_text("标定很费心")).to_be_visible()
        expect(self.page.get_by_text("噪声降低")).to_be_visible()
        self.assertFalse(run("state", {})["preferences"])

    def test_follow_up_interview_and_compare_sources(self):
        run("preference.update", {"dimension":"出勤", "condition":"周末不上班"})
        self.page.goto(self.base)
        self.link("面试跟进").click()
        self.button("添加联系人").click()
        self.fill("导师姓名", "林老师")
        self.save()
        self.button("录入回信").click()
        self.fill("回信原文", "来面试吧")
        self.page.get_by_label("回复含义").select_option(label="正向回复")
        self.save()
        expect(self.page.get_by_text("跟进中", exact=True)).to_be_visible()
        self.button("编辑安排").click()
        self.fill("面试时间", "2026-12-28T10:00")
        self.fill("下一步", "准备汇报")
        self.save()
        self.button("待了解事项").click()
        expect(self.page.get_by_text("周末不上班")).to_be_visible()
        self.page.keyboard.press("Escape")
        for source, text in (("导师", "每周三天"), ("组员", "实验期间每天")):
            self.button("记录交流").click()
            self.fill("关注事项", "出勤")
            self.fill("来源", source)
            self.fill("交流内容", text)
            if source == "组员":
                self.page.get_by_label("标记为已知冲突").check()
            self.save()
        run("contact.update", {"name":"刘老师"})
        self.link("课题组对比").click()
        self.button("设置对比").click()
        self.fill("比较维度", "出勤\n指导频率")
        self.save()
        self.page.reload()
        table = self.page.get_by_role("table")
        for expected in ("导师", "组员", "每周三天", "实验期间每天", "已知冲突", "指导频率", "未知"):
            expect(table).to_contain_text(expected)

    def test_pending_rows_do_not_display_web_text_as_research(self):
        site = "https://faculty.example.org"
        run("discovery.import", {"directions":["类脑计算"], "units":[{
            "school":"科大", "department":"电子系", "url":site, "expected":1,
            "snapshots":{site:'<a class="teacher" href="/li">李老师</a>',
                         site+"/li":"研究方向：脉冲神经网络 教育经历 入学年份 页脚"},
        }]})
        self.page.goto(self.base + "#faculty")
        table = self.page.get_by_role("table")
        expect(table).to_contain_text("李老师")
        expect(table).not_to_contain_text("入学年份")
        self.button("李老师").click()
        detail = self.page.get_by_role("dialog")
        expect(detail).to_contain_text("类脑计算")
        expect(detail).not_to_contain_text("入学年份")
        self.button("编辑导师").click()
        expect(self.page.get_by_label("研究方向", exact=True)).to_have_value("")
        expect(self.page.get_by_label("判断依据", exact=True)).to_have_value("")

    def test_reviewed_directions_show_separate_decisions_quotes_and_gaps(self):
        site = "https://faculty.example.org"
        profile = site + "/wang"
        quote = "研究神经形态芯片与低功耗存储"
        run("discovery.import", {"directions":["类脑计算", "天文"], "units":[{
            "school":"科大", "department":"电子系", "url":site, "expected":1,
            "snapshots":{site:'<a class="teacher" href="/wang">王老师</a>', profile:f"<p>{quote}</p>"},
        }]})
        teacher, = run("discovery.read", {"pending":True})["items"]
        run("discovery.review", {"reviews":[
            {"id":teacher["id"], "direction":"类脑计算", "match":"hit",
             "research":"神经形态芯片、低功耗存储", "research_source":profile, "research_quote":quote,
             "reason":"芯片模仿神经系统计算", "source":profile, "quote":"神经形态芯片"},
            {"id":teacher["id"], "direction":"天文", "match":"miss",
             "reason":"工作集中在集成电路与存储", "source":profile, "quote":quote},
        ]})
        self.page.goto(self.base + "#faculty")
        table = self.page.get_by_role("table")
        expect(table).to_contain_text("神经形态芯片、低功耗存储")
        self.button("重新匹配").click()
        self.fill("新增方向", "脑机接口")
        self.save()
        run("discovery.review", {"reviews":[
            {"id":teacher["id"], "direction":"脑机接口", "match":"unknown",
             "reason":"未说明能否读取脑信号"},
        ]})
        self.page.reload()
        expect(table).to_contain_text("神经形态芯片、低功耗存储")
        expect(table).to_contain_text("类脑计算")
        expect(table).not_to_contain_text("人工修改")
        self.button("王老师").click()
        detail = self.page.get_by_role("dialog")
        for direction, decision, reason in (
            ("类脑计算", "命中", "芯片模仿神经系统计算"),
            ("天文", "未命中", "工作集中在集成电路与存储"),
            ("脑机接口", "信息不足", "未说明能否读取脑信号"),
        ):
            judgment = detail.get_by_role("article", name=direction, exact=True)
            expect(judgment.get_by_text(decision, exact=True)).to_be_visible()
            expect(judgment).to_contain_text(reason)
            if decision != "信息不足":
                expect(judgment).to_contain_text("神经形态芯片")
                expect(judgment.get_by_role("link")).to_have_attribute("href", profile)

    def test_directory_sources_are_labeled_and_untrusted_links_stay_inert(self):
        listing = "https://school.example.org/faculty"
        run("discovery.add", {"name":"冯老师", "url":listing})
        for index, url in enumerate(("javascript:alert(1)", "https://user:pass@example.org/",
                                     "https://example.org:80000/", "https://host.example.org\\@example.org")):
            run("discovery.add", {"name":f"待查{index}", "homepage":url})
        self.page.goto(self.base + "#faculty")
        self.button("全部 5").click()
        table = self.page.get_by_role("table")
        expect(table.get_by_role("link")).to_have_count(1)
        expect(table.get_by_role("link", name="目录来源")).to_have_attribute("href", listing)
        self.button("冯老师").click()
        detail = self.page.get_by_role("dialog")
        expect(detail).to_contain_text("目录来源")
        expect(detail).not_to_contain_text("院系详情页")
        self.page.keyboard.press("Escape")
        self.button("待查1").click()
        expect(detail.get_by_role("link")).to_have_count(0)

    def test_historical_edits_keep_uncertain_provenance_separate_from_current_summary(self):
        listing = "https://example.org/faculty"
        profile = listing + "/qin"
        run("discovery.import", {"directions":["类脑计算"], "units":[{
            "school":"科大", "department":"电子系", "url":listing, "expected":1,
            "snapshots":{listing:'<a class="teacher" href="/faculty/qin">秦老师</a>',
                         profile:"研究方向：神经形态芯片"},
        }]})
        # Replay the public state of a historical record. Current edits cannot create ambiguous provenance.
        snapshot = run("state", {})
        teacher, = snapshot["teachers"]
        teacher.update(email="old@example.org", legacy_manual={"email":"old@example.org"},
                       research="神经形态芯片", homepage=profile, pending=[],
                       curated={"research":"神经形态芯片", "research_source":profile,
                                "research_quote":"研究方向：神经形态芯片", "homepage":""})
        self.page.route("**/api/state", lambda route: route.fulfill(json=snapshot))
        self.page.goto(self.base + "#faculty")
        row = self.page.get_by_role("row").filter(has_text="秦老师")
        expect(row).to_contain_text("old@example.org")
        expect(row).to_contain_text("来源不明")
        expect(row).not_to_contain_text("人工修改")
        self.button("秦老师").click()
        detail = self.page.get_by_role("dialog")
        expect(detail).to_contain_text("来源不明")
        expect(detail).not_to_contain_text("人工修改")
        expect(detail).to_contain_text("研究方向：神经形态芯片")
        expect(detail.get_by_role("link", name="查看原文")).to_have_attribute("href", profile)

    def test_roster_and_coverage_distinguish_confirmed_homepage_from_profile_fallback(self):
        listing = "https://example.org/people"
        profile_a, profile_b = listing + "/wu", listing + "/yin"
        person = "https://wu.example.net/"
        lab = "https://lab.example.org/"
        quote = "研究神经形态芯片和低功耗存储器"
        run("discovery.import", {"directions":["类脑计算"], "units":[{
            "school":"科大", "department":"电子系", "url":listing, "expected":2,
            "snapshots":{
                listing:'<a class="teacher" href="/people/wu">吴老师</a>'
                        '<a class="teacher" href="/people/yin">尹老师</a>',
                profile_a:f'<p>{quote}</p><a href="{lab}">实验室主页</a><a href="{person}">个人主页</a>',
                profile_b:"<p>研究脉冲神经网络</p>",
                person:"<h1>吴老师 · 科大电子系</h1>", lab:"实验室团队介绍",
            },
        }]})
        ids = {t["name"]:t["id"] for t in run("discovery.read", {"pending":True})["items"]}
        run("discovery.review", {"reviews":[
            {"id":ids["吴老师"], "direction":"类脑计算", "match":"hit",
             "research":"神经形态芯片、低功耗存储", "research_source":profile_a, "research_quote":quote,
             "reason":"用芯片模拟神经系统", "source":profile_a, "quote":"神经形态芯片", "homepage":person},
            {"id":ids["尹老师"], "direction":"类脑计算", "match":"hit",
             "research":"脉冲神经网络", "research_source":profile_b, "research_quote":"研究脉冲神经网络",
             "reason":"以脉冲模拟神经元", "source":profile_b, "quote":"脉冲神经网络"},
        ]})
        self.page.goto(self.base + "#faculty")
        table = self.page.get_by_role("table")
        expect(table.get_by_role("link", name="独立主页")).to_have_attribute("href", person)
        expect(table.get_by_role("link", name="院系详情页")).to_have_attribute("href", profile_b)
        expect(table).to_contain_text("神经形态芯片、低功耗存储")
        self.button("吴老师").click()
        detail = self.page.get_by_role("dialog")
        expect(detail.get_by_role("link", name=profile_a, exact=True).first).to_have_attribute("href", profile_a)
        expect(detail).to_contain_text("访问成功")
        self.page.keyboard.press("Escape")
        self.button("覆盖报告").click()
        expect(detail).to_contain_text("院系详情页成功 2")
        expect(detail).to_contain_text("独立主页已确认 1")

    def test_email_edit_and_favorite_survive_refresh_until_undo_restores_latest_facts(self):
        listing = "https://example.org/people"
        profile = listing + "/hu"

        def refresh(topic, email):
            run("discovery.import", {"directions":["类脑计算"], "refresh":True, "units":[{
                "school":"科大", "department":"电子系", "url":listing, "expected":1,
                "snapshots":{listing:'<a class="teacher" href="/people/hu">胡老师</a>',
                             profile:f"<p>研究{topic}</p><p>邮箱：{email}</p>"},
            }]})
            self.page.goto(self.base + "#faculty")
            self.page.reload()
            table = self.page.get_by_role("table")
            expect(table).to_contain_text("胡老师")
            expect(table).not_to_contain_text("信息不足")
            teacher, = run("discovery.read", {"pending":True})["items"]
            run("discovery.review", {"reviews":[{
                "id":teacher["id"], "direction":"类脑计算", "match":"hit",
                "research":topic, "research_source":profile, "research_quote":"研究" + topic,
                "source":profile, "quote":topic, "reason":"通过神经元模型研究计算",
            }]})
            self.page.reload()
            expect(table.get_by_role("cell", name=topic, exact=True)).to_be_visible()

        refresh("脉冲神经网络", "old@example.org")
        self.button("收藏胡老师").click()
        expect(self.button("收藏胡老师")).to_have_attribute("aria-pressed", "true")
        self.button("胡老师").click()
        self.button("编辑导师").click()
        self.fill("邮箱", "student@example.org")
        self.save()
        refresh("神经形态芯片", "new@example.org")
        table = self.page.get_by_role("table")
        expect(table).to_contain_text("student@example.org")
        self.assertEqual(run("state", {})["teachers"][0]["manual"], {"email":"student@example.org"})
        expect(self.button("收藏胡老师")).to_have_attribute("aria-pressed", "true")
        self.button("胡老师").click()
        self.button("撤销修改").click()
        self.button("恢复最新资料").click()
        expect(table).to_contain_text("new@example.org")
        self.page.reload()
        expect(table).to_contain_text("神经形态芯片")
        expect(table).not_to_contain_text("人工修改")
        expect(self.button("收藏胡老师")).to_have_attribute("aria-pressed", "true")

    def test_browse_all_review_coverage_and_keep_manual_judgment(self):
        site = "https://faculty.example.org"
        snapshots = {site: "".join(f'<a class="teacher" href="/{i}">导师{i}</a>' for i in range(200))}
        snapshots.update({f"{site}/{i}": ("研究方向：脉冲神经网络" if i < 40 else
                          "待补充" if i < 45 else "研究方向：射电天文学") for i in range(200)})
        run("discovery.import", {"directions":["类脑计算"],"units":[{
            "school":"科大","department":"物理系","snapshots":snapshots,"url":site,"expected":200
        }]})
        self.page.goto(self.base)
        self.link("导师名单").click()
        table = self.page.get_by_role("table")
        expect(table.get_by_role("columnheader")).to_have_count(6)
        expect(table.get_by_role("row")).to_have_count(41)
        self.button("全部 200").click()
        expect(table.get_by_role("row")).to_have_count(201)
        self.button("覆盖报告").click()
        expect(self.page.get_by_role("dialog")).to_contain_text("目录人数已核对")
        self.page.keyboard.press("Escape")
        self.fill("搜索导师", "导师47")
        self.button("导师47").click()
        self.button("编辑导师").click()
        self.page.get_by_label("方向判断").select_option("hit")
        self.fill("个人主页网址", "javascript:alert(1)")
        self.fill("研究方向", "<img src=x onerror=alert(1)>")
        self.save()
        self.button("重新匹配").click()
        self.fill("新增方向", "射电天文学")
        self.save()
        self.page.reload()
        expect(table).to_contain_text("导师47")
        expect(table).to_contain_text("<img src=x onerror=alert(1)>")
        self.assertEqual(table.locator("img, a[href^='javascript:']").count(), 0)
        self.button("导师47").click()
        expect(self.page.get_by_role("dialog")).to_contain_text("人工修改")

    def test_manual_faculty_entry_default_unknown_and_favorite(self):
        self.page.goto(self.base)
        self.link("导师名单").click()
        self.button("添加导师").click()
        self.fill("姓名", "夏老师")
        self.fill("邮箱", "xia@example.org")
        self.save()
        self.button("收藏夏老师").click()
        expect(self.button("收藏夏老师")).to_have_attribute("aria-pressed","true")
        self.page.reload()
        self.button("信息不足 1").click()
        expect(self.button("夏老师")).to_be_visible()

    def test_overview_surfaces_next_step_and_mobile_navigation(self):
        run("profile.update", {"name":"小岑", "grade":"大三"})
        run("contact.update", {"name":"许老师", "status":"following", "next_step":"准备汇报"})
        run("interest.update", {"direction":"光学"})
        self.page.goto(self.base)
        expect(self.page.get_by_text("准备汇报")).to_be_visible()
        expect(self.page.get_by_text("光学")).to_be_visible()
        self.page.set_viewport_size({"width":375, "height":812})
        self.assertTrue(self.page.evaluate("document.body.scrollWidth <= innerWidth"))
        self.link("查看安排").click()
        expect(self.button("编辑安排")).to_be_visible()

    def test_review_only_selected_drafts_correct_and_export_without_sending(self):
        self.enterContext(patch.dict(os.environ, FAA_MAIL_MCP=""))
        run("profile.update", {"name":"小岑"})
        for name, address in (("许青","xu@example.org"), ("钟达",""), ("王方","wang@example.org")):
            run("discovery.add", {"name":name, "email":address, "match":"hit"})
        self.page.goto(self.base)
        self.link("材料与邮件").click()
        self.button("新建草稿").click()
        expect(self.page.get_by_role("checkbox", checked=True)).to_have_count(3)
        self.page.get_by_role("checkbox",name="王方").uncheck()
        self.button("生成草稿").click()
        expect(self.page.get_by_text("邮箱缺失",exact=False).first).to_be_visible()
        self.button("编辑许青的草稿").click()
        self.fill("主题", "关于科研项目")
        self.save()
        self.button("统一审核").click()
        review = self.page.get_by_role("dialog")
        expect(review).to_contain_text("关于科研项目")
        expect(review).to_contain_text("许青老师您好")
        drafts = run("state", {})["drafts"]
        self.assertEqual(len(drafts),2)
        self.assertFalse(any(d.get("export_path") for d in drafts))
        self.button("导出可编辑草稿").click()
        expect(self.page.get_by_text(".eml", exact=False).first).to_be_visible()
        self.assertFalse(run("state", {})["contacts"])

    def test_overview_favorites_include_nonmatches(self):
        t = run("discovery.add", {"name":"夏瑶", "match":"unknown"})
        run("discovery.update", {"id":t["id"], "favorite":True})
        run("discovery.add", {"name":"王一", "match":"hit"})
        self.page.goto(self.base)
        self.page.get_by_role("link", name="我的收藏").click()
        expect(self.button("夏瑶")).to_be_visible()
        expect(self.button("王一")).to_have_count(0)

    def test_profile_keeps_new_information_from_conversation(self):
        run("profile.update", {"name":"林同学"})
        self.page.goto(self.base)
        self.link("个人档案").click()
        self.button("编辑资料").click()
        self.fill("年级", "大二")
        run("profile.update", {"skills":["绘图", "实验记录"]})
        self.save()
        expect(self.page.get_by_role("main")).to_contain_text("实验记录")

    def test_review_uses_current_teacher_and_attachment_even_when_panel_is_stale(self):
        from pathlib import Path

        run("profile.update", {"name": "小岑"})
        teacher = run("discovery.add", {"name": "许青", "email": "xu@example.org", "match": "hit"})
        [draft] = run("mail.prepare", {"scope": "hits"})["drafts"]
        self.page.goto(self.base)
        self.link("材料与邮件").click()
        expect(self.button("编辑许青的草稿")).to_be_visible()
        run("discovery.update", {"id": teacher["id"], "name": "许华", "school": "江大", "department": "物理系"})
        brief = run("materials.create", {"kind": "cv"})
        cv = run("materials.create", {"task_id": brief["task_id"], "result": {"sections": {"教育": ["小岑"]}}})
        run("mail.update", {"id": draft["id"], "attachments": [cv["id"]]})
        self.button("统一审核").click()
        review = self.page.get_by_role("dialog")
        for text in ("许华", "江大", "物理系", Path(cv["path"]).name):
            expect(review).to_contain_text(text, timeout=1500)

    def test_controlled_mailbox_receives_only_a_confirmed_fresh_review(self):
        import json
        import sys
        from pathlib import Path

        mailbox = Path(os.environ["FAA_DB"]).with_name("mailbox.jsonl")
        transport = Path(__file__).with_name("mailbox_stdio.py")
        config = json.dumps({"command":sys.executable,
                             "args":["-B","-X","utf8",str(transport),str(mailbox)],
                             "account_name":"controlled"})
        self.enterContext(patch.dict(os.environ, FAA_MAIL_MCP=config))
        run("discovery.add", {"name":"许青","email":"xu@example.org","match":"hit"})
        draft, = run("mail.prepare", {"scope":"hits"})["drafts"]
        self.page.goto(self.base)
        self.link("材料与邮件").click()
        self.button("统一审核").click()
        send = self.button("确认发送 1 封")
        expect(send).to_be_disabled(timeout=1200)
        consent = self.page.get_by_role("dialog").get_by_role("checkbox")
        consent.check()
        run("mail.update", {"id":draft["id"], "subject":"已更新的版本"})
        send.click()
        expect(self.page.get_by_role("alert")).to_contain_text("重新审核")
        self.assertFalse(mailbox.exists())
        self.page.keyboard.press("Escape")
        self.button("统一审核").click()
        expect(self.page.get_by_role("dialog")).to_contain_text("已更新的版本")
        expect(send).to_be_disabled()
        consent.check()
        send.click()
        expect(self.page.get_by_text("已发送", exact=True)).to_be_visible(timeout=30000)
        self.assertEqual(json.loads(mailbox.read_text(encoding="utf-8"))["subject"],"已更新的版本")
