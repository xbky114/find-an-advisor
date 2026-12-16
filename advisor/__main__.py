"""Command-line gateway for the local workspace."""

import argparse
import json
import sys
from pathlib import Path

from .core import run


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        prog="python -m advisor",
        description="管理导师工作台。使用 context 查看档案，state 查看全部数据，serve 启动面板。",
        epilog="示例 python -m advisor profile.update student.json。操作列表见 references/core.md。",
    )
    parser.add_argument("action", help="操作名，如 profile.update")
    parser.add_argument("file", nargs="?", help="UTF-8 JSON 文件或 - 表示标准输入")
    parser.add_argument("--port", type=int, default=8765, help="面板端口，默认 8765")
    args = parser.parse_args()
    try:
        if args.action == "serve":
            from .server import serve
            serve(args.port)
            return 0
        if args.file and args.file != "-":
            data = json.loads(Path(args.file).read_text(encoding="utf-8-sig"))
        elif (args.file == "-" or args.action not in {"state", "context", "compare", "mail.check", "mail.sync", "discovery.report"}
              or (args.action == "compare" and sys.stdin and not sys.stdin.isatty())):
            data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig") or "{}")
        else:
            data = {}
        result = run(args.action, data)
        status = 1 if args.action == "mail.check" and result["status"] in {"blocked", "partial"} else 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        result = {"error": str(exc) or type(exc).__name__}
        status = 1
    print(json.dumps(result, ensure_ascii=False))
    return status


if __name__ == "__main__":
    sys.exit(main())
