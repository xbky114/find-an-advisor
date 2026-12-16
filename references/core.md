# 本地命令与面板

## 运行命令

在学生的工作目录运行命令。Windows 下用 PowerShell，路径按实际安装位置调整。下例读取档案和已有体验。

```powershell
$faa = Join-Path $HOME '.agents\skills\find-an-advisor\advisor.cmd'
$OutputEncoding = [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
& $faa context
& $faa state | ConvertFrom-Json | Select-Object -ExpandProperty experiences
```

其他系统用专用环境的 Python，例如 `python "/实际技能目录/run.py" context`。

写入时传一个 UTF-8 JSON 对象。用 `-` 从标准输入读取，或传私有临时文件的路径。比如学生明确更正年级后，运行 `'{"grade":"大三"}' | & $faa profile.update -`。示例中的 ID 换成实际值。

成功时返回结果。失败通常返回 `{"error":"…"}` 和非零退出码。`mail.check` 退出码为 1 时也要读检查报告。

## 独立使用面板

运行 `& $faa` 或 `python "/实际技能目录/run.py"`，程序会选端口并尝试打开浏览器。要固定端口，可运行 `python -m advisor serve --port 8765` 后打开[本机面板](http://127.0.0.1:8765/)。端口占用就换一个。

复用面板前核对工作目录和数据库。使用「材料与邮件」时，确认 `GET /api/state` 中的 `mail_templates` 是数组，空数组也可以。字段缺失或类型不对，在原档案目录启动新版服务后再给学生实际地址。

服务保持运行，学生退出助手后仍能用面板。点「刷新数据」查看更新。按 Ctrl+C 停止服务不影响命令行。

## 读取和更新

`context` 返回 `profile`、`preferences` 和 `interests`，不含历史。新档案的 `profile` 是 `{}`。

面板只显示各页要用的内容。需要完整记录时查 `state`，结果太长就在本机筛选。`profile` 和 `coverage_summary` 是对象，后者汇总各院系完成情况和失败总数。其他字段都是数组。

新增偏好、兴趣、体验、联系人或交流笔记时省略 `id`，修改时传原 `id`。未传的字段保持不变。每次保存独立生效，返回整条记录。

### 操作表

| 用途 | 命令 |
|---|---|
| 档案、偏好、兴趣、体验 | `profile.update`、`preference.update`、`interest.update`、`experience.update` |
| 导师名单 | `discovery.crawl`、`discovery.import`、`discovery.read`、`discovery.review`、`discovery.rematch`、`discovery.add`、`discovery.update` |
| 材料和训练 | `materials.consult`、`materials.create`、`materials.register`、`materials.skill` |
| 邮件模板和草稿 | `mail.template`、`mail.finalize`、`mail.prepare`、`mail.update`、`mail.attachments` |
| 审核、导出和发信 | `mail.review`、`mail.export`、`mail.check`、`mail.send`、`mail.sync` |
| 联系、交流记录和比较 | `contact.update`、`contact.reply`、`note.update`、`interview.prepare`、`compare` |

## 安装与工作目录

只用档案和面板需要 Python 3.11+，完整环境用 Python 3.12，见[准备环境](../README.md#准备环境)。

首次安装时确认一次随附技能的安装位置。给安装命令加 `--scope local` 供本技能使用，或加 `--scope global` 全局使用。自定义目录用 `--skills-dir` 指定。上游技能无法启动时查[第三方清单](../third_party/README.md)。

面板和命令行默认共用当前目录的 `advisor.sqlite3`。只有学生指定时才设置 `FAA_DB`，成品保存在该文件所在目录。读不到原档案时核对[解释器和数据库](../README.md#选定解释器和数据库)、目录和权限。修复后重试，仍有问题就说明原因，不另建空档案。

每人使用独立的私有目录。数据库和文件在本机未加密，勿提交到版本库。不要录入邮件配置或凭据。程序会拒绝常见凭据字段，但无法识别自由文本中的所有秘密。旧字段只在读取时隐藏，数据库里可能仍有原值。
