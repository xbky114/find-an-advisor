# 简历、科研汇报和套磁信

学生只问“准备得怎么样”时，直接根据已有事实指出最值得补的内容，不用建任务。已有文件要随信发，直接[登记附件](#已有成品用作附件)。

## 启动写作

明确要制作时，用 `python -m advisor materials.create request.json` 创建任务。每份简历、每份汇报各建一个任务，同一批套磁信共用一个。

| 字段 | 填什么 |
|---|---|
| `kind` | 简历 `cv`、汇报 `ppt`、套磁信 `letter`。 |
| `requirements` | 原样保留学生要求，包括换行和限制。群发只写共同要求，后面再选收件人。 |
| `sources` | 获准参考的文件路径或链接数组。 |
| `language` | 默认 `zh`，英文 `en`；套磁信也支持 `bilingual`。 |
| `project_name` | 简历和汇报可选简短名称，日期由程序自动补上。 |
| `teacher_id` | 给单人制作时可传；用到该导师专属附件时必填，群发不传。 |
| `attachments` | 只在写信时传已选附件 ID 数组，不附文件传 `[]`。 |

### 先看返回状态

首次调用不传跳过参数。返回 `awaiting_content` 和 `task_id` 即可开始制作；返回 `awaiting_project_confirmation` 说明档案里还有待确认经历，任务尚未创建：

- 对照 `pending_projects` 和最新档案，按[经历确认](profile.md#经历确认)列出疑点，等学生答复。
- 学生确认或更正后，先保存档案再重发原请求。
- 学生明确本次暂缓使用或同意跳过时，重试传 `skip_pending_projects:true` 和刚核对的 `expected_updated_at`（即 `profile.updated_at`）。告诉学生本次略过了哪些经历，别从参考资料里补回来。

## 把简历和汇报交给上游技能

打开返回的 `entry`（`SKILL.md`），按上游流程完成选模板、制作、审核和导出。把原始要求、授权资料和 `workspace` 传给上游。只用任务返回的 `student` 和可选 `teacher` 里的事实，别从对话或笔记里带入选组偏好、私人笔记、旧申请目标或其他导师的信息。

上游需要学生拍板的地方等本人决定。遇到上游启动失败或环境缺失（如简历缺 `xelatex`/中文字体、技能包损坏），直接说明卡在哪里，必要时在当前技能目录运行 `python install.py` 重新离线安装。

### 中英文简历

把空目录 `workspace` 交给 `cv-skill`，`root` 即 `CV_SKILL_ROOT`。上游完成审核并生成 `output/resume.pdf` 和源码后，用 `materials.create -` 登记：

```json
{"task_id":"本次任务 ID","result":{"reviewed":true}}
```

默认只交付 PDF。学生要源码时，再提供返回的 `tex_path` 和 `class_path`。

### 科研汇报

`PPT Master` 的 `SKILL_DIR` 为返回的 `root`。用 `workspace` 的父目录作项目位置，最后一级目录名作项目名（保留日期），由 PPT Master 创建并导出。

导出后，用 `materials.create -` 登记项目内的 PPTX（填绝对路径或相对 `workspace` 的路径）：

```json
{"task_id":"本次任务 ID","result":{"path":"exports/项目汇报.pptx"}}
```

登记成功后，把返回的 `path` 发给学生。如果中途档案或导师资料有变动导致登记被拒，核对最新事实后重做。

## 套磁信

打开返回的 `template`（[套磁信模板](email-template.md)）。学生没指定写法时，**动笔前必须完整读完模板，严格按模板逐段撰写**；学生明确要求改的地方按其要求处理，别带入示例里的个人信息。群发共用一份主题和正文，每句话都要适用于全批，不用逐人查论文。

经历只依据 `student` 和授权资料，分清主导和参与、投稿和录用；没有科研经历可写相关课程或实践。写信时只凭附件名称和类型提附件，没作为 `sources` 授权就不读附件正文。

`result.subject` 写一行主题；`result.body` 从问候语写到署名，不要写收件人称谓、Markdown 标题和占位符（生成逐人草稿时会自动加称谓）。英文按英文邮件习惯写；双语稿用 `result.primary_language` 指定 `zh` 或 `en`，正文只放主语言，对照稿另给学生。

- **只写信**：把 `task_id` 和 `result` 提交给 `materials.create -`，交付可编辑 TXT 即结束，就算学生点名了某位导师也一样。
- **准备联系导师**：把这两项放进 `letter`，交给 `mail.template` 保存后走[联系导师](mail.md)流程，不要再交回 `materials.create`。

## 已有成品用作附件

只登记学生同意随信发出的文件。已在库里的直接从 `state.materials` 取原 ID；套磁信正文、简历源码和仅供写作参考的文件不作为附件。

通用附件可在面板「材料与邮件 → 上传附件」保存（单个上限 25 MiB），也可用 `python -m advisor materials.register attachment.json` 登记。导师专属附件必须用命令行传 `teacher_id`。

```json
{"kind":"transcript","path":"D:/申请/成绩单.pdf"}
```

| 类型 | 支持格式 |
|---|---|
| `cv` 简历 | PDF、DOCX |
| `transcript` 成绩单 | PDF、DOCX、XLSX、JPG、JPEG、PNG |
| `ppt` 科研汇报 | PPTX、PDF |
| `other` 其他材料（研究计划、论文、证书等） | PDF、DOCX、PPTX、XLSX、JPG、JPEG、PNG |

登记保存的是本机独立副本，原件改动不会同步；更换文件后需重新登记。
