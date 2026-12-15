# 04 Review and send email

Status: closed
Depends on: 01

Implement advisor/mail.py for scoped batch drafts, review, identity checks, version-specific confirmation, MCP delivery, safe retry and editable export. Verify T11–12 with a controlled mail service. Publish references/mail.md. See ../contract.md and ../spec.md.

验收通过。`9451de1` 的 `tests/test_mail.py` 共 16 项通过，覆盖 80 人批量审核、去重、修改后重新确认、失败重试及导出。仅使用模拟邮箱。
