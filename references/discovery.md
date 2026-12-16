# 查找导师

找名单只需学校和方向，缺哪项问哪项。指定院系的学校只查这些院系，其余学校查遍相关单位。检索词、访问范围和答复都围绕研究内容。你负责找入口、采集、补漏和判断，不用学生逐批确认。

- 已有名单，想加方向或更新资料，见[新增方向和刷新网页](#新增方向和刷新网页)。
- 只问“吴老师今年招不招生”，核对身份后只查这件事，附出处并说明未知项。不扩查全院，也不改名单。

## 学生已给出导师时

在 `state.teachers` 中用院系、邮箱或主页核对身份。沿用已有 `id`，不能只凭姓名合并。需要登记且查无此人时，在面板添加或用 `discovery.add` 提交资料，把返回的 `id` 用作 `teacher_id`。

```json
{"name":"何老师","school":"示例大学","department":"物理学院","research":"光学","note":"由学生提供"}
```

只有 `name` 必填，还可传 `title`、`email`、`homepage`、`url`、`directions` 和 `match`。手工添加不会触发检索或发信。记录默认是信息不足，在「全部」可见。学生明确判为命中才填 `match=hit`。刷新和重新匹配保留手工记录。

## 查全相关院系

用方向的中英文名称、方法、子方向和应用找线索。逐校核实院系、研究院、附属机构和交叉聘任。例如查类脑计算，微电子、材料和医学中心也可能有相关团队。

从学校官网确认各单位的教师目录、分类和人数，记下纳入理由与待查单位。对照首末页、不同类型的教师介绍和浏览器渲染结果，找出分页和主页入口。只访问公开页面，遵守 robots 和站点限速，不提交凭据或学生资料。

按实际网页填写计划，运行 `python -m advisor discovery.crawl plan.json`。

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

- 每个单位一项，其他入口放进 `entries`。核实过目录总人数才填 `expected`。
- 默认识别有遗漏时才指定 CSS 选择器，通常指向链接。只有集体目录时，`profile_selector` 可指向个人姓名元素。
- 异步加载时，分别用 `wait_for`、`profile_wait_for`、`homepage_wait_for` 指定目录、介绍页和主页加载完成后才出现的元素。

缺依赖时在技能环境运行 `python -m pip install requests beautifulsoup4 playwright`。动态页用 `python -m playwright install chromium` 安装浏览器，Windows 也可用 Edge。默认间隔 1 秒，可用 `FAA_DELAY` 延长。临时错误会重试，中断后重跑原计划可复用已保存的页面。

### 补漏

对照 `state.coverage` 的入口、页数和人数查漏。核对每类目录、独立中心、介绍页和所有候选主页。从 `failures` 和 `gaps` 找原因，补入口、改选择器或换经核实的官方来源再查。遇到验证码或失效页，记录仍查不到的部分。

需要点击、滚动或切换标签时，用浏览器逐类展开到底，核对人数和首末姓名。需要离线导入时，把公开页面放进单位的 `snapshots`，用实际绝对网址作键，HTML 作值。同一网址的内容合并，保留段落、论文条目、链接归属和侧栏入口，去掉遍历完的控件。运行 `python -m advisor discovery.import plan.json`，再用 `discovery.crawl` 补查缺页。

## 逐人逐方向复核

关键词只提供线索。目录里每个人都要复核，包括没找到关键词、缺邮箱或主页打不开的人。不按职称、论文数量或资料新旧筛人。

用 `discovery.read` 传 `{"school":"示例大学","department":"电子学院","pending":true,"limit":5}`。逐一查看 `items`，资料太长可按 `id` 单独读。

1. 从 `visits` 补查失败页。根据链接上下文、姓名、单位和页面用途核对 `homepage_candidates`。只有成功读取且确属本人的独立学术主页才填 `homepage`。不能确认就省略，系统会优先显示可用的院系详情页。集体目录只作来源。
2. 从 `sources` 读本人当前研究介绍，用归属明确的论文辅助判断。排除导航、履历、公告和同名者资料。用自己的话概括主要研究，也保留目标以外的主题。推断要说明依据，身份和邮箱不能猜。
3. 对每个 `pending` 方向写一条判断，用 `discovery.review` 一起提交。每位教师只在第一条填写摘要、摘要依据和已核实的主页。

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

有合理联系记 `hit`。资料充分且能判断无关才记 `miss`。两者都要写理由、来源和引文。摘要和判断的引文都须在对应网址的 `sources` 中连续出现。

无法判断记 `unknown`，在 `reason` 说明缺什么，可省略该方向的引文和来源。连研究主题也无法确认时，三个 `research` 相关字段都传空串，各方向都记 `unknown`。

每次写回后重读待复核的第一批，直到各单位的 `total` 都为零。抽查三类判断、摘要、引文和主页归属。

## 新增方向和刷新网页

**加方向**用 `discovery.rematch`，例如 `{"school":"示例大学","department":"电子学院","directions":["脑机接口"]}`。省略 `department` 会查该校已有的所有院系。旧方向保留，复用原文和已核实的摘要与主页，逐人补交新方向判断。要更正原摘要或主页，复核原方向。新涉及的单位从查目录开始。

**网页变了或缓存了错误页**，在采集计划顶层加 `"refresh":true`，更新或移除过期快照。只用本次成功读取的资料，重新核对有变化的身份、邮箱、主页和研究内容。

本次目录没再出现的人，或网址已换人的旧记录，会归档为 `archived`。备注、草稿和专属附件仍归原教师。只有核实该单位缺少的人员确已移出，才设 `confirmed_removed:true`。

## 学生修改名单

面板显示 `state.teachers` 的当前值。`original` 保存原资料，`curated` 保存摘要、依据和选定主页，`reviews` 保存逐方向判断。

复核网页用 `discovery.review`。只有学生要求修改才用 `discovery.update`，例如 `{"id":"导师 ID","email":"wu@example.edu","favorite":true}`。

- 可改资料、备注 `note` 和收藏 `favorite`。只有手工记录能改学校和院系。
- 修改 `directions` 和 `evidence` 只影响当时的方向。新方向单独查。学生改判的 `match` 保留到本人修改或撤销。
- `reset:["email"]` 只撤销对邮箱的修改。`reset:true` 撤销全部修改，保留收藏。手工记录恢复初始值。

刷新或重新匹配保留学生的修改和收藏。各字段优先用 `manual`。旧值 `legacy_manual` 来源不明，不能当作学生判断。

## 在面板交付

还有办法补查就继续。`complete` 只表示目录核对情况。整院、整类或整页缺失，有链接没尝试，或本次各校和补查计划合计仍有 **100 项及以上访问失败**，都须明确说明未完成。零散缺口也要交代。总人数未知就说清遍历范围。

给学生[面板地址](core.md#独立使用面板)，简述本次范围、结果和遗漏。核对个人主页时，不把院系详情页当作独立主页。

- 「导师名单」可按院系和方向筛选、搜索，切换命中、全部、未命中和信息不足。双聘教师在各院系各留一行。点姓名看摘要、理由和原文链接。
- 「覆盖报告」可核对目录人数、识别人数、三类判断和待复核人数，查看遗漏原因。

不贴访问日志、失败网址或论文清单，不生成导师联系表。
