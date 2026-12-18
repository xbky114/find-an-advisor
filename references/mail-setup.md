# 配置和检查寻师手册的邮箱

写信、审稿和导出 `.eml` 都不需要邮箱。只排查邮箱时，在学生的工作目录运行 `advisor mail.check`（未装全局命令时用当前技能目录的 `advisor.cmd` / `run.py`），不读写学生档案。

**首次配置前先明确用途**：如果学生没说清楚，先问一句——**希望邮箱 MCP 只负责收邮件（看导师回信），还是也要能发邮件（需要额外配置 SMTP 和收件人白名单）？** 按学生的选择操作。

密码、授权码和管理页登录链接全部由学生亲自在本机管理页填写，不要泄露。

## 打开本机管理页

寻师手册通过 `FAA_MAIL_MCP` 启动本机 [mcp-email-server 1.20.2](https://pypi.org/project/mcp-email-server/1.20.2/) 的 stdio 服务，无需全局注册。用 `uvx` 隔离客户端（MCP 2.x）和服务端（MCP 1.x）。

Windows 下先激活实际安装寻师手册所用的 Python 环境（如你自己的 Conda 环境、venv，或 `uv` 工具环境），再运行 PowerShell（若当前窗口未读到已有用户变量，先用 `$env:FAA_MAIL_MCP = [Environment]::GetEnvironmentVariable('FAA_MAIL_MCP', 'User')` 载入）：

```powershell
# 先激活安装寻师手册时使用的 Python 环境（Conda / venv / uv 均可，按实际环境调整）
$python = (Get-Command python -CommandType Application | Select-Object -First 1).Source
$uvx = Join-Path (Split-Path $python) 'Scripts\uvx.exe'
if (-not (Test-Path -LiteralPath $uvx)) { $uvx = Join-Path (Split-Path $python) 'uvx.exe' }
if (-not (Test-Path -LiteralPath $uvx)) { $uvx = (Get-Command uvx -CommandType Application | Select-Object -First 1).Source }
& $python -m pip show mcp uv
```

缓存齐全且需离线启动时，在参数开头加 `'--offline',`。启动管理页：

```powershell
$serviceArgs = @('--python', $python, 'mcp-email-server@1.20.2')
& $uvx @serviceArgs ui
```

macOS 和 Linux 在技能环境运行 `uvx --python "$(command -v python)" mcp-email-server@1.20.2 ui`。

浏览器打开 **Local Email Management** 后保持终端运行；配置保存后按 Ctrl+C 停止管理页，保留当前终端继续绑定账户。

## 配置账户

### 新建账户

**Accounts** 里找不到指定邮箱时点 **Add account**：

1. **收信配置（仅收信和收发都要填）**：填完整邮箱 **Email address**，请学生在 **Password or app password** 填收信授权码，核对 **Incoming server (IMAP)** 并勾选 **Verify the server certificate**，再核对 **Account nickname** 和 **Name shown on sent mail**。如果学生**只需要收邮件**，直接点 **Add account** 保存即可，不要开启发信。
2. **额外发信配置（仅学生要求能发信时填写）**：展开 **Outgoing mail (SMTP)**，勾选 **Enable sending**。核对服务器、TLS、端口并勾选 **Verify the server certificate**，请学生在 **Outgoing mail password** 填发信授权码，点 **Add account** 保存。

个人 QQ 邮箱先在[网页版](https://mail.qq.com/)账号与安全设置中开启 IMAP/SMTP 获取授权码（别填 QQ 登录密码；收发可填同一有效授权码）：

| QQ 个人邮箱 | 用途 | Mail server | Login name | Security | Port |
|---|---|---|---|---|---|
| Incoming (IMAP) | 收信必填 | `imap.qq.com` | 完整邮箱地址 | TLS | 993 |
| Outgoing (SMTP) | 仅发信需要 | `smtp.qq.com` | 完整邮箱地址 | TLS | 465 |

其他邮箱使用服务商预设或官方参数。如遇到不支持邮箱，告知用户该MCP不支持你的邮箱，并告知用户以后需要手动给导师发信。

### 为已有账户开通发信

学生此前只配了收信、现在想开通发信，或换授权码时，在 **Accounts → Edit → Outgoing mail (SMTP)** 查看 **Enable sending**：

1. 在 **Accounts** 点 **More → Pause account**，确认变为 **Paused**。
2. 在 **Edit → Outgoing mail (SMTP)** 勾选 **Enable sending**，核对服务器、登录名、TLS、端口和证书验证后点 **Save changes**。
3. 回到账户卡片点 **Password → Outgoing (SMTP)**，由学生填写发信授权码并点 **Save password**。
4. 点 **More → Enable account** 重新启用。

### 权限和白名单

- **仅发信需要**：在 **Accounts → Edit → Permissions & tags** 确认账户有 **Send — send, reply and forward** 权限（只改当前账户选 **Customize**）；在 **Settings → Access & safety → Senders & recipients → Allowed recipients** 添加获准的收件地址或域名规则（如 `*@example.edu`），空列表会拦截所有发信。只有学生明确允许任意收件人时才能填 `*`。
- **按需限制读信范围**：同页的 **Allowed senders** 可限制允许读取的来信来源。

## 绑定账户

用保存后的账户昵称作 `account_name`（原样填写，不加前缀）。Windows 沿用前面的变量，把示例邮箱换成实际地址：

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
```

macOS 和 Linux：

```sh
export FAA_MAIL_MCP="$(python -c 'import json,shutil,sys; print(json.dumps(dict(command=shutil.which("uvx"), args=["--python",sys.executable,"mcp-email-server@1.20.2","stdio"], account_name=sys.argv[1])))' '实际昵称')"
```

当前终端设置的变量只对该终端及其子进程生效，从同一终端启动面板。Windows 需要长期保留时，经学生授权后执行 `[Environment]::SetEnvironmentVariable('FAA_MAIL_MCP', $env:FAA_MAIL_MCP, 'User')`，重启终端、助手和面板后复查。

## 无投递验证

`mail.check` 主要用来检查**发信配置**（仅在本机命令行运行，默认不登录邮箱）。如果学生只配了收信，账户已在管理端启用并完成 `FAA_MAIL_MCP` 绑定即可，不必通过 `mail.check` 的发信项检查。

```powershell
# 优先用全局命令 advisor；未安装全局命令时先设 $faa = '<实际技能目录>\advisor.cmd' 并用 & $faa 替换 advisor
# 检查本地配置、账户状态、Send 权限和白名单
advisor mail.check
# 核对指定发件地址与本次收件人是否在白名单内（仅本地比对）
@{expected_email=$email; recipients=@('teacher@example.edu')} | ConvertTo-Json -Compress | advisor mail.check -
# 首次配置发信、更换授权码或学生要求验证登录时，做一次无投递 SMTP 测试
@{expected_email=$email; smtp=$true} | ConvertTo-Json -Compress | advisor mail.check -
```

返回结果中的 `status` 含义如下（`partial` 和 `blocked` 退出码为 1，按 `issues` 里的具体提示修复后复查）：

| `status` | 含义 |
|---|---|
| `configured` | 本地发信配置通过，尚未验证 SMTP 登录 |
| `verified` | 服务商接受本次 SMTP 登录和发件地址，未投递 |
| `partial` | 自定义启动命令，仅核对了部分 MCP 接口 |
| `blocked` | 存在阻塞项，按 `issues` 逐项修复 |

排查时注意：
- 遇到认证失败（如 SMTP 535）不要连续重试，先核对服务开启状态、登录名和授权码。
- `blocked_indices`（从 1 开始）指出被白名单拦截的收件人，不要自行放宽白名单权限。
- 只排查配置到此为止，向学生说明已验证和仍不确定的部分；原任务若要发信且配置有变动，须回到[邮件手册](mail.md)重新审核确认。

## 读取回信

仅在学生明确授权账户和范围后，用 `list_emails_metadata` 查找往来，再用 `get_emails_content` 读取指定邮件。保持 `mark_as_read=false`，不自动轮询。
