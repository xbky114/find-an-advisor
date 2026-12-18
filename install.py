"""Install this skill and its pinned dependencies in one offline operation."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

SOURCE = Path(__file__).resolve().parent
FILES = ("SKILL.md", "README.md", "advisor.cmd", "run.py", "install.py", "requirements.txt", "pyproject.toml")
DIRECTORIES = ("advisor", "assets", "references", "www", "third_party")


def resolve_target(skills_dir=None, source=SOURCE):
    source = Path(source).resolve()
    if skills_dir is not None:
        skills = Path(skills_dir).expanduser().resolve()
        dest = source if source.parent == skills else skills / "find-an-advisor"
        return skills, dest
    if source.parent.name.lower() == "skills":
        return None, source
    skills = (Path.home() / ".agents/skills").resolve()
    return None, skills / "find-an-advisor"


def main():
    parser = argparse.ArgumentParser(description="离线安装寻师手册及其附带的三个技能")
    parser.add_argument(
        "--skills-dir",
        type=Path,
        default=None,
        help="目标技能目录（如 ~/.agents/skills、~/.codex/skills、~/.claude/skills）；未指定时若当前目录已在 skills 目录内则原地安装，否则安装到 ~/.agents/skills（--scope global 未指定路径时默认安装到 ~/.agents/skills）",
    )
    parser.add_argument("--scope", choices=("local", "global"))
    args = parser.parse_args()
    global_root, dest = resolve_target(args.skills_dir)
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
                "__pycache__", "*.pyc", ".installed", ".installation.json", ".python"))
    command = [sys.executable, "-B", "-X", "utf8", "-m", "advisor.upstreams", "install"]
    if global_root is not None:
        command.extend(["--global-root", str(global_root)])
    if args.scope:
        command.extend(["--scope", args.scope])
    subprocess.run(command, cwd=dest, check=True)
    (dest / ".python").write_text(f"{Path(sys.executable).resolve()}\n", encoding="utf-8")
    print(f"寻师手册已安装到 {dest}")


if __name__ == "__main__":
    main()
