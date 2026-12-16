"""Local mail transport and non-delivering checks for mcp-email-server 1.20.2."""
import asyncio
import json
import os
import re
import subprocess
from contextlib import asynccontextmanager
from fnmatch import fnmatchcase
from pathlib import Path


ADDRESS = re.compile(r"[\w%+'-]+(?:\.[\w%+'-]+)*@[\w-]+(?:\.[\w-]+)+")
SEND_FIELDS = {"account_name", "recipients", "subject", "body", "attachments"}


def service_config():
    config = json.loads(os.environ["FAA_MAIL_MCP"])
    if (not isinstance(config, dict)
            or not all(isinstance(config.get(k), str) and config[k].strip() for k in ("account_name", "command"))
            or not isinstance(config.get("args"), list)
            or not all(isinstance(arg, str) for arg in config["args"])):
        raise ValueError("请核对 FAA_MAIL_MCP 的 command、args 和 account_name")
    return config


@asynccontextmanager
async def session(config):
    from mcp import ClientSession, StdioServerParameters, stdio_client

    server = StdioServerParameters(command=config["command"], args=config["args"])
    with open(os.devnull, "w") as errlog:
        async with stdio_client(server, errlog=errlog) as streams:
            async with ClientSession(*streams, read_timeout_seconds=60) as client:
                await client.initialize()
                yield client


async def send_tools(client):
    catalog = await client.list_tools()
    return {tool.name for tool in catalog.tools
            if tool.name != "send_email" or SEND_FIELDS <= set(tool.input_schema.get("properties", {}))}


async def _list(client, tool):
    response = await client.call_tool(tool, {})
    rows = response.structured_content
    if isinstance(rows, dict):
        rows = rows.get("result")
    if response.is_error or not isinstance(rows, list):
        raise ValueError("邮件服务未返回有效列表")
    return rows


async def selected_account(client, name):
    rows = await _list(client, "list_available_accounts")
    return next((row for row in rows if row.get("account_name") == name), None)


def _issue(report, code, message):
    # Never return server output, exception text, command arguments or credentials.
    report["issues"].append({"code": code, "message": message})


async def _inspect(config, options, report):
    async with session(config) as client:
        tools = await send_tools(client)
        if "send_email" not in tools:
            _issue(report, "incompatible_tool", "缺少兼容的 send_email 工具，请核对服务端版本。")
        if "list_available_accounts" not in tools:
            _issue(report, "accounts_unknown", "服务未提供账户列表，无法核实发件账户。")
        else:
            account = await selected_account(client, config["account_name"])
            if account is None:
                _issue(report, "account_unavailable", "未找到已启用的同名账户，请核对 Account nickname 和暂停状态。")
            else:
                if account.get("can_send") is not True:
                    _issue(report, "smtp_missing", "账户未开通发信。先暂停账户，再添加 SMTP、保存发件授权码并启用。")
                if "expected_email" in options and str(account.get("email_address")).lower() != options["expected_email"].lower():
                    _issue(report, "sender_mismatch", "所选账户与预期发件邮箱不符，请核对 account_name。")

        if "list_allowed_recipients" not in tools:
            _issue(report, "policy_unknown", "服务未提供收件人白名单，无法核实发信范围。")
            return
        patterns = await _list(client, "list_allowed_recipients")
        if not all(isinstance(p, str) and p.strip() for p in patterns):
            raise ValueError("收件人白名单无效")
        report["recipient_scope"] = "all" if "*" in patterns else "restricted" if patterns else "none"
        if not patterns:
            _issue(report, "empty_allowlist", "Allowed recipients 为空，所有收件人均被拦截。请按授权范围添加。")
        else:
            # Only bare addresses accepted by the draft validator. Match locally, never pass them to MCP.
            blocked = [i for i, address in enumerate(options.get("recipients", []), 1)
                       if not any(fnmatchcase(address.lower(), p.lower()) for p in patterns)]
            if blocked:
                report["blocked_indices"] = blocked
                _issue(report, "recipient_denied", "部分地址不在白名单内，见 blocked_indices（从 1 开始）。")


def _management_command(config):
    # Only translate the documented uvx launch forms. Never repurpose a custom stdio command.
    args = config["args"]
    if (Path(config["command"]).name.lower() not in {"uvx", "uvx.exe"}
            or args[-2:] != ["mcp-email-server@1.20.2", "stdio"]):
        return None
    flags = args[:-2]
    if flags[:1] == ["--offline"]:
        flags = flags[1:]
    if flags and not (len(flags) == 2 and flags[0] == "--python"):
        return None
    return [config["command"], *args[:-1]]


def _management(prefix, group, operation, *args):
    """Use the server's JSON interface under the same environment as MCP stdio."""
    from mcp.client.stdio import get_default_environment

    result = subprocess.run(
        [*prefix, group, operation, "--json", "--", *args],
        env={**get_default_environment(), "PYTHONUTF8": "1"}, timeout=45,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    response = json.loads(result.stdout)
    if response.get("ok") is False:
        return None, response["error"]["code"]
    if (result.returncode or response.get("ok") is not True or response.get("command") != f"{group}.{operation}"
            or not isinstance(response.get("data"), dict)):
        raise ValueError("管理命令未返回有效结果")
    return response["data"], None


_SMTP_ERRORS = {
    "authentication_or_provider_rejected": "服务商拒绝登录或发件地址。核对发件授权码、登录名和服务商限制，勿连续重试。",
    "credential_unavailable": "发件凭据不可用，请在 Password → Outgoing (SMTP) 中重新保存。",
    "endpoint_unavailable": "缺少 SMTP 服务器，请先配置 Outgoing mail (SMTP)。",
    "tls_or_connection_failed": "请核对网络、端口、TLS 模式和服务器证书。",
    "timeout": "连接超时，请检查服务商和网络。",
}


def _inspect_managed(prefix, name, smtp, report):
    account, _ = _management(prefix, "account", "show", name)
    if account is None or account.get("name") != name:
        _issue(report, "account_unknown", "管理端未找到该账户。检查昵称、当前系统用户和管理模式。")
        return
    if account.get("enabled") is not True:
        _issue(report, "paused", "账户已暂停。补齐服务器和密码后选择 More → Enable account。")
    outgoing = account.get("outgoing")
    if not outgoing:
        if not any(issue["code"] == "smtp_missing" for issue in report["issues"]):
            _issue(report, "smtp_missing", "请在 Edit → Outgoing mail (SMTP) 下启用发信。")
    else:
        if account.get("outgoing_binding") != "ACTIVE":
            _issue(report, "password_missing", "请在 Password → Outgoing (SMTP) 中保存发件授权码。")
        if outgoing.get("verify_ssl") is not True or not (outgoing.get("use_ssl") or outgoing.get("start_ssl")):
            _issue(report, "tls_required", "请开启 TLS 或 STARTTLS 并验证服务器证书，再测试登录。")
    grants = account["allowed_mutations"]
    if grants is None:
        policy, _ = _management(prefix, "config", "policy")
        if policy is None:
            _issue(report, "grants_unknown", "无法读取 Default permissions，请检查管理端设置。")
            return
        grants = policy["allowed_mutations"]
    if not isinstance(grants, list) or "send" not in grants:
        _issue(report, "send_denied", "账户有效权限缺少 Send，请核对 Permissions & tags 和 Default permissions。")
    if smtp and not report["issues"]:
        report["smtp"] = "failed"
        data, error = _management(prefix, "account", "test", name, "outgoing")
        if data and data.get("name") == name and data.get("role") == "outgoing" and data.get("status") == "ok":
            report["smtp"] = "passed"
        elif error in _SMTP_ERRORS:
            _issue(report, error, _SMTP_ERRORS[error])
        else:
            _issue(report, "smtp_unknown", "未能验证 SMTP，请在本机核对账户和服务版本。")


def check(options):
    if (options.keys() - {"smtp", "recipients", "expected_email"}
            or not isinstance(options.get("smtp", False), bool)
            or not isinstance(options.get("recipients", []), list)
            or not all(isinstance(a, str) and ADDRESS.fullmatch(a) for a in options.get("recipients", []))
            or ("expected_email" in options and not (
                isinstance(options["expected_email"], str) and ADDRESS.fullmatch(options["expected_email"])))):
        raise ValueError("mail.check 仅接受布尔值 smtp、邮箱地址 expected_email 和单地址数组 recipients")

    report = {"status": "blocked", "smtp": "not_tested", "recipient_scope": "unknown", "issues": []}
    if not os.getenv("FAA_MAIL_MCP", "").strip():
        _issue(report, "missing_config", "当前进程没有 FAA_MAIL_MCP，请从设置变量的终端启动。")
        return report
    try:
        config = service_config()
    except (ValueError, RecursionError):
        _issue(report, "invalid_config", "请核对 FAA_MAIL_MCP 的 JSON、command、args 和 account_name。")
        return report
    try:
        asyncio.run(asyncio.wait_for(_inspect(config, options, report), timeout=30))
    except ImportError:
        _issue(report, "client_missing", "请在技能环境中安装 mcp==2.3.0。")
        return report
    except TimeoutError:
        _issue(report, "timeout", "MCP 启动或查询超时，请检查 uvx 缓存及服务状态。")
        return report
    except Exception:
        _issue(report, "service_error", "无法启动或查询 MCP，请核对命令、依赖、当前用户和账户配置。")
        return report

    prefix = _management_command(config)
    if not prefix:
        if not report["issues"]:
            report["status"] = "partial"
            _issue(report, "management_unavailable", "仅核对了 MCP 接口。请用手册中的 uvx 启动方式检查权限和 SMTP。")
        return report
    try:
        _inspect_managed(prefix, config["account_name"], options.get("smtp", False), report)
    except subprocess.TimeoutExpired:
        _issue(report, "timeout", "管理命令超时，请检查服务状态和网络。")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ImportError):
        _issue(report, "management_error", "无法核实管理端配置，请确认使用 1.20.2 的本机托管账户。")
    if not report["issues"]:
        report["status"] = "verified" if report["smtp"] == "passed" else "configured"
    return report
