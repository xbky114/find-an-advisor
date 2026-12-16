# 回信、面试与选组

学生想练面试或了解课题组，直接开始，无需先有回信。

## 录入回复并跟进

学生可以提供原信、转述内容或在面板登记。要查邮箱先核对[读取授权](mail-setup.md#读取回信)。保留日期、来源和原话，转述就注明。同一封只记一次，不自动回复或发日历邀请。

在 `state.contacts` 中用导师 ID、邮箱、院系或主页核对身份，不能只看姓名。

- 用 `contact.reply` 记回信。已有联系传 `contact_id`。只有一条对应记录时也可传 `teacher_id`。
- 有回信但没有记录，传 `name` 或 `teacher_id` 即可新建。只是补登在别处的联系，用 `contact.update`，无需重新发信。

导师发出邀请或愿意继续交流记 `positive`，明确婉拒记 `negative`，含义不明记 `unclear`。

```json
{"contact_id":"联系人ID","text":"下周三有空的话来聊聊项目。","source":"导师邮件","date":"2026-12-16","sentiment":"positive"}
```

收到 `positive` 回复后，系统将 `contacted` 改为 `following`，其他状态不变。邀请不代表录取。双方约好时间和方式后，用 `contact.update` 更新安排。日期含糊时保留原话，影响安排再问。

```json
{"id":"联系人ID","status":"scheduled","interview_at":"2026-12-23T14:00+08:00","remarks":"线上，双方已确认","next_step":"选一张能说明标注误差的图"}
```

面试后记 `interviewed`，明确结束才记 `closed`。

## 模拟面试

用 `python -m advisor materials.skill request.json` 传 `{"kind":"interview"}`。打开返回的 `entry`，以 `root` 为技能目录，把学生的原始要求和目标交给 Interview Coach。如何练习和反馈由它决定。

只提供获准使用的经历、本人贡献和本次交流背景。选组偏好不参与训练。学生只想练科研汇报时，用现有材料练，明确要做 PPT 才另行制作。

Interview Coach 的 `coaching_state.md` 只保存在学生的私有目录中，下次沿用。假想情境要标明。练习内容不写进简历或真实面试记录，也不用来评价导师。

## 进组前想了解什么

对照公开资料和真实交流，结合学生在意的条件、已确认的偏好及例外，列出仍需核实的事。没有偏好也能列，让学生自由增删。只列事项，不替学生写提问台词。

- 未联系导师时，直接在对话里列。不要为此新建联系记录，以免发信时被判为已联系。
- 已经联系时，用 `interview.prepare` 传 `contact_id`，从 `items` 找遗漏。学生限定范围时再传 `dimensions`。

例如，学生只能在实验期间集中到场，就列出平时每周要去几天、集中实验期和考试周怎么安排。

## 记录和比较

用 `note.update` 按联系人和来源分条记录。相同话题沿用偏好记录中的维度名。新增省略 `id`，更正传原 `id`。

区分有来源的事实 `fact`、意向 `intention`、明确承诺 `promise` 和待核实的推断 `inference`。保留适用时间和条件。

```json
{"contact_id":"联系人ID","dimension":"出勤","source":"导师 · 面谈","date":"2026-12-23","kind":"intention","text":"希望下学期能让大家自己安排"}
```

```json
{"contact_id":"联系人ID","dimension":"出勤","source":"在读组员 · 私聊","date":"2026-12-24","kind":"fact","text":"本学期实验期外也每天到场","remarks":"下学期是否变化未知"}
```

用 `compare` 并列已有联系人。下面只比较两位导师的出勤和独立选题情况。

`{"contact_ids":["甲的ID","乙的ID"],"dimensions":["出勤","独立选题"]}`

省略 `contact_ids` 就显示全部。没指定比较项时，优先使用 `profile.compare_dimensions`，否则从已确认偏好和现有记录中归纳。用 `profile.update` 或「课题组对比 → 设置对比」可保存默认比较项。未联系的组直接用已有资料在对话里比较。

按学生指定顺序并列原话、来源、时间、偏好及例外。`unknown` 表示没有记录。只有意向时，能否落实也还不清楚。

`needs_review` 提醒你核对说法。上例中，导师说下学期的打算，组员说本学期的要求，两句话可以同时成立。只有确实矛盾或违反学生明确条件时才标 `conflict:true`，写明和哪一点冲突。保留分歧，不打分、排名、估算录取概率或替学生决定。
