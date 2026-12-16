# 学生档案、交流与比较

使用 Python 3.11+。工作目录是用户打开的文件夹，默认数据库为当前目录的 `advisor.sqlite3`。以下示例的 `python -m advisor` 代表[技能绝对路径入口](../SKILL.md#命令与面板)，保持工作目录不变。多人共用电脑时分别设置环境变量 `FAA_DB` 为各自私有的 SQLite 文件。数据库和导出文件均含个人信息，保存在本机且未加密，勿提交到版本库。不要录入账号密码、令牌或任何邮件服务配置。

```sh
python -m advisor context
python -m advisor profile.update student.json
python -m advisor state
python -m advisor mail.check
python -m advisor serve --port 8765
```

启动后访问 http://127.0.0.1:8765/ ，保持该进程运行即可脱离 Agent 操作；按 Ctrl+C 停止。端口冲突时改用其他端口。CLI 输入为一个 UTF-8 JSON 对象，文件名可换成 `-` 从标准输入读取。写操作不指定文件时也从标准输入读。`compare` 接受管道传入的筛选条件，在终端无参数运行时直接使用默认条件。成功输出结果对象，错误输出 `{"error":"…"}` 并以非零状态退出。

本地同源页面通过 `GET /api/state` 读取或以 `Content-Type: application/json` 向 `POST /api` 提交 `{"action":"profile.update","data":{"grade":"大三"}}`。面板与 CLI 共享数据库。面板按用途返回精简字段，完整记录用 CLI 读取。网页逐条改经历用 `project.update`，提交 `index`、`expected_updated_at` 和变更字段，由服务端合并，新增时下标等于现有条数。面板还支持 `discovery.update`、`discovery.rematch`。同源邮件请求交给 `advisor.mail.handle_web(action, data)`，收件范围、附件和确认版本由邮件模块校验。采集和生成材料通过 CLI 处理。静态资源放在 `www/`，脚本要用本地独立文件，禁止内嵌脚本。

`POST /api/attachments` 仅接收同源 `application/octet-stream` 文件字节，最大 25 MiB。`X-Attachment-Name` 是经 `encodeURIComponent` 编码的文件名，`X-Attachment-Kind` 是[附件类型](materials.md#已有成品用作附件)。服务端检查格式后生成本地副本和记录 ID。网页不能指定本机路径、命令、账户或服务配置。后续批量选择只传记录 ID。`GET /api/materials/<id>` 仅下载当前工作区内已登记的成品。

`mail.check` 仅限本机 CLI，无需档案和草稿。无参数只检查本机邮件服务，传 `{"smtp":true}` 才会尝试 SMTP 登录。返回 `status`、`issues`、`smtp` 和 `recipient_scope`，阻塞或检查不完整时也会输出报告并以非零状态退出。详见[邮件 MCP 配置与检查](mail-setup.md)。

## 先读再写

保存时会拒绝 `password`、`token`、`api_key` 等常见凭据字段，包括嵌套对象。读取旧档案会隐藏这些字段。原始数据库仍可能含有旧值，且程序无法识别自由文本中的所有凭据。

- `context` 返回 `{profile,preferences,interests}` 的当前值，省略历史和大型名单。首次 profile 为 `{}`。先读此命令，已有资料只需补充。
- `state` 返回 `{profile,preferences,interests,experiences,teachers,coverage,coverage_summary,materials,mail_templates,drafts,contacts,notes}`。profile 和 coverage_summary 为对象，其余为数组。coverage_summary 提供所有院系的覆盖状态、是否完成和失败总数。
- `mail_templates` 保存讨论中或已定稿但尚未生成群发数据的模板。继续改稿前按 `id` 核对 `revision` 和 `status`。按[邮件流程](mail.md)生成群发数据后，改从 `drafts` 读取该批草稿。
- 下表中 `*.update` 直接接收字段，返回保存后的整条记录。除单例 profile 外，新增省略 id，修改传已保存的字符串 id。未提及字段保留，数组整体替换。由系统维护 `updated_at` 和历史，不回传这些字段来覆盖。未知信息留空。每次保存独立生效，不会启动其他任务。
- 更改 `profile.projects` 时，将上次读到的 `profile.updated_at` 作为 `expected_updated_at` 传给 `profile.update`，防止覆盖另一处的修改。详见[经历确认](profile.md#经历确认)和[制作前确认经历](materials.md#制作前确认经历)。

| 操作 | 字段与示例 |
| --- | --- |
| `profile.update` | `{"name":"小林","school":"某大学","major":"电子工程","grade":"大三","courses":["信号与系统"],"projects":[{"name":"原型调试","contribution":"分析误差","methods":"对照测试","result":"完成记录"}],"source":"2025 年简历"}`。可补 email、phone、gpa、rank、skills、language、honors、goals、时间安排等；当前目标只据本人陈述填写。学生跳过偏好讨论时可记录 `skip_preferences: true`。保存 `compare_dimensions` 字符串数组可设置默认比较维度。 |
| `preference.update` | `{"dimension":"出勤","condition":"不能每天坐班","exceptions":"集中实验可以","stage":"学期内","strength":"avoid","origin":"direct","source":"学生原话","confirmed":true}`。strength 为 must / avoid / prefer / undecided。origin 为 direct / scenario / experience / simulation / inference。推断默认未确认，待确认内容不用于准备或比较；确认后另行更新。history 保存修改前的版本和时间。 |
| `interest.update` | `{"direction":"类脑计算","route":"神经形态芯片","reason":"低功耗","familiarity":"入门","attitude":"想了解"}`。只在明确表达兴趣时写入并向学生回显。 |
| `experience.update` | `{"direction":"类脑计算","route":"芯片","sources":["论文、链接等"],"plan":"目标、材料、时间、任务","steps":[{"choice":"换输入","feedback":"输出变化"}],"reflection":"本人感受","delegated":"环境配置","omitted":"硬件实测","unknown":"长期调试","status":"paused"}`。支持 `interest_id` 和简短的 `project_name`。首次保存返回 `workspace`，续做沿用同一目录。记录不会自动修改方向态度或跨任务偏好。 |
| `contact.update` | `{"name":"林老师","email":"lin@example.org","status":"contacted","interview_at":"2026-12-28T10:00+08:00","next_step":"整理汇报","remarks":"线上"}`。也可指定 teacher_id 引用名单中的导师。手动发出已导出的邮件后，按学生实际确认的草稿传 `{"draft_id":"对应草稿 ID"}`，同步该批记录表。 |
| `contact.reply` | `{"contact_id":"已有联系记录的 id","text":"下周聊聊","sentiment":"positive","date":"2026-12-16","source":"邮件"}`。也可传 teacher_id，自动复用唯一关联记录，有多条时请指定 contact_id。尚未联系过的导师可用 name 或 teacher_id 建档。sentiment 为 positive / unclear / negative，默认 unclear。positive 将 contacted 转为 following，保留已安排的面试及后续阶段。含义不明时只保留原文。返回含 replies 数组的联系记录。 |
| `note.update` | `{"contact_id":"联系记录 id","dimension":"出勤","text":"通常每周三天","source":"在读组员","date":"2026-12-16","kind":"fact","remarks":"考试周另议","conflict":true}`。kind 为 fact / intention / promise / inference。不同来源各新增一条；conflict 标注已经发现的冲突，未知时不填。 |

## 面试与横向比较

- `interview.prepare` 输入 `{"contact_id":"…"}`，返回 `{contact,items}`。items 中每项为 `{dimension,reason,preferences,notes}`，仅列与已确认偏好、已有交流相关的待了解事项，供学生增删。可指定 `dimensions` 数组限制清单范围。项目追问等使用 context 的事实另行准备。
- `compare` 可输入 `{"contact_ids":["…","…"],"dimensions":["出勤","指导频率"]}`。未选联系人时显示全部；未提供维度时先用 profile.compare_dimensions，否则从已确认偏好和已记录的事项中归纳。返回 `{contacts,rows}`。每行 `{dimension,preferences,cells}`。每格 `{contact_id,notes,unknown,conflict,needs_review}`，不同来源的记录并列。无记录时 unknown 为真；已标冲突时 conflict 为真；说法不一时 needs_review 为真，须核对原文，不自动下结论。没有评分或排序。
