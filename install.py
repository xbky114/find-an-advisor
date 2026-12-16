"""Install this skill and its pinned dependencies in one offline operation."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

SOURCE = Path(__file__).resolve().parent
FILES = ("SKILL.md", "README.md", "advisor.cmd", "run.py", "install.py", "requirements.txt")
DIRECTORIES = ("advisor", "assets", "references", "www", "third_party")


def main():
    parser = argparse.ArgumentParser(description="离线安装寻师手册及其附带的三个技能")
    parser.add_argument("--skills-dir", type=Path, default=Path.home() / ".agents/skills")
    parser.add_argument("--scope", choices=("local", "global"))
    args = parser.parse_args()
    skills = args.skills_dir.expanduser().resolve()
    dest = skills / "find-an-advisor"
    if dest != SOURCE:
        if dest.exists():
            parser.error(f"{dest} 已存在，未覆盖。请用现有目录中的安装入口。")
        dest.mkdir(parents=True)
        for name in FILES:
            shutil.copy2(SOURCE / name, dest / name)
        for name in DIRECTORIES:
            if name == "assets" and not (SOURCE / name).exists():
                continue
            shutil.copytree(SOURCE / name, dest / name, ignore=shutil.ignore_patterns(
                "__pycache__", "*.pyc", ".installed", ".installation.json"))
    command = [sys.executable, "-B", "-X", "utf8", "-m", "advisor.upstreams", "install", "--global-root", str(skills)]
    if args.scope:
        command.extend(["--scope", args.scope])
    subprocess.run(command, cwd=dest, check=True)
    print(f"寻师手册已安装到 {dest}")


if __name__ == "__main__":
    main()
