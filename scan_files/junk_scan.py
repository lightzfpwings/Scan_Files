"""Headless junk-scan pipeline shared by the CLI and the GUI: scan -> rules -> duplicates -> report -> clean."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import json
import os
import threading
from typing import Callable

from .constants import SCAN_MODE_FAST
from .duplicates import duplicate_items, find_duplicates
from .junk_rules import (
    JunkItem,
    _is_protected,
    _under,
    analyze_junk,
    compile_rules,
    duplicate_candidates,
    load_rules,
    path_key,
    summarize,
)
from .scanner import ScanProgress, is_junction_entry, scan_folders_worker

REPORT_VERSION = 1
_MTIME_TOLERANCE_S = 2.0


@dataclass
class JunkReport:
    roots: list[str]
    items: list[JunkItem]
    config_path: str | None = None
    generated_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    dirs: int = 0
    files: int = 0
    total_bytes: int = 0
    skipped_dirs: int = 0
    skipped_files: int = 0
    junctions: int = 0
    skipped_samples: list[str] = field(default_factory=list)
    stopped: bool = False
    top_dirs: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "version": REPORT_VERSION,
            "generated_at": self.generated_at,
            "roots": self.roots,
            "config_path": self.config_path,
            "stats": {
                "dirs": self.dirs,
                "files": self.files,
                "total_bytes": self.total_bytes,
                "skipped_dirs": self.skipped_dirs,
                "skipped_files": self.skipped_files,
                "junctions_skipped": self.junctions,
                "stopped_early": self.stopped,
            },
            "summary": summarize(self.items),
            "top_dirs": self.top_dirs,
            "skipped_samples": self.skipped_samples[:50],
            "items": [it.to_dict() for it in self.items],
        }

    def save(self, path: str) -> None:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fp:
            json.dump(self.to_dict(), fp, ensure_ascii=False, indent=1)
        os.replace(tmp, path)


def compute_top_dirs(roots: list[str], dir_records: list[dict], all_files: list[dict], n: int = 20,
                     max_depth: int = 3) -> list[dict]:
    """Largest directories (recursive size) up to max_depth below the roots."""
    sizes: dict[str, list] = {}
    parent_of: dict[str, str | None] = {}
    for rec in dir_records:
        k = path_key(rec["path"])
        sizes[k] = [rec["path"], 0, 0, rec.get("depth", 0)]
        parent_of[k] = path_key(rec["parent"]) if rec.get("parent") else None
    for f in all_files:
        k = path_key(f["folder"])
        if k in sizes:
            sizes[k][1] += f["size_bytes"]
            sizes[k][2] += 1
    for k in sorted(sizes, key=lambda x: sizes[x][3], reverse=True):
        p = parent_of.get(k)
        if p and p in sizes:
            sizes[p][1] += sizes[k][1]
            sizes[p][2] += sizes[k][2]
    rows = [v for v in sizes.values() if 1 <= v[3] <= max_depth]
    rows.sort(key=lambda v: v[1], reverse=True)
    return [{"path": v[0], "size": v[1], "files": v[2], "depth": v[3]} for v in rows[:n]]


def build_report(
    roots: list[str],
    dir_records: list[dict],
    all_files: list[dict],
    *,
    rules: dict,
    config_path: str | None = None,
    find_dupes: bool = True,
    progress: ScanProgress | None = None,
    stop_event: threading.Event | None = None,
    on_phase: Callable[[str, int, int], None] | None = None,
    top_n: int = 20,
) -> JunkReport:
    """Analyse already-scanned records (GUI reuses its scan; CLI calls run_junk_scan)."""
    items = analyze_junk(roots, dir_records, all_files, rules)
    if find_dupes:
        candidates = duplicate_candidates(all_files, items, rules)
        groups = find_duplicates(
            candidates,
            min_size=int(float(rules.get("duplicate_min_kb", 1024)) * 1024),
            stop_event=stop_event,
            on_progress=(lambda d, t: on_phase("dupes", d, t)) if on_phase else None,
        )
        items.extend(duplicate_items(groups))

    rep = JunkReport(roots=list(roots), items=items, config_path=config_path)
    rep.dirs = len(dir_records)
    rep.files = len(all_files)
    rep.total_bytes = sum(f["size_bytes"] for f in all_files)
    if progress is not None:
        rep.skipped_dirs = progress.skipped_dirs
        rep.skipped_files = progress.skipped_files
        rep.junctions = progress.junctions
        rep.skipped_samples = list(progress.skipped_samples)
    rep.top_dirs = compute_top_dirs(roots, dir_records, all_files, n=top_n)
    rep.stopped = bool(stop_event is not None and stop_event.is_set())
    return rep


def run_junk_scan(
    roots: list[str],
    *,
    config_path: str | None = None,
    find_dupes: bool = True,
    stop_event: threading.Event | None = None,
    on_phase: Callable[[str, int, int], None] | None = None,
    top_n: int = 20,
) -> JunkReport:
    rules, used = load_rules(config_path)
    stop_event = stop_event or threading.Event()
    progress = ScanProgress()
    if on_phase:
        on_phase("scan", 0, 0)
    dir_records, all_files, _stopped, err = scan_folders_worker(
        roots,
        img_exts=set(),
        excel_exts=set(),
        custom_exts=set(),
        ignore_temp=False,  # temp files are exactly what we want to see here
        scan_mode=SCAN_MODE_FAST,
        verify_corrupt=False,
        check_compress=False,
        stop_event=stop_event,
        is_closing=lambda: False,
        progress=progress,
    )
    if err is not None:
        raise err
    if on_phase:
        on_phase("analyze", len(dir_records), len(all_files))
    return build_report(
        roots, dir_records, all_files,
        rules=rules, config_path=used, find_dupes=find_dupes,
        progress=progress, stop_event=stop_event, on_phase=on_phase, top_n=top_n,
    )


# ---------------------------------------------------------------------------------------------
# Cleaning from a reviewed report
# ---------------------------------------------------------------------------------------------

@dataclass
class CleanResult:
    path: str
    ok: bool
    message: str
    size: int = 0


def load_report(path: str) -> dict:
    with open(path, encoding="utf-8-sig") as fp:
        data = json.load(fp)
    if not isinstance(data, dict) or "items" not in data:
        raise ValueError(f"Not a Scan_Files junk report: {path}")
    return data


def select_clean_targets(report: dict, *, categories: set[str] | None = None, use_selected: bool = True) -> list[dict]:
    out = []
    for it in report.get("items", []):
        if it.get("keep"):
            continue  # never remove the kept copy of a duplicate group
        if categories is not None and it.get("category") not in categories:
            continue
        if use_selected and not it.get("selected"):
            continue
        out.append(it)
    return out


def _is_link_dir(path: str) -> bool:
    if os.path.islink(path):
        return True
    isj = getattr(os.path, "isjunction", None)  # Python 3.12+
    return bool(isj and isj(path))


def _is_trivial_file(name: str, compiled) -> bool:
    """Files that do not make a folder 'non-empty' (Thumbs.db, ~$ lock files, ...)."""
    low = name.lower()
    return low == "desktop.ini" or low in compiled.temp_names or low.startswith(compiled.temp_prefixes)


def _dir_hazard(path: str, compiled, require_empty: bool = False) -> str | None:
    """Walk a folder before recycling it as a whole: refuse if anything inside is protected or a link,
    or (for empty-folder items) if real files appeared since the scan."""
    key = path_key(path)
    if any(p != key and _under(p, key) for p in compiled.protected):
        return "contains_protected"
    stack = [path]
    while stack:
        cur = stack.pop()
        try:
            it = os.scandir(cur)
        except OSError:
            return "unreadable"
        with it:
            for entry in it:
                try:
                    if entry.is_symlink() or (entry.is_dir(follow_symlinks=False) and is_junction_entry(entry)):
                        return "contains_link"
                    ek = path_key(entry.path)
                    if _is_protected(ek, compiled):
                        return "contains_protected"
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(entry.path)
                    elif require_empty and not _is_trivial_file(entry.name, compiled):
                        return "changed"
                except OSError:
                    return "unreadable"
    return None


def keep_paths_of(items: list) -> dict[int, dict]:
    """Duplicate group id -> the item (dict) suggested to keep."""
    out: dict[int, dict] = {}
    for it in items:
        d = it if isinstance(it, dict) else it.to_dict()
        if d.get("category") == "duplicate" and d.get("keep") and d.get("group") is not None:
            out[int(d["group"])] = d
    return out


def verify_target(item: dict, roots: list[str], rules: dict, compiled=None,
                  keep_paths: dict[int, dict] | None = None) -> str | None:
    """Return a refusal reason, or None if the item is still safe to recycle."""
    compiled = compiled if compiled is not None else compile_rules(rules)
    if item.get("keep"):
        return "is_kept_copy"
    if item.get("category") == "duplicate":
        # Only remove a copy while the kept copy still exists unchanged.
        keep = (keep_paths or {}).get(int(item.get("group") or -1))
        if keep is None:
            return "keep_missing"
        try:
            kst = os.stat(keep["path"])
        except OSError:
            return "keep_missing"
        if kst.st_size != item.get("size") or path_key(keep["path"]) == path_key(item["path"]):
            return "keep_missing"
    p = item["path"]
    k = path_key(p)
    if any(k == path_key(r) for r in roots):
        return "is_scan_root"
    if len(k) <= 3:  # e.g. "c:\\" or "/"
        return "is_drive_root"
    if _is_protected(k, compiled):
        return "protected"
    if item.get("kind") == "dir":
        if not os.path.isdir(p):
            return "missing"
        if _is_link_dir(p):
            return "contains_link"
        return _dir_hazard(p, compiled, require_empty=item.get("category") == "empty_dir")
    try:
        st = os.stat(p)
    except OSError:
        return "missing"
    if st.st_size != item.get("size") or abs(st.st_mtime - float(item.get("mtime", 0))) > _MTIME_TOLERANCE_S:
        return "changed"
    return None


def clean_targets(
    targets: list[dict],
    *,
    roots: list[str],
    rules: dict,
    recycle: Callable[[str], tuple[bool, str]],
    on_item: Callable[[int, int, CleanResult], None] | None = None,
    stop_event: threading.Event | None = None,
    keep_paths: dict[int, dict] | None = None,
) -> list[CleanResult]:
    """Move targets to the Recycle Bin via `recycle` after re-verifying each one. Never deletes permanently."""
    results: list[CleanResult] = []
    total = len(targets)
    compiled = compile_rules(rules)
    for i, it in enumerate(targets, 1):
        if stop_event is not None and stop_event.is_set():
            break
        refusal = verify_target(it, roots, rules, compiled, keep_paths)
        if refusal:
            res = CleanResult(it["path"], False, refusal, 0)
        else:
            ok, msg = recycle(it["path"])
            res = CleanResult(it["path"], ok, msg, int(it.get("size", 0)) if ok else 0)
        results.append(res)
        if on_item is not None:
            on_item(i, total, res)
    return results
