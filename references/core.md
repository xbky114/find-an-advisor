# 本地命令与面板

## 运行命令

在学生的工作目录运行命令。其他手册里写的 `python -m advisor <命令>` 是简写：

- Windows（PowerShell）：用技能目录下的 `advisor.cmd`，如 `& $faa context`。
- 其他系统：用专用环境的 Python 运行 `python "/实际技能目录/run.py" context`。

写入时传一个 UTF-8 JSON 对象。用 `-` 从标准输入读取，或传私有临时文件的路径。比如学生明确更正年级后，运行 `'{"grade":"大三"}' | & $faa profile.update -`。示例中的 ID 换成实际值。

成功时返回结果。失败通常返回 `{"error":"…"}` 和非零退出码。`mail.check` 退出码为 1 时也要读检查报告。

## 使用面板

运行 `& $faa` 或 `python "/实际技能目录/run.py"`，程序会选端口并尝试打开浏览器。要固定端口，可运行 `python -m advisor serve --port 8765` 后打开[本机面板](http://127.0.0.1:8765/)。端口占用就换一个。

## 读取和更新

`context` 返回 `profile`、`preferences` 和 `interests`。新档案的 `profile` 是 `{}`。

下例读取档案和已有体验。

```powershell
$faa = '<实际技能目录>\advisor.cmd'   # 换成当前 SKILL.md 同目录下的 advisor.cmd 绝对路径
$OutputEncoding = [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
& $faa context
& $faa state | ConvertFrom-Json | Select-Object -ExpandProperty experiences
```

需要完整记录时查 `state`，结果太长就在本机筛选。`profile` 和 `coverage_summary` 是对象，后者汇总各院系完成情况和失败总数。其他字段都是数组。

新增偏好、兴趣、体验、联系人或交流笔记时省略 `id`，修改时传原 `id`。未传字段保持不变；**但数组字段（如 `projects`、`attachments`）会整体替换**，修改前需先读最新记录并合并后再写回。每次保存独立生效，返回整条记录。

## 命令速查

各命令的完整入参与业务流程见对应手册，这里只列用途。

| 命令 | 作用 | 详参 |
|---|---|---|
| `context` | 读取档案、偏好和兴趣（不含历史） | 本页 |
| `state` | 读取工作区全部记录与覆盖汇总 | 本页 |
| `serve` | 启动本地 Web 面板（支持 `--port`） | 本页 |
| `profile.update` | 新建或更新学生基本资料与项目经历 | [profile.md](profile.md) |
| `preference.update` | 新增或修改选组偏好 | [preferences.md](preferences.md) |
| `interest.update` | 记录或更新研究方向兴趣 | [explorer.md](explorer.md) |
| `experience.update` | 创建或更新科研体验进度与感受 | [explorer.md](explorer.md) |
| `discovery.crawl` | 按采集计划抓取院系教师目录与主页 | [discovery.md](discovery.md) |
| `discovery.import` | 导入本地 HTML 快照以离线解析目录 | [discovery.md](discovery.md) |
| `discovery.read` | 分批读取待复核的导师原始网页资料 | [discovery.md](discovery.md) |
| `discovery.review` | 提交导师逐方向命中判断、摘要与引文 | [discovery.md](discovery.md) |
| `discovery.rematch` | 对已有院系追加新方向并重新待复核 | [discovery.md](discovery.md) |
| `discovery.add` | 手工登记学生直接提供的导师 | [discovery.md](discovery.md) |
| `discovery.update` | 按学生要求修改导师资料、备注、收藏或撤销修改 | [discovery.md](discovery.md) |
| `materials.create` | 发起简历/汇报/套磁信任务，或提交成品登记 | [materials.md](materials.md) |
| `materials.register` | 登记已有文件（简历、成绩单等）为附件 | [materials.md](materials.md) |
| `materials.skill` | 获取内置第三方技能（CV/PPT/面试）的入口路径 | [materials.md](materials.md) / [interview.md](interview.md) |
| `mail.template` | 创建或修改邮件模板（也可从 `模板.txt` 读回） | [mail.md](mail.md) |
| `mail.finalize` | 确认并定稿指定版本的邮件模板 | [mail.md](mail.md) |
| `mail.prepare` | 按定稿模板和导师名单生成逐人草稿 | [mail.md](mail.md) |
| `mail.update` | 修改单封草稿的地址、称谓、正文或附件 | [mail.md](mail.md) |
| `mail.attachments` | 为多封草稿批量替换或清空附件 | [mail.md](mail.md) |
| `mail.review` | 逐封核对草稿并生成一次性 `review_id` | [mail.md](mail.md) |
| `mail.export` | 将草稿导出为可编辑的 `.eml` 文件 | [mail.md](mail.md) |
| `mail.check` | 检查本地邮箱 MCP 配置、白名单及可选 SMTP 登录 | [mail-setup.md](mail-setup.md) |
| `mail.send` | 凭确认后的 `review_id` 向合格草稿逐人发信 | [mail.md](mail.md) |
| `mail.sync` | 按数据库已发记录重建本地 `记录表.csv` | [mail.md](mail.md) |
| `contact.update` | 新增或更新导师联系状态与面试安排，或补登手动发信 | [interview.md](interview.md) |
| `contact.reply` | 录入导师回信并记录态度（`positive/negative/unclear`） | [interview.md](interview.md) |
| `note.update` | 分维度、分来源记录交流中获知的课题组信息 | [interview.md](interview.md) |
| `interview.prepare` | 对照偏好与已有记录，列出进组前仍待了解的事项 | [interview.md](interview.md) |
| `compare` | 按维度并列对比多个已联系课题组的信息与分歧 | [interview.md](interview.md) |
