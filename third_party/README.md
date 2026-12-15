# 第三方组件

在项目根目录、专用 Python 3.12 环境运行

```sh
python -m pip install -r third_party/requirements.txt
python -m advisor.upstreams install
python -m unittest discover -s tests -p test_materials.py -v
```

首次安装从 GitHub 下载固定版本的 PPT Master（约 58 MB），核对 SHA-256 后解压完整技能目录，包括官方署名、说明、脚本、模板和图标。离线安装可以先取得[指定的上游 ZIP](https://codeload.github.com/hugohe3/ppt-master/zip/a8b61392b25a3478748f7ea44f9452bf5bd67ee8)，改用 `python -m advisor.upstreams install --ppt-archive 文件路径`。其余四个技能源码包已经随项目提供。安装过程不注册全局触发器，不调用邮件服务。

默认缓存位于 `~/.cache/find-an-advisor`，可通过 `FAA_SKILLS` 指定受信任的私有目录。不同版本分开缓存。遇到损坏的缓存，先移开对应子目录，再执行安装。断网时使用已安装技能和最近一次核实的统计。仅需刷新 Star 数时执行 `python -m advisor.upstreams refresh`，通过 GitHub 公开 API 请求仓库元数据，逐项记录成功核实的本地日期。刷新失败的项目保留上次核实记录，不改统计日期。

## 固定来源

[清单](sources.json) 记录精确提交、目录、许可证、SHA-256、GitHub Star 数和统计日期。以下快照由 GitHub API 于 2026-12-16（北京时间）核对，统计对象为仓库。

| 组件与来源 | 角色 | 许可与交付方式 | Stars |
|---|---|---|---:|
| [baoyan-resume-writing](https://github.com/meanwhile371/baoyan-resume-writing/tree/31980bdde4c563efb67a6f3770b0b04272e711b6) | 简历写作、核查及 Word 排版 | [MIT](cv.LICENSE)，`cv.zip` 完整源码 | 9 |
| [undergrad-taoci](https://github.com/agcenn/undergrad-taoci-skill/tree/158e87a40a1acbefac716e718d590cae69462ad2) | 套磁写作和复核 | [MIT](letter.LICENSE)，`letter.zip` 完整源码 | 1 |
| [PPT Master](https://github.com/hugohe3/ppt-master/tree/a8b61392b25a3478748f7ea44f9452bf5bd67ee8/skills/ppt-master) | 从资料到可编辑 PPTX | [MIT](ppt.LICENSE)，本地安装官方技能目录 | 84,850 |
| [Interview Coach](https://github.com/noamseg/interview-coach-skill/tree/634a8dd8689e0420c21e5f0c8ae3cfa9e1a7ab7e) | 口述、项目和技术追问训练 | [MIT](interview.LICENSE)，`interview.zip` 完整源码 | 2,636 |
| [crawl-mentors-to-xlsx](https://github.com/JunieTeam/AutoEmailSender/tree/827abe5c68f2987f69b47308b18d503ef46ec70f/.agents/skills/crawl-mentors-to-xlsx) | 采集约定、XLSX 导出及校验 | [GPL-3.0](crawl.LICENSE)，`crawl.zip` 独立技能完整源码 | 169 |
| [RenderCV 2.8](https://pypi.org/project/rendercv/2.8/) | PDF 排版工具 | [MIT](https://github.com/rendercv/rendercv)，从 PyPI 安装，仓库提交只用于记录查验时点 | 18,139 |

`crawl.zip` 只保留 AutoEmailSender 的 v2 分支中指定技能的全部原始文件和根许可证，未修改脚本。清单同时记录上游 ZIP 与所附子集的哈希。此组件独立通过命令行运行，不包含该仓库的邮件应用或社区上传模块。

RenderCV 依赖 [typst-fontawesome 0.6.0](https://packages.typst.org/preview/fontawesome-0.6.0.tar.gz)。[本地副本](typst-fontawesome/typst.toml) 保留 [MIT 许可证](typst-fontawesome/LICENSE)，用于离线构建。中文 PDF 需要本机有支持中文的字体。

`requirements.txt` 覆盖本地写作、校验和导出路径。旧版 `.doc` 提取依赖 Windows 上可用的 Microsoft Word。PPT Master 可选的文档转换、语音、图像和扩展格式依赖见其原始 [requirements.txt](https://github.com/hugohe3/ppt-master/blob/a8b61392b25a3478748f7ea44f9452bf5bd67ee8/skills/ppt-master/requirements.txt)。仅按任务安装需要的扩展，使用外部服务前核实授权范围。工作流与技能交接见 [材料手册](../references/materials.md)。
