"""Verify skill installation and runtime discovery work under any agent skills directory."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import install
from advisor import upstreams

REPO_ROOT = Path(__file__).resolve().parents[1]


class SkillDirectoryPortability(unittest.TestCase):
    def test_resolve_target_keeps_inplace_dest_and_only_sets_global_root_when_explicit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            codex_skill = root / ".codex" / "skills" / "find-an-advisor"
            codex_skill.mkdir(parents=True)
            global_root, dest = install.resolve_target(None, source=codex_skill)
            self.assertIsNone(global_root)
            self.assertEqual(dest, codex_skill)

            renamed = root / ".claude" / "skills" / "my-advisor"
            renamed.mkdir(parents=True)
            global_root, dest = install.resolve_target(None, source=renamed)
            self.assertIsNone(global_root)
            self.assertEqual(dest, renamed)

            global_root, dest = install.resolve_target(codex_skill.parent, source=codex_skill)
            self.assertEqual(global_root, codex_skill.parent)
            self.assertEqual(dest, codex_skill)

            explicit_dir = root / ".cursor" / "skills"
            global_root, dest = install.resolve_target(explicit_dir, source=codex_skill)
            self.assertEqual(global_root, explicit_dir)
            self.assertEqual(dest, explicit_dir / "find-an-advisor")

    def test_resolve_target_falls_back_to_agents_skills_outside_skills_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            checkout = root / "downloads" / "find-an-advisor"
            checkout.mkdir(parents=True)
            fake_home = root / "home"
            fake_home.mkdir()
            with patch.object(Path, "home", return_value=fake_home):
                global_root, dest = install.resolve_target(None, source=checkout)
            self.assertIsNone(global_root)
            self.assertEqual(dest, (fake_home / ".agents" / "skills" / "find-an-advisor").resolve())

    def test_upstreams_default_global_root_uses_agents_skills(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp).resolve() / "home"
            fake_home.mkdir()
            with patch.object(Path, "home", return_value=fake_home):
                self.assertEqual(upstreams.default_global_root(), (fake_home / ".agents" / "skills").resolve())

    def test_codex_local_default_global_and_explicit_global_flows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            codex_skills = root / ".codex" / "skills"
            fake_home = root / "home"
            fake_home.mkdir()
            agents_skills = fake_home / ".agents" / "skills"
            env = {**os.environ, "HOME": str(fake_home), "USERPROFILE": str(fake_home)}
            env.pop("FAA_SKILLS", None)

            # 1. Install into ~/.codex/skills with --scope local -> installs under ~/.codex/skills/find-an-advisor/third_party/.installed
            subprocess.run(
                [sys.executable, "-B", str(REPO_ROOT / "install.py"),
                 "--skills-dir", str(codex_skills), "--scope", "local", "--no-shortcut"],
                cwd=REPO_ROOT, env=env, check=True,
            )
            installed = codex_skills / "find-an-advisor"
            self.assertTrue((installed / "SKILL.md").is_file())
            self.assertTrue((installed / "third_party" / ".installed" / "resume-crafter" / "SKILL.md").is_file())
            self.assertFalse((fake_home / ".agents").exists())

            # 2. Run install.py from inside ~/.codex/skills/find-an-advisor WITHOUT --skills-dir and --scope local:
            #    must remain in-place under ~/.codex/skills/find-an-advisor and never touch ~/.agents.
            subprocess.run(
                [sys.executable, "-B", str(installed / "install.py"), "--scope", "local", "--no-shortcut"],
                cwd=installed, env=env, check=True,
            )
            self.assertFalse((fake_home / ".agents").exists())
            out = subprocess.run(
                [sys.executable, "-B", "-c",
                 "import json; from advisor.upstreams import skill; print(json.dumps(skill('cv')))"],
                cwd=installed, env=env, check=True, capture_output=True, text=True,
            )
            self.assertEqual(
                Path(json.loads(out.stdout)["root"]).resolve(),
                (installed / "third_party" / ".installed" / "resume-crafter").resolve(),
            )

            # 3. Run install.py from inside ~/.codex/skills/find-an-advisor WITHOUT --skills-dir and --scope global:
            #    find-an-advisor stays in ~/.codex/skills, while unspecified global upstreams go to ~/.agents/skills.
            subprocess.run(
                [sys.executable, "-B", str(installed / "install.py"), "--scope", "global", "--no-shortcut"],
                cwd=installed, env=env, check=True,
            )
            self.assertFalse((agents_skills / "find-an-advisor").exists())
            for src in upstreams.SOURCES.values():
                self.assertTrue((agents_skills / src["directory"] / ".faa-revision").is_file())
            out = subprocess.run(
                [sys.executable, "-B", "-c",
                 "import json; from advisor.upstreams import skill; print(json.dumps(skill('cv')))"],
                cwd=installed, env=env, check=True, capture_output=True, text=True,
            )
            self.assertEqual(
                Path(json.loads(out.stdout)["root"]).resolve(),
                (agents_skills / "resume-crafter").resolve(),
            )

            # 4. Explicit --skills-dir ~/.codex/skills --scope global installs sibling upstreams into ~/.codex/skills
            #    and stays self-contained if the directory is relocated to ~/.claude/skills.
            subprocess.run(
                [sys.executable, "-B", str(installed / "install.py"),
                 "--skills-dir", str(codex_skills), "--scope", "global", "--no-shortcut"],
                cwd=installed, env=env, check=True,
            )
            for src in upstreams.SOURCES.values():
                self.assertTrue((codex_skills / src["directory"] / ".faa-revision").is_file())
            config = json.loads((installed / "third_party" / ".installation.json").read_text(encoding="utf-8"))
            self.assertEqual(config["root"], "..")

            claude_skills = root / ".claude" / "skills"
            shutil.move(str(codex_skills), str(claude_skills))
            moved = claude_skills / "find-an-advisor"
            out = subprocess.run(
                [sys.executable, "-B", "-c",
                 "import json; from advisor.upstreams import skill; print(json.dumps(skill('cv')))"],
                cwd=moved, env=env, check=True, capture_output=True, text=True,
            )
            self.assertEqual(
                Path(json.loads(out.stdout)["root"]).resolve(),
                (claude_skills / "resume-crafter").resolve(),
            )

    def test_agent_instructions_do_not_hardcode_agents_directory(self):
        docs = [REPO_ROOT / "SKILL.md", *(REPO_ROOT / "references").glob("*.md")]
        for doc in docs:
            text = doc.read_text(encoding="utf-8")
            self.assertNotIn(".agents\\skills", text, msg=f"Hardcoded .agents path in {doc.name}")
            self.assertNotIn(".agents/skills", text, msg=f"Hardcoded .agents path in {doc.name}")
            self.assertNotIn("conda activate find-an-advisor", text, msg=f"Hardcoded conda env in {doc.name}")

        skill_text = (REPO_ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("advisor ", skill_text)

        core_text = (REPO_ROOT / "references" / "core.md").read_text(encoding="utf-8")
        self.assertIn("--dir", core_text)
        self.assertIn("advisor context", core_text)

        mail_text = (REPO_ROOT / "references" / "mail-setup.md").read_text(encoding="utf-8")
        self.assertIn("advisor mail.check", mail_text)


if __name__ == "__main__":
    unittest.main()
