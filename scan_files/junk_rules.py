"""Rule-based junk detection (temp / cache / logs & dumps / empty dirs / old installers / large stale files).

Every finding is a *suggestion*: items carry a risk level ("safe" or "review") and nothing is ever
deleted here. Paths under the protected list are never flagged.

Config file (JSON, all keys optional) is merged over DEFAULT_RULES:
  * ``protected_paths`` / ``protected_patterns`` are ADDED to the defaults;
  * every other key REPLACES the default value.
Paths may use Windows-style environment variables such as ``%LOCALAPPDATA%``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import fnmatch
import json
import os
import re
import sys
import time
from typing import Iterable

JUNK_CATEGORIES = ["temp", "cache", "log_dump", "empty_dir", "old_installer", "large_old", "duplicate"]
RISK_SAFE = "safe"
RISK_REVIEW = "review"

CONFIG_FILENAME = "junk_rules.json"

DEFAULT_RULES: dict = {
    # --- temp files (safe) ---
    # NOTE: no ".chk" — it is also Gaussian's checkpoint format (real research data).
    "temp_exts": [".tmp", ".temp", ".gid", "._mp", ".crdownload", ".partial"],
    "temp_names": ["thumbs.db", "ehthumbs.db", ".ds_store"],
    "temp_prefixes": ["~$", "~wrl"],
    # --- logs & crash dumps (review: some apps keep useful logs) ---
    "log_dump_exts": [".log", ".dmp", ".mdmp", ".hdmp"],
    # --- cache roots: their *contents* are flagged, the root itself is kept (safe) ---
    "cache_roots": [
        "%TEMP%",
        "%LOCALAPPDATA%\\Temp",
        "%WINDIR%\\Temp",
        "%WINDIR%\\SoftwareDistribution\\Download",
        "%WINDIR%\\Prefetch",
        "%LOCALAPPDATA%\\CrashDumps",
        "%LOCALAPPDATA%\\D3DSCache",
        "%LOCALAPPDATA%\\NVIDIA\\DXCache",
        "%LOCALAPPDATA%\\NVIDIA\\GLCache",
        "%LOCALAPPDATA%\\AMD\\DxCache",
        "%LOCALAPPDATA%\\AMD\\DxcCache",
        "%LOCALAPPDATA%\\Microsoft\\Windows\\INetCache",
        "%LOCALAPPDATA%\\Microsoft\\Windows\\WER",
        "%PROGRAMDATA%\\Microsoft\\Windows\\WER",
    ],
    # cache-root content newer than this is still listed but not pre-selected (may be in use)
    "cache_root_min_age_days": 2,
    # --- directories flagged as a whole by name ---
    "cache_dir_names_safe": ["__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"],
    "cache_dir_names_review": [
        "cache", "caches", "code cache", "gpucache", "shadercache", "grshadercache",
        "dawncache", "dawngraphitecache", "dawnwebgpucache", "crashpad", "crashdumps",
    ],
    # --- old installers / archives in download folders (review) ---
    "installer_exts": [".exe", ".msi", ".msix", ".appx", ".zip", ".rar", ".7z", ".iso"],
    "download_dirs": ["%USERPROFILE%\\Downloads"],
    "download_dir_names": ["downloads", "download", "下载"],
    "installer_min_age_days": 30,
    # --- large files not modified for a long time (review) ---
    "large_old_min_mb": 500,
    "large_old_min_age_days": 365,
    # --- empty directories (review: project/template skeletons are often intentionally empty) ---
    "flag_empty_dirs": True,
    # --- duplicates (review) ---
    "duplicate_min_kb": 1024,
    # --- never flag anything under these ---
    "protected_paths": [
        "%WINDIR%\\System32",
        "%WINDIR%\\SysWOW64",
        "%WINDIR%\\WinSxS",
        "%WINDIR%\\Installer",
        "%PROGRAMFILES%",
        "%PROGRAMFILES(X86)%",
        "%USERPROFILE%\\.gradle",
        "%USERPROFILE%\\.m2",
        "%USERPROFILE%\\.cargo",
        "%USERPROFILE%\\.rustup",
        "%USERPROFILE%\\.conda",
        "%LOCALAPPDATA%\\Google\\Chrome\\User Data\\OptGuideOnDeviceModel",
    ],
    "protected_patterns": ["*\\.git", "*\\.git\\*", "*/.git", "*/.git/*"],
}

_UNION_KEYS = {"protected_paths", "protected_patterns"}
_ENV_RE = re.compile(r"%([^%]+)%")


def expand_env(path: str) -> str | None:
    """Expand %VAR% (Windows style) and $VAR; return None if any %VAR% is undefined."""
    missing = False

    def _sub(m: re.Match) -> str:
        nonlocal missing
        val = os.environ.get(m.group(1))
        if val is None:
            # Windows env lookups are case-insensitive
            low = m.group(1).lower()
            val = next((v for k, v in os.environ.items() if k.lower() == low), None)
        if val is None:
            missing = True
            return ""
        return val

    out = _ENV_RE.sub(_sub, path)
    if missing:
        return None
    out = os.path.expandvars(os.path.expanduser(out))
    return out.replace("\\", os.sep) if os.sep != "\\" else out


def path_key(path: str) -> str:
    return os.path.normpath(path).lower()


def _under(key: str, prefix_key: str) -> bool:
    return key == prefix_key or key.startswith(prefix_key.rstrip(os.sep) + os.sep)


def default_config_candidates() -> list[str]:
    """Config lookup order: next to the exe/script, then %APPDATA%\\Scan_Files."""
    cands = []
    if getattr(sys, "frozen", False):
        cands.append(os.path.join(os.path.dirname(sys.executable), CONFIG_FILENAME))
    else:
        cands.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), CONFIG_FILENAME))
    appdata = os.environ.get("APPDATA")
    if appdata:
        cands.append(os.path.join(appdata, "Scan_Files", CONFIG_FILENAME))
    return cands


def load_rules(config_path: str | None = None) -> tuple[dict, str | None]:
    """Return (merged_rules, used_config_path). Raises ValueError on a broken explicit config."""
    rules = json.loads(json.dumps(DEFAULT_RULES))
    used = None
    paths = [config_path] if config_path else default_config_candidates()
    for p in paths:
        if p and os.path.isfile(p):
            try:
                with open(p, encoding="utf-8-sig") as fp:
                    user = json.load(fp)
            except (OSError, json.JSONDecodeError) as exc:
                raise ValueError(f"Cannot read junk rules config {p}: {exc}") from exc
            if not isinstance(user, dict):
                raise ValueError(f"Junk rules config {p} must be a JSON object")
            for k, v in user.items():
                if k.startswith("_"):
                    continue  # comments
                if k in _UNION_KEYS and isinstance(v, list):
                    rules[k] = list(rules.get(k, [])) + [x for x in v if x not in rules.get(k, [])]
                else:
                    rules[k] = v
            used = p
            break
    if config_path and used is None:
        raise ValueError(f"Junk rules config not found: {config_path}")
    return rules, used


@dataclass
class JunkItem:
    category: str
    risk: str
    kind: str  # "file" | "dir"
    path: str
    size: int
    mtime: float
    reason: str
    file_count: int = 1
    group: int | None = None  # duplicate group id
    keep: bool = False  # duplicate: the copy suggested to keep
    selected: bool = False

    def to_dict(self) -> dict:
        return {
            "category": self.category,
            "risk": self.risk,
            "kind": self.kind,
            "path": self.path,
            "size": self.size,
            "mtime": self.mtime,
            "reason": self.reason,
            "file_count": self.file_count,
            "group": self.group,
            "keep": self.keep,
            "selected": self.selected,
        }


@dataclass
class _Compiled:
    temp_exts: set[str]
    temp_names: set[str]
    temp_prefixes: tuple[str, ...]
    log_exts: set[str]
    cache_roots: list[str]
    cache_safe_names: set[str]
    cache_review_names: set[str]
    installer_exts: set[str]
    download_dirs: list[str]
    download_names: set[str]
    installer_age_s: float
    large_bytes: int
    large_age_s: float
    flag_empty: bool
    cache_root_age_s: float
    protected: list[str]
    protected_patterns: list[str]
    extra: dict = field(default_factory=dict)


def _lower_list(vals: Iterable) -> list[str]:
    return [str(v).lower() for v in vals or []]


def _expand_keys(vals: Iterable) -> list[str]:
    out = []
    for v in vals or []:
        exp = expand_env(str(v))
        if exp:
            out.append(path_key(exp))
    return out


def compile_rules(rules: dict) -> _Compiled:
    return _Compiled(
        temp_exts=set(_lower_list(rules.get("temp_exts"))),
        temp_names=set(_lower_list(rules.get("temp_names"))),
        temp_prefixes=tuple(_lower_list(rules.get("temp_prefixes"))),
        log_exts=set(_lower_list(rules.get("log_dump_exts"))),
        cache_roots=_expand_keys(rules.get("cache_roots")),
        cache_safe_names=set(_lower_list(rules.get("cache_dir_names_safe"))),
        cache_review_names=set(_lower_list(rules.get("cache_dir_names_review"))),
        installer_exts=set(_lower_list(rules.get("installer_exts"))),
        download_dirs=_expand_keys(rules.get("download_dirs")),
        download_names=set(_lower_list(rules.get("download_dir_names"))),
        installer_age_s=float(rules.get("installer_min_age_days", 30)) * 86400,
        large_bytes=int(float(rules.get("large_old_min_mb", 500)) * 1024 * 1024),
        large_age_s=float(rules.get("large_old_min_age_days", 365)) * 86400,
        flag_empty=bool(rules.get("flag_empty_dirs", True)),
        cache_root_age_s=float(rules.get("cache_root_min_age_days", 2)) * 86400,
        protected=_expand_keys(rules.get("protected_paths")),
        protected_patterns=_lower_list(rules.get("protected_patterns")),
    )


def _is_protected(key: str, c: _Compiled) -> bool:
    if any(fnmatch.fnmatchcase(key, pat) for pat in c.protected_patterns):
        return True
    for p in c.protected:
        if _under(key, p):
            # A more specific cache root inside a protected area wins (e.g. %WINDIR%\Temp vs %WINDIR%).
            if any(r != p and _under(r, p) and _under(key, r) for r in c.cache_roots):
                continue
            return True
    return False


def _cache_root_of(key: str, c: _Compiled) -> str | None:
    best = None
    for r in c.cache_roots:
        if key != r and _under(key, r) and (best is None or len(r) > len(best)):
            best = r
    return best


def analyze_junk(
    roots: list[str],
    dir_records: list[dict],
    all_files: list[dict],
    rules: dict | None = None,
    *,
    now: float | None = None,
) -> list[JunkItem]:
    """Flag junk among already-scanned records (from scanner.scan_folders_worker)."""
    c = compile_rules(rules if rules is not None else DEFAULT_RULES)
    now = time.time() if now is None else now
    items: list[JunkItem] = []
    root_keys = {path_key(r) for r in roots}

    # ---- 1. Directory-level items: cache roots' children, named cache dirs, empty dirs ----
    dir_keys: dict[str, dict] = {}
    children: dict[str, list[str]] = {}
    for rec in dir_records:
        k = path_key(rec["path"])
        dir_keys[k] = rec
        if rec.get("parent"):
            children.setdefault(path_key(rec["parent"]), []).append(k)

    files_by_dir: dict[str, list[dict]] = {}
    for f in all_files:
        files_by_dir.setdefault(path_key(f["folder"]), []).append(f)

    def activity(f: dict) -> float:
        """Latest of modification and creation time (used for "is it in use?" decisions)."""
        return max(f["mtime_ts"], f.get("ctime_ts") or 0.0)

    # Subtree aggregates (size, count, newest mtime, newest activity) — process deepest first.
    agg: dict[str, list[float]] = {}
    for k in sorted(dir_keys, key=lambda x: x.count(os.sep), reverse=True):
        size = cnt = 0
        newest = 0.0
        active = 0.0
        for f in files_by_dir.get(k, ()):
            size += f["size_bytes"]
            cnt += 1
            newest = max(newest, f["mtime_ts"])
            active = max(active, activity(f))
        for ch in children.get(k, ()):
            a = agg.get(ch)
            if a:
                size += a[0]
                cnt += a[1]
                newest = max(newest, a[2])
                active = max(active, a[3])
        agg[k] = [size, cnt, newest, active]

    # "Tainted" dirs may never be flagged as a whole: they are/contain something protected,
    # a cache root, an NTFS junction, or something the scan could not read. Their children are still evaluated individually.
    tainted: set[str] = set()

    def taint_up(key: str) -> None:
        cur = key
        while cur and cur not in tainted:
            tainted.add(cur)
            parent = os.path.dirname(cur)
            if parent == cur:
                break
            cur = parent

    for p in c.protected + c.cache_roots:
        taint_up(p)
    for k, rec in dir_keys.items():
        if rec.get("junctions") or rec.get("unreadable") or (c.protected_patterns and _is_protected(k, c)):
            taint_up(k)
    if c.protected_patterns:
        for fk_dir, flist in files_by_dir.items():
            if fk_dir in tainted:
                continue
            if any(fnmatch.fnmatchcase(path_key(f["full_path"]), pat) for f in flist for pat in c.protected_patterns):
                taint_up(fk_dir)

    claimed: set[str] = set()  # dir keys already covered by an item (skip everything under them)

    def is_claimed(key: str) -> bool:
        cur = key
        while True:
            if cur in claimed:
                return True
            parent = os.path.dirname(cur)
            if parent == cur or not parent:
                return False
            cur = parent

    def add_dir(key: str, category: str, risk: str, reason: str) -> None:
        rec = dir_keys[key]
        size, cnt, newest = agg.get(key, [0, 0, 0.0, 0.0])[:3]
        items.append(JunkItem(category, risk, "dir", rec["path"], int(size), newest, reason, int(cnt),
                              selected=(risk == RISK_SAFE)))
        claimed.add(key)

    def cache_child_risk(newest: float) -> tuple[str, str]:
        if newest and now - newest < c.cache_root_age_s:
            return RISK_REVIEW, "cache_root_recent"
        return RISK_SAFE, "cache_root_child"

    def dir_newest(key: str) -> float:
        """Latest activity (mtime or creation time) of the folder itself and everything scanned below it."""
        newest = agg.get(key, [0, 0, 0.0, 0.0])[3]
        try:
            st = os.stat(dir_keys[key]["path"])
            newest = max(newest, st.st_mtime, getattr(st, "st_birthtime", None) or st.st_ctime)
        except OSError:
            pass
        return newest

    def under_cache_recent(croot: str | None, newest: float) -> bool:
        return croot is not None and bool(newest) and now - newest < c.cache_root_age_s

    for k in sorted(dir_keys, key=lambda x: x.count(os.sep)):  # shallowest first
        if k in root_keys or is_claimed(k):
            continue
        if k in tainted or _is_protected(k, c):
            continue
        croot = _cache_root_of(k, c)
        name = os.path.basename(k)
        if croot is not None and os.path.dirname(k) == croot:
            add_dir(k, "cache", *cache_child_risk(dir_newest(k)))
        elif name in c.cache_safe_names:
            # Anything below a cache root (e.g. %TEMP%) that changed recently may be in use.
            if under_cache_recent(croot, dir_newest(k)):
                add_dir(k, "cache", RISK_REVIEW, "cache_root_recent")
            else:
                add_dir(k, "cache", RISK_SAFE, "cache_dir_safe")
        elif name in c.cache_review_names:
            add_dir(k, "cache", RISK_REVIEW, "cache_dir_review")
        elif c.flag_empty and agg.get(k, [0, 0])[1] == 0:
            add_dir(k, "empty_dir", RISK_REVIEW, "empty_dir")

    # ---- 2. File-level items ----
    def in_download_dir(folder_key: str) -> bool:
        if any(_under(folder_key, d) for d in c.download_dirs):
            return True
        return any(part in c.download_names for part in folder_key.split(os.sep))

    folder_cache: dict[str, tuple[bool, str | None]] = {}  # folder -> (skip, cache_root)

    for f in all_files:
        folder_key = path_key(f["folder"])
        st = folder_cache.get(folder_key)
        if st is None:
            st = (is_claimed(folder_key) or _is_protected(folder_key, c), _cache_root_of(folder_key + os.sep + "x", c))
            folder_cache[folder_key] = st
        if st[0]:
            continue
        fkey = path_key(f["full_path"])
        if c.protected_patterns and any(fnmatch.fnmatchcase(fkey, pat) for pat in c.protected_patterns):
            continue
        croot = st[1]
        name = f["name_lower"]
        ext = f["raw_ext"]
        size = f["size_bytes"]
        mtime = f["mtime_ts"]
        age = now - mtime

        cat = risk = reason = None
        if croot is not None and folder_key == croot:
            cat = "cache"
            risk, reason = cache_child_risk(activity(f))
        elif ext in c.temp_exts or name in c.temp_names or name.startswith(c.temp_prefixes):
            cat, risk, reason = "temp", RISK_SAFE, "temp_file"
            if under_cache_recent(croot, activity(f)):
                risk, reason = RISK_REVIEW, "cache_root_recent"
        elif ext in c.log_exts:
            cat, risk, reason = "log_dump", RISK_REVIEW, "log_dump"
        elif ext in c.installer_exts and age >= c.installer_age_s and in_download_dir(folder_key):
            cat, risk, reason = "old_installer", RISK_REVIEW, "old_installer"
        elif size >= c.large_bytes and age >= c.large_age_s:
            cat, risk, reason = "large_old", RISK_REVIEW, "large_old"
        if cat:
            items.append(JunkItem(cat, risk, "file", f["full_path"], size, mtime, reason,
                                  selected=(risk == RISK_SAFE)))
    return items


def is_path_protected(path: str, rules: dict | None = None) -> bool:
    c = compile_rules(rules if rules is not None else DEFAULT_RULES)
    return _is_protected(path_key(path), c)


def summarize(items: list[JunkItem]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for it in items:
        if it.category == "duplicate" and it.keep:
            continue
        s = out.setdefault(it.category, {"count": 0, "bytes": 0})
        s["count"] += 1
        s["bytes"] += it.size
    return out


def _ancestor_in(key: str, keys: set[str]) -> bool:
    cur = key
    while True:
        if cur in keys:
            return True
        parent = os.path.dirname(cur)
        if parent == cur or not parent:
            return False
        cur = parent


def duplicate_candidates(all_files: list[dict], items: list[JunkItem], rules: dict | None = None) -> list[dict]:
    """Files eligible for duplicate detection: not protected and not already flagged by another rule."""
    c = compile_rules(rules if rules is not None else DEFAULT_RULES)
    flagged_files = {it.path for it in items if it.kind == "file"}
    flagged_dirs = {path_key(it.path) for it in items if it.kind == "dir"}
    folder_ok: dict[str, bool] = {}
    out = []
    for f in all_files:
        if f["full_path"] in flagged_files:
            continue
        fk = path_key(f["folder"])
        ok = folder_ok.get(fk)
        if ok is None:
            ok = not _ancestor_in(fk, flagged_dirs) and not _is_protected(fk, c)
            folder_ok[fk] = ok
        if ok:
            out.append(f)
    return out
