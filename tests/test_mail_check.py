"""No live mailbox, stored credentials or network connections are used here."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from advisor import mail, mail_service
from advisor.core import run


class CheckEntryPoints(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, FAA_DB=str(self.folder / "unused.db"), FAA_MAIL_MCP=""))

    def test_cli_without_config_does_not_wait_for_input_or_open_db(self):
        proc = subprocess.run([sys.executable, "-m", "advisor", "mail.check"], input=b"invalid",
                              capture_output=True, timeout=10)
        self.assertEqual(1, proc.returncode)
        self.assertEqual("missing_config", json.loads(proc.stdout)["issues"][0]["code"])
        self.assertEqual([], list(self.folder.iterdir()))

    def test_invalid_config_is_not_echoed(self):
        for value in ("not-json-password", "null", '{"command":"sensitive","args":[1],"account_name":"x"}'):
            os.environ["FAA_MAIL_MCP"] = value
            result = run("mail.check", {})
            self.assertEqual("invalid_config", result["issues"][0]["code"])
            self.assertNotIn("sensitive", str(result))
            self.assertNotIn("not-json-password", str(result))

    def test_web_and_overrides_are_rejected(self):
        with self.assertRaises(ValueError):
            mail.handle_web("mail.check", {"smtp": True})
        for data in ({"password": "unused"}, {"command": "other"}, {"account_name": "other"},
                     {"smtp": "false"}, {"recipients": "me@example.org"}, {"expected_email": 2},
                     {"recipients": ["a@example.org,b@example.org"]}):
            with self.assertRaises(ValueError):
                run("mail.check", data)

    def test_real_stdio_checks_policy_without_delivery_or_management_of_custom_command(self):
        mailbox = self.folder / "mailbox.jsonl"
        os.environ["FAA_MAIL_MCP"] = json.dumps({
            "command": sys.executable, "account_name": "controlled",
            "args": ["-B", "-X", "utf8", str(Path(__file__).with_name("mailbox_stdio.py")), str(mailbox)],
        })
        result = run("mail.check", {"smtp": True, "recipients": ["one@EXAMPLE.org", "two@example.net"]})
        self.assertEqual("restricted", result["recipient_scope"])
        self.assertEqual([2], result["blocked_indices"])
        self.assertEqual("blocked", result["status"])
        self.assertEqual("not_tested", result["smtp"])
        self.assertNotIn("two@example.net", str(result))
        with patch.object(mail_service, "_management") as management:
            result = run("mail.check", {"smtp": True})
            self.assertEqual("partial", result["status"])
            management.assert_not_called()
        self.assertEqual([], list(self.folder.iterdir()))

    def test_startup_failure_is_sanitized(self):
        os.environ["FAA_MAIL_MCP"] = json.dumps({
            "command": str(self.folder / "sensitive-does-not-exist"), "args": [], "account_name": "account",
        })
        result = run("mail.check", {})
        self.assertEqual("service_error", result["issues"][0]["code"])
        self.assertNotIn("sensitive", str(result))


class ManagedChecks(unittest.TestCase):
    def setUp(self):
        config = {"command": "uvx", "args": ["--offline", "--python", "a path/python",
                                             "mcp-email-server@1.20.2", "stdio"], "account_name": "student"}
        self.enterContext(patch.dict(os.environ, FAA_MAIL_MCP=json.dumps(config)))
        self.account = {"account_name": "student", "can_send": True, "email_address": "me@example.org"}
        self.tools = {"send_email": dict.fromkeys(mail_service.SEND_FIELDS),
                      "list_available_accounts": {}, "list_allowed_recipients": {}}
        self.patterns = ["*"]
        self.details = {"name": "student", "enabled": True, "outgoing_binding": "ACTIVE",
                        "outgoing": {"use_ssl": True, "verify_ssl": True}, "allowed_mutations": None}
        self.default = ["send"]
        self.smtp_error = None
        self.calls = []
        self.enterContext(patch.object(mail_service, "session", self.session))
        self.enterContext(patch.object(subprocess, "run", self.management))

    @asynccontextmanager
    async def session(self, config):
        yield self

    async def list_tools(self):
        return SimpleNamespace(tools=[SimpleNamespace(name=k, input_schema={"properties": v})
                                      for k, v in self.tools.items()])

    async def call_tool(self, name, args):
        self.assertEqual({}, args)
        rows = {"list_available_accounts": [self.account], "list_allowed_recipients": self.patterns}[name]
        return SimpleNamespace(is_error=False, structured_content={"result": rows})

    def management(self, argv, **kwargs):
        self.assertEqual(["uvx", "--offline", "--python", "a path/python", "mcp-email-server@1.20.2"], argv[:5])
        self.assertEqual(["--json", "--"], argv[7:9])
        self.assertEqual(subprocess.DEVNULL, kwargs["stdin"])
        self.assertNotIn("FAA_MAIL_MCP", kwargs["env"])
        cmd = ".".join(argv[5:7])
        self.calls.append(cmd)
        if cmd == "account.show":
            self.assertEqual(["student"], argv[9:])
            data = self.details
        elif cmd == "config.policy":
            data = {"allowed_mutations": self.default}
        else:
            self.assertEqual("account.test", cmd)
            self.assertEqual(["student", "outgoing"], argv[9:])
            if self.smtp_error:
                error = {"code": self.smtp_error, "message": "private server output"}
                return subprocess.CompletedProcess(argv, 1, json.dumps({"ok": False, "error": error}))
            data = {"name": "student", "status": "ok", "role": "outgoing"}
        return subprocess.CompletedProcess(argv, 0, json.dumps({"ok": True, "command": cmd, "data": data}))

    def test_default_never_logs_in(self):
        result = run("mail.check", {"expected_email": "me@example.org"})
        self.assertEqual({"status": "configured", "issues": [], "recipient_scope": "all", "smtp": "not_tested"}, result)
        self.assertEqual(["account.show", "config.policy"], self.calls)

    def test_explicit_smtp_success_and_rejection(self):
        self.assertEqual("verified", run("mail.check", {"smtp": True})["status"])
        self.smtp_error = "authentication_or_provider_rejected"
        result = run("mail.check", {"smtp": True})
        self.assertEqual("failed", result["smtp"])
        self.assertEqual("blocked", result["status"])
        self.assertEqual(self.smtp_error, result["issues"][0]["code"])
        self.assertNotIn("private server output", str(result))
        self.assertEqual(2, self.calls.count("account.test"))

    def assert_blocked(self, *codes, **options):
        self.calls.clear()
        result = run("mail.check", {"smtp": True, **options})
        self.assertEqual("blocked", result["status"])
        self.assertCountEqual(codes, [issue["code"] for issue in result["issues"]])
        self.assertNotIn("account.test", self.calls)

    def test_wrong_identity_paused_or_incomplete(self):
        self.assert_blocked("sender_mismatch", expected_email="other@example.org")
        self.account["account_name"] = "something else"
        self.assert_blocked("account_unavailable")
        self.details.update(enabled=False, outgoing_binding="MISSING")
        self.assert_blocked("account_unavailable", "paused", "password_missing")

    def test_missing_smtp_and_empty_allowlist_are_reported_together(self):
        self.account["can_send"] = False
        self.details["outgoing"] = None
        self.patterns = []
        self.assert_blocked("smtp_missing", "empty_allowlist")

    def test_permission_override_and_insecure_transport(self):
        self.default = []
        self.assert_blocked("send_denied")
        self.details["allowed_mutations"] = ["send"]
        self.assertEqual("configured", run("mail.check", {})["status"])
        self.default = ["send"]
        self.details["allowed_mutations"] = []
        self.assert_blocked("send_denied")
        self.details["allowed_mutations"] = None
        self.details["outgoing"]["verify_ssl"] = False
        self.assert_blocked("tls_required")

    def test_incompatible_or_missing_tools(self):
        del self.tools["send_email"]["attachments"]
        del self.tools["list_available_accounts"]
        del self.tools["list_allowed_recipients"]
        self.assert_blocked("incompatible_tool", "accounts_unknown", "policy_unknown")
