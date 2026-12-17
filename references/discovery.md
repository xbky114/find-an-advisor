# 查找导师

找导师只需要学校和研究方向，缺哪项问哪项。指定了院系的学校只查这些院系，没指定就查遍可能相关的单位。全过程只按研究内容筛选，由助手负责找入口、抓网页、补漏和判断，不用让学生逐批确认。

- 如果已有院系名单，只想加方向或刷新网页，见[加方向、刷新和手动修改](#加方向刷新和手动修改)。
- 如果学生只问某一位导师的具体问题（比如“吴老师今年招不招生”），核对身份后只答所问并附出处，不扩查全院，也不改名单。

## 学生已给出导师时

先在 `state.teachers` 里按院系、邮箱或主页核对是否已有记录，不要只凭姓名合并。查无此人且需要登记时，通过面板添加或调用 `discovery.add`，将返回的 `id` 用作后续的 `teacher_id`：

```json
{"name":"何老师","school":"示例大学","department":"物理学院","research":"光学","note":"由学生提供"}
```

只有 `name` 必填，其余按实际填（`title`、`email`、`homepage`、`url`、`directions`、`match`）。只有学生明确判为命中时才填 `match=hit`。

## 找全院系并抓网页

先用方向的中英文名、子方向和交叉学科线索，去学校官网找全可能相关的院系、研究院、附属机构和交叉聘任单位（比如查类脑计算，微电子、材料、医学中心都可能有相关团队），确认各单位的教师目录入口。

按实际网页写好采集计划，运行 `python -m advisor discovery.crawl plan.json`：

```json
{
  "directions":["类脑计算","智能感知"],
  "aliases":{"类脑计算":["忆阻器","spiking neuron"],"智能感知":["事件相机"]},
  "units":[{
    "school":"示例大学","department":"电子学院",
    "url":"https://faculty.example.edu/people","expected":120,
    "profile_selector":"ul.people a.name","category_selector":"nav.groups a",
    "page_selector":".pagination a","homepage_selector":".personal a"
  }]
}
```

- 每个单位写一项，同单位的其他目录入口放进 `entries`；确实核实过目录总人数才填 `expected`。
- 默认解析有漏抓时，再补充 CSS 选择器；异步加载的页面可用 `wait_for`、`profile_wait_for`、`homepage_wait_for` 指定等待元素。

抓完后看 `state.coverage` 里的 `gaps` 和 `failures` 补漏：缺入口就补入口，漏抓就调选择器。如果目录必须点击、滚动或切标签才能加载，用浏览器逐类展开后，把公开页面放进该单位的 `snapshots`（绝对网址作键、完整 HTML 作值），跑 `python -m advisor discovery.import plan.json` 导入，再用 `discovery.crawl` 补抓个人页。

## 逐人提炼方向并匹配

抓取脚本只做了粗糙的关键词初筛，真正的方向判断由助手逐人完成。目录里的每个人都要看（不管有没有命中关键词，也不按职称、论文数或资料新旧筛人）。

用 `discovery.read` 分批取出待复核记录（如 `{"school":"示例大学","department":"电子学院","pending":true,"limit":5}`，资料太长可按 `id` 单读），每条都带有已抓回的网页正文 `sources`（院系个人页和候选主页）。如 `visits` 里有失败页，先尝试补查。

核心判断分两步：

1. **提炼这位老师实际在做什么研究**：把**老师主页上自己写的研究方向介绍**，和**主页展示的代表性论文/工作所体现出的研究方向**结合起来看，用自己的话概括他的主要研究（写进 `research`，不限于学生指定的方向；不要猜身份和邮箱）。如果 `homepage_candidates` 里有候选链接，顺手核对哪一个是本人独立学术主页再填 `homepage`，拿不准就省略（程序会自动退回院系页）。
2. **与学生提出的方向做语义匹配**：拿提炼出的研究内容，跟学生每个待判方向逐一比对：
   - `hit`：研究内容与目标方向有合理联系。
   - `miss`：资料充分且确定无关。
   - `unknown`：资料不足无法判断，在 `reason` 里写明缺什么；如果连研究主题都无法确认，`research` 相关三个字段传空串，各方向都记 `unknown`。

将判断通过 `discovery.review` 写回（程序会自动校验 `hit` 和 `miss` 的 `quote` 是否在对应 `source` 原文中连续出现）。同一位老师有多个待判方向时，只在第一条填 `research`、`research_source`、`research_quote` 和 `homepage`：

```json
{
  "reviews": [{
    "id":"导师 ID","direction":"类脑计算","match":"hit",
    "research":"神经形态芯片、低功耗存储",
    "research_source":"https://faculty.example.edu/wu",
    "research_quote":"研究神经形态芯片和低功耗存储器",
    "homepage":"https://wu.example.org/",
    "reason":"用芯片模拟神经元放电，属于类脑计算硬件。",
    "source":"https://wu.example.org/","quote":"采用神经形态芯片模拟神经元放电"
  }]
}
```

写回后继续读下一批，直到各单位待复核数归零。

## 加方向、刷新和手动修改

- **加方向**：对已有院系调用 `discovery.rematch`（如 `{"school":"示例大学","department":"电子学院","directions":["脑机接口"]}`，省略 `department` 则覆盖该校已有全部院系）。旧网页和已核实的摘要、主页都会复用，只需补交新方向判断；涉及新院系再从找目录开始。
- **刷新网页**：页面更新或缓存了错误页时，在采集计划顶层加 `"refresh":true` 重抓，并重新核对变化项。目录里消失的旧记录会被归档，只有核实确已移出才设 `confirmed_removed:true`。
- **按学生要求修改**：学生要改资料、备注 `note`、收藏 `favorite` 或改判 `match` 时，调用 `discovery.update`（如 `{"id":"导师 ID","email":"wu@example.edu","favorite":true}`）。撤销单个字段传 `reset:["email"]`，全部撤销传 `reset:true`（保留收藏）。

## 在面板交付

能补查的尽量补完再交付。结合 `state.coverage_summary` 向学生说明本次范围、命中情况和遗漏——如果仍未完成（比如整院/整页缺失、有未尝试链接或失败项过多），要明确告知未完成及缺口原因。

把[面板地址](core.md#使用面板)发给学生即可（面板里的「导师名单」可按院系、方向和命中状态筛选，「覆盖报告」可看人数和漏抓原因）。不要把访问日志、失败网址列表或论文清单贴给学生，也不要另行生成导师联系表。
