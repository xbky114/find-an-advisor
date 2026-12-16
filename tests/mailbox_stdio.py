"""Controlled stdio mailbox using mcp-email-server 1.20.2's send_email wire contract."""
import hashlib
import json
import sys
from pathlib import Path

from mcp.server import MCPServer


server = MCPServer("test-mailbox")
mailbox = Path(sys.argv[1])


@server.tool()
def list_available_accounts() -> list[dict]:
    return [{"account_name": "controlled", "email_address": "student@example.org", "can_send": True}]


@server.tool()
def list_allowed_recipients() -> list[str]:
    return ["*@example.org"]


@server.tool(structured_output=False)
def send_email(account_name: str, recipients: list[str], subject: str, body: str,
               attachments: list[str] | None = None) -> str:
    recipient, = recipients
    assert account_name == "controlled"
    assert recipient.endswith("@example.org")
    if recipient == "fail@example.org" and not mailbox.with_suffix(".retry").exists():
        mailbox.with_suffix(".retry").touch()
        return f"Email delivery [failed: {recipient} (smtp-recipient-rejected); sent-copy: skipped]"
    files = {Path(p).name: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in attachments or []}
    with mailbox.open("a", encoding="utf-8") as output:
        print(json.dumps(dict(to=recipient, subject=subject, body=body, files=files)), file=output)
    if recipient == "lost@example.org":
        return f"Email delivery [unknown: {recipient} (smtp-data-unknown); sent-copy: skipped]"
    if recipient == "copy@example.org":
        return f"Email delivery [succeeded: {recipient}; message-id: <m@example.org>; sent-copy: failed]"
    info = f" with {len(attachments)} attachment(s)" if attachments else ""
    return f"Email sent successfully to {recipient}{info}. Message-Id: <m@example.org>"


server.run()
