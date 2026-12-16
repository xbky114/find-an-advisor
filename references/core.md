# 学生档案、交流与比较

## 命令与面板

在用户打开的工作目录，用技能程序的绝对路径执行各手册中的操作。`python -m advisor` 是这个入口的简写。技能根目录是 `SKILL.md` 所在的文件夹。首次安装、找不到解释器或读不到原档案时见[安装与工作目录](#安装与工作目录)。

Windows 用 PowerShell。下面假设安装在默认位置，路径不同时按实际位置替换。前两行设置程序路径和编码，后面的操作按需执行。

```powershell
$faa = Join-Path $HOME '.agents\skills\find-an-advisor\advisor.cmd'
$OutputEncoding = [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
& $faa context
& $faa state | ConvertFrom-Json | Select-Object -ExpandProperty experiences
# 仅演示如何提交本人明确更正的字段
'{"grade":"大三"}' | & $faa profile.update -
```

其他系统用专用环境的 Python，例如 `python "/实际技能目录/run.py" context`。输入输出用 UTF-8。写操作接收一个 JSON 对象，优先用 `-` 从标准输入读取，省略文件名也读标准输入。需要文件时放在私有临时目录，如 `python -m advisor profile.update student.json`。`compare` 可从管道接收筛选条件，在终端无参数运行时采用默认条件。

成功时返回结果对象。失败一般返回 `{"error":"…"}` 并以非零状态退出。`mail.check` 仅供本机命令行使用，不需要档案和草稿。无参数只查本地配置，显式传 `{"smtp":true}` 才可能尝试登录。检查受阻或不完整时，退出码非零仍有报告，按[检查结果](mail-setup.md#检查结果)解读 `status`、`issues`、`smtp` 和 `recipient_scope`。

### 独立使用面板

1. 从同一工作目录运行 `& $faa` 或 `python "/实际技能目录/run.py"`。交互式启动会尝试打开浏览器，使用系统分配的本机端口。也可用 `python -m advisor serve --port 8765` 后访问 [本机面板](http://127.0.0.1:8765/)，端口占用就换一个。
2. 复用已有面板前核对工作目录和数据库。提供「材料与邮件」入口前，确认本机 `GET /api/state` 返回的 `mail_templates` 是数组，空数组也有效。缺少该字段或类型不对时，从原档案所在目录另起新版服务，核对后给学生实际地址。
3. 保持服务进程运行，退出助手后学生仍可使用面板。对话中有更新时，点「刷新数据」查看。按 Ctrl+C 停止服务，命令行仍可用。

## 先读再写

- `context` 返回 `{profile,preferences,interests}`，不含偏好历史和大型名单。新档案的 `profile` 为 `{}`。已有资料只补充或更正。
- `state` 返回 `{profile,preferences,interests,experiences,teachers,coverage,coverage_summary,materials,mail_templates,drafts,contacts,notes}`。`profile` 和 `coverage_summary` 是对象，后者汇总全部院系的覆盖状态、是否完成和失败总数。其余字段是数组。结果较大时先在本地筛选，不能把截断的输出当成全部记录。
- 续改邮件模板从 `mail_templates` 按 `id` 核对 `revision` 和 `status`。按[邮件流程](mail.md)生成群发数据后，从 `drafts` 读取该批草稿。
- 下表的更新操作返回保存后的整条记录。`profile` 只有一份。其他 `*.update` 新增时省略 `id`，修改时传已有的字符串 `id`。示例中的 ID 换成实际返回值。只传变更字段，没提到的字段保留，未知信息留空。系统维护 `updated_at` 和历史，别用旧值覆盖。
- 数组会整体替换。保存前读最新记录，合并面板和对话中的改动。用 `profile.update` 修改 `projects` 时另传 `expected_updated_at`，值取自刚读取的 `profile.updated_at`。版本冲突就重读并核对差异。每次保存独立生效，核对返回结果，不自动启动下一项任务。

### 操作表

| 操作 | 字段与示例 |
|---|---|
| `profile.update` | `{"name":"小林","school":"某大学","major":"电子工程","grade":"大三","courses":["信号与系统"],"source":"本人本次口述"}`。可补 `email`、`phone`、`gpa`、`rank`、`skills`、`language`、`honors`、`goals`、`schedule` 等。`projects` 见[经历确认](profile.md#经历确认)。`skip_preferences` 是布尔值，`compare_dimensions` 是默认比较维度的字符串数组。 |
| `preference.update` | 每项用 `dimension` 标明维度，`condition`、`exceptions`、`stage` 保留条件、例外和适用阶段。`strength`、`origin`、`source` 和 `confirmed` 的取值见[记录和更正](preferences.md#记录和更正)。`history` 保存修改前的版本和时间。 |
| `interest.update` | `{"direction":"类脑计算","route":"神经形态芯片","reason":"低功耗","familiarity":"入门","attitude":"想深入了解"}`。只填本人说过的部分。 |
| `experience.update` | 新增时传 `direction`、简短的 `project_name` 和已有的 `interest_id`（如有）。首次保存返回 `workspace`，续做沿用原目录。方案、步骤、感受与进度的完整示例见[记录、暂停与复盘](explorer.md#记录暂停与复盘)。 |
| `contact.update` | `{"id":"联系记录 ID","name":"林老师","email":"lin@example.org","status":"scheduled","interview_at":"2026-12-28T10:00+08:00","next_step":"整理汇报","remarks":"线上"}`。也可用 `teacher_id` 引用名单中的导师。学生确认已手动发出某份导出草稿后，传 `{"draft_id":"对应草稿 ID"}` 同步该批[记录表](mail.md#本地文件)。 |
| `contact.reply` | `{"contact_id":"联系记录 ID","text":"下周聊聊","sentiment":"positive","date":"2026-12-16","source":"邮件"}`。也可传 `teacher_id`，自动复用唯一关联记录，有多条时指定 `contact_id`。此前没有联系记录可用 `name` 或 `teacher_id` 新建。`sentiment` 取 `positive`、`unclear`（默认）或 `negative`。返回含 `replies` 数组的联系记录。`positive` 只将 `contacted` 转为 `following`，保留已安排的面试及后续阶段。 |
| `note.update` | `{"contact_id":"联系记录 ID","dimension":"出勤","text":"通常每周三天","source":"在读组员","date":"2026-12-16","kind":"fact","remarks":"考试周另议","conflict":true}`。`kind` 取 `fact`、`intention`、`promise` 或 `inference`。不同来源各新增一条。已发现冲突才标 `conflict`，未知时不填。 |

## 面试与横向比较

- `interview.prepare` 输入 `{"contact_id":"…"}`，可用 `dimensions` 数组限定范围。返回 `{contact,items}`，每项是 `{dimension,reason,preferences,notes}`，供学生增删待了解事项。项目追问依据 `context` 中的事实另行准备。
- `compare` 可输入 `{"contact_ids":["…","…"],"dimensions":["出勤","指导频率"]}`。未选联系人时显示全部。未提供维度时先用 `profile.compare_dimensions`，否则从已确认偏好和已有记录中归纳。返回 `{contacts,rows}`，每行是 `{dimension,preferences,cells}`，每格是 `{contact_id,notes,unknown,conflict,needs_review}`。不同来源并列。无记录时 `unknown` 为真，已标冲突时 `conflict` 为真，原文不同则 `needs_review` 为真。核对原话后再判断，保留分歧，不评分或排序。

## 面板接口

面板和命令行共享数据库。面板只返回对应页面需要的字段，取完整记录用命令行。采集和制作材料也用命令行。

- 同源页面通过 `GET /api/state` 读取，向 `POST /api` 提交 `Content-Type: application/json`，例如 `{"action":"profile.update","data":{"grade":"大三"}}`。
- 面板逐条修改经历用 `project.update`，提交 `index`、`expected_updated_at` 和变更字段，由服务端合并。新增时下标等于现有条数。面板也支持 `discovery.update` 和 `discovery.rematch`。
- 同源邮件请求由 `advisor.mail.handle_web(action, data)` 处理。邮件模块校验收件范围、附件和确认版本。网页不能指定本机路径、命令、账户或服务配置。
- `POST /api/attachments` 仅接收同源 `application/octet-stream` 文件字节，最大 25 MiB。`X-Attachment-Name` 是经 `encodeURIComponent` 编码的文件名，`X-Attachment-Kind` 是[附件类型](materials.md#已有成品用作附件)。服务端检查格式后生成本地副本和记录 ID，后续批量选择只传 ID。`GET /api/materials/<id>` 仅下载当前工作区已登记的成品。
- 静态资源放在 `www/`，脚本用本地独立文件，禁止内嵌脚本。

## 安装与工作目录

**安装。** 只使用档案和面板时，Python 3.11+ 即可，完整环境按[准备环境](../README.md#准备环境)使用 Python 3.12。安装时只问一次，随包的简历、PPT Master 和模拟面试技能是仅供本技能使用（`local`），还是注册到全局技能目录（`global`）。由安装者或助手调用 `install.py --scope local` 或 `install.py --scope global`，使用其他技能目录时传 `--skills-dir`。三个源码包均已随附，不要求学生另装，启动时不下载。第三方技能启动失败按[第三方清单](../third_party/README.md)恢复。

**找回原档案。** 核对[解释器和数据库](../README.md#选定解释器和数据库)、目录和读写权限，修复后重试原命令。默认数据库是工作目录下的 `advisor.sqlite3`。学生明确指定 `FAA_DB` 时，面板和命令行都用该文件，文件所在目录存放产物。多人共用电脑时各用私有工作目录，需指定数据库时分别设置私有文件。读不到原有记录就说明具体阻碍，不另建空档案替代。

**存放文件。** 报告放在 `advisors_info/`，简历在 `CV/`，汇报在 `PPT/`，邮件按批保存在 `email_drafts/`，另行登记的成绩单等在 `附件库/`，科研体验用 `experience/`。用简短、有意义的名字，避免随机编号，实际路径以各操作返回值为准。

**保护资料。** 数据库和导出文件留在本机，未加密，勿提交到版本库。不要录入密码、令牌或邮件服务配置。保存时会拒绝 `password`、`token`、`api_key` 等常见凭据字段，包括嵌套字段。读取时会隐藏旧记录中的这些字段，原始数据库仍可能保留旧值，程序也无法识别自由文本中的所有凭据。
