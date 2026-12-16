# 01 全员研究摘要、方向判断与资料更新

Status: closed
Depends on: none

修改 `advisor/discovery.py`、`advisor/core.py` 和 `tests/test_discovery.py`。按[规格](../spec.md)分别保存原始资料、Agent 整理和学生修改。

- `discovery.review` 的 `reviews[]` 中，每位教师首次整理的第一项携带 `research`、`research_source`、`research_quote`。资料不足时摘要留空。每个方向分别提交判断和 `source`、`quote`、`reason`。新增方向复用未变的资料与摘要。
- 仅接受 Agent 核实且访问成功的候选个人主页作为可选 `homepage`。状态返回有效主页，缺失或失效时回退到教师详情页，目录另列。未经整理的 `research` 为空，保留 `reviews`、`pending`。
- `manual` 仅记录学生明确修改，旧版来源不明的覆盖值以 `legacy_manual` 保留。刷新保留逐字段修改、判断、收藏和备注，撤销时恢复最新资料。

验收 D03–D08。通过公开接口检查采集期间和复核后的三类结果、证据、主页选择、增量重匹配、刷新重开、撤销及旧数据兼容。

集成提交 `d81c171` 的 111 项测试全部通过。回归覆盖旧记录新增方向及引文、跨方向摘要一致性、已核实主页与联系方式保留。详见[复核记录](../review.md)。
