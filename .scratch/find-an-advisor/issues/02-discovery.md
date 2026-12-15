# 02 Advisor discovery and coverage

Status: closed
Depends on: none

Implement advisor/discovery.py, real directory traversal, retries, coverage reporting, inclusive matching, manual edits and rematching. Verify T06–09 using observed requests to controlled websites. Publish references/discovery.md. See ../contract.md and ../spec.md.

验收通过。`9451de1` 的 `tests/test_discovery.py` 共 24 项通过，覆盖受控网站的动态目录、分页和外链访问、失败恢复、缺口报告、重新匹配及网址换人。
