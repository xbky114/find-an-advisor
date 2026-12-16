# 导师发现与资料整理 · 审查与复核

2026-12-16 · 初审范围 `c03c57a..a3de823`。Standards 和 Spec 的行号均指 `a3de823`。初次验收使用独立临时数据库，禁用外部邮件，103 项测试全部通过（44.215 秒）。`pip check` 和 `git diff --check c03c57a` 通过。另见[采集对照及样本限制](comparison.md)。

## D01–D02 真实对话

新 Agent 在受控虚构高校完成两轮对话。测试档案含一份与目标方向无关的虚构 CV。

- **D01** 访问日志包含目录、5 个教师详情页和 1 个跨主机名的本人主页，未访问招生公告。脉冲神经网络、神经形态芯片和仅论文标题体现相关性的 3 人命中，另 1 人未命中、1 人信息不足。未按 CV 推荐或排序。
- **D02 部分验证** 追问仅针对一位教师。自动审批无法核实原任务范围外的授权，在发出测试公告的 HTTP 请求前拒绝了访问，Agent 未重试。改用包含两位教师的离线虚构公告后，答复只涉及指定教师。测试库 SHA-256 与 D01 结束时一致。在线打开公告仍未验证。

## Standards

1. 非可信链接的查询参数、内嵌凭据可被当作教师邮箱写入状态。`advisor/faculty.py:235–244,280`，见 `.scratch/find-an-advisor/contract.md:3` 的 “No secrets in state”。
2. 仅有目录时，目录仍计作成功读取的详情页，院办邮箱可能归给教师。`advisor/discovery.py:66–71,392,430`，见 `references/discovery.md:52,99`。
3. “实习机会主页”和“Internship website”被当作个人主页访问。`advisor/faculty.py:151–155,184–189`，见 `references/discovery.md:5`。
4. 已由选择器指定的“计算机学院个人主页”仍被 `OTHER` 排除。`advisor/faculty.py:160–164,184–189`，见 `references/discovery.md:52`。
5. 旧记录转换为 `legacy_manual` 时，历史修改会覆盖已合并的新增方向。`advisor/core.py:66–84`，见 `references/discovery.md:95`。
6. 新增方向提交空 `homepage` 会清除已核实主页及取自该页的联系方式。`advisor/discovery.py:63–71,204–209`，见 `references/discovery.md:92`。
7. 将一个方向改为信息不足并清空摘要后，另一方向仍显示命中。`advisor/discovery.py:197–203,229–237`，见 `references/discovery.md:53–54`。

**重复代码观察（审查判断）** 编辑表单与保存前比较重复组装初始值（`www/faculty.js:164,173`）。仅有目录的判断分散在 `advisor/core.py:72`、`advisor/discovery.py:113` 和 `www/faculty.js:32`。

## Spec

1. **目录归属** 去掉网址锚点后，共用目录的两人合为一人。具名但无链接的教师也会漏掉，导致人数错误和邮箱错配。`advisor/faculty.py:70–74,127–134`，见[规格](spec.md)第 89、104 行。
2. **邮箱** 中文标签与 `mailto:` 链接中的可见地址粘连，造成邮箱错误。`advisor/faculty.py:214–215,235–236,280`，见规格第 58 行。
3. **主页** 相邻的“物理学院”字样会使有效本人主页被过滤。`advisor/faculty.py:164,173–189`，见规格第 88 行。
4. **论文** 论文段落后紧随的公告文字被列为论文标题。`advisor/faculty.py:261–277`，见规格第 60、96 行。

Standards 共 7 项问题、2 项重复代码观察，最严重的是链接内嵌凭据进入邮箱字段。Spec 共 4 项问题、0 项范围外改动，最严重的是共享目录导致教师资料错配。

## 修复与复核

`701c15c` 已合并至 `d81c171`。以下测试行号均指该集成提交。

| 初审项 | 修复及回归证据 | 测试位置 |
|---|---|---|
| Standards 1、Spec 2 | 排除带凭据的链接和网址中的邮箱，优先读取详情页的邮件地址。含中文标签的明文及 `mailto:` 均得到正确邮箱，样本凭据未出现在来源或状态中。 | `tests/test_faculty.py:61,85` |
| Standards 2、Spec 1 | 按目录行隔离来源，锚点不同或具名无链接的记录分别保留。4 人目录只请求一次，详情成功数为 0，邮箱互不串用。另测失效链接仍报缺口。 | `tests/test_discovery.py:235,269` |
| Standards 3、4、Spec 3 | 区分实习入口、机构主页与个人主页。请求记录排除了中英文实习链接，包含选择器指定的个人主页和紧邻学院名的本人页面。 | `tests/test_faculty.py:101` |
| Standards 5 | 读取旧记录时按原修改范围合并，重开和收藏后仍保留新增方向及复核引文。 | `tests/test_discovery.py:322` |
| Standards 6 | 新增方向不能清空已确认主页，省略主页时保留原链接与邮箱。重新复核原方向仍可更正。 | `tests/test_discovery.py:116` |
| Standards 7 | 按整批判断的最终状态检查摘要。仍有明确结论时拒绝清空，全部改为信息不足时允许清空。 | `tests/test_discovery.py:140` |
| Spec 4 | 遇到公告时结束论文提取，链接和段落两种公告均只保留在原始来源中。 | `tests/test_faculty.py:47` |
| 重复代码观察 1、2 | 编辑与保存共用 `editValues`，面板按后端的 `directory_only` 标识显示来源。复核目录标签和邮箱编辑、刷新、撤销。 | `tests/test_dashboard.py:216,302` |

使用独立临时库并禁用外部邮件，`python -m unittest discover -s tests` 的 111 项测试全部通过（42.871 秒），`pip check` 和 `git diff --check c03c57a` 通过。面板测试中本地服务器记录了一次连接中断（WinError 10053），未影响断言。修复后复核[采集对照](comparison.md)，4 个公开页面的样本哈希全部匹配，除用时外结果不变。

**仍有限制** 同一目录内同名、无链接且无锚点或元素 ID 的教师依靠出现顺序区分。目录重排后需要核对身份。D02 在线打开公告仍未验证。
