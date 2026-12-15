"""Serve the local student panel and its JSON actions on IPv4 loopback."""

import json
import mimetypes
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

from .core import run


WWW = Path(__file__).resolve().parent.parent / "www"
WEB_ACTIONS = {
    "state", "context", "profile.update", "preference.update", "interest.update",
    "experience.update", "contact.update", "contact.reply", "note.update",
    "compare", "interview.prepare", "discovery.add", "discovery.update", "discovery.rematch",
}


def _reserved(name):
    if hasattr(os.path, "isreserved"):
        return os.path.isreserved(name)
    return Path(name).is_reserved()


class Panel(BaseHTTPRequestHandler):
    timeout = 20

    def _local(self):
        host = self.headers.get("Host")
        origin = self.headers.get("Origin")
        port = self.server.server_port
        return (
            host in {f"127.0.0.1:{port}", f"localhost:{port}"}
            and origin in {None, f"http://{host}"}
            and self.headers.get("Sec-Fetch-Site") in {None, "same-origin", "none"}
        )

    def _response(self, status, data, mime="application/json; charset=utf-8"):
        if isinstance(data, dict):
            data = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        ))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self._local():
            return self._response(403, {"error": "仅接受同源请求"})
        path = unquote(self.path.partition("?")[0])
        if path == "/api/state":
            try:
                return self._response(200, run("state", {}))
            except Exception:
                return self._response(500, {"error": "无法读取本地档案，请检查数据库路径和文件权限"})
        name = "index.html" if path == "/" else path.removeprefix("/")
        # Reject absolute paths, device names and parent traversal before filesystem access.
        parts = name.split("/")
        if any(not p or p.startswith(".") or _reserved(p) for p in parts) or any(
            ch in name for ch in ("\\", ":", "\x00")
        ):
            return self._response(404, {"error": "找不到页面"})
        try:
            root = self.server.web_root
            file = (root / name).resolve()
            if file.is_relative_to(root) and file.is_file():
                mime = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
                if file.suffix == ".js":
                    mime = "text/javascript"
                return self._response(200, file.read_bytes(), mime)
        except (OSError, ValueError):
            pass
        self._response(404, {"error": "找不到页面"})

    def do_POST(self):
        if not self._local():
            return self._response(403, {"error": "仅接受同源请求"})
        if self.path != "/api":
            return self._response(404, {"error": "找不到接口"})
        if self.headers.get_content_type() != "application/json":
            return self._response(415, {"error": "请提交 application/json"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 8 * 1024 * 1024:
                return self._response(413, {"error": "请求体长度须在 1 字节至 8 MiB 之间"})
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("请提交 JSON 对象")
            action, data = payload.get("action"), payload.get("data", {})
            if not isinstance(action, str) or not isinstance(data, dict):
                raise ValueError("action 须为字符串，data 须为对象")
            if action in WEB_ACTIONS:
                result = run(action, data)
            elif action.startswith("mail."):
                from .mail import handle_web
                result = handle_web(action, data)
            else:
                return self._response(403, {"error": "面板不允许这项操作"})
        except (ValueError, TypeError, KeyError) as exc:
            return self._response(400, {"error": str(exc)})
        except Exception:
            self.log_error("本地服务处理失败")
            return self._response(500, {"error": "本地服务处理失败，请检查安装及配置"})
        self._response(200, result)


def make_server(port=8765, *, web_root=WWW):
    server = ThreadingHTTPServer(("127.0.0.1", port), Panel)
    server.web_root = Path(web_root).resolve()
    return server


def serve(port=8765):
    with make_server(port) as server:
        print(f"http://127.0.0.1:{server.server_port}/   按 Ctrl+C 停止", flush=True)
        server.serve_forever()
