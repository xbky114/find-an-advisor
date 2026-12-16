# 寻师手册 · Find an Advisor

给想体验科研、找导师或比较课题组的本科生。和助手对话，或者自己打开本地面板，都能用同一份记录。**已有环境的 Windows 用户，双击 [advisor.cmd](advisor.cmd) 即可打开面板**，无需先启动 Agent。保留命令窗口，按 Ctrl+C 停止服务。窗口里会显示本次地址，可手动复制到浏览器。

## 从现在想做的事开始

将整个目录放在 Agent 的技能目录下，例如 `~/.agents/skills/find-an-advisor/`，保留 [SKILL.md](SKILL.md)、子目录及资源。让支持本地技能的 Agent 加载 `find-an-advisor`，也可直接指向该入口文件。第一次可以给旧简历、项目材料、成绩单、个人主页，或只用几句话介绍自己。对话例子如下。

| 可以这样说 | 你会得到什么 |
|---|---|
| “这是我去年的简历。我现在大三了。” | [档案](references/profile.md)里更新有依据的经历，旧的申请目标不会触发新任务。 |
| “我对机器人控制有兴趣，给我一次半小时的体验，计算你帮我做。” | [研究探索](references/explorer.md)提供可核查的材料、长期工作节奏、可选择的操作、可选实操和复盘。中途能暂停。 |
| “帮我找清华大学做类脑计算的老师。” | [导师名单](references/discovery.md)按院系汇总，能看命中、未命中、信息不足、原始证据和未覆盖范围。 |
| “帮我做英文 CV，再按项目原图做三页科研汇报，最后一页讲失败案例。” | [材料流程](references/materials.md)使用已有事实和原始要求，交付可打开的文件。 |
| “给本次命中者写套磁信，去掉我已联系的两位，只生成草稿。” | [材料与邮件](references/mail.md)逐封编辑、批量审核。确认发送前不会投递。 |
| “导师约我聊聊项目。先模拟面试，再列我需要了解的事。” | [面试跟进](references/interview.md)记录安排、练习回答。面板按自定义维度对比不同来源与未知项，由你自己决定。 |

**找导师只需学校和方向，可一次多选。** 即使有简历，初筛也只看研究内容。额外调查由你指定对象和范围。面板默认按院系列出命中者，切换到全部可复查其他老师。点姓名查看每个方向的理由、原文链接或资料缺口。个人主页优先打开经核实的本人学术主页，其次是院系教师详情页。只有目录时单独注明。修改某个字段后，更新资料仍保留该项修改和收藏，撤销修改可恢复最新资料。

面板可编辑档案、经历、偏好、兴趣和体验，浏览与修正名单、重新匹配、新建或审核邮件、登记回信与交流记录。对话更新后点“刷新数据”。实际查网站、全员语义复核、执行研究体验、制作个性化材料和模拟面试需要具备相应能力的 Agent。独立面板中的重新匹配只做本地预筛。新建草稿默认用通用正文，编辑时可套用给该导师写的信，仍需逐封核对。

## 准备环境

只查导师和使用面板时，在 Python 3.12 环境安装 `python -m pip install requests beautifulsoup4 playwright`，动态网页另需下面的浏览器。此流程无需安装第三方技能。需要兼容 Excel 时再[按需导出](references/discovery.md#按需导出兼容-excel)，缺邮箱等受限记录仍保留在面板。

完整流程用 Python 3.12，以下安装命令在本目录执行。已有 `find-an-advisor` 环境时跳过创建。仅使用档案和本地面板可用 Python 3.11+ 标准库启动。需要重新匹配、浏览器采集、材料或邮件服务时使用完整环境。

```powershell
conda create -n find-an-advisor python=3.12 pip
conda activate find-an-advisor
python -m pip install -r requirements.txt
python -m advisor.upstreams install
python -m advisor context
```

没有 Conda 时可用 `python -m venv .venv` 创建环境，激活后执行后三条。Windows 对应 `.\.venv\Scripts\Activate.ps1`，macOS 和 Linux 用 `source .venv/bin/activate`。完整依赖见 [requirements.txt](requirements.txt)，其中包含[材料依赖](third_party/requirements.txt)。

- **第三方技能。** 四个固定版本的源码包随目录提供，首次安装还需联网下载并校验 PPT Master。离线 ZIP 安装、可选依赖、字体和许可证见[来源清单](third_party/README.md)。安装或查询来源不会执行写作或发信。执行相应任务时助手才打开上游入口和资料、调用对应脚本。`python -m advisor.upstreams refresh` 可更新 GitHub Star 统计。
- **浏览器。** 动态目录需要 Playwright。Windows 有 Edge 时可直接使用。其他环境运行 `python -m playwright install chromium`。网站限制、不可达页面和无法确定的总数都会影响覆盖情况，先看报告中的具体缺口。
- **发信。** 默认不配置账户，可以导出可编辑的 `.eml`。需要投递时按[本机邮件说明](references/mail.md#选配本机邮件服务)单独配置服务并从同一环境重启面板。服务端通过 uvx 隔离运行。密码或授权码只在服务自己的账户界面输入。面板不自动读信。

## 选定解释器和数据库

Windows 的 `advisor.cmd` 优先用环境变量 `FAA_PYTHON` 指定的完整路径，其次查当前用户 `.conda\environments.txt` 中名为 `find-an-advisor` 的环境，最后找技能目录的 `.venv`。找不到时在 PowerShell 中显式指定，例如本机环境可用以下命令。路径不同请按实际位置替换。`context` 输出已保存档案，不会写入示例数据。

```powershell
$env:FAA_PYTHON = 'D:\minicondae\envs\find-an-advisor\python.exe'
.\advisor.cmd context
.\advisor.cmd
```

其他系统在专用环境运行 `python run.py`。交互式启动时自动尝试打开浏览器，使用系统分配的本机端口。也可固定地址运行 `python -m advisor serve --port 8765`，手动打开 [本地面板](http://127.0.0.1:8765/)。从其他目录调用时用 `python "/实际技能目录/run.py" context` 或 `& '实际技能目录\advisor.cmd' context`，所有操作见[本地命令说明](references/core.md)。

- 默认数据库 `~/.find-an-advisor/advisor.sqlite3`，材料和导出邮件在数据库同级的 `materials` 和 `outbox`。技能缓存默认 `~/.cache/find-an-advisor`，可用 `FAA_SKILLS` 指定。查看或备份个人资料时注意同级目录中的副本及附件。
- 多人使用时各用私有目录，用 `FAA_DB` 指向自己的绝对文件路径。要让双击和 Agent 一致，在 Windows 用户环境变量中设置后重新启动相关程序。临时在一个 PowerShell 中设置的变量只传给该窗口启动的进程。如果记录不一致，先检查当前用户和路径，再刷新页面。
- 数据在本机明文保存。服务只监听 `127.0.0.1`，本机其他进程可能访问。只在可信设备使用，结束后关闭服务。资料、凭据和真实往来勿提交仓库。联网检索、模型处理或发送邮件时只使用该任务获准使用的信息。

## 验收

完整环境运行 `python -m unittest discover -s tests`。浏览器测试默认 Windows Edge，已安装 Playwright Chromium 时也可设置 `FAA_TEST_BROWSER=chromium`。测试使用临时档案、受控网站和模拟邮箱，真实账号无需配置。参见[学生场景验收](tests/acceptance.md)区分自动测试与需要实际对话观察的部分。
