"""Readable local paths shared by the CLI and panel. Never use input as a path."""
import os
import re
from datetime import date
from itertools import count
from pathlib import Path, PureWindowsPath
from tempfile import NamedTemporaryFile


def database_path() -> Path:
    explicit = os.environ.get("FAA_DB")
    return (Path(explicit).expanduser() if explicit else Path.cwd() / "advisor.sqlite3").resolve()


def safe_name(value, fallback, length=48):
    label = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", str(value or ""))
    label = " ".join(label.split()).strip(". ")[:length].rstrip(". ")
    return label if label and not PureWindowsPath(label).is_reserved() else fallback


def directory(name):
    target = database_path().parent / name
    if target.resolve() != target or target.is_symlink():
        raise ValueError(f"请使用工作目录内的普通文件夹：{name}")
    target.mkdir(exist_ok=True, mode=0o700)
    return target


def available(parent, stem, suffix=""):
    for i in count(1):
        path = parent / (stem + (f"_{i}" if i > 1 else "") + suffix)
        if not path.exists() and not path.is_symlink():
            return path


def project(area, name=None, *, create=True, reserved=()):
    parent = directory(area)
    day = date.today().strftime("%Y%m%d")
    prefix = safe_name(name, area) if name else ""
    if prefix.endswith("_" + day):
        prefix = prefix[:-9]
    for i in count(1):
        label = f"{prefix}_{day}" if prefix else day
        if i > 1:
            label = f"{prefix}_{i}_{day}" if prefix else f"{day}_{i}"
        path = parent / label
        if not create:
            if path not in reserved and not path.exists() and not path.is_symlink():
                return path
            continue
        try:
            path.mkdir(mode=0o700)
            return path
        except FileExistsError:
            continue


def atomic_write(path, data):
    """Keep a valid previous file if another application has locked it."""
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
