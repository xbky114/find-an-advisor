# 本地命令与面板

## 运行命令

在学生的工作目录运行命令，或加 `--dir <工作区目录>` 从任意目录定位工作区。其他手册里写的 `python -m advisor <命令>` 是简写：

- **首选（已全局安装 `advisor`）**：直接运行 `advisor <命令>`，如 `advisor context`、`advisor context --dir "<工作区路径>"`。
- **回退（未安装全局命令）**：
  - Windows（PowerShell）：用当前 `SKILL.md` 同目录下的 `advisor.cmd`，如 `& $faa context`。
  - 其他系统：用安装寻师手册的 Python 环境运行 `python "/实际技能目录/run.py" context`。

写入时传一个 UTF-8 JSON 对象。用 `-` 从标准输入读取，或传私有临时文件的路径。比如学生明确更正年级后，运行 `'{"grade":"大三"}' | advisor profile.update -`（回退入口同理）。示例中的 ID 换成实际值。

成功时返回结果。失败通常返回 `{"error":"…"}` 和非零退出码。`mail.check` 退出码为 1 时也要读检查报告。

## 使用面板与工作区切换

运行 `advisor`（未装全局命令时运行 `& $faa` 或 `python "/实际技能目录/run.py"`），程序会自动选端口并尝试打开浏览器；Windows 安装后也可直接双击桌面上的“寻师手册”快捷方式启动。要固定端口，可运行 `advisor serve --port 8765`（支持 `--dir <路径>`）后打开[本机面板](http://127.0.0.1:8765/)，端口占用就换一个。

- **自动工作区解析**：启动面板时按 `--dir` 参数 → `FAA_DB` 环境变量 → 当前目录已有 `advisor.sqlite3` → 最近使用过的有效工作区依次定位；全机尚无工作区时进入引导态，不会在空目录、桌面或技能目录静默创建空数据库。
- **面板内切换工作区**：侧边栏顶部展示当前工作区名称与路径，可点击侧边栏「切换」按钮切换到其他历史工作区、移除已失效的历史记录，或选择“打开或新建其他目录”在不重启服务的情况下切换。

## 读取和更新

`context` 返回 `profile`、`preferences` 和 `interests`。新档案的 `profile` 是 `{}`。

下例读取档案和已有体验（优先用全局命令 `advisor`，未安装时将 `advisor` 替换为 `$faa`）：

```powershell
$OutputEncoding = [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
advisor context
advisor state | ConvertFrom-Json | Select-Object -ExpandProperty experiences

# 未安装全局命令时的回退入口：
# $faa = '<实际技能目录>\advisor.cmd'   # 换成当前 SKILL.md 同目录下的 advisor.cmd 绝对路径
# & $faa context
```

需要完整记录时查 `state`，结果太长就在本机筛选。`profile` 和 `coverage_summary` 是对象，后者汇总各院系完成情况和失败总数。其他字段都是数组。

新增偏好、兴趣、体验、联系人或交流笔记时省略 `id`，修改时传原 `id`。未传字段保持不变；**但数组字段（如 `projects`、`attachments`）会整体替换**，修改前需先读最新记录并合并后再写回。每次保存独立生效，返回整条记录。

## 命令速查

各命令的完整入参与业务流程见对应手册，这里只列用途。

| 命令 | 作用 | 详参 |
|---|---|---|
| `context` | 读取档案、偏好和兴趣（不含历史） | 本页 |
| `state` | 读取工作区全部记录与覆盖汇总 | 本页 |
| `serve` | 启动本地 Web 面板（支持 `--port`、`--dir`） | 本页 |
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
