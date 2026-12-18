"""Readable local paths shared by the CLI and panel. Never use input as a path."""
import json
import os
import re
import sys
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timezone
from itertools import count
from pathlib import Path, PureWindowsPath
from tempfile import NamedTemporaryFile

SKILL_ROOT = Path(__file__).resolve().parents[1]
MAX_RECENT_WORKSPACES = 20
_DB_SUFFIXES = {".sqlite3", ".sqlite", ".db"}
_RESERVED_RE = re.compile(r"^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?$", re.IGNORECASE)
_ACTIVE_DB: ContextVar[Path | None] = ContextVar("_ACTIVE_DB", default=None)
_REGISTRY_LOCK = threading.Lock()


def is_reserved_name(name: str) -> bool:
    if not name:
        return False
    if hasattr(os.path, "isreserved") and os.path.isreserved(name):
        return True
    return bool(_RESERVED_RE.match(name.rstrip(" .")))


def _normkey(path: Path | str) -> str:
    return os.path.normcase(str(path))


def _is_in_skill_root(path: Path) -> bool:
    return _normkey(path) == _normkey(SKILL_ROOT) or path.is_relative_to(SKILL_ROOT)


def _to_db_path(resolved: Path) -> Path:
    if resolved.is_dir():
        return resolved / "advisor.sqlite3"
    if resolved.is_file() or resolved.suffix.lower() in _DB_SUFFIXES:
        return resolved
    return resolved / "advisor.sqlite3"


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
    home = Path.home()
    for candidate in (
        home / "Desktop",
        home / "桌面",
        home / "OneDrive" / "Desktop",
        home / "OneDrive" / "桌面",
    ):
        if candidate.is_dir():
            return candidate
    return home / "Desktop"


def database_path() -> Path:
    active = _ACTIVE_DB.get()
    if active is not None:
        return active
    explicit = os.environ.get("FAA_DB")
    return (Path(explicit).expanduser() if explicit else Path.cwd() / "advisor.sqlite3").resolve()


@contextmanager
def use_workspace(db_or_dir: Path | str | None):
    if db_or_dir is None:
        target = None
    else:
        resolved = Path(db_or_dir).expanduser().resolve()
        target = _to_db_path(resolved)
    token = _ACTIVE_DB.set(target)
    try:
        yield target
    finally:
        _ACTIVE_DB.reset(token)


def _registry_path() -> Path:
    override = os.environ.get("FAA_WORKSPACES")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".config" / "find-an-advisor" / "workspaces.json"


def _read_registry() -> list[dict]:
    reg_path = _registry_path()
    try:
        raw = json.loads(reg_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return []
    items = raw.get("workspaces") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        return []
    entries = []
    seen = set()
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str) or not item["path"].strip():
            continue
        key = _normkey(item["path"])
        if key in seen:
            continue
        seen.add(key)
        entries.append({
            "path": item["path"],
            "name": item.get("name") if isinstance(item.get("name"), str) and item["name"] else Path(item["path"]).name or item["path"],
            "last_opened": item.get("last_opened") if isinstance(item.get("last_opened"), str) else "",
        })
    entries.sort(key=lambda e: e.get("last_opened", ""), reverse=True)
    return entries[:MAX_RECENT_WORKSPACES]


def _write_registry(entries: list[dict]) -> None:
    reg_path = _registry_path()
    reg_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    payload = json.dumps({"workspaces": entries[:MAX_RECENT_WORKSPACES]}, ensure_ascii=False, indent=2).encode("utf-8")
    atomic_write(reg_path, payload)


def _is_ignored_workspace(folder: Path) -> bool:
    if _is_in_skill_root(folder):
        return True
    key = _normkey(folder)
    desktops: list[Path] = []
    try:
        desktops.append(resolve_desktop().resolve())
    except (OSError, RuntimeError):
        pass
    try:
        home = Path.home().resolve()
        desktops.extend([
            home / "Desktop",
            home / "桌面",
            home / "OneDrive" / "Desktop",
            home / "OneDrive" / "桌面",
        ])
    except (OSError, RuntimeError):
        pass
    return any(key == _normkey(d) for d in desktops)


def record_workspace(path: Path | str, *, explicit: bool = False) -> bool:
    if os.environ.get("FAA_NO_RECENT") == "1":
        return False
    if os.environ.get("FAA_DB") and not os.environ.get("FAA_WORKSPACES"):
        return False
    resolved = Path(path).expanduser().resolve()
    if resolved.is_file():
        resolved = resolved.parent
    if not explicit and _is_ignored_workspace(resolved):
        return False
    key = _normkey(resolved)
    with _REGISTRY_LOCK:
        existing = _read_registry()
        if not explicit and existing and _normkey(existing[0]["path"]) == key:
            return False
        entry = {
            "path": str(resolved),
            "name": resolved.name or str(resolved),
            "last_opened": datetime.now(timezone.utc).isoformat(),
        }
        entries = [item for item in existing if _normkey(item["path"]) != key]
        entries.insert(0, entry)
        entries.sort(key=lambda e: e.get("last_opened", ""), reverse=True)
        _write_registry(entries[:MAX_RECENT_WORKSPACES])
    return True


def list_workspaces() -> list[dict]:
    with _REGISTRY_LOCK:
        entries = _read_registry()
    result = []
    for item in entries:
        folder = Path(item["path"])
        try:
            exists = folder.is_dir()
            has_db = exists and (folder / "advisor.sqlite3").is_file()
        except OSError:
            exists = False
            has_db = False
        result.append({
            "path": item["path"],
            "name": item["name"],
            "last_opened": item["last_opened"],
            "exists": exists,
            "has_db": has_db,
        })
    return result


def remove_workspace(path: Path | str) -> bool:
    raw = str(path or "").strip()
    if not raw:
        return False
    keys = {_normkey(raw)}
    try:
        keys.add(_normkey(Path(raw).expanduser().resolve()))
    except (OSError, ValueError, RuntimeError):
        pass
    with _REGISTRY_LOCK:
        entries = _read_registry()
        kept = [item for item in entries if _normkey(item["path"]) not in keys]
        if len(kept) == len(entries):
            return False
        _write_registry(kept)
    return True


def validate_workspace_dir(raw_path: str, *, create: bool = False, require_absolute: bool = False) -> Path:
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ValueError("工作区路径不能为空")
    text = raw_path.strip()
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise ValueError("工作区路径包含非法控制字符")
    win_path = PureWindowsPath(text)
    for part in win_path.parts:
        if part == win_path.anchor or part in ("", ".", "..", "/", "\\"):
            continue
        if is_reserved_name(part):
            raise ValueError("工作区路径不能包含系统保留名称")
    try:
        expanded = Path(text).expanduser()
    except (OSError, ValueError, RuntimeError) as exc:
        raise ValueError("工作区路径无效") from exc
    if require_absolute and not expanded.is_absolute():
        raise ValueError("请输入完整的本地文件夹绝对路径")
    try:
        target = expanded.resolve()
    except (OSError, ValueError, RuntimeError) as exc:
        raise ValueError("工作区路径无效") from exc
    for part in target.parts:
        if part == target.anchor:
            continue
        if is_reserved_name(part):
            raise ValueError("工作区路径不能包含系统保留名称")
    if _is_in_skill_root(target):
        raise ValueError("不能将技能代码目录或其子目录作为工作区")
    if (target.exists() or target.is_symlink()) and not target.is_dir():
        raise ValueError("目标路径不是文件夹")
    if not create:
        if not target.is_dir():
            raise ValueError("指定的文件夹不存在；如需新建请勾选创建目录")
    else:
        for parent in target.parents:
            if (parent.exists() or parent.is_symlink()) and not parent.is_dir():
                raise ValueError("上级路径包含普通文件，无法创建文件夹")
    return target


def resolve_panel_workspace(explicit_dir: Path | str | None = None) -> Path | None:
    if explicit_dir is not None and str(explicit_dir).strip():
        resolved = Path(explicit_dir).expanduser().resolve()
        return _to_db_path(resolved)
    explicit_db = os.environ.get("FAA_DB")
    if explicit_db:
        return Path(explicit_db).expanduser().resolve()
    cwd = Path.cwd().resolve()
    cwd_db = cwd / "advisor.sqlite3"
    if not _is_in_skill_root(cwd) and cwd_db.is_file():
        return cwd_db.resolve()
    for item in list_workspaces():
        if item["exists"] and item["has_db"]:
            candidate = Path(item["path"]).resolve()
            if not _is_in_skill_root(candidate):
                return (candidate / "advisor.sqlite3").resolve()
    return None


def _windows_drives() -> list[dict]:
    drives = []
    if os.name == "nt":
        try:
            import ctypes
            mask = ctypes.windll.kernel32.GetLogicalDrives()
            for idx in range(26):
                if mask & (1 << idx):
                    letter = chr(ord("A") + idx)
                    root = f"{letter}:\\"
                    drives.append({
                        "name": f"{letter}:",
                        "path": root,
                        "has_db": False,
                        "restricted": False,
                    })
        except Exception:
            pass
    return drives


def _browse_shortcuts() -> list[dict]:
    shortcuts = []
    if os.name == "nt":
        shortcuts.append({"label": "此电脑", "path": "__roots__"})
    else:
        shortcuts.append({"label": "根目录", "path": "/"})
    home = Path.home().resolve()
    shortcuts.append({"label": "用户目录", "path": str(home)})
    for label, candidate in (("文档", home / "Documents"), ("桌面", resolve_desktop())):
        if candidate is not None and candidate.is_dir():
            shortcuts.append({"label": label, "path": str(candidate.resolve())})
    return shortcuts


def _breadcrumbs(target: Path) -> list[dict]:
    crumbs = []
    for parent in reversed((target, *target.parents)):
        label = parent.name or parent.anchor or str(parent)
        crumbs.append({"label": label, "path": str(parent)})
    return crumbs


def browse_directory(raw_path: str | None = None, *, default_path: Path | None = None, limit: int = 300) -> dict:
    shortcuts = _browse_shortcuts()
    text = str(raw_path or "").strip()
    if text == "__roots__":
        if os.name == "nt":
            return {
                "path": "",
                "parent": None,
                "can_select": False,
                "has_db": False,
                "shortcuts": shortcuts,
                "breadcrumbs": [{"label": "此电脑", "path": "__roots__"}],
                "entries": _windows_drives(),
                "truncated": False,
            }
        text = "/"
    if not text:
        if default_path is not None and default_path.is_dir():
            target = default_path.resolve()
        else:
            target = Path.home().resolve()
    else:
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
            raise ValueError("文件夹路径包含非法控制字符")
        try:
            target = Path(text).expanduser().resolve()
        except (OSError, ValueError, RuntimeError) as exc:
            raise ValueError("文件夹路径无效") from exc
        if not target.is_dir():
            raise ValueError("指定的文件夹不存在或无法访问")

    entries = []
    truncated = False
    try:
        with os.scandir(target) as it:
            for item in it:
                name = item.name
                if name.startswith(".") or name.startswith("$"):
                    continue
                try:
                    if not item.is_dir(follow_symlinks=False):
                        continue
                    child = Path(item.path).resolve()
                    has_db = (child / "advisor.sqlite3").is_file()
                except OSError:
                    continue
                entries.append({
                    "name": name,
                    "path": str(child),
                    "has_db": has_db,
                    "restricted": _is_in_skill_root(child),
                })
    except PermissionError as exc:
        raise ValueError("没有权限访问该文件夹") from exc
    except OSError as exc:
        raise ValueError("无法读取该文件夹内容") from exc

    entries.sort(key=lambda e: (not e["has_db"], e["name"].casefold()))
    if len(entries) > limit:
        entries = entries[:limit]
        truncated = True

    if target.parent == target:
        parent = "__roots__" if os.name == "nt" else None
    else:
        parent = str(target.parent)
    try:
        current_has_db = (target / "advisor.sqlite3").is_file()
    except OSError:
        current_has_db = False

    return {
        "path": str(target),
        "parent": parent,
        "can_select": not _is_in_skill_root(target),
        "has_db": current_has_db,
        "shortcuts": shortcuts,
        "breadcrumbs": _breadcrumbs(target),
        "entries": entries,
        "truncated": truncated,
    }


def safe_name(value, fallback, length=48):
    label = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", str(value or ""))
    label = " ".join(label.split()).strip(". ")[:length].rstrip(". ")
    return label if label and not is_reserved_name(label) else fallback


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
