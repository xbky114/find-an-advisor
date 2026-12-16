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

    def prepare_mail(self, **scope):
        t = run("mail.template", {"subject": "科研咨询", "body": "您好！\n请问可以参与科研吗？"})
        ref = {"template_id": t["id"], "revision": t["revision"]}
        run("mail.finalize", {**ref, "confirm": True})
        return run("mail.prepare", {**ref, **scope})["drafts"]

    def finalize_and_select(self):
        self.button("保存模板").click()
        self.button("确认定稿").click()
        self.button("选择收件人").click()

    def test_grade_correction_survives_reopening_without_other_actions(self):
        run("profile.update", {"name": "小林", "grade": "大二", "source": "旧简历"})
        self.page.goto(self.base)
        self.link("个人档案").click()
        self.button("编辑资料").click()
        expect(self.page.locator('[name="source"]')).to_have_count(0)
        expect(self.page.locator("main")).not_to_contain_text("旧简历")
        self.fill("年级", "大三")
        self.save()
        self.page.reload()
        expect(self.page.get_by_role("main").get_by_text("大三", exact=True)).to_be_visible()
        snapshot = run("state", {})
        self.assertEqual(snapshot["profile"]["source"], "旧简历")
        self.assertFalse(snapshot["teachers"] or snapshot["materials"] or snapshot["drafts"])

    def test_project_confirmation_is_visible_reversible_and_specific_to_one_entry(self):
        projects = [
            {"name": "旧简历", "contribution": "整理数据"},
            {"name": "树突模型", "source": "简历第 2 页", "confirmed": False,
             "confirmation_reason": "请核对本人贡献", "notes": "保留原始记录"},
            {"name": "初步推断", "inferred": True},
            {"name": "已核对项目", "confirmed": True},
        ]
        run("profile.update", {"projects": projects})
        self.page.goto(self.base)
        expect(self.page.get_by_text("2 段经历待确认")).to_be_visible()
        self.link("查看经历").click()
        self.button("查看待确认经历").click()
        card = self.page.get_by_role("article").filter(has_text="树突模型")
        expect(card.get_by_text("待确认", exact=True)).to_be_visible()
        expect(card).to_contain_text("请核对本人贡献")
        expect(card).not_to_contain_text("简历第 2 页")
        expect(self.page.get_by_text("可用于材料", exact=True)).to_have_count(1)
        expect(self.page.get_by_text("已确认", exact=True)).to_have_count(1)
        self.assertEqual(run("context", {})["profile"]["projects"], projects)
        card.get_by_role("button", name="确认经历", exact=True).click()
        expect(card.get_by_text("已确认", exact=True)).to_be_visible()
        self.page.reload()
        expect(card.get_by_text("已确认", exact=True)).to_be_visible()
        expect(card).not_to_contain_text("请核对本人贡献")
        after = run("context", {})["profile"]["projects"]
        self.assertEqual(after[1]["notes"], projects[1]["notes"])
        self.assertEqual(after[1]["source"], projects[1]["source"])
        self.assertTrue(after[1]["confirmed"])
        self.assertEqual(after[:1] + after[2:], projects[:1] + projects[2:])
        self.page.set_viewport_size({"width": 390, "height": 844})
        card.get_by_role("button", name="撤销确认").click()
        expect(card.get_by_text("待确认", exact=True)).to_be_visible()
        card.get_by_role("button", name="编辑经历").click()
        expect(self.page.locator('[name="source"]')).to_have_count(0)
        self.fill("本人贡献", "实验")
        self.save()
        expect(card.get_by_text("待确认", exact=True)).to_be_visible()
        self.assertTrue(self.page.evaluate("document.body.scrollWidth <= innerWidth"))
        card.get_by_role("button", name="确认经历", exact=True).click()
        expect(card.get_by_text("已确认", exact=True)).to_be_visible()
        self.button("确认经历").click()
        expect(self.button("查看待确认经历")).to_have_count(0)
        self.assertFalse(run("context", {})["profile"]["projects"][2].get("inferred"))
        self.assertEqual(run("context", {})["profile"]["projects"][1]["source"], "简历第 2 页")
        self.link("概览").click()
        expect(self.page.get_by_role("heading", name="工作概览")).to_be_visible()
        expect(self.link("查看经历")).to_have_count(0)

    def test_project_confirmation_rejects_a_stale_panel(self):
        run("profile.update", {"projects": [{"name": "建模", "confirmed": False}]})
        self.page.goto(self.base + "#profile")
        expect(self.button("确认经历")).to_be_visible()
        latest = [{"name": "建模", "confirmed": False, "contribution": "更正后的贡献"}]
        run("profile.update", {"projects": latest})
        self.button("确认经历").click()
        expect(self.page.locator("#notice")).to_contain_text("刷新")
        self.assertEqual(run("context", {})["profile"]["projects"], latest)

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
        self.save()
        state = run("state", {})
        experience, = state["experiences"]
        self.assertEqual(experience["interest_id"], state["interests"][0]["id"])
        private = {"plan":"核对配置", "cycle":"学期安排", "sources":["https://example.org/log"],
                   "steps":[{"choice":"更换传感器", "feedback":"噪声降低"}],
                   "delegated":"安装驱动", "omitted":"等待时间", "unknown":"实机操作", "next_step":"续做点"}
        run("experience.update", {"id":experience["id"], **private})
        self.page.reload()
        expect(self.page.get_by_text("标定很费心")).to_be_visible()
        expect(self.page.locator("main a")).to_have_count(0)
        self.button("编辑体验").click()
        for key in private:
            expect(self.page.locator(f'dialog [name="{key}"]')).to_have_count(0)
        for text in ("噪声降低", "核对配置", "续做点", "example.org", "添加步骤"):
            expect(self.page.locator("body")).not_to_contain_text(text)
        self.fill("自己的感受", "我想再试一次")
        self.save()
        expect(self.page.get_by_text("我想再试一次")).to_be_visible()
        saved, = run("state", {})["experiences"]
        self.assertEqual({k:saved[k] for k in private}, private)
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
        expect(self.page.get_by_text("来面试吧")).not_to_be_visible()
        self.page.locator("summary").filter(has_text="查看回信").click()
        expect(self.page.get_by_text("来面试吧")).to_be_visible()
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

    def test_coverage_groups_failed_pages_without_listing_visit_urls(self):
        site = "https://faculty.example.org"
        run("discovery.import", {"directions":["类脑计算"], "units":[{
            "school":"科大", "department":"电子系", "url":site, "expected":2,
            "snapshots":{site:'<a class="teacher" href="/a">王老师</a><a class="teacher" href="/b">林老师</a>'},
        }]})
        self.page.goto(self.base + "#faculty")
        self.button("覆盖报告").click()
        report = self.page.get_by_role("dialog")
        expect(report).to_contain_text("未完成")
        expect(report).to_contain_text("2 项访问失败")
        expect(report).to_contain_text("尚未访问或导入（2 处）")
        expect(report).not_to_contain_text(site)
        self.assertEqual(len(run("state", {})["coverage"][0]["failures"]),2)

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
        expect(detail.get_by_role("link")).to_have_count(0)
        detail.get_by_text("查看原文",exact=True).click()
        expect(detail.get_by_role("link")).to_have_attribute("href", profile)
        expect(detail.get_by_text("“"+quote+"”",exact=True)).to_have_count(1)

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
        from advisor.panel import panel_result
        self.page.route("**/api/state", lambda route: route.fulfill(json=panel_result("state",snapshot)))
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
        detail.get_by_text("查看原文",exact=True).click()
        expect(detail.get_by_role("link", name="院系详情页")).to_have_attribute("href", profile)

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
        expect(detail).not_to_contain_text("访问成功")
        expect(detail).not_to_contain_text(lab)
        detail.get_by_text("查看原文",exact=True).click()
        expect(detail.get_by_role("link", name="院系详情页")).to_have_attribute("href", profile_a)
        expect(detail.get_by_role("link", name="独立主页")).to_have_attribute("href", person)
        self.page.keyboard.press("Escape")
        self.button("覆盖报告").click()
        expect(detail.locator("a")).to_have_count(0)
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

    def test_mail_opens_on_an_older_running_server_without_templates_or_downloads(self):
        snapshot = run("state", {})
        del snapshot["mail_templates"]
        snapshot["materials"] = [{"kind":"cv", "id":"cv", "path":"cv/resume.pdf",
                                  "tex_path":"private.tex", "class_path":"private.cls"}]
        self.page.route("**/api/state", lambda route: route.fulfill(json=snapshot))
        self.page.goto(self.base)
        self.link("材料与邮件").click()
        main = self.page.get_by_role("main")
        expect(main.get_by_role("heading", name="材料与邮件")).to_be_visible()
        expect(main).not_to_contain_text("暂时无法读取数据")
        expect(main).to_contain_text("resume.pdf")
        expect(main).not_to_contain_text("private.")
        expect(self.button("复制路径")).to_have_attribute("data-key", "cv/resume.pdf")
        expect(main.locator("a[download]")).to_have_count(0)
        expect(self.button("新建邮件模板")).to_have_count(0)
        expect(self.button("上传附件")).to_have_count(0)
        snapshot["drafts"] = [{"id":"d", "teacher_id":"t", "status":"draft", "attachments":["cv"],
                               "subject":"暑期科研", "body":"你好", "to":"t@example.org"}]
        self.button("刷新数据").click()
        expect(main).to_contain_text("暑期科研")
        expect(self.button("统一审核")).to_have_count(0)
        self.page.unroute("**/api/state")
        self.button("刷新数据").click()
        expect(self.button("新建邮件模板")).to_be_visible()
        expect(self.button("上传附件")).to_be_visible()
        expect(main).not_to_contain_text("暑期科研")

    def test_render_failure_is_distinct_from_service_being_offline(self):
        self.page.route("**/mail.js", lambda route: route.fulfill(
            content_type="text/javascript", body="export function mail() { throw new TypeError('render error') }"))
        self.page.goto(self.base)
        self.link("材料与邮件").click()
        main = self.page.get_by_role("main")
        expect(main).to_contain_text("暂时无法显示")
        expect(main).not_to_contain_text("请确认本地服务仍在运行")
        self.page.unroute("**/mail.js")
        self.button("重新加载").click()
        expect(self.button("新建邮件模板")).to_be_visible()
        self.page.route("**/api/state", lambda route: route.abort())
        self.button("刷新数据").click()
        expect(self.button("重新连接")).to_be_visible()
        self.page.unroute("**/api/state")
        self.button("重新连接").click()
        expect(self.button("新建邮件模板")).to_be_visible()

    def test_review_only_selected_drafts_correct_and_export_without_sending(self):
        self.enterContext(patch.dict(os.environ, FAA_MAIL_MCP=""))
        run("profile.update", {"name":"小岑"})
        for name, address in (("许青","xu@example.org"), ("钟达",""), ("王方","wang@example.org")):
            run("discovery.add", {"name":name, "email":address, "match":"hit"})
        self.page.goto(self.base)
        self.link("材料与邮件").click()
        self.button("新建邮件模板").click()
        self.fill("主题", "咨询暑期科研")
        self.button("保存模板").click()
        expect(self.button("继续修改")).to_be_visible()
        expect(self.button("选择收件人")).to_have_count(0)
        self.page.reload()
        self.button("继续修改").click()
        self.fill("通用正文", "您好！\n我希望暑期参与研究。\n小岑")
        self.finalize_and_select()
        self.assertEqual(run("state", {})["drafts"], [])
        expect(self.page.get_by_role("checkbox", checked=True)).to_have_count(3)
        self.page.get_by_role("checkbox",name="王方").uncheck()
        self.button("生成群发数据").click()
        expect(self.page.get_by_text("邮箱缺失",exact=False).first).to_be_visible()
        self.button("编辑许青的草稿").click()
        self.fill("主题", "关于科研项目")
        self.save()
        self.button("统一审核").click()
        review = self.page.get_by_role("dialog")
        expect(review).to_contain_text("关于科研项目")
        expect(review).to_contain_text("尊敬的许青老师：")
        expect(review).to_contain_text("我希望暑期参与研究。")
        expect(review).to_contain_text("咨询暑期科研")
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

    def test_upload_and_set_shared_attachments_once_for_only_the_selected_drafts(self):
        from io import BytesIO
        from pypdf import PdfWriter

        self.enterContext(patch.dict(os.environ, FAA_MAIL_MCP=""))
        for name, address in (("许青", "xu@example.org"), ("王方", "wang@example.org")):
            run("discovery.add", {"name": name, "email": address, "match": "hit"})
        brief = run("materials.create", {"kind": "letter"})
        run("materials.create", {"task_id": brief["task_id"], "result": {
            "subject": "请教研究方法", "body": "您好！\n想请教您如何入门。"}})
        raw = BytesIO()
        pdf = PdfWriter()
        pdf.add_blank_page(width=595, height=842)
        pdf.write(raw)
        self.page.goto(self.base + "#mail")
        dialog = self.page.get_by_role("dialog")
        file = dialog.get_by_label("本地文件", exact=True)
        self.button("上传附件").click()
        dialog.get_by_label("附件类型").select_option("transcript")
        file.set_input_files({"name": "我的成绩单.pdf", "mimeType": "application/pdf", "buffer": raw.getvalue()})
        self.button("保存到本机").click()
        expect(dialog).not_to_be_visible()
        self.button("新建邮件模板").click()
        expect(dialog.get_by_role("checkbox", name="套用每位导师")).to_have_count(0)
        dialog.get_by_text("添加本地附件", exact=True).click()
        file.set_input_files({"name": "CV.pdf", "mimeType": "application/pdf", "buffer": raw.getvalue()})
        self.button("保存并勾选").click()
        expect(dialog.get_by_role("checkbox", name="简历 CV.pdf")).to_be_checked()
        expect(dialog.get_by_role("checkbox", name="成绩单 我的成绩单.pdf")).not_to_be_checked()
        self.finalize_and_select()
        self.button("生成群发数据").click()
        expect(dialog).not_to_be_visible()
        state = run("state", {})
        files = {m["kind"]: m["id"] for m in state["materials"]}
        self.assertEqual(len(state["drafts"]), 2)
        for draft in state["drafts"]:
            self.assertEqual(draft["attachments"], [files["cv"]])
            self.assertNotEqual(draft["subject"], "请教研究方法")
            self.assertNotIn("想请教您如何入门", draft["body"])
        self.button("编辑许青的草稿").click()
        expect(dialog.get_by_role("button", name="套用这封信")).to_have_count(0)
        self.button("取消").click()
        self.button("统一审核").click()
        expect(dialog).to_contain_text("本批次随信附件 · CV.pdf")
        expect(dialog).not_to_contain_text("我的成绩单.pdf")
        self.button("取消").click()
        self.button("统一设置附件").click()
        dialog.get_by_role("checkbox", name="成绩单 我的成绩单.pdf").check()
        self.button("应用到所选草稿").click()
        expect(dialog).not_to_be_visible()
        for draft in run("state", {})["drafts"]:
            self.assertCountEqual(draft["attachments"], [files["cv"], files["transcript"]])
        self.page.get_by_role("checkbox", name="选中王方的草稿").uncheck()
        self.button("统一设置附件").click()
        self.button("不附文件").click()
        self.button("应用到所选草稿").click()
        expect(dialog).not_to_be_visible()
        self.assertEqual([len(d["attachments"]) for d in run("state", {})["drafts"]], [0, 2])
        self.button("新建邮件模板").click()
        expect(dialog.locator('[name=attachments]:checked')).to_have_count(0)
        self.finalize_and_select()
        dialog.get_by_role("checkbox", name="许青").uncheck()
        self.button("生成群发数据").click()
        expect(dialog).not_to_be_visible()
        self.page.reload()
        expect(self.page.locator('[name=drafts]:checked')).to_have_count(1)
        self.button("统一设置附件").click()
        dialog.get_by_role("checkbox", name="简历 CV.pdf").check()
        self.button("应用到所选草稿").click()
        expect(dialog).not_to_be_visible()
        self.assertEqual([len(d["attachments"]) for d in run("state", {})["drafts"]], [0, 2, 1])

    def test_cv_only_shows_the_downloadable_pdf_and_offers_it_as_attachment(self):
        from contextlib import closing
        from advisor.core import connect, put_record, database_path

        folder = database_path().parent / "materials" / "version1"
        folder.mkdir(parents=True)
        pdf = folder / "resume.pdf"
        pdf.write_bytes(b"%PDF-test")
        with closing(connect()) as db, db:
            put_record(db, "materials", {"kind": "cv", "path": str(pdf), "language": "zh",
                                         "tex_path": "resume.tex", "class_path": "common/resume.cls"})
        teacher = run("discovery.add", {"name": "许青", "email": "xu@example.org"})
        self.prepare_mail(teacher_ids=[teacher["id"]])
        self.page.goto(self.base)
        self.link("材料与邮件").click()
        expect(self.button("复制路径")).to_have_attribute("data-key", str(pdf))
        for text in ("LaTeX", "resume.tex", "resume.cls", "version1"):
            expect(self.page.locator("main")).not_to_contain_text(text)
        with self.page.expect_download() as event:
            self.link("resume.pdf").click()
        self.assertEqual(event.value.path().read_bytes(),pdf.read_bytes())
        self.assertEqual(run("state", {})["materials"][0]["tex_path"],"resume.tex")
        self.button("编辑许青的草稿").click()
        choices = self.page.get_by_role("dialog").get_by_role("checkbox")
        expect(choices).to_have_count(1)
        expect(choices).to_have_accessible_name("简历 resume.pdf")

    def test_review_uses_current_teacher_and_attachment_even_when_panel_is_stale(self):
        from pathlib import Path
        from docx import Document

        run("profile.update", {"name": "小岑"})
        teacher = run("discovery.add", {"name": "许青", "email": "xu@example.org", "match": "hit"})
        [draft] = self.prepare_mail(scope="hits")
        self.page.goto(self.base)
        self.link("材料与邮件").click()
        expect(self.button("编辑许青的草稿")).to_be_visible()
        run("discovery.update", {"id": teacher["id"], "name": "许华", "school": "江大", "department": "物理系"})
        supplied = Path(os.environ["FAA_DB"]).with_name("小岑.docx")
        doc = Document()
        doc.add_paragraph("小岑")
        doc.save(supplied)
        cv = run("materials.register", {"kind": "cv", "path": str(supplied)})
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
        draft, = self.prepare_mail(scope="hits")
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
