"""Install this skill and its pinned dependencies in one offline operation."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

SOURCE = Path(__file__).resolve().parent
FILES = ("SKILL.md", "README.md", "advisor.cmd", "run.py", "install.py", "requirements.txt", "pyproject.toml")
DIRECTORIES = ("advisor", "assets", "references", "www", "third_party")
SHORTCUT_NAME = "寻师手册.lnk"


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


def resolve_desktop() -> Path:
    override = os.environ.get("FAA_DESKTOP")
    if override:
        return Path(override).expanduser()
    if sys.platform == "win32":
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(260)
            # CSIDL_DESKTOPDIRECTORY = 0x0010
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf) == 0 and buf.value:
                return Path(buf.value)
        except Exception:
            pass
    return Path.home() / "Desktop"


def resolve_shortcut_target(dest: Path) -> Path:
    which_exe = shutil.which("advisor.exe")
    if which_exe and Path(which_exe).is_file():
        return Path(which_exe).resolve()
    py_dir = Path(sys.executable).resolve().parent
    for candidate in (py_dir / "Scripts" / "advisor.exe", py_dir / "advisor.exe"):
        if candidate.is_file():
            return candidate.resolve()
    return Path(dest).resolve() / "advisor.cmd"


def create_desktop_shortcut(dest: Path) -> Path | None:
    if sys.platform != "win32":
        return None
    desktop = resolve_desktop()
    if not desktop.is_dir():
        print(f"提示：未找到桌面目录 {desktop}，已跳过创建桌面快捷方式。", file=sys.stderr)
        return None
    shortcut = desktop / SHORTCUT_NAME
    target = resolve_shortcut_target(dest)
    script = (
        "$ErrorActionPreference = 'Stop'; "
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:FAA_LNK_PATH); "
        "$s.TargetPath = $env:FAA_LNK_TARGET; "
        "$s.WorkingDirectory = ''; "
        "$s.Description = '寻师手册 · Find an Advisor'; "
        "$s.Save()"
    )
    env = {
        **os.environ,
        "FAA_LNK_PATH": str(shortcut),
        "FAA_LNK_TARGET": str(target),
    }
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            env=env,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except Exception as exc:
        print(f"提示：创建桌面快捷方式失败（已跳过）：{exc}", file=sys.stderr)
        return None
    return shortcut


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="离线安装寻师手册及其附带的三个技能")
    parser.add_argument(
        "--skills-dir",
        type=Path,
        default=None,
        help="目标技能目录（如 ~/.agents/skills、~/.codex/skills、~/.claude/skills）；未指定时若当前目录已在 skills 目录内则原地安装，否则安装到 ~/.agents/skills（--scope global 未指定路径时默认安装到 ~/.agents/skills）",
    )
    parser.add_argument("--scope", choices=("local", "global"))
    parser.add_argument("--no-shortcut", action="store_true", help="跳过在桌面创建“寻师手册”快捷方式")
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
    if not args.no_shortcut:
        shortcut = create_desktop_shortcut(dest)
        if shortcut is not None:
            print(f"桌面快捷方式已创建：{shortcut}")


if __name__ == "__main__":
    main()
