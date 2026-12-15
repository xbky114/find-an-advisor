# Find an Advisor 修复前代码审查

审查范围为 `main` 的 `08245ba..5aa490b`。以下行号均指 `5aa490b`。两组发现分别按工程约定和学生需求记录，存在交叉。

## Standards

共 7 项明确违反约定，另有 2 项维护风险。最严重的是刷新后仍沿用旧收件人的邮箱。

**明确违反约定**

1. 去重只检查首个个人主页和院系介绍页。两条记录只共享第二个主页时会漏判。`advisor/mail.py:45–47`，见 `references/mail.md:24`。
2. 刷新时复制全部旧网页，已移除链接的主页仍参与邮箱和证据提取。介绍页从 Alex 换成 Sarah 后仍可能读到 Alex 的邮箱。`advisor/discovery.py:284–298`，见 `references/discovery.md:41,49–50`。
3. 审核签名缺少学校和院系，面板又从浏览器旧状态取导师信息。名单变更后，学生看到的身份可能与服务端不一致，旧确认仍可用。`advisor/mail.py:167,177`、`www/mail.js:29,139–146`，见 `references/mail.md:23,26`。
4. 保存时直接合并输入，读取状态时完整返回记录。顶层 `password` 和嵌套 `token` 都可随状态泄露。`advisor/core.py:61,205,219–221`，见 `contract.md:3`。
5. 将含 `contact_ids` 的 JSON 重定向给 `compare` 时，省略文件参数 `-` 就会忽略筛选条件。`advisor/__main__.py:30–33`，见 `contract.md:3`。
6. 重置人工修改时清空了 `manual`，但原始字段中没有 `note`，旧备注仍会显示。`advisor/discovery.py:94–95,114,299`，见 `references/discovery.md:57`。
7. `id=[]`、`limit=null`、`reviews=[null]`、`kind=[]` 可触发底层异常，未按约定返回 `ValueError`。`advisor/discovery.py:90,131,140–141`、`advisor/upstreams.py:78`，见 `contract.md:5`。

**维护风险（审查判断）**

1. 三处分别计算默认数据库路径，对用户主目录缩写的处理也有差异，可能使材料和邮件输出位置偏离数据目录。`advisor/core.py:20`、`advisor/materials.py:189`、`advisor/mail.py:192`。
2. 失败数达到 100 即标记覆盖未完成的规则在后端和面板各自实现，修改时易造成报告口径不一致。`advisor/discovery.py:329,348`、`www/faculty.js:49`。

## Spec

共 7 项需求缺口，范围外事项 0 项。最严重的是名单变更后旧授权仍可能生效，邮件可能发给错误的人。

1. **审核与发送**（`spec.md:128–129`）。清空名单邮箱后，旧草稿的收件地址仍能通过核验。学校或院系变化也不会使旧确认失效。`advisor/mail.py:39–48,81–82,167`。
2. **导师身份变更**（`spec.md:127–128`）。院系复用介绍页网址时，新导师可能继承前任的邮箱和人工修改。按该教师 ID 关联的个性化材料也需重新核实归属。`advisor/discovery.py:283–306`、`advisor/faculty.py:173–194`。
3. **跨院系联系**（`spec.md:119`）。双聘教师只在第二个主页上有共同标识时，可能收到两封邮件。`advisor/mail.py:45–47`。
4. **称谓检查**（`spec.md:129`）。姓名字段已含“老师”时会生成并接受“何老师老师您好！”。英文称谓只要姓氏相符，即使名字写错也可能通过。`advisor/mail.py:51–61,145`。
5. **新增方向**（`spec.md:114,121`）。已有人工方向列表会覆盖重新匹配结果，新增且已确认的命中方向无法同时显示。`advisor/discovery.py:53–58,112–120`。
6. **材料交接**（`spec.md:24,125`）。面板记录的项目时间、困难、解决过程未传给制作工具。学生修正这些事实后，旧任务仍可通过版本检查。`www/profile.js:12–16`、`advisor/materials.py:15–39,215–216`。
7. **回复与进度**（`spec.md:134,137`）。已有面试安排时，仅传 `teacher_id` 录入正向回复会另建联系记录。回复和原定安排分属两条记录，新记录看不到原进度。`advisor/core.py:94–122`。
