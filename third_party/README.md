# 第三方组件

本技能的安装入口 `python install.py` 会安装寻师手册和下列三个固定版本的技能，支持任意 Agent 的技能目录：若当前目录已位于 `skills` 目录内（如 `~/.codex/skills`、`~/.claude/skills`、`~/.agents/skills` 等），默认原地安装本技能；从其他目录运行时可用 `--skills-dir <目录>` 指定目标位置（未指定时默认 `~/.agents/skills`）。上游技能安装范围只询问一次，也可显式指定：`--scope local` 按当前技能目录安装到 `third_party/.installed/`，`--scope global` 安装到全局技能目录（传了 `--skills-dir` / `--global-root` 则装到指定目录，未指定时默认 `~/.agents/skills`）。不要覆盖同名的其他安装。直接复制完整目录到任意技能目录时，缺失的内部技能可从随附 ZIP 离线解包，不请求下载。

安装时核对每个 ZIP 的 SHA-256 和入口文件。PPT Master 的 `ppt.zip` 来自本机已安装的固定提交，保留上游技能目录和许可证，排除 Python 字节码。清单中 `source_sha256` 是原上游整库压缩包的哈希，`sha256` 是随附子包的哈希。手动刷新统计的 `python -m advisor.upstreams refresh` 仅请求仓库元数据，不参与技能的安装或启动。

## 简历环境

仅使用简历流程时，安装 `pypdf` 和 `python-docx` 即可读取、校验附件。制作简历时，本机还要能执行 `xelatex --version`。可安装带 XeLaTeX 的 TeX Live 或 MiKTeX，确保 `fontspec`、`xeCJK` 和模板依赖可用。中文需要可用的中文字体，模板优先选用微软雅黑或 Noto Sans SC。

在当前技能目录的 PowerShell 中可离线解压并自检简历技能。以下命令会校验随附的源码包、返回完整资源根目录并运行上游四种模板的编译测试。

```powershell
$cv = '{"kind":"cv"}' | python -m advisor materials.skill - | ConvertFrom-Json
$env:CV_SKILL_ROOT = $cv.root
& (Join-Path $cv.root 'tools/verify.ps1')
```

制作时使用 `materials.create` 返回的 `CV_SKILL_ROOT`。入口为 `skills/resume-crafter/SKILL.md`，同一仓库中的三个辅助技能负责提取、撰写和审核。无需把这些子目录单独安装为全局技能。详见[简历交付](../references/materials.md#中英文简历)。

## 固定来源

[清单](sources.json) 记录精确提交、目录、许可证、SHA-256、GitHub Star 数和统计日期。以下快照由 GitHub API 于 2026-12-16（北京时间）核对，统计对象为仓库。

| 组件与来源 | 角色 | 许可与交付方式 | Stars |
|---|---|---|---:|
| [cv-skill](https://github.com/Li-Baichuan-James/cv-skill/tree/eb923813110abad652d75f2f792df0507f830fff) | 中英文简历提取、写作、核查、PDF 和 LaTeX 交付 | [MIT](cv.LICENSE)，`cv.zip` 完整仓库 | 148 |
| [PPT Master](https://github.com/hugohe3/ppt-master/tree/a8b61392b25a3478748f7ea44f9452bf5bd67ee8/skills/ppt-master) | 从资料到可编辑 PPTX | [MIT](ppt.LICENSE)，`ppt.zip` 官方技能目录和许可证 | 84,850 |
| [Interview Coach](https://github.com/noamseg/interview-coach-skill/tree/634a8dd8689e0420c21e5f0c8ae3cfa9e1a7ab7e) | 口述、项目和技术追问训练 | [MIT](interview.LICENSE)，`interview.zip` 完整源码 | 2,636 |

`requirements.txt` 覆盖本地写作、校验和导出的 Python 依赖。PPT Master 可选的文档转换、语音、图像和扩展格式依赖见其原始 [requirements.txt](https://github.com/hugohe3/ppt-master/blob/a8b61392b25a3478748f7ea44f9452bf5bd67ee8/skills/ppt-master/requirements.txt)。仅按任务安装需要的扩展，使用外部服务前核实授权范围。工作流与技能交接见 [材料手册](../references/materials.md)。
