# 简历、科研汇报和套磁信

学生只问准备得怎么样，就根据事实指出最值得补的内容。`materials.consult` 只返回 `discussion`。已有文件要随信发，直接[登记附件](#已有成品用作附件)。

## 启动写作

学生明确要制作时，用 `python -m advisor materials.create request.json` 创建任务。每份简历、每份汇报各建一个任务，同一批信共用一个。

| 字段 | 填什么 |
|---|---|
| `kind` | 简历 `cv`、汇报 `ppt`、套磁信 `letter`。 |
| `requirements` | 原样保留学生的要求，包括换行和限制。群发只写共同要求，稍后再选收件人。 |
| `sources` | 用数组列出获准参考的文件路径或链接。材料含无关隐私时，只提供必要片段。 |
| `language` | 默认 `zh`，英文用 `en`。套磁信也支持 `bilingual`。 |
| `project_name` | 简历和汇报可取简短名称，日期由程序补上。 |
| `teacher_id` | 为一位导师制作时可传。使用专属附件时必填，群发省略。 |
| `attachments` | 只在写信时传本次选中的附件 ID 数组，没选就传 `[]`。 |

### 先看返回状态

首次提交不传跳过参数。收到 `awaiting_content` 和 `task_id` 就可以制作。收到 `awaiting_project_confirmation` 说明还有经历待确认，任务尚未创建。

对照 `pending_projects` 和最新档案，按[经历确认](profile.md#经历确认)一次列出疑点。问过且没变的项目沿用本人答复。学生还没回应就等。

- 本人确认或更正后，先保存并读回。全部确认就重试原请求。
- 学生只回答了一部分，接下来只问仍需本人决定的项目。
- 本人明确暂缓使用或同意本次略过其余经历，重试时加 `skip_pending_projects:true`，并将 `expected_updated_at` 设为刚核对的 `profile.updated_at`。档案有变先核对差异。

告诉学生本次略过了什么。保留原确认状态，不从参考资料补回这些经历。下次独立制作时再问。

## 把简历和汇报交给上游技能

打开 `entry` 指向的 `SKILL.md`，按上游指引完成制作。传入原始要求、授权资料和 `workspace`。从 `student` 和可选的 `teacher` 中选取相关事实，保留本人分工和成果进度，排除选组偏好、私人笔记、旧申请目标和其他导师的资料。

选流程、定模板、制作、审核和导出都由上游负责。需要学生选择时等本人决定。启动失败时按[第三方清单](../third_party/README.md)恢复。未完成就说清卡在哪里，不登记临时文件。

### 中英文简历

把空目录 `workspace` 交给 cv-skill，`root` 即 `CV_SKILL_ROOT`。上游完成审核并交付 `output/resume.pdf` 和配套源码后，用 `materials.create -` 登记。

`{"task_id":"本次任务 ID","result":{"reviewed":true}}`

默认只交付 PDF。学生需要源码时提供 `tex_path` 和 `class_path` 指向的文件。

### 科研汇报

PPT Master 的 `SKILL_DIR` 是返回的 `root`。用 `workspace` 的父目录作项目位置，最后一级目录名作项目名，保留日期。由 PPT Master 创建项目。

上游导出后，用 `materials.create -` 登记项目内的 PPTX。填实际文件的绝对路径或相对 `workspace` 的路径。

`{"task_id":"本次任务 ID","result":{"path":"exports/项目汇报.pptx"}}`

### 交付

登记成功后，用返回的 `path` 给学生文件链接，原 `task_id` 随即失效。若因档案或导师资料变化无法登记，核对最新事实后重新发起制作。

## 套磁信

打开 `template` 指向的[套磁信模板](email-template.md)。如果学生没有指定写法，**写信前必须完整阅读模板，严格按模板逐段撰写。** 学生明确要求改动的部分按其要求处理。别照抄示例中的个人信息。群发共用一份主题和正文，每句话都要适用于全批，无需逐人查论文。

根据 `student` 和授权资料写经历，分清主导和参与、投稿和录用。没有科研经历可写相关学习或实践。写信只用附件名和类型，另获准作为 `sources` 时才读内容。

`result.subject` 用一行写主题。`result.body` 从问候语写到署名，省去示例中的收件人称谓、提示和占位符。生成逐人草稿时系统会加称谓。英文按英文邮件习惯写。双语稿用 `result.primary_language` 指定 `zh` 或 `en`，正文只放主语言，对照稿另给学生。

- **只写信**，把 `task_id` 和 `result` 提交给 `materials.create -`。交付可编辑的 TXT 后结束，即使学生点名了导师也一样。
- **准备联系导师**，把这两个字段放进 `letter`，用 `mail.template` 保存后给学生看稿。不要再向 `materials.create` 提交这封信。

## 已有成品用作附件

只选本人授权随信发出的文件。核对内容、隐藏备注和个人信息。已登记的从 `state.materials` 取原 ID。信稿、简历源码和仅供写作参考的文件不随信发送。

通用附件可在「材料与邮件 → 上传附件」保存副本，也可用 `python -m advisor materials.register attachment.json` 登记。专属文件用命令行传对应的 `teacher_id`，只给这一位导师。

```json
{"kind":"transcript","path":"D:/申请/成绩单.pdf"}
```

| 类型 | 支持格式 |
|---|---|
| `cv` 简历 | PDF、DOCX |
| `transcript` 成绩单 | PDF、DOCX、XLSX、JPG、JPEG、PNG |
| `ppt` 科研汇报 | PPTX、PDF |
| `other` 其他材料，如研究计划、论文或证书 | PDF、DOCX、PPTX、XLSX、JPG、JPEG、PNG |

面板每个文件最多 25 MiB，投递还受邮箱限制。格式检查不能代替内容核对或恶意文件扫描。登记只保存副本，原件改动不会同步。更换文件后需重新登记、选择和审核。
