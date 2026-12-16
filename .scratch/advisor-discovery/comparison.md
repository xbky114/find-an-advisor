# 教师页采集对照

2026-12-16 · Windows · Python 3.12.16 · Playwright 1.66.0 · Edge · Crawl4AI 0.9.6

沿用 Requests 和 BeautifulSoup，动态目录用 Playwright，并启用此次改进的结构化解析。Crawl4AI 在本样本上比旧版更好地保留了论文链接和语义标签，但配合相同的正文解析后没有额外的覆盖或引文收益。它保留为独立对照工具，不加入检索的必需依赖。

## 范围与方法

从清华大学计算机系[教职工名录](https://www.cs.tsinghua.edu.cn/szzk/jzgml.htm)预先选定[唐杰](https://www.cs.tsinghua.edu.cn/info/1111/3486.htm)和[刘知远](https://www.cs.tsinghua.edu.cn/info/1121/7037.htm)，并核对院系列出的[唐杰本人主页](https://keg.cs.tsinghua.edu.cn/jietang/)。四个公开页面由现有 Reader 限速访问一次，均为 HTTP 200，共约 4.23 秒。四组回放同一份解析后序列化的 HTML，Crawl4AI 使用 raw: 输入。这样可以控制内容变化，无法据此比较两种引擎对公网访问限制的适应性。

每组另启相同的本地 HTTP 网站，静态首页链接到脚本生成的第二页。4 位虚构教师包含跨主机名侧栏、同名异校、新闻、重复导航、长履历、失效主页及仅以论文体现方向的情形。每组都通过实网请求服务器，不读取学生资料或数据库。对照程序只向受控地址发起浏览器访问。公开输入使用固定样本。受控站免延时，503 最多试三次。

| 运行方式 | 目录人数 / 详情成功 | 找到本人主页 | 含指定导航或页脚的详情 | 连续保留的检查项 | 本次用时 |
|---|---|---|---|---|---|
| 原版 c03c57a | 6 / 6 | 1 / 2 | 6 / 6 | 9 / 11 | 1.15 秒 |
| 改进的原引擎 | 6 / 6 | 2 / 2 | 0 / 6 | 11 / 11 | 1.05 秒 |
| Crawl4AI 的 CSS 输出和清洗后 Markdown | 6 / 6 | 2 / 2 | 2 / 6 | 10 / 11 | 3.38 秒 |
| Crawl4AI 渲染后加本次解析 | 6 / 6 | 2 / 2 | 0 / 6 | 11 / 11 | 2.98 秒 |

- 两页本地目录、限定的公开名录条目均无遗漏。四组都在王青详情页收到一次 503 后重试成功。唯一未恢复的教师相关失败是陈安主页 404。浏览器附带的图标请求单独保留在[实测记录](comparison-results.json)中。用时从每组处理开始到关闭浏览器，含浏览器启动与模块首次加载，不含共享的公网采样。表中是一轮固定顺序的实测值，后组受益于已加载的模块，时间仅供参考。
- 原版候选逻辑访问了一条新闻，漏掉李艺侧栏中的主页。其他三组共用新候选规则，Crawl4AI 组分别从清洗后的 HTML 和原始 DOM 提取候选，个人身份都由阅读者核实。不能把筛选规则的收益计入 Crawl4AI。原版人工核实后有 5 人回退详情，另三组各有 4 人回退，均未误选新闻或同名者。唐杰的独立页中英文姓名、职称和单位一致。
- 11 项为人工选定的姓名、研究用语、论文题名片段和链接，详见 [MARKERS](compare.py)。原版丢失王青论文的链接，且将李艺的“脉冲神经网络”拆成多行。Crawl4AI 清洗后带有 Markdown 强调标记及空格，无法直接按这个连续引文定位。其 nav、footer 排除配置清除了受控页中这些标签，两份公开样本中仍有“热点新闻”等栏目。改进解析也处理了实测校园模板的导航类名。四组各有 3 份详情仍保留履历供复核，以下摘要均未采用履历。

## 逐人复核

方向统一为类脑计算。对四组保存的资料逐人阅读，先核对身份，再按自述和明确归属的论文整理。这是对抓取结果的人工语义核对，并未通过自动关键词规则推断。四组各有 2 人命中、3 人未命中、1 人资料不足。相对于以下样本判断均无漏判或误判。原版李艺的内容仍能从分行文字理解，引用时须另找完整片段。

| 教师 | 摘要与结论 | 核对依据 |
|---|---|---|
| 李艺 | 脉冲神经网络及低功耗芯片，命中 | /li 的研究方向，另三组还可在 /li-home 核实姓名、单位及方向 |
| 王青 | 神经形态芯片测量、光电测量，命中 | /wang 列出王青署名的“神经形态芯片测量方法” |
| 陈安 | 古典汉语音韵，未命中 | /chen 的研究自述，独立页 404 不影响结论 |
| 苏悦 | 信息不足 | /su 仅提供职称，/another 所列单位不同，不能借用其研究主题 |
| 唐杰 | 社交网络、数据挖掘、机器学习与知识图谱，未命中 | [院系研究领域](https://www.cs.tsinghua.edu.cn/info/1111/3486.htm)及[本人主页](https://keg.cs.tsinghua.edu.cn/jietang/)中按脑规模描述的预训练计算量不足以说明模拟神经机制 |
| 刘知远 | 知识图谱、语义计算、社会计算与大模型，未命中 | [院系研究概况](https://www.cs.tsinghua.edu.cn/info/1121/7037.htm)与代表作涉及语义、语言模型微调等工作 |

以上判断仅针对此次公开资料。仅核对 6 份详情，其中两个公开样本同属一所院系，不能估计全校召回率、其他模板或长期性能。动态分类、双聘、缺页和恢复另由 tests/test_discovery.py 的本地站点测试覆盖，不计入此表。

## 复现

在仓库根目录运行 PowerShell 7，使用已有环境和本机 Edge。仅对照需要 Crawl4AI。[官方快速入门](https://docs.crawl4ai.com/core/quickstart/)与[Markdown 输出说明](https://docs.crawl4ai.com/core/markdown-generation/)介绍了本地模式及配置。无需云端账号。

```powershell
$python = 'D:/minicondae/envs/find-an-advisor/python.exe'
& $python -m pip install 'crawl4ai==0.9.6'
$trial = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $trial | Out-Null
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = ".;$trial"
git show c03c57a:advisor/faculty.py | Set-Content -Encoding utf8NoBOM -LiteralPath (Join-Path $trial 'faculty_before.py')
& $python .scratch/advisor-discovery/sample_pages.py $trial
& $python .scratch/advisor-discovery/compare.py $trial
Get-Content -LiteralPath (Join-Path $trial 'results.json') -Encoding utf8
```

同一批样本重跑时保留临时目录，跳过 sample_pages.py。重新采样时对照结果中的 SHA-256 以确认网站是否更新。完整网页和各组的 `*-docs.json` 只输出到本机临时目录。仓库仅保留汇总、访问记录和复核所需的短片段。
