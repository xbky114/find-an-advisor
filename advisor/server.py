"""Serve the local student panel and its JSON actions on IPv4 loopback."""

import json
import mimetypes
import os
import threading
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

from .core import COLLECTIONS, connect, database_path, get_record, run
from .panel import is_document, panel_result, update_project
from .workspace import (
    browse_directory,
    is_reserved_name,
    list_workspaces,
    record_workspace,
    remove_workspace,
    resolve_panel_workspace,
    use_workspace,
    validate_workspace_dir,
)


WWW = Path(__file__).resolve().parent.parent / "www"
_UNSET = object()
WEB_ACTIONS = {
    "state", "context", "profile.update", "preference.update", "interest.update",
    "experience.update", "contact.update", "contact.reply", "note.update",
    "compare", "interview.prepare", "discovery.add", "discovery.update", "discovery.rematch",
}


def workspace_banner(workspace_db: Path | None) -> str:
    if workspace_db is not None:
        return f"工作区：{workspace_db.parent}"
    return "未选择工作区，请在面板中选择"


def _workspace_info(active_db: Path | None) -> dict:
    recent = list_workspaces()
    if active_db is None:
        return {"ready": False, "path": None, "name": None, "recent": recent}
    folder = active_db.parent
    return {
        "ready": True,
        "path": str(folder),
        "name": folder.name or str(folder),
        "recent": recent,
    }


def _empty_state() -> dict:
    return {
        "profile": {},
        **{key: [] for key in COLLECTIONS},
        "coverage_summary": {},
        "workspace": _workspace_info(None),
    }


class Panel(BaseHTTPRequestHandler):
    timeout = 20

    def _active_workspace(self) -> Path | None:
        with self.server.workspace_lock:
            return self.server.workspace_db

    def _resolve_live_workspace(self) -> Path | None:
        active_db = self._active_workspace()
        if active_db is not None and not os.environ.get("FAA_DB") and not active_db.parent.exists():
            with self.server.workspace_lock:
                if self.server.workspace_db == active_db:
                    self.server.workspace_db = None
            return None
        return active_db

    def _handle_workspace(self, action: str, data: dict) -> dict:
        if action == "workspace.switch":
            create = data.get("create", False)
            if not isinstance(create, bool):
                raise ValueError("create 须为布尔值")
            target = validate_workspace_dir(data.get("path"), create=create, require_absolute=True)
            if create:
                try:
                    target.mkdir(parents=True, exist_ok=True, mode=0o700)
                except OSError as exc:
                    raise ValueError(f"无法创建工作区目录：{exc}") from exc
            new_db = target / "advisor.sqlite3"
            with use_workspace(new_db):
                result = panel_result("state", run("state", {}))
            recent = list_workspaces()
            if not recent or os.path.normcase(recent[0]["path"]) != os.path.normcase(str(target)):
                try:
                    record_workspace(target, explicit=True)
                except OSError:
                    pass
            with self.server.workspace_lock:
                self.server.workspace_db = new_db
            result["workspace"] = _workspace_info(new_db)
            return result
        if action == "workspace.remove":
            raw_path = data.get("path")
            if not isinstance(raw_path, str) or not raw_path.strip():
                raise ValueError("请指定要移除的工作区路径")
            remove_workspace(raw_path)
            return {"workspace": _workspace_info(self._resolve_live_workspace())}
        if action == "workspace.browse":
            active_db = self._resolve_live_workspace()
            default_dir = active_db.parent if active_db is not None and active_db.parent.is_dir() else None
            return browse_directory(data.get("path"), default_path=default_dir)
        if action == "workspace.refresh":
            return {"workspace": _workspace_info(self._resolve_live_workspace())}
        raise ValueError("未知的工作区操作")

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
        try:
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            # A closed tab cannot receive an error response either.
            self.close_connection = True

    def do_GET(self):
        if not self._local():
            return self._response(403, {"error": "仅接受同源请求"})
        path = unquote(self.path.partition("?")[0])
        if path == "/api/state":
            active_db = self._resolve_live_workspace()
            if active_db is None:
                return self._response(200, _empty_state())
            try:
                with use_workspace(active_db):
                    result = panel_result("state", run("state", {}))
                result["workspace"] = _workspace_info(active_db)
                return self._response(200, result)
            except Exception:
                return self._response(500, {"error": "无法读取本地档案，请检查数据库路径和文件权限"})
        if path.startswith("/api/materials/"):
            return self._material(path.removeprefix("/api/materials/"))
        name = "index.html" if path == "/" else path.removeprefix("/")
        # Reject absolute paths, device names and parent traversal before filesystem access.
        parts = name.split("/")
        if any(not p or p.startswith(".") or is_reserved_name(p) for p in parts) or any(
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

    def _material(self, key):
        # Resolve a registered final document by ID only. Never serve sibling work files.
        active_db = self._active_workspace()
        if active_db is None:
            return self._response(404, {"error": "材料不存在或已移动"})
        with use_workspace(active_db):
            with closing(connect()) as db:
                item = get_record(db, "materials", key)
            if item and is_document(item):
                try:
                    root = database_path().parent
                    file = Path(item["path"]).resolve(strict=True)
                    if (any(file.is_relative_to(root / name) for name in ("CV", "PPT", "附件库", "email_drafts", "materials"))
                            and file == Path(item["path"]) and file.is_file()):
                        return self._response(200, file.read_bytes(), "application/octet-stream")
                except (OSError, ValueError, RuntimeError):
                    pass
        self._response(404, {"error": "材料不存在或已移动"})

    def do_POST(self):
        if not self._local():
            return self._response(403, {"error": "仅接受同源请求"})
        if self.path not in ("/api", "/api/attachments"):
            return self._response(404, {"error": "找不到接口"})
        upload = self.path == "/api/attachments"
        mime = "application/octet-stream" if upload else "application/json"
        if self.headers.get_content_type() != mime:
            return self._response(415, {"error": f"请提交 {mime}"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            limit = 25 if upload else 8
            if not 0 < length <= limit * 1024 * 1024:
                return self._response(413, {"error": f"请求体长度须在 1 字节至 {limit} MiB 之间"})
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError("未收到完整数据，请重试")
            if upload:
                active_db = self._active_workspace()
                if active_db is None:
                    return self._response(400, {"error": "请先选择或新建工作区"})
                from .materials import upload_attachment
                name = unquote(self.headers.get("X-Attachment-Name", ""), errors="strict")
                with use_workspace(active_db):
                    result = upload_attachment(self.headers.get("X-Attachment-Kind"), name, raw)
                return self._response(200, result)
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                raise ValueError("请提交 JSON 对象")
            action, data = payload.get("action"), payload.get("data", {})
            if not isinstance(action, str) or not isinstance(data, dict):
                raise ValueError("action 须为字符串，data 须为对象")
            if action in {"workspace.switch", "workspace.remove", "workspace.refresh", "workspace.browse"}:
                return self._response(200, self._handle_workspace(action, data))
            if action == "project.update" or action in WEB_ACTIONS or action.startswith("mail."):
                active_db = self._active_workspace()
                if active_db is None:
                    return self._response(400, {"error": "请先选择或新建工作区"})
                with use_workspace(active_db):
                    if action == "project.update":
                        result = update_project(data)
                    elif action in WEB_ACTIONS:
                        if action == "profile.update" and "projects" in data:
                            raise ValueError("请刷新页面后逐条修改经历。")
                        result = run(action, data)
                    else:
                        from .mail import handle_web
                        result = handle_web(action, data)
                    result = panel_result(action, result)
            else:
                return self._response(403, {"error": "面板不允许这项操作"})
        except (ValueError, TypeError, KeyError) as exc:
            return self._response(400, {"error": str(exc)})
        except Exception:
            self.log_error("本地服务处理失败")
            return self._response(500, {"error": "本地服务处理失败，请检查安装及配置"})
        self._response(200, result)


def make_server(port=8765, *, web_root=WWW, workspace=_UNSET):
    server = ThreadingHTTPServer(("127.0.0.1", port), Panel)
    server.web_root = Path(web_root).resolve()
    server.workspace_lock = threading.Lock()
    if workspace is _UNSET:
        server.workspace_db = resolve_panel_workspace()
    elif workspace is None:
        server.workspace_db = None
    else:
        server.workspace_db = resolve_panel_workspace(workspace)
    return server


def serve(port=8765, *, workspace=_UNSET):
    with make_server(port, workspace=workspace) as server:
        print(f"http://127.0.0.1:{server.server_port}/   {workspace_banner(server.workspace_db)}   按 Ctrl+C 停止", flush=True)
        server.serve_forever()
