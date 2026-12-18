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
    def _clean_env(self):
        env = dict(os.environ)
        env.pop("FAA_DB", None)
        return env

    def test_cli_dispatches_help_context_state_and_dir_flag_via_module_and_run_py(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ws = root / "student workspace"
            other_cwd = root / "other"
            other_cwd.mkdir()
            env = self._clean_env()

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
        from advisor import cli, workspace

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / "serve ws"
            observed = []

            def fake_serve(port=8765):
                observed.append((port, workspace.database_path()))

            with patch("advisor.server.serve", side_effect=fake_serve):
                status = cli.main(["serve", "--port", "9456", "--dir", str(ws)])

            self.assertEqual(status, 0)
            self.assertEqual(observed, [(9456, (ws / "advisor.sqlite3").resolve())])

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
                 "--skills-dir", str(skills_dir), "--scope", "local"],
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
            self.assertEqual(lines, [str(Path(sys.executable).resolve())])
            self.assertTrue((dest / "pyproject.toml").is_file())

            # Plant stale .python files in source copy and install to a second destination:
            # root .python must reflect current sys.executable (not stale), and subdir .python must not be copied.
            (dest / ".python").write_text("C:\\stale\\python.exe\n", encoding="utf-8")
            (dest / "advisor" / ".python").write_text("C:\\stale\\sub\\python.exe\n", encoding="utf-8")
            second_skills = root / "second skills"
            subprocess.run(
                [sys.executable, "-B", str(dest / "install.py"),
                 "--skills-dir", str(second_skills), "--scope", "local"],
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
                [str(Path(sys.executable).resolve())],
            )
            self.assertFalse((dest2 / "advisor" / ".python").exists())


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
            proc = self._run_cmd(REPO_ROOT / "advisor.cmd", ["context", "--dir", str(ws)], env, root)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            data = json.loads(proc.stdout)
            self.assertIn("profile", data)
            self.assertTrue((ws / "advisor.sqlite3").is_file())


if __name__ == "__main__":
    unittest.main()
