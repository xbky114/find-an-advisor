"""Install the bundled skills offline. Only an explicit statistics refresh uses the network."""
import argparse
import hashlib
import json
import os
import shutil
import tempfile
import zipfile
from datetime import date
from pathlib import Path
from urllib.request import urlopen

SKILL_ROOT = Path(__file__).resolve().parents[1]
BASE = SKILL_ROOT / "third_party"
SOURCES = json.loads((BASE / "sources.json").read_text(encoding="utf-8"))
LOCAL = BASE / ".installed"
CONFIG = BASE / ".installation.json"


def default_global_root():
    return (Path.home() / ".agents/skills").resolve()


def cache():
    if os.environ.get("FAA_SKILLS"):
        return Path(os.environ["FAA_SKILLS"]).expanduser().resolve()
    if CONFIG.exists():
        configured = Path(json.loads(CONFIG.read_text(encoding="utf-8"))["root"])
        if not configured.is_absolute():
            configured = SKILL_ROOT / configured
        return configured.resolve()
    return LOCAL


def _check_installation(root, src):
    for path in (src.get("entry", "SKILL.md"), *src.get("required", [])):
        if not (root / path).is_file():
            raise ValueError(f"{src['name']} 缺少 {path}，请检查技能包或移开损坏的缓存后重新安装")


def _unpack(archive, src, target):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != src["sha256"]:
        raise ValueError(f"{archive.name} SHA-256 校验失败，未安装")
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp, zipfile.ZipFile(archive) as z:
        root = z.namelist()[0].split("/")[0] + "/"
        prefix = root + src["subdir"]
        for item in z.infolist():
            if not item.filename.startswith(prefix) or item.is_dir():
                continue
            dest = (Path(tmp) / item.filename[len(prefix):]).resolve()
            if not dest.is_relative_to(Path(tmp)):
                raise ValueError("技能包含越界路径")
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(item) as f, dest.open("xb") as out:
                shutil.copyfileobj(f, out)
        _check_installation(Path(tmp), src)
        if not (Path(tmp) / "LICENSE").exists():
            (Path(tmp) / "LICENSE").write_bytes(z.read(root + "LICENSE"))
        if src.get("entry"):
            # Keep CV_SKILL_ROOT and all helper skills together, with a discoverable main entry.
            shutil.copyfile(Path(tmp) / src["entry"], Path(tmp) / "SKILL.md")
        (Path(tmp) / ".faa-revision").write_text(src["revision"], encoding="ascii")
        Path(tmp).rename(target)


def install(kind, root=None):
    src = SOURCES[kind]
    dest = (root or cache()) / src["directory"]
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            _unpack(BASE / f"{kind}.zip", src, dest)
        except FileExistsError:
            if not dest.exists():
                raise
    marker = dest / ".faa-revision"
    if dest.is_symlink() or not marker.is_file() or marker.read_text(encoding="ascii") != src["revision"]:
        raise ValueError(f"{dest} 已有其他安装，未覆盖。请选择内部安装或先移开冲突版本。")
    _check_installation(dest, src)
    return dest


def install_all(scope, global_root=None):
    if scope not in ("local", "global"):
        raise ValueError("请选择 local 或 global")
    if scope == "local":
        root = LOCAL
    elif global_root is not None:
        root = Path(global_root).expanduser().resolve()
    else:
        root = default_global_root()
    paths = {kind: install(kind, root) for kind in SOURCES}
    if scope == "global":
        stored = ".." if root == SKILL_ROOT.parent.resolve() else str(root)
        CONFIG.write_text(json.dumps({"root": stored}, ensure_ascii=False), encoding="utf-8")
    else:
        CONFIG.unlink(missing_ok=True)
    return paths


def notice(kind):
    src = SOURCES[kind]
    stars, verified = src.get("stars"), src.get("verified")
    local = cache() / f"{kind}.json"
    if local.is_file():
        fresh = json.loads(local.read_text(encoding="utf-8"))
        # Repo-less legacy counts predate the CV package change.
        if fresh.get("repo", None if kind == "cv" else src["repo"]) == src["repo"]:
            stars, verified = fresh["stars"], fresh["verified"]
    info = f"GitHub {stars} Stars，截至 {verified}" if stars is not None and verified else "GitHub Star 数暂未核实"
    return f"将用 [{src['name']}](https://github.com/{src['repo']}) {src['purpose']}（{info}）。"


def skill(kind):
    if not isinstance(kind, str) or kind not in SOURCES:
        raise ValueError("未知的技能")
    root = cache() / SOURCES[kind]["directory"]
    if not root.exists() and (cache() == LOCAL or os.environ.get("FAA_SKILLS")):
        # Direct folder copies may not have run the optional installer. No network access.
        root = install(kind)
    _check_installation(root, SOURCES[kind])
    entry = root / SOURCES[kind].get("entry", "SKILL.md")
    info = {"root": str(root), "entry": str(entry), "notice": notice(kind)}
    if kind == "cv":
        info["CV_SKILL_ROOT"] = str(root)
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", default="install", choices=["install", "refresh"])
    parser.add_argument("--scope", choices=["local", "global"])
    parser.add_argument("--global-root", type=Path)
    args = parser.parse_args()
    if args.command == "install":
        scope = args.scope
        if not scope:
            target = Path(args.global_root).expanduser().resolve() if args.global_root is not None else default_global_root()
            choice = input(f"附带的简历、PPT 和面试技能安装到哪里？1 仅本技能内部（默认） / 2 用户全局技能目录（{target}）[1/2] ").strip()
            if choice not in ("", "1", "2"):
                parser.error("请选择 1 或 2")
            scope = "global" if choice == "2" else "local"
        for kind, path in install_all(scope, args.global_root).items():
            print(kind, path)
        return
    for kind, src in SOURCES.items():
        try:
            with urlopen(f"https://api.github.com/repos/{src['repo']}", timeout=12) as response:
                count = int(json.load(response)["stargazers_count"])
            cache().mkdir(parents=True, exist_ok=True, mode=0o700)
            (cache() / f"{kind}.json").write_text(json.dumps({
                "repo": src["repo"], "stars": count, "verified": date.today().isoformat(),
            }), encoding="utf-8")
        except (OSError, KeyError, ValueError) as error:
            print(f"{kind} 本次刷新失败，保留上次核实日期。{error}")
        print(notice(kind))


if __name__ == "__main__":
    main()
