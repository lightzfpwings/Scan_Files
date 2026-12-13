"""Background single-pass directory scanner (fast tree mode + full image inspection) & on-demand verifier."""

from __future__ import annotations

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import datetime
import os
import threading
from typing import Callable

from .constants import SCAN_MODE_FAST, classify_semantic_group
from .image_inspector import format_exc_detail, inspect_image_file

_TEMP_FILENAMES = frozenset({"thumbs.db", "desktop.ini"})
_IMG_BATCH_LIMIT = 48
_MAX_SKIP_SAMPLES = 200
_FILE_ATTRIBUTE_REPARSE_POINT = 0x400
_IO_REPARSE_TAG_MOUNT_POINT = 0xA0000003


@dataclass(slots=True)
class ScanProgress:
    dirs: int = 0
    files: int = 0
    corrupt: int = 0
    skipped_dirs: int = 0
    skipped_files: int = 0
    junctions: int = 0
    skipped_samples: list[str] = field(default_factory=list)

    def note_skipped_dir(self, path: str) -> None:
        self.skipped_dirs += 1
        if len(self.skipped_samples) < _MAX_SKIP_SAMPLES:
            self.skipped_samples.append(path)


def is_junction_entry(entry: os.DirEntry) -> bool:
    """
    True for NTFS junctions / mount points. These alias another directory, so following them
    double-counts sizes (e.g. 'C:\\Users\\x\\Application Data'). Cloud placeholders such as
    OneDrive folders are also reparse points, so only the mount-point tag is treated as a junction.
    """
    fn = getattr(entry, "is_junction", None)  # Python 3.12+
    if fn is not None:
        try:
            return bool(fn())
        except OSError:
            return False
    if os.name != "nt":
        return False
    try:
        attrs = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
        if not attrs & _FILE_ATTRIBUTE_REPARSE_POINT:
            return False
        return getattr(os.lstat(entry.path), "st_reparse_tag", 0) == _IO_REPARSE_TAG_MOUNT_POINT
    except OSError:
        return False


def _make_error_img_info(ext: str, verify_corrupt: bool, exc: BaseException) -> dict:
    return {
        "valid_metrics": False,
        "is_vector": False,
        "w": 0,
        "h": 0,
        "pixels": 0,
        "bpp": 0.0,
        "has_exif": False,
        "exif_count": 0,
        "has_icc": False,
        "q_step": None,
        "ext_group": ext,
        "corrupt_checked": verify_corrupt,
        "raw_corrupt": False,
        "corrupt_code": None,
        "skip_code": ("skip_io", {"detail": format_exc_detail(exc)}),
    }


def scan_folders_worker(
    roots: list[str],
    *,
    img_exts: set[str],
    excel_exts: set[str],
    custom_exts: set[str],
    ignore_temp: bool,
    scan_mode: str,
    verify_corrupt: bool,
    check_compress: bool,
    stop_event: threading.Event,
    is_closing: Callable[[], bool],
    progress: ScanProgress,
) -> tuple[list[dict], list[dict], bool, Exception | None]:
    """
    Single-pass os.scandir traversal producing both full directory topology (including empty dirs)
    and flat file records. Uses cached DirEntry.stat() metadata to avoid redundant syscalls on
    Windows, and skips thread-pool allocation entirely in fast_tree mode.
    """
    seen_dirs: set[str] = set()
    rec_by_key: dict[str, dict] = {}
    dir_records: list[dict] = []
    all_files: list[dict] = []
    scan_err: Exception | None = None

    inspect_images = (scan_mode != SCAN_MODE_FAST) and (verify_corrupt or check_compress)
    workers = min(4, max(2, os.cpu_count() or 2))
    fromtimestamp = datetime.fromtimestamp
    splitext = os.path.splitext
    normcase = os.path.normcase
    abspath = os.path.abspath
    normpath = os.path.normpath

    pool_ctx = ThreadPoolExecutor(max_workers=workers) if inspect_images else nullcontext(None)

    try:
        with pool_ctx as pool:
            pending_imgs: list[tuple[dict, object]] = []

            def flush_img_batch() -> None:
                for rec, fut in pending_imgs:
                    if stop_event.is_set() or is_closing():
                        fut.cancel()  # type: ignore[attr-defined]
                        continue
                    try:
                        img_info = fut.result()  # type: ignore[attr-defined]
                    except Exception as exc:
                        img_info = _make_error_img_info(rec["raw_ext"], verify_corrupt, exc)
                    rec["img_info"] = img_info
                    if img_info["raw_corrupt"]:
                        progress.corrupt += 1
                    all_files.append(rec)
                    progress.files += 1
                pending_imgs.clear()

            for root_dir in roots:
                if stop_event.is_set() or is_closing():
                    break
                norm_root = normpath(root_dir)
                if not os.path.isdir(norm_root):
                    continue

                # Iterative DFS stack: (dir_path, parent_path, depth)
                stack: deque[tuple[str, str | None, int]] = deque([(norm_root, None, 0)])
                while stack:
                    if stop_event.is_set() or is_closing():
                        break
                    norm_dir, parent_dir, depth = stack.pop()
                    norm_key = normcase(abspath(norm_dir))
                    if norm_key in seen_dirs:
                        continue
                    seen_dirs.add(norm_key)

                    try:
                        scandir_it = os.scandir(norm_dir)
                    except OSError:
                        progress.note_skipped_dir(norm_dir)
                        # The parent is NOT really empty: junk cleaning must never recycle it as a whole.
                        parent_rec = rec_by_key.get(normcase(abspath(parent_dir))) if parent_dir else None
                        if parent_rec is not None:
                            parent_rec["unreadable"] = parent_rec.get("unreadable", 0) + 1
                        continue

                    dir_rec = {
                        "path": norm_dir,
                        "parent": parent_dir,
                        "root": norm_root,
                        "depth": depth,
                    }
                    dir_records.append(dir_rec)
                    rec_by_key[norm_key] = dir_rec
                    progress.dirs += 1

                    norm_dir_lower = norm_dir.lower()
                    subdirs: list[str] = []

                    with scandir_it:
                        for entry in scandir_it:
                            if stop_event.is_set() or is_closing():
                                break
                            try:
                                is_dir = entry.is_dir(follow_symlinks=False)
                            except OSError:
                                progress.skipped_files += 1
                                dir_rec["unreadable"] = dir_rec.get("unreadable", 0) + 1
                                continue

                            if is_dir:
                                if is_junction_entry(entry):
                                    progress.junctions += 1
                                    # Remember it: a folder holding a junction is never "empty" and must
                                    # not be recycled as a whole by junk cleaning.
                                    dir_rec["junctions"] = dir_rec.get("junctions", 0) + 1
                                    continue
                                subdirs.append(entry.path)
                                continue

                            fname = entry.name
                            fname_lower = fname.lower()
                            if ignore_temp and (fname.startswith("~$") or fname_lower in _TEMP_FILENAMES):
                                continue

                            try:
                                st = entry.stat(follow_symlinks=entry.is_symlink())
                                size_bytes = st.st_size
                                size_kb = round(size_bytes / 1024, 1)
                                mtime_ts = st.st_mtime
                                # Creation time on Windows (st_birthtime on 3.12+, st_ctime before);
                                # a file copied/extracted recently keeps an old mtime but gets a new one.
                                ctime_ts = getattr(st, "st_birthtime", None) or st.st_ctime
                                mtime_str = fromtimestamp(mtime_ts).strftime("%Y-%m-%d %H:%M")
                            except (OSError, OverflowError, ValueError):
                                progress.skipped_files += 1
                                dir_rec["unreadable"] = dir_rec.get("unreadable", 0) + 1
                                continue

                            full_path = entry.path
                            ext = splitext(fname_lower)[1]
                            if ext in img_exts:
                                cat_key = "img"
                            elif ext in excel_exts:
                                cat_key = "excel"
                            elif ext in custom_exts:
                                cat_key = "custom"
                            else:
                                cat_key = "normal"

                            type_group = classify_semantic_group(ext, img_exts, excel_exts, custom_exts)

                            rec = {
                                "name": fname,
                                "name_lower": fname_lower,
                                "raw_ext": ext,
                                "cat_key": cat_key,
                                "type_group": type_group,
                                "size_bytes": size_bytes,
                                "img_info": None,
                                "res_str": "-",
                                "base_res_str": "-",
                                "meta_str": "-",
                                "is_corrupt": False,
                                "is_compressed": False,
                                "status": "-",
                                "size_kb": size_kb,
                                "mtime_ts": mtime_ts,
                                "ctime_ts": ctime_ts,
                                "mtime": mtime_str,
                                "folder": norm_dir,
                                "folder_lower": norm_dir_lower,
                                "full_path": full_path,
                            }

                            if cat_key == "img" and pool is not None:
                                fut = pool.submit(inspect_image_file, full_path, ext, size_bytes, verify_corrupt)
                                pending_imgs.append((rec, fut))
                                if len(pending_imgs) >= _IMG_BATCH_LIMIT:
                                    flush_img_batch()
                            else:
                                all_files.append(rec)
                                progress.files += 1

                    if pending_imgs:
                        flush_img_batch()

                    # Push subdirectories in reverse order to preserve natural traversal order
                    for sub_path in reversed(subdirs):
                        stack.append((normpath(sub_path), norm_dir, depth + 1))

            if pending_imgs:
                flush_img_batch()
    except Exception as exc:
        scan_err = exc

    return dir_records, all_files, stop_event.is_set(), scan_err


def verify_unchecked_worker(
    unchecked_specs: list[tuple[int, str, str, int]],
    *,
    verify_integrity: bool,
    stop_event: threading.Event,
    is_closing: Callable[[], bool],
    on_progress: Callable[[int, int, float], None],
) -> tuple[list[tuple[int, str, dict]], bool, Exception | None]:
    """On-demand image verification for files skipped during fast-tree scan or with corrupt check off."""
    total = len(unchecked_specs)
    updates: list[tuple[int, str, dict]] = []
    verify_err: Exception | None = None
    workers = min(4, max(2, os.cpu_count() or 2))

    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            done_cnt = 0
            for start in range(0, total, _IMG_BATCH_LIMIT):
                if stop_event.is_set() or is_closing():
                    break
                chunk = unchecked_specs[start : start + _IMG_BATCH_LIMIT]
                futs = [
                    (idx, fpath, ext, pool.submit(inspect_image_file, fpath, ext, sz, verify_integrity))
                    for idx, fpath, ext, sz in chunk
                ]
                for idx, fpath, ext, fut in futs:
                    if stop_event.is_set() or is_closing():
                        fut.cancel()
                        continue
                    try:
                        new_info = fut.result()
                    except Exception as exc:
                        new_info = _make_error_img_info(ext, verify_integrity, exc)
                    updates.append((idx, fpath, new_info))
                    done_cnt += 1
                    if done_cnt % 10 == 0 or done_cnt == total:
                        on_progress(done_cnt, total, (done_cnt / total) * 100.0)
    except Exception as exc:
        verify_err = exc

    return updates, stop_event.is_set(), verify_err
