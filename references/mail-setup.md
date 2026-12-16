# 配置和检查寻师手册的邮箱

写信、审稿和导出无需邮箱。只排查邮箱时，在学生的工作目录运行 `python -m advisor mail.check`，看[检查结果](#检查结果)，不读写学生档案。

| 遇到什么情况 | 从哪里继续 |
|---|---|
| 首次配置 | [打开本机管理页](#打开本机管理页)，先找已有账户 |
| Enable sending 变灰 | [检查发信开关](#为已有账户开通发信) |
| 显示 Receive & send 仍发不出 | [检查权限和收件人](#发件权限和收件人) |
| 换电脑、换邮箱或面板找不到配置 | [核对账户绑定](#绑定账户) |
| 学生要查来信 | [读取回信](#读取回信) |

只改学生指定的账户。学生自己向服务商申请授权码，在本机管理页填写。密码、授权码和管理页登录链接不要放进聊天、命令行、环境变量、档案或截图。不读取密钥库，不直接改服务数据库。

## 打开本机管理页

寻师手册用 `FAA_MAIL_MCP` 启动本机 [mcp-email-server 1.20.2](https://pypi.org/project/mcp-email-server/1.20.2/) 的 stdio 服务，无需全局注册。用 `uvx` 隔离客户端 MCP 2.x 和服务端 MCP 1.x。

Windows 下在 PowerShell 按实际安装位置设置路径。若当前窗口没读到已有用户变量，核对来源后用 `$env:FAA_MAIL_MCP = [Environment]::GetEnvironmentVariable('FAA_MAIL_MCP', 'User')` 载入。

```powershell
conda activate find-an-advisor
$faa = Join-Path $HOME '.agents\skills\find-an-advisor\advisor.cmd'
$python = (Get-Command python -CommandType Application | Select-Object -First 1).Source
$uvx = Join-Path (Split-Path $python) 'Scripts\uvx.exe'
if (-not (Test-Path -LiteralPath $uvx)) { $uvx = Join-Path (Split-Path $python) 'uvx.exe' }
& $python -m pip show mcp uv
& $faa mail.check
```

没有激活 Conda 时，直接指定技能环境的 `$python` 路径。缺依赖才运行 `& $python -m pip install mcp==2.3.0 uv==0.13.15`。首次启动可能下载依赖。缓存齐全且要离线启动时，在参数数组开头加 `'--offline',`。

```powershell
$serviceArgs = @('--python', $python, 'mcp-email-server@1.20.2')
& $uvx @serviceArgs ui
```

macOS 和 Linux 在技能环境运行 `uvx --python "$(command -v python)" mcp-email-server@1.20.2 ui`。

浏览器打开 **Local Email Management** 后保持终端运行。链接失效就重跑 `ui`。提示设置已变化时点 **Reload settings**。保存后按 Ctrl+C 停止管理页，保留当前终端用于绑定。

## 新建账户

**Accounts** 里找不到指定邮箱才点 **Add account**。

1. **Email address** 填完整邮箱。请学生在 **Password or app password** 填收信授权码。
2. 核对 **Incoming server**。展开 **Outgoing mail (SMTP)**，勾选 **Enable sending**。学生在 **Outgoing mail password** 另填发信授权码。
3. 在 **Account details** 核对账户昵称 **Account nickname** 和收件人看到的姓名 **Name shown on sent mail**。点 **Add account** 保存。

个人 QQ 邮箱可在[网页版](https://mail.qq.com/)的账号与安全设置中开启 IMAP/SMTP，完成验证后生成授权码。两处可填同一有效授权码，别填 QQ 登录密码。

| QQ 个人邮箱 | Mail server | Login name | Security | Port |
|---|---|---|---|---|
| Incoming | `imap.qq.com` | 完整邮箱地址 | TLS | 993 |
| Outgoing | `smtp.qq.com` | 完整邮箱地址 | TLS | 465 |

收发两处都勾选 **Verify the server certificate**。其他邮箱用服务商预设或官方参数。

## 为已有账户开通发信

在 **Accounts → Edit → Outgoing mail (SMTP)** 看 **Enable sending** 是否勾选。

- **已勾选但变灰**，通常已有发件密码。如果只换授权码，就做第 3 步。收信授权码也失效时再更新 Incoming (IMAP)。已显示 **Receive & send** 且不用换密码，直接查权限。
- **未勾选且变灰**，1.20.2 需要暂停账户，分开保存设置和密码。等正在投递的任务结束再操作。

1. 回到 **Accounts**，点 **More → Pause account**，确认显示 **Paused**。已暂停就跳过。
2. 在 **Edit → Outgoing mail (SMTP)** 勾选 **Enable sending**，核对服务器、登录名、TLS、端口和证书验证，点 **Save changes**。
3. 回到账户卡片点 **Password → Outgoing (SMTP)**，由学生填授权码并点 **Save password**。
4. 对已暂停的账户点 **More → Enable account**。仍显示 **Receive only** 或无法启用时，核对收发设置和两个密码是否都已保存。

## 发件权限和收件人

在 **Accounts → Edit → Permissions & tags** 确认有 **Send — send, reply and forward** 权限。**Inherits defaults** 会沿用全局设置。只改当前账户就用 **Customize** 单独设置，保留其他权限并保存。

在 **Settings → Access & safety → Senders & recipients** 查看 **Allowed recipients**。空列表会阻止所有发信。用 **Add recipient** 添加获准的地址或域名规则（如 `*@example.edu`），点 **Save safety settings**。只有学生明确允许任意收件人时才能填 `*`。

**Allowed senders** 限制的是可读取的来信来源。放行地址不代表学生同意发送。

## 绑定账户

用保存后的昵称作 `account_name`。例如昵称是 `123456` 就原样填写，不加前缀。

Windows 沿用前面的变量。把示例邮箱换成实际地址。在本机按邮箱查账户，多条匹配时先核实昵称。

```powershell
$email = '123456@qq.com'
$catalog = & $uvx @serviceArgs account list --json | ConvertFrom-Json
$matchesForEmail = @($catalog.data.accounts | Where-Object { $_.email_address -eq $email })
if (-not $catalog.ok -or $matchesForEmail.Count -ne 1) { throw '请在 Accounts 核对邮箱和唯一昵称' }
$selected = $matchesForEmail[0]
if (-not $selected.enabled) { throw '请先在 More 中启用账户' }
$env:FAA_MAIL_MCP = @{
    command = $uvx
    args = $serviceArgs + @('stdio')
    account_name = $selected.name
} | ConvertTo-Json -Compress
@{expected_email=$email} | ConvertTo-Json -Compress | & $faa mail.check -
```

macOS 和 Linux 使用实际昵称。

```sh
export FAA_MAIL_MCP="$(python -c 'import json,shutil,sys; print(json.dumps(dict(command=shutil.which("uvx"), args=["--python",sys.executable,"mcp-email-server@1.20.2","stdio"], account_name=sys.argv[1])))' '实际昵称')"
python "/实际技能目录/run.py" mail.check
```

`FAA_MAIL_MCP` 只存可信本地命令、参数和昵称。当前终端设置的变量只对该终端及其子进程生效，从这里启动面板。网页不能改绑账户或指定命令。

Windows 需要长期保留时，核对配置并获授权后执行 `[Environment]::SetEnvironmentVariable('FAA_MAIL_MCP', $env:FAA_MAIL_MCP, 'User')`，重启已打开的终端、助手和面板后复查。

## 无投递验证

`mail.check` 仅在本机命令行运行。默认检查工具、账户、权限和收件范围，不登录邮箱。已知发件地址就用 `expected_email` 核对。发信前用 `recipients` 传实际地址数组。检查时只在本地匹配，不把地址交给服务。

```powershell
& $faa mail.check
# 仅在本地比对白名单，使用实际待核对的单地址数组
@{expected_email=$email; recipients=@('teacher@example.edu')} | ConvertTo-Json -Compress | & $faa mail.check -
# 学生要求验证发信授权时，使用 MCP 自带的 SMTP 测试
@{expected_email=$email; smtp=$true} | ConvertTo-Json -Compress | & $faa mail.check -
```

首次配置、更换授权码或学生要验证登录时，在获准登录后用 `smtp=true`。本地检查通过才会调用 `account test <昵称> outgoing --json`，用已保存的凭据登录 SMTP，核验信封发件地址后重置会话。检查不会提交收件人和正文，也不会读信、改草稿或消耗审核编号。

## 检查结果

| `status` | 能确认什么 |
|---|---|
| `configured` | 本地配置通过，尚未验证登录。 |
| `verified` | 服务商接受本次登录和发件地址，未投递。 |
| `partial` | 自定义命令只能核对部分接口。完整验证需用上面的固定版本和 `uvx`。 |
| `blocked` | 从 `issues` 找原因。`smtp=not_tested` 表示没尝试登录，`failed` 表示尝试后未通过。 |

后两种状态退出码为 1。`recipient_scope` 表示收件范围。`blocked_indices` 按输入顺序从 1 开始指出被拦的地址，不自行放宽权限。

- 找不到配置，先查启动面板的进程能否读到变量，检查 JSON、解释器和 `uvx` 路径。服务无法启动再查依赖、版本和缓存。
- 账户不可用，核对系统用户、昵称、发件地址和暂停状态。无权发信就查 **Send** 和 **Allowed recipients**。
- SMTP 535 先查服务是否开启、登录名是否完整、授权码和服务商限制。不连续重试。连接超时先区分本地进程和 SMTP，再核对网络、服务器、端口和加密方式，保留证书验证。

修复后在原环境复查，说清已验证和仍不确定的事项。只排查配置就停在这里。原任务要投递且配置有变，重新审核并等学生确认。

## 读取回信

在学生授权的账户和范围内用 `list_emails_metadata` 找往来，再用 `get_emails_content` 读指定邮件。保持 `mark_as_read=false`，不自动轮询。
