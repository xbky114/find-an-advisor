"""Workspace registry, auto-resolution, and panel workspace switching."""

import json
import os
import shutil
import tempfile
import threading
import unittest
from contextlib import chdir, closing
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from advisor.core import connect, put_record, run
from advisor.server import make_server
from advisor.workspace import (
    SKILL_ROOT,
    database_path,
    is_reserved_name,
    list_workspaces,
    record_workspace,
    remove_workspace,
    resolve_desktop,
    resolve_panel_workspace,
    use_workspace,
    validate_workspace_dir,
)


class WorkspaceRegistry(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.registry = self.root / "workspaces.json"
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "FAA_DB": "",
                    "FAA_WORKSPACES": str(self.registry),
                    "FAA_NO_RECENT": "",
                },
            )
        )

    def test_use_workspace_binds_context_without_mutating_env(self):
        ws_a = self.root / "ws_a"
        ws_b = self.root / "ws_b"
        ws_a.mkdir()
        ws_b.mkdir()
        with chdir(ws_a):
            self.assertEqual(database_path(), ws_a / "advisor.sqlite3")
            with use_workspace(ws_b):
                self.assertEqual(database_path(), ws_b / "advisor.sqlite3")
                self.assertEqual(os.environ.get("FAA_DB"), "")
            self.assertEqual(database_path(), ws_a / "advisor.sqlite3")
            custom_db = ws_b / "custom.db"
            with use_workspace(custom_db):
                self.assertEqual(database_path(), custom_db)

    def test_connect_records_workspace_and_remove_preserves_disk_files(self):
        ws_a = self.root / "summer_2026"
        ws_b = self.root / "baoyan_2026"
        ws_a.mkdir()
        ws_b.mkdir()
        with chdir(ws_a):
            run("profile.update", {"name": "林舟"})
        with chdir(ws_b):
            run("profile.update", {"name": "陈明"})

        recent = list_workspaces()
        self.assertEqual([item["path"] for item in recent], [str(ws_b), str(ws_a)])
        self.assertTrue(all(item["exists"] and item["has_db"] for item in recent))
        self.assertEqual(recent[0]["name"], "baoyan_2026")

        remove_workspace(str(ws_b))
        self.assertEqual([item["path"] for item in list_workspaces()], [str(ws_a)])
        self.assertTrue((ws_b / "advisor.sqlite3").is_file())

    def test_recording_skips_when_opt_out_or_faa_db_without_registry_override(self):
        ws = self.root / "isolated"
        ws.mkdir()
        with patch.dict(os.environ, {"FAA_NO_RECENT": "1"}):
            with chdir(ws):
                run("profile.update", {"name": "测试"})
        self.assertEqual(list_workspaces(), [])

        fake_home = self.root / "fake_home"
        fake_home.mkdir()
        real_index = fake_home / ".config" / "find-an-advisor" / "workspaces.json"
        with patch.dict(
            os.environ,
            {"FAA_DB": str(ws / "test.db"), "FAA_WORKSPACES": "", "FAA_NO_RECENT": ""},
        ):
            with patch("pathlib.Path.home", return_value=fake_home):
                run("profile.update", {"name": "隔离测试"})
        self.assertFalse(real_index.exists())

    def test_recording_skips_skill_root_and_desktop_unless_explicit(self):
        fake_home = self.root / "home"
        desktop = fake_home / "Desktop"
        desktop.mkdir(parents=True)
        with patch("pathlib.Path.home", return_value=fake_home):
            record_workspace(SKILL_ROOT)
            record_workspace(desktop)
            self.assertEqual(list_workspaces(), [])
            record_workspace(desktop, explicit=True)
            self.assertEqual([item["path"] for item in list_workspaces()], [str(desktop)])

    def test_recent_list_caps_at_20_entries(self):
        for i in range(25):
            folder = self.root / f"ws_{i:02d}"
            folder.mkdir()
            record_workspace(folder)
        recent = list_workspaces()
        self.assertEqual(len(recent), 20)
        self.assertEqual(recent[0]["name"], "ws_24")

    def test_validate_workspace_dir_rejects_invalid_and_handles_create(self):
        regular_file = self.root / "plain.txt"
        regular_file.write_text("hi", encoding="utf-8")
        missing = self.root / "brand_new"

        for bad in ("", "   ", "bad\x00path", "bad\npath", str(regular_file), str(SKILL_ROOT), "CON", str(self.root / "NUL")):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_workspace_dir(bad)

        with self.assertRaises(ValueError):
            validate_workspace_dir(str(missing), create=False)

        validated = validate_workspace_dir(str(missing), create=True)
        self.assertEqual(validated, missing)
        self.assertFalse(missing.exists())

    def test_resolve_panel_workspace_precedence_and_empty_onboarding(self):
        empty_cwd = self.root / "empty_cwd"
        ws_recent = self.root / "recent_ws"
        ws_cwd = self.root / "cwd_ws"
        ws_explicit = self.root / "explicit_ws"
        for d in (empty_cwd, ws_recent, ws_cwd, ws_explicit):
            d.mkdir()

        # 1. No DB anywhere -> None (onboarding), and NO DB created in cwd
        with chdir(empty_cwd):
            self.assertIsNone(resolve_panel_workspace())
            self.assertFalse((empty_cwd / "advisor.sqlite3").exists())

        # 2. Recent workspace exists with DB -> falls back to recent
        with chdir(ws_recent):
            run("profile.update", {"name": "最近"})
        with chdir(empty_cwd):
            self.assertEqual(resolve_panel_workspace(), ws_recent / "advisor.sqlite3")
            self.assertFalse((empty_cwd / "advisor.sqlite3").exists())

        # 3. CWD has advisor.sqlite3 -> beats recent
        with chdir(ws_cwd):
            run("profile.update", {"name": "当前"})
            self.assertEqual(resolve_panel_workspace(), ws_cwd / "advisor.sqlite3")

        # 4. FAA_DB -> beats CWD
        env_db = self.root / "env_locked" / "locked.db"
        with patch.dict(os.environ, {"FAA_DB": str(env_db)}):
            with chdir(ws_cwd):
                self.assertEqual(resolve_panel_workspace(), env_db)

        # 5. explicit_dir -> beats FAA_DB
        with patch.dict(os.environ, {"FAA_DB": str(env_db)}):
            self.assertEqual(
                resolve_panel_workspace(ws_explicit),
                ws_explicit / "advisor.sqlite3",
            )

    def test_db_suffix_directory_and_nonexistent_dir_resolution(self):
        dir_named_db = self.root / "research.db"
        dir_named_db.mkdir()
        nonexistent_dir = self.root / "future_workspace"
        nonexistent_db = self.root / "custom.sqlite3"

        self.assertEqual(
            resolve_panel_workspace(dir_named_db),
            dir_named_db / "advisor.sqlite3",
        )
        with use_workspace(dir_named_db):
            self.assertEqual(database_path(), dir_named_db / "advisor.sqlite3")
        with use_workspace(nonexistent_dir):
            self.assertEqual(database_path(), nonexistent_dir / "advisor.sqlite3")
        with use_workspace(nonexistent_db):
            self.assertEqual(database_path(), nonexistent_db)

    def test_validate_workspace_dir_rejects_relative_and_skill_root_subdirs(self):
        with self.assertRaisesRegex(ValueError, "请输入完整的本地文件夹绝对路径"):
            validate_workspace_dir("relative_subdir", create=True, require_absolute=True)
        with self.assertRaisesRegex(ValueError, "请输入完整的本地文件夹绝对路径"):
            validate_workspace_dir(".", create=False, require_absolute=True)

        for skill_sub in (SKILL_ROOT / "advisor", SKILL_ROOT / "www", SKILL_ROOT / "new_nested"):
            with self.subTest(skill_sub=skill_sub):
                with self.assertRaises(ValueError):
                    validate_workspace_dir(str(skill_sub), create=True, require_absolute=True)

        fake_home = self.root / "tilde_home"
        fake_home.mkdir()
        with patch("pathlib.Path.home", return_value=fake_home), patch.dict(
            os.environ, {"HOME": str(fake_home), "USERPROFILE": str(fake_home)}
        ):
            resolved = validate_workspace_dir("~/advisor-2026", create=True, require_absolute=True)
            self.assertEqual(resolved, fake_home / "advisor-2026")

        self.assertTrue(is_reserved_name("CON"))
        self.assertTrue(is_reserved_name("nul.txt"))
        self.assertFalse(is_reserved_name("advisor"))

    def test_record_workspace_skips_head_rewrite_and_ignores_localized_desktops(self):
        ws = self.root / "head_ws"
        ws.mkdir()
        self.assertTrue(record_workspace(ws))
        with patch("advisor.workspace.atomic_write") as mock_write:
            self.assertFalse(record_workspace(ws))
            mock_write.assert_not_called()

        custom_desktop = self.root / "custom_desktop"
        custom_desktop.mkdir()
        with patch.dict(os.environ, {"FAA_DESKTOP": str(custom_desktop)}):
            self.assertEqual(resolve_desktop(), custom_desktop)
            self.assertFalse(record_workspace(custom_desktop))

        fake_home = self.root / "zh_home"
        zh_desktop = fake_home / "桌面"
        od_zh_desktop = fake_home / "OneDrive" / "桌面"
        zh_desktop.mkdir(parents=True)
        od_zh_desktop.mkdir(parents=True)
        with patch.dict(os.environ, {"FAA_DESKTOP": ""}), patch("pathlib.Path.home", return_value=fake_home):
            self.assertFalse(record_workspace(zh_desktop))
            self.assertFalse(record_workspace(od_zh_desktop))


class PanelWorkspaceSwitching(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.registry = self.root / "workspaces.json"
        self.web_root = self.root / "www"
        self.web_root.mkdir()
        (self.web_root / "index.html").write_text("面板", encoding="utf-8")
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "FAA_DB": "",
                    "FAA_WORKSPACES": str(self.registry),
                    "FAA_NO_RECENT": "",
                },
            )
        )

    def _start_server(self, **kwargs):
        server = self.enterContext(make_server(0, web_root=self.web_root, **kwargs))
        host = f"127.0.0.1:{server.server_port}"
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(server.shutdown)
        return server, host

    def _request(self, host, path, payload=None, **headers):
        client = HTTPConnection(host, timeout=5)
        self.addCleanup(client.close)
        if payload is None:
            client.request("GET", path, headers=headers)
        else:
            headers.setdefault("Content-Type", "application/json")
            headers.setdefault("Origin", "http://" + host)
            body = payload if isinstance(payload, bytes) else json.dumps(payload)
            client.request("POST", path, body, headers)
        response = client.getresponse()
        return response.status, response.read()

    def test_empty_onboarding_creates_no_db_and_rejects_data_actions(self):
        empty_cwd = self.root / "empty_dir"
        empty_cwd.mkdir()
        with chdir(empty_cwd):
            _, host = self._start_server()
            status, body = self._request(host, "/api/state")
            self.assertEqual(status, 200)
            data = json.loads(body)
            self.assertFalse(data["workspace"]["ready"])
            self.assertIsNone(data["workspace"]["path"])
            self.assertEqual(data["profile"], {})
            self.assertEqual(data["teachers"], [])
            self.assertFalse((empty_cwd / "advisor.sqlite3").exists())

            status, body = self._request(host, "/api", {"action": "profile.update", "data": {"name": "林舟"}})
            self.assertEqual(status, 400)
            self.assertIn("请先选择或新建工作区", json.loads(body)["error"])

            status, body = self._request(
                host,
                "/api/attachments",
                b"%PDF-1.4\n%%EOF",
                **{
                    "Content-Type": "application/octet-stream",
                    "X-Attachment-Kind": "cv",
                    "X-Attachment-Name": "cv.pdf",
                },
            )
            self.assertEqual(status, 400)
            self.assertIn("请先选择或新建工作区", json.loads(body)["error"])

            status, _ = self._request(host, "/api/materials/missing-id")
            self.assertEqual(status, 404)

            status, _ = self._request(host, "/api", {"action": "forbidden.op", "data": {}})
            self.assertEqual(status, 403)
            self.assertFalse((empty_cwd / "advisor.sqlite3").exists())

    def test_switch_between_workspaces_isolates_records_materials_and_attachments(self):
        ws_a = self.root / "ws_alpha"
        ws_b = self.root / "ws_beta"
        ws_c = self.root / "ws_gamma_new"
        ws_a.mkdir()
        ws_b.mkdir()

        _, host = self._start_server(workspace=ws_a)

        # Populate ws_a
        status, _ = self._request(host, "/api", {"action": "profile.update", "data": {"name": "林舟"}})
        self.assertEqual(status, 200)
        mat_a_dir = ws_a / "materials"
        mat_a_dir.mkdir()
        pdf_a = mat_a_dir / "cv_a.pdf"
        pdf_a.write_bytes(b"%PDF-1.4\nALPHA\n%%EOF")
        with use_workspace(ws_a):
            with closing(connect()) as db, db:
                mat_a = put_record(db, "materials", {"kind": "cv", "path": str(pdf_a)})
        status, body = self._request(host, "/api/materials/" + mat_a["id"])
        self.assertEqual(status, 200)
        self.assertEqual(body, b"%PDF-1.4\nALPHA\n%%EOF")

        # Switch to ws_b
        status, body = self._request(host, "/api", {"action": "workspace.switch", "data": {"path": str(ws_b), "create": False}})
        self.assertEqual(status, 200)
        snap_b = json.loads(body)
        self.assertTrue(snap_b["workspace"]["ready"])
        self.assertEqual(snap_b["workspace"]["path"], str(ws_b))
        self.assertEqual(snap_b["workspace"]["name"], "ws_beta")
        self.assertEqual(snap_b["profile"], {})

        # ws_a material must NOT be downloadable in ws_b
        status, _ = self._request(host, "/api/materials/" + mat_a["id"])
        self.assertEqual(status, 404)

        # Populate ws_b and upload attachment into ws_b
        from io import BytesIO
        from PIL import Image

        png_buf = BytesIO()
        Image.new("RGB", (2, 2), color=(10, 20, 30)).save(png_buf, format="PNG")
        png_bytes = png_buf.getvalue()

        status, _ = self._request(host, "/api", {"action": "profile.update", "data": {"name": "陈明"}})
        self.assertEqual(status, 200)
        status, body = self._request(
            host,
            "/api/attachments",
            png_bytes,
            **{
                "Content-Type": "application/octet-stream",
                "X-Attachment-Kind": "transcript",
                "X-Attachment-Name": "score_b.png",
            },
        )
        self.assertEqual(status, 200)
        mat_b = json.loads(body)
        self.assertTrue(Path(mat_b["path"]).is_relative_to(ws_b))
        status, body = self._request(host, "/api/materials/" + mat_b["id"])
        self.assertEqual(status, 200)
        self.assertEqual(body, png_bytes)

        # Switch back to ws_a: ws_a data intact, ws_b material blocked
        status, body = self._request(host, "/api", {"action": "workspace.switch", "data": {"path": str(ws_a), "create": False}})
        self.assertEqual(status, 200)
        snap_a = json.loads(body)
        self.assertEqual(snap_a["profile"]["name"], "林舟")
        self.assertEqual(self._request(host, "/api/materials/" + mat_a["id"])[0], 200)
        self.assertEqual(self._request(host, "/api/materials/" + mat_b["id"])[0], 404)

        # Create a brand new workspace directory via create=True
        status, body = self._request(host, "/api", {"action": "workspace.switch", "data": {"path": str(ws_c), "create": True}})
        self.assertEqual(status, 200)
        self.assertTrue((ws_c / "advisor.sqlite3").is_file())
        self.assertEqual(json.loads(body)["workspace"]["path"], str(ws_c))

    def test_cross_origin_and_invalid_paths_rejected(self):
        ws = self.root / "valid_ws"
        ws.mkdir()
        regular_file = self.root / "not_a_dir.txt"
        regular_file.write_text("file", encoding="utf-8")
        missing = self.root / "does_not_exist"

        _, host = self._start_server(workspace=None)

        for action, payload in (
            ("workspace.switch", {"path": str(ws), "create": False}),
            ("workspace.remove", {"path": str(ws)}),
        ):
            status, _ = self._request(
                host,
                "/api",
                {"action": action, "data": payload},
                Origin="https://evil.example",
            )
            self.assertEqual(status, 403)

        for bad in ("", "   ", "bad\x00dir", str(regular_file), str(SKILL_ROOT), "CON", str(missing)):
            with self.subTest(bad=bad):
                status, _ = self._request(
                    host,
                    "/api",
                    {"action": "workspace.switch", "data": {"path": bad, "create": False}},
                )
                self.assertEqual(status, 400)

        status, _ = self._request(
            host,
            "/api",
            {"action": "workspace.switch", "data": {"path": str(ws), "create": "yes"}},
        )
        self.assertEqual(status, 400)

    def test_workspace_remove_clears_index_only_and_keeps_files(self):
        ws_a = self.root / "ws_keep_a"
        ws_b = self.root / "ws_keep_b"
        ws_a.mkdir()
        ws_b.mkdir()
        _, host = self._start_server(workspace=None)
        self.assertEqual(self._request(host, "/api", {"action": "workspace.switch", "data": {"path": str(ws_a), "create": False}})[0], 200)
        self.assertEqual(self._request(host, "/api", {"action": "workspace.switch", "data": {"path": str(ws_b), "create": False}})[0], 200)

        status, body = self._request(host, "/api", {"action": "workspace.remove", "data": {"path": str(ws_a)}})
        self.assertEqual(status, 200)
        recent_paths = [item["path"] for item in json.loads(body)["workspace"]["recent"]]
        self.assertNotIn(str(ws_a), recent_paths)
        self.assertIn(str(ws_b), recent_paths)
        self.assertTrue((ws_a / "advisor.sqlite3").is_file())

    def test_explicit_faa_db_locks_server_and_does_not_pollute_real_recent_list(self):
        fake_home = self.root / "home_clean"
        fake_home.mkdir()
        locked_dir = self.root / "locked_ws"
        locked_dir.mkdir()
        locked_db = locked_dir / "locked.db"
        real_index = fake_home / ".config" / "find-an-advisor" / "workspaces.json"

        with patch.dict(os.environ, {"FAA_DB": str(locked_db), "FAA_WORKSPACES": "", "FAA_NO_RECENT": ""}):
            with patch("pathlib.Path.home", return_value=fake_home):
                _, host = self._start_server()
                status, body = self._request(host, "/api/state")
                self.assertEqual(status, 200)
                data = json.loads(body)
                self.assertTrue(data["workspace"]["ready"])
                self.assertEqual(data["workspace"]["path"], str(locked_dir))
                status, _ = self._request(host, "/api", {"action": "profile.update", "data": {"name": "锁定模式"}})
                self.assertEqual(status, 200)
        self.assertTrue(locked_db.is_file())
        self.assertFalse(real_index.exists())

    def test_workspace_refresh_returns_fresh_disk_status_and_blocks_cross_origin(self):
        ws_a = self.root / "refresh_a"
        ws_b = self.root / "refresh_b"
        ws_c = self.root / "refresh_c"
        ws_a.mkdir()
        ws_b.mkdir()
        ws_c.mkdir()

        _, host = self._start_server(workspace=ws_a)
        status, _ = self._request(host, "/api", {"action": "profile.update", "data": {"name": "林舟"}})
        self.assertEqual(status, 200)

        # Simulate external changes on disk: ws_b recorded then deleted, ws_c added externally
        record_workspace(ws_b)
        shutil.rmtree(ws_b)
        with use_workspace(ws_c):
            run("profile.update", {"name": "外部新增"})

        status, _ = self._request(
            host,
            "/api",
            {"action": "workspace.refresh", "data": {}},
            Origin="https://evil.example",
        )
        self.assertEqual(status, 403)

        status, body = self._request(host, "/api", {"action": "workspace.refresh", "data": {}})
        self.assertEqual(status, 200)
        ws_info = json.loads(body)["workspace"]
        self.assertTrue(ws_info["ready"])
        self.assertEqual(ws_info["path"], str(ws_a))
        by_path = {item["path"]: item for item in ws_info["recent"]}
        self.assertTrue(by_path[str(ws_a)]["exists"])
        self.assertTrue(by_path[str(ws_a)]["has_db"])
        self.assertFalse(by_path[str(ws_b)]["exists"])
        self.assertFalse(by_path[str(ws_b)]["has_db"])
        self.assertTrue(by_path[str(ws_c)]["exists"])
        self.assertTrue(by_path[str(ws_c)]["has_db"])

    def test_workspace_switch_rejects_relative_and_skill_root_subdirs_and_writes_once(self):
        ws = self.root / "single_write_ws"
        ws.mkdir()
        _, host = self._start_server(workspace=None)

        for rel in ("relative_folder", ".", "..\\sibling"):
            with self.subTest(rel=rel):
                status, body = self._request(
                    host,
                    "/api",
                    {"action": "workspace.switch", "data": {"path": rel, "create": True}},
                )
                self.assertEqual(status, 400)
                self.assertIn("请输入完整的本地文件夹绝对路径", json.loads(body)["error"])

        for skill_sub in (str(SKILL_ROOT / "advisor"), str(SKILL_ROOT / "www")):
            with self.subTest(skill_sub=skill_sub):
                status, _ = self._request(
                    host,
                    "/api",
                    {"action": "workspace.switch", "data": {"path": skill_sub, "create": False}},
                )
                self.assertEqual(status, 400)

        import advisor.workspace as ws_mod
        real_atomic_write = ws_mod.atomic_write
        write_calls = []

        def counting_write(path, data):
            write_calls.append(Path(path))
            return real_atomic_write(path, data)

        with patch("advisor.workspace.atomic_write", side_effect=counting_write):
            status, _ = self._request(
                host,
                "/api",
                {"action": "workspace.switch", "data": {"path": str(ws), "create": False}},
            )
        self.assertEqual(status, 200)
        self.assertEqual(len(write_calls), 1)

    def test_deleted_active_workspace_returns_onboarding_without_recreating_dir(self):
        ws = self.root / "ephemeral_ws"
        ws.mkdir()
        _, host = self._start_server(workspace=ws)

        status, _ = self._request(host, "/api", {"action": "profile.update", "data": {"name": "临时"}})
        self.assertEqual(status, 200)
        self.assertTrue((ws / "advisor.sqlite3").is_file())

        shutil.rmtree(ws)
        self.assertFalse(ws.exists())

        status, body = self._request(host, "/api/state")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertFalse(data["workspace"]["ready"])
        self.assertIsNone(data["workspace"]["path"])
        self.assertFalse(ws.exists())

    def test_workspace_browse_lists_dirs_only_marks_db_and_enforces_same_origin(self):
        base = self.root / "browse_root"
        alpha = base / "Alpha"
        with_db = base / "Zebra_With_DB"
        hidden = base / ".hidden_dir"
        alpha.mkdir(parents=True)
        with_db.mkdir(parents=True)
        hidden.mkdir(parents=True)
        (with_db / "advisor.sqlite3").write_bytes(b"")
        (base / "secret.txt").write_text("do not expose files", encoding="utf-8")

        _, host = self._start_server(workspace=None)

        # Cross-origin blocked with 403.
        status, _ = self._request(
            host,
            "/api",
            {"action": "workspace.browse", "data": {"path": str(base)}},
            Origin="https://evil.example",
        )
        self.assertEqual(status, 403)

        # Same-origin browse lists subdirectories only, puts has_db first, hides dot-dirs and files.
        status, body = self._request(
            host,
            "/api",
            {"action": "workspace.browse", "data": {"path": str(base)}},
        )
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(Path(data["path"]).resolve(), base.resolve())
        self.assertTrue(data["can_select"])
        self.assertFalse(data["has_db"])
        self.assertEqual([e["name"] for e in data["entries"]], ["Zebra_With_DB", "Alpha"])
        self.assertTrue(data["entries"][0]["has_db"])
        self.assertFalse(data["entries"][1]["has_db"])
        self.assertGreaterEqual(len(data["breadcrumbs"]), 2)
        self.assertTrue(data["shortcuts"])

        # Browsing SKILL_ROOT marks can_select=False.
        status, body = self._request(
            host,
            "/api",
            {"action": "workspace.browse", "data": {"path": str(SKILL_ROOT)}},
        )
        self.assertEqual(status, 200)
        self.assertFalse(json.loads(body)["can_select"])

        # Browsing __roots__ returns drive list on Windows (or root on POSIX).
        status, body = self._request(
            host,
            "/api",
            {"action": "workspace.browse", "data": {"path": "__roots__"}},
        )
        self.assertEqual(status, 200)
        roots = json.loads(body)
        self.assertTrue(roots["entries"])
        if os.name == "nt":
            self.assertFalse(roots["can_select"])

        # Non-existent or file path returns 400.
        for bad in (str(base / "does-not-exist"), str(base / "secret.txt")):
            status, _ = self._request(host, "/api", {"action": "workspace.browse", "data": {"path": bad}})
            self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
