"""Tests for packaging metadata, unified advisor CLI, install interpreter binding, and advisor.cmd."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]


def _read_requirements(path: Path) -> list[str]:
    items = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("-r "):
            continue
        items.append(line)
    return items


class PackagingMetadata(unittest.TestCase):
    def test_pyproject_defines_advisor_script_dependencies_and_excludes_pywin32(self):
        pyproject_path = REPO_ROOT / "pyproject.toml"
        self.assertTrue(pyproject_path.is_file(), "pyproject.toml must exist at repo root")

        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        build = data.get("build-system", {})
        self.assertEqual(build.get("build-backend"), "setuptools.build_meta")
        self.assertTrue(any(req.startswith("setuptools") for req in build.get("requires", [])))

        project = data["project"]
        self.assertEqual(project["name"], "find-an-advisor")
        self.assertEqual(project["requires-python"], ">=3.12")
        self.assertEqual(project["scripts"]["advisor"], "advisor.cli:main")

        deps = project["dependencies"]
        expected = _read_requirements(REPO_ROOT / "third_party" / "requirements.txt") + _read_requirements(
            REPO_ROOT / "requirements.txt"
        )
        for req in expected:
            self.assertIn(req, deps)
        self.assertFalse(any("pywin32" in dep.lower() for dep in deps))


class UnifiedCliEntryPoint(unittest.TestCase):
    def _clean_env(self, *, workspaces_file: Path | None = None):
        env = dict(os.environ)
        env.pop("FAA_DB", None)
        if workspaces_file is not None:
            env["FAA_WORKSPACES"] = str(workspaces_file)
            env.pop("FAA_NO_RECENT", None)
        else:
            env["FAA_NO_RECENT"] = "1"
            env.pop("FAA_WORKSPACES", None)
        return env

    def test_cli_dispatches_help_context_state_and_dir_flag_via_module_and_run_py(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ws = root / "student workspace"
            other_cwd = root / "other"
            other_cwd.mkdir()
            registry = root / "workspaces.json"
            env = self._clean_env(workspaces_file=registry)

            for cmd_prefix in ([sys.executable, "-B", "-m", "advisor"], [sys.executable, "-B", str(REPO_ROOT / "run.py")]):
                with self.subTest(cmd_prefix=cmd_prefix):
                    help_proc = subprocess.run(
                        [*cmd_prefix, "--help"],
                        cwd=REPO_ROOT,
                        env=env,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                    )
                    self.assertEqual(help_proc.returncode, 0)
                    self.assertIn("--port", help_proc.stdout)
                    self.assertIn("--dir", help_proc.stdout)

                    env_with_path = {**env, "PYTHONPATH": str(REPO_ROOT)}
                    ctx_proc = subprocess.run(
                        [*cmd_prefix, "context", "--dir", str(ws)],
                        cwd=other_cwd,
                        env=env_with_path,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                    )
                    self.assertEqual(ctx_proc.returncode, 0, msg=ctx_proc.stderr)
                    ctx_data = json.loads(ctx_proc.stdout)
                    self.assertIn("profile", ctx_data)
                    self.assertTrue((ws / "advisor.sqlite3").is_file())
                    self.assertFalse((other_cwd / "advisor.sqlite3").exists())

                    state_proc = subprocess.run(
                        [*cmd_prefix, "--dir", str(ws), "state"],
                        cwd=other_cwd,
                        env=env_with_path,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                    )
                    self.assertEqual(state_proc.returncode, 0, msg=state_proc.stderr)
                    state_data = json.loads(state_proc.stdout)
                    self.assertIn("teachers", state_data)

    def test_cli_no_action_launches_panel_with_port_and_dir(self):
        from advisor import cli

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / "panel ws"
            recorded = []

            def fake_open_panel(port=0, *, directory=None):
                recorded.append((port, directory))

            with patch.object(cli, "open_panel", side_effect=fake_open_panel):
                self.assertEqual(cli.main([]), 0)
                self.assertEqual(cli.main(["--port", "9123", "--dir", str(ws)]), 0)

            self.assertEqual(recorded, [(0, None), (9123, str(ws))])

    def test_cli_serve_passes_port_and_targets_dir(self):
        from advisor import cli

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / "serve ws"
            observed = []

            def fake_serve(port=8765, *, workspace=None):
                observed.append((port, workspace))

            with patch("advisor.server.serve", side_effect=fake_serve):
                status = cli.main(["serve", "--port", "9456", "--dir", str(ws)])

            self.assertEqual(status, 0)
            self.assertEqual(observed, [(9456, (ws / "advisor.sqlite3").resolve())])

    def test_cli_dir_records_recent_workspace_without_faa_db_pollution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ws = root / "recorded_via_dir"
            other_cwd = root / "empty_cwd"
            other_cwd.mkdir()
            fake_home = root / "fake_home"
            fake_home.mkdir()
            env = {
                **self._clean_env(),
                "HOME": str(fake_home),
                "USERPROFILE": str(fake_home),
                "PYTHONPATH": str(REPO_ROOT),
            }
            env.pop("FAA_NO_RECENT", None)
            proc = subprocess.run(
                [sys.executable, "-B", "-m", "advisor", "context", "--dir", str(ws)],
                cwd=other_cwd,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            default_registry = fake_home / ".config" / "find-an-advisor" / "workspaces.json"
            self.assertTrue(default_registry.is_file(), "Using --dir must record to recent workspaces (no FAA_DB pollution)")
            data = json.loads(default_registry.read_text(encoding="utf-8"))
            self.assertEqual([w["path"] for w in data["workspaces"]], [str(ws)])

    def test_panel_launch_from_empty_dir_auto_opens_recent_and_handles_onboarding(self):
        from http.client import HTTPConnection
        import re

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            empty_cwd = root / "empty_desktop_like"
            empty_cwd.mkdir()
            recent_ws = root / "summer_app"
            recent_ws.mkdir()
            registry = root / "workspaces.json"
            env = {**self._clean_env(workspaces_file=registry), "PYTHONPATH": str(REPO_ROOT)}

            def start_panel_and_inspect(extra_args):
                proc = subprocess.Popen(
                    [sys.executable, "-B", "-m", "advisor", *extra_args],
                    cwd=empty_cwd,
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                )
                try:
                    banner_lines = []
                    url = None
                    while True:
                        line = proc.stdout.readline()
                        if not line:
                            break
                        banner_lines.append(line.strip())
                        m = re.search(r"http://127\.0\.0\.1:(\d+)/", line)
                        if m:
                            url = (f"127.0.0.1:{m.group(1)}", line)
                            # Read one more line if workspace info is printed on a second line,
                            # or keep single-line banner check.
                            break
                    if url is None:
                        self.fail(f"No URL in banner; stderr={proc.stderr.read()}")
                    host = url[0]
                    conn = HTTPConnection(host, timeout=5)
                    conn.request("GET", "/api/state")
                    resp = conn.getresponse()
                    state = json.loads(resp.read())
                    conn.close()
                    return "\n".join(banner_lines), state
                finally:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=5)
                    proc.stdout.close()
                    proc.stderr.close()

            # 1. Empty registry -> onboarding mode, no DB created in empty_cwd
            banner, state = start_panel_and_inspect(["--port", "0"])
            self.assertIn("未选择工作区，请在面板中选择", banner)
            self.assertFalse(state["workspace"]["ready"])
            self.assertFalse((empty_cwd / "advisor.sqlite3").exists())

            # 2. Seed recent workspace via CLI --dir, then launch panel from empty_cwd -> auto-opens recent_ws
            seed = subprocess.run(
                [sys.executable, "-B", "-m", "advisor", "profile.update", "--dir", str(recent_ws)],
                cwd=empty_cwd,
                env=env,
                input=json.dumps({"name": "林舟"}, ensure_ascii=False),
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(seed.returncode, 0, msg=seed.stderr)

            banner2, state2 = start_panel_and_inspect(["--port", "0"])
            self.assertIn(str(recent_ws), banner2)
            self.assertTrue(state2["workspace"]["ready"])
            self.assertEqual(state2["workspace"]["path"], str(recent_ws))
            self.assertEqual(state2["profile"]["name"], "林舟")
            self.assertFalse((empty_cwd / "advisor.sqlite3").exists())

            # 3. `advisor serve --port 0` from empty_cwd also auto-opens recent_ws and prints workspace path
            banner3, state3 = start_panel_and_inspect(["serve", "--port", "0"])
            self.assertIn(str(recent_ws), banner3)
            self.assertTrue(state3["workspace"]["ready"])
            self.assertEqual(state3["workspace"]["path"], str(recent_ws))
            self.assertFalse((empty_cwd / "advisor.sqlite3").exists())

    def test_cli_dir_rejects_regular_file(self):
        from advisor import cli

        with tempfile.TemporaryDirectory() as tmp:
            not_a_dir = Path(tmp) / "plain.txt"
            not_a_dir.write_text("hello", encoding="utf-8")
            with patch("sys.stdout"), patch("sys.stderr"):
                status = cli.main(["context", "--dir", str(not_a_dir)])
            self.assertEqual(status, 1)


class InstallInterpreterBinding(unittest.TestCase):
    def test_gitignore_ignores_dot_python(self):
        lines = [line.strip() for line in (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()]
        self.assertIn(".python", lines)

    def test_install_writes_dot_python_and_excludes_stale_dot_python_from_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            fake_home = root / "home"
            fake_home.mkdir()
            skills_dir = root / "agent skills"
            env = {**os.environ, "HOME": str(fake_home), "USERPROFILE": str(fake_home)}
            env.pop("FAA_SKILLS", None)

            subprocess.run(
                [sys.executable, "-B", str(REPO_ROOT / "install.py"),
                 "--skills-dir", str(skills_dir), "--scope", "local", "--no-shortcut"],
                cwd=REPO_ROOT,
                env=env,
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            dest = skills_dir / "find-an-advisor"
            dot_python = dest / ".python"
            self.assertTrue(dot_python.is_file(), "install.py must write dest/.python")
            raw = dot_python.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), ".python must not have a UTF-8 BOM")
            lines = raw.decode("utf-8").splitlines()
            self.assertEqual(lines, [str(Path(os.path.abspath(sys.executable)))])
            self.assertTrue((dest / "pyproject.toml").is_file())

            # Plant stale .python files in source copy and install to a second destination:
            # root .python must reflect current sys.executable (not stale), and subdir .python must not be copied.
            (dest / ".python").write_text("C:\\stale\\python.exe\n", encoding="utf-8")
            (dest / "advisor" / ".python").write_text("C:\\stale\\sub\\python.exe\n", encoding="utf-8")
            second_skills = root / "second skills"
            subprocess.run(
                [sys.executable, "-B", str(dest / "install.py"),
                 "--skills-dir", str(second_skills), "--scope", "local", "--no-shortcut"],
                cwd=dest,
                env=env,
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            dest2 = second_skills / "find-an-advisor"
            self.assertEqual(
                (dest2 / ".python").read_text(encoding="utf-8").splitlines(),
                [str(Path(os.path.abspath(sys.executable)))],
            )
            self.assertFalse((dest2 / "advisor" / ".python").exists())

    def test_install_preserves_symlinked_venv_executable_without_resolving(self):
        import install as install_mod

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            dest = root / "skill_dest"
            dest.mkdir()
            venv_scripts = root / "my_venv" / "Scripts"
            venv_scripts.mkdir(parents=True)
            fake_venv_py = venv_scripts / "python.exe"
            fake_venv_py.write_bytes(b"")
            fake_venv_advisor = venv_scripts / "advisor.exe"
            fake_venv_advisor.write_bytes(b"")
            base_py = root / "base_python" / "python.exe"
            base_py.parent.mkdir(parents=True)
            base_py.write_bytes(b"")

            real_resolve = Path.resolve

            def fake_resolve(path_self, *args, **kwargs):
                if os.path.normcase(os.path.abspath(path_self)) == os.path.normcase(str(fake_venv_py)):
                    return base_py
                return real_resolve(path_self, *args, **kwargs)

            with (
                patch.object(sys, "executable", str(fake_venv_py)),
                patch.object(shutil, "which", return_value=None),
                patch.object(Path, "resolve", fake_resolve),
            ):
                target = install_mod.resolve_shortcut_target(dest)
                self.assertEqual(os.path.normcase(str(target)), os.path.normcase(str(fake_venv_advisor)))

                with (
                    patch.object(install_mod, "resolve_target", return_value=(None, dest)),
                    patch.object(install_mod, "SOURCE", dest),
                    patch.object(subprocess, "run"),
                    patch.object(sys, "argv", ["install.py", "--no-shortcut"]),
                    patch("sys.stdout"),
                ):
                    install_mod.main()

            self.assertEqual(
                (dest / ".python").read_text(encoding="utf-8").splitlines(),
                [str(fake_venv_py)],
            )


@unittest.skipUnless(sys.platform == "win32", "Desktop .lnk shortcut is Windows-only")
class WindowsDesktopShortcut(unittest.TestCase):
    def _inspect_lnk(self, lnk_path: Path) -> dict:
        script = (
            "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:FAA_LNK_PATH); "
            "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); "
            "@{target=$s.TargetPath; workdir=$s.WorkingDirectory; desc=$s.Description} | ConvertTo-Json -Compress"
        )
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            env={**os.environ, "FAA_LNK_PATH": str(lnk_path)},
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        return json.loads(proc.stdout)

    def test_install_creates_overwrites_skips_and_warns_on_missing_desktop(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            fake_home = root / "home"
            fake_home.mkdir()
            desktop = root / "fake desktop"
            desktop.mkdir()
            skills_dir = root / "skills"
            fake_bin = root / "fake_bin"
            fake_bin.mkdir()
            fake_advisor_exe = fake_bin / "advisor.exe"
            fake_advisor_exe.write_bytes(b"")

            base_env = {
                **os.environ,
                "HOME": str(fake_home),
                "USERPROFILE": str(fake_home),
                "FAA_DESKTOP": str(desktop),
            }
            base_env.pop("FAA_SKILLS", None)

            # 1. With advisor.exe on PATH -> creates 寻师手册.lnk targeting advisor.exe and neutral WorkingDirectory
            env_with_exe = {**base_env, "PATH": f"{fake_bin}{os.pathsep}{base_env.get('PATH', '')}"}
            proc1 = subprocess.run(
                [sys.executable, "-B", str(REPO_ROOT / "install.py"),
                 "--skills-dir", str(skills_dir), "--scope", "local"],
                cwd=REPO_ROOT,
                env=env_with_exe,
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            dest = skills_dir / "find-an-advisor"
            lnk = desktop / "寻师手册.lnk"
            self.assertTrue(lnk.is_file(), msg=f"Expected shortcut at {lnk}; stdout={proc1.stdout} stderr={proc1.stderr}")
            self.assertEqual([p.name for p in desktop.glob("*.lnk")], ["寻师手册.lnk"])
            info1 = self._inspect_lnk(lnk)
            self.assertEqual(Path(info1["target"]).resolve(), fake_advisor_exe.resolve())
            self.assertEqual(info1["workdir"], "")

            # 2. Re-run in-place WITHOUT advisor.exe on PATH -> idempotently overwrites single shortcut
            #    (falls back to dest/advisor.cmd unless sys.executable itself has an installed advisor.exe)
            env_no_fake_bin = {**base_env}
            subprocess.run(
                [sys.executable, "-B", str(dest / "install.py"), "--scope", "local"],
                cwd=dest,
                env=env_no_fake_bin,
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual([p.name for p in desktop.glob("*.lnk")], ["寻师手册.lnk"])
            info2 = self._inspect_lnk(lnk)
            expected_candidates = {
                (dest / "advisor.cmd").resolve(),
                (Path(sys.executable).resolve().parent / "Scripts" / "advisor.exe").resolve(),
                (Path(sys.executable).resolve().parent / "advisor.exe").resolve(),
            }
            which_exe = shutil.which("advisor.exe", path=env_no_fake_bin.get("PATH"))
            if which_exe:
                expected_candidates.add(Path(which_exe).resolve())
            self.assertIn(Path(info2["target"]).resolve(), expected_candidates)
            self.assertEqual(info2["workdir"], "")

            # 3. --no-shortcut skips creating any shortcut
            empty_desktop = root / "empty_desktop"
            empty_desktop.mkdir()
            subprocess.run(
                [sys.executable, "-B", str(dest / "install.py"), "--scope", "local", "--no-shortcut"],
                cwd=dest,
                env={**base_env, "FAA_DESKTOP": str(empty_desktop)},
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(list(empty_desktop.iterdir()), [])

            # 4. Missing desktop directory prints warning and succeeds (returncode 0)
            missing_desktop = root / "no_such_desktop"
            proc_missing = subprocess.run(
                [sys.executable, "-B", str(dest / "install.py"), "--scope", "local"],
                cwd=dest,
                env={**base_env, "FAA_DESKTOP": str(missing_desktop)},
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            self.assertEqual(proc_missing.returncode, 0, msg=proc_missing.stderr)
            combined_out = proc_missing.stdout + proc_missing.stderr
            self.assertTrue("桌面" in combined_out or "快捷方式" in combined_out, msg=combined_out)
            self.assertFalse(missing_desktop.exists())


@unittest.skipUnless(sys.platform == "win32", "advisor.cmd is Windows-only")
class WindowsBatchLauncher(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._base_tmp = tempfile.TemporaryDirectory()
        cls._base_root = Path(cls._base_tmp.name).resolve()
        cls._template_venv = cls._base_root / "template_venv"
        subprocess.run(
            [sys.executable, "-m", "venv", "--without-pip", str(cls._template_venv)],
            check=True,
            capture_output=True,
        )

    @classmethod
    def tearDownClass(cls):
        cls._base_tmp.cleanup()

    def _stamp_python(self, target_python: Path) -> Path:
        target_python.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self._template_venv / "Scripts" / "python.exe", target_python)
        cfg_dir = target_python.parent.parent if target_python.parent.name.lower() == "scripts" else target_python.parent
        shutil.copy2(self._template_venv / "pyvenv.cfg", cfg_dir / "pyvenv.cfg")
        return target_python.resolve()

    def _run_cmd(self, cmd_path: Path, args: list[str], env: dict[str, str], cwd: Path):
        return subprocess.run(
            ["cmd.exe", "/d", "/c", "call", str(cmd_path), *args],
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

    def test_advisor_cmd_resolution_order_spaces_and_no_conda_name_matching(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            skill_dir = root / "skill dir with spaces"
            skill_dir.mkdir()
            cmd_path = skill_dir / "advisor.cmd"
            shutil.copy2(REPO_ROOT / "advisor.cmd", cmd_path)
            (skill_dir / "run.py").write_text(
                "import json, pathlib, sys\n"
                "print(json.dumps({'executable': str(pathlib.Path(sys.executable).resolve()), 'argv': sys.argv[1:]}))\n",
                encoding="utf-8",
            )

            explicit_py = self._stamp_python(root / "explicit env" / "python.exe")
            recorded_py = self._stamp_python(root / "recorded env" / "python.exe")
            local_venv_py = self._stamp_python(skill_dir / ".venv" / "Scripts" / "python.exe")
            active_venv_dir = root / "active venv"
            active_venv_py = self._stamp_python(active_venv_dir / "Scripts" / "python.exe")
            conda_base_dir = root / "conda base"
            conda_base_py = self._stamp_python(conda_base_dir / "python.exe")
            legacy_conda_dir = root / "legacy conda" / "find-an-advisor"
            self._stamp_python(legacy_conda_dir / "python.exe")

            fake_profile = root / "user profile"
            conda_meta = fake_profile / ".conda"
            conda_meta.mkdir(parents=True)
            (conda_meta / "environments.txt").write_text(f"{legacy_conda_dir}\n", encoding="utf-8")

            base_env = {
                k: v for k, v in os.environ.items()
                if k.upper() not in {"FAA_PYTHON", "VIRTUAL_ENV", "CONDA_PREFIX"}
            }
            base_env["USERPROFILE"] = str(fake_profile)

            (skill_dir / ".python").write_text(f"{recorded_py}\n", encoding="utf-8")

            # 1. FAA_PYTHON beats .python, .venv, VIRTUAL_ENV, CONDA_PREFIX
            env1 = {
                **base_env,
                "FAA_PYTHON": str(explicit_py),
                "VIRTUAL_ENV": str(active_venv_dir),
                "CONDA_PREFIX": str(conda_base_dir),
            }
            proc = self._run_cmd(cmd_path, ["context", "--dir", str(root / "my ws")], env1, root)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(Path(payload["executable"]).resolve(), explicit_py)
            self.assertEqual(payload["argv"], ["context", "--dir", str(root / "my ws")])

            # 2. .python beats .venv, VIRTUAL_ENV, and auto-activated CONDA_PREFIX (base)
            env2 = {
                **base_env,
                "VIRTUAL_ENV": str(active_venv_dir),
                "CONDA_PREFIX": str(conda_base_dir),
            }
            proc = self._run_cmd(cmd_path, ["context"], env2, root)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertEqual(Path(json.loads(proc.stdout)["executable"]).resolve(), recorded_py)

            # 2b. Stale FAA_PYTHON falls back to .python
            env2b = {**env2, "FAA_PYTHON": str(root / "missing" / "python.exe")}
            proc = self._run_cmd(cmd_path, ["context"], env2b, root)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertEqual(Path(json.loads(proc.stdout)["executable"]).resolve(), recorded_py)

            # 3. Stale .python falls back to .venv\Scripts\python.exe
            (skill_dir / ".python").write_text(f"{root / 'deleted env' / 'python.exe'}\n", encoding="utf-8")
            proc = self._run_cmd(cmd_path, ["context"], env2, root)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertEqual(Path(json.loads(proc.stdout)["executable"]).resolve(), local_venv_py)

            # 4. Without .venv, falls back to VIRTUAL_ENV\Scripts\python.exe (beating CONDA_PREFIX)
            shutil.rmtree(skill_dir / ".venv")
            proc = self._run_cmd(cmd_path, ["context"], env2, root)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertEqual(Path(json.loads(proc.stdout)["executable"]).resolve(), active_venv_py)

            # 5. Without VIRTUAL_ENV, falls back to CONDA_PREFIX\python.exe
            env5 = {**base_env, "CONDA_PREFIX": str(conda_base_dir)}
            proc = self._run_cmd(cmd_path, ["context"], env5, root)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertEqual(Path(json.loads(proc.stdout)["executable"]).resolve(), conda_base_py)

            # 6. Fake %USERPROFILE%\.conda\environments.txt containing find-an-advisor MUST be ignored
            (skill_dir / ".python").unlink()
            proc = self._run_cmd(cmd_path, ["context"], base_env, root)
            self.assertNotEqual(proc.returncode, 0, msg=f"Unexpectedly resolved python: {proc.stdout}")
            self.assertNotIn("find-an-advisor", proc.stderr.lower())
            self.assertIn("FAA_PYTHON", proc.stderr)

    def test_repo_advisor_cmd_runs_context_with_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ws = root / "real workspace"
            env = {k: v for k, v in os.environ.items() if k.upper() != "FAA_DB"}
            env["FAA_PYTHON"] = str(Path(sys.executable).resolve())
            env["FAA_NO_RECENT"] = "1"
            proc = self._run_cmd(REPO_ROOT / "advisor.cmd", ["context", "--dir", str(ws)], env, root)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            data = json.loads(proc.stdout)
            self.assertIn("profile", data)
            self.assertTrue((ws / "advisor.sqlite3").is_file())

    def test_advisor_cmd_reads_utf8_chinese_dot_python_and_restores_code_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            skill_dir = root / "skill_zh"
            skill_dir.mkdir()
            cmd_path = skill_dir / "advisor.cmd"
            shutil.copy2(REPO_ROOT / "advisor.cmd", cmd_path)
            (skill_dir / "run.py").write_text(
                "import json, pathlib, sys\n"
                "print(json.dumps({'executable': str(pathlib.Path(sys.executable).resolve()), 'argv': sys.argv[1:]}))\n",
                encoding="utf-8",
            )

            chinese_py = self._stamp_python(root / "中文目录" / "python.exe")
            (skill_dir / ".python").write_text(f"{chinese_py}\n", encoding="utf-8")

            base_env = {
                k: v for k, v in os.environ.items()
                if k.upper() not in {"FAA_PYTHON", "VIRTUAL_ENV", "CONDA_PREFIX"}
            }
            # Simulate CP936 console before invoking advisor.cmd, then inspect chcp afterwards.
            wrapper = root / "check_cp936.cmd"
            wrapper.write_text(
                "@echo off\r\n"
                "chcp 936 >nul\r\n"
                f'call "{cmd_path}" context\r\n'
                "set RC=%errorlevel%\r\n"
                "echo ---CHCP---\r\n"
                "chcp\r\n"
                "exit /b %RC%\r\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                ["cmd.exe", "/d", "/c", str(wrapper)],
                cwd=root,
                env=base_env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            self.assertEqual(proc.returncode, 0, msg=f"stdout={proc.stdout}\nstderr={proc.stderr}")
            before, sep, after = proc.stdout.partition("---CHCP---")
            self.assertTrue(sep, msg=proc.stdout)
            payload = json.loads(before.strip())
            self.assertEqual(Path(payload["executable"]).resolve(), chinese_py)
            self.assertIn("936", after)


if __name__ == "__main__":
    unittest.main()
