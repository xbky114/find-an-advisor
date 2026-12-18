"""Unified command-line and panel launcher for Find an Advisor."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sys

from .core import run


@contextmanager
def _workspace_dir(directory):
    if not directory:
        yield None
        return
    target = Path(directory).expanduser().resolve()
    if target.exists() and not target.is_dir():
        raise ValueError(f"工作区路径不是目录：{target}")
    target.mkdir(parents=True, exist_ok=True)
    previous_db = os.environ.get("FAA_DB")
    os.environ["FAA_DB"] = str(target / "advisor.sqlite3")
    try:
        yield target
    finally:
        if previous_db is None:
            os.environ.pop("FAA_DB", None)
        else:
            os.environ["FAA_DB"] = previous_db


def open_panel(port=0, *, directory=None):
    from .server import make_server

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    with _workspace_dir(directory):
        with make_server(port) as server:
            url = f"http://127.0.0.1:{server.server_port}/"
            print(url, "  保持窗口打开，按 Ctrl+C 停止。", flush=True)
            if sys.stdout.isatty():
                import webbrowser
                webbrowser.open(url)
            server.serve_forever()


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        prog="advisor",
        description="管理导师工作台。不带操作名直接打开本地面板；使用 context 查看档案，state 查看全部数据，serve 启动面板。",
        epilog="示例 advisor 或 advisor profile.update student.json。操作列表见 references/core.md。",
    )
    parser.add_argument("action", nargs="?", help="操作名，如 profile.update；省略时直接打开本地面板")
    parser.add_argument("file", nargs="?", help="UTF-8 JSON 文件或 - 表示标准输入")
    parser.add_argument("--port", type=int, default=None, help="面板端口（无操作名启动时默认自动分配，serve 默认 8765）")
    parser.add_argument("--dir", dest="directory", default=None, help="工作区目录路径")
    args = parser.parse_args(argv)
    if args.action is None:
        try:
            open_panel(port=0 if args.port is None else args.port, directory=args.directory)
            return 0
        except KeyboardInterrupt:
            return 0
        except Exception as exc:
            print(json.dumps({"error": str(exc) or type(exc).__name__}, ensure_ascii=False), file=sys.stderr)
            return 1
    try:
        if args.action == "serve":
            with _workspace_dir(args.directory):
                from .server import serve
                serve(8765 if args.port is None else args.port)
            return 0
        if args.file and args.file != "-":
            data = json.loads(Path(args.file).read_text(encoding="utf-8-sig"))
        elif (args.file == "-" or args.action not in {"state", "context", "compare", "mail.check", "mail.sync"}
              or (args.action == "compare" and sys.stdin and not sys.stdin.isatty())):
            data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig") or "{}")
        else:
            data = {}
        with _workspace_dir(args.directory):
            result = run(args.action, data)
        status = 1 if args.action == "mail.check" and result["status"] in {"blocked", "partial"} else 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        result = {"error": str(exc) or type(exc).__name__}
        status = 1
    print(json.dumps(result, ensure_ascii=False))
    return status
