"""Pinned, private tool cache. Network access only for explicit installation/refresh."""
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

BASE = Path(__file__).resolve().parents[1] / "third_party"
SOURCES = json.loads((BASE / "sources.json").read_text(encoding="utf-8"))


def cache():
    return Path(os.environ.get("FAA_SKILLS") or Path.home() / ".cache" / "find-an-advisor").resolve()


def _unpack(archive, src, target):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != src["sha256"]:
        raise ValueError(f"{archive.name} SHA-256 校验失败，未安装")
    with tempfile.TemporaryDirectory(dir=cache()) as tmp, zipfile.ZipFile(archive) as z:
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
        if not (Path(tmp) / "SKILL.md").is_file():
            raise ValueError("技能包缺少入口")
        if not (Path(tmp) / "LICENSE").exists():
            (Path(tmp) / "LICENSE").write_bytes(z.read(root + "LICENSE"))
        if not target.exists():
            Path(tmp).rename(target)


def install(kind, *, download=False, archive=None):
    src = SOURCES[kind]
    dest = cache() / f"{kind}-{src['revision'][:12]}"
    if not dest.exists():
        cache().mkdir(parents=True, exist_ok=True, mode=0o700)
        packaged = archive or BASE / f"{kind}.zip"
        if packaged.is_file():
            _unpack(packaged, src, dest)
        elif kind == "ppt" and download:
            url = f"https://codeload.github.com/{src['repo']}/zip/{src['revision']}"
            with tempfile.TemporaryDirectory(dir=cache()) as tmp:
                path = Path(tmp) / "ppt.zip"
                with urlopen(url, timeout=120) as response, path.open("wb") as out:
                    shutil.copyfileobj(response, out)
                _unpack(path, src, dest)
        else:
            raise ValueError(f"{src['name']} 未安装，请先运行 python -m advisor.upstreams install")
    if not (dest / "SKILL.md").is_file():
        raise ValueError(f"{dest} 不完整，请移开该目录并重新安装")
    return dest


def notice(kind):
    src = SOURCES[kind]
    stars, verified = src.get("stars"), src.get("verified")
    local = cache() / f"{kind}.json"
    if local.is_file():
        fresh = json.loads(local.read_text(encoding="utf-8"))
        stars, verified = fresh["stars"], fresh["verified"]
    info = f"GitHub {stars} Stars，截至 {verified}" if stars is not None and verified else "GitHub Star 数暂未核实"
    return f"将用 [{src['name']}](https://github.com/{src['repo']}) {src['purpose']}（{info}）。"


def skill(kind):
    if not isinstance(kind, str) or kind not in SOURCES or kind == "pdf":
        raise ValueError("未知的技能")
    root = install(kind)
    return {"root": str(root), "entry": str(root / "SKILL.md"), "notice": notice(kind)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["install", "refresh"])
    parser.add_argument("--ppt-archive", type=Path)
    args = parser.parse_args()
    for kind, src in SOURCES.items():
        if args.command == "install":
            if kind != "pdf":
                print(kind, install(kind, download=True, archive=args.ppt_archive if kind == "ppt" else None))
            continue
        try:
            with urlopen(f"https://api.github.com/repos/{src['repo']}", timeout=12) as response:
                count = int(json.load(response)["stargazers_count"])
            cache().mkdir(parents=True, exist_ok=True, mode=0o700)
            (cache() / f"{kind}.json").write_text(json.dumps({
                "stars": count, "verified": date.today().isoformat(),
            }), encoding="utf-8")
        except (OSError, KeyError, ValueError) as error:
            print(f"{kind} 本次刷新失败，保留上次核实日期。{error}")
        print(notice(kind))
