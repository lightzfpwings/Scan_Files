"""Duplicate file detection: size bucket -> head/tail sample hash -> full content hash."""

from __future__ import annotations

import hashlib
import os
import threading
from typing import Callable

from .junk_rules import RISK_REVIEW, JunkItem

_SAMPLE = 64 * 1024
_CHUNK = 1024 * 1024


def _sample_hash(path: str, size: int) -> bytes | None:
    try:
        with open(path, "rb") as fp:
            h = hashlib.blake2b(digest_size=16)
            h.update(fp.read(_SAMPLE))
            if size > 2 * _SAMPLE:
                fp.seek(size - _SAMPLE)
                h.update(fp.read(_SAMPLE))
            return h.digest()
    except OSError:
        return None


def _full_hash(path: str, stop_event: threading.Event | None) -> bytes | None:
    try:
        with open(path, "rb") as fp:
            h = hashlib.blake2b(digest_size=20)
            while True:
                if stop_event is not None and stop_event.is_set():
                    return None
                buf = fp.read(_CHUNK)
                if not buf:
                    break
                h.update(buf)
            return h.digest()
    except OSError:
        return None


def _file_identity(path: str) -> tuple[int, int] | None:
    """(device, inode) so hard links to the same data are not reported as duplicates."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    if not st.st_ino:
        return None
    return (st.st_dev, st.st_ino)


def find_duplicates(
    files: list[dict],
    *,
    min_size: int = 1024 * 1024,
    skip_paths: set[str] | None = None,
    stop_event: threading.Event | None = None,
    on_progress: Callable[[int, int], None] | None = None,
) -> list[list[dict]]:
    """Return groups (each >= 2 records) of byte-identical files. Records are scanner file dicts."""
    skip_paths = skip_paths or set()
    by_size: dict[int, list[dict]] = {}
    for f in files:
        if f["size_bytes"] >= min_size and f["full_path"] not in skip_paths:
            by_size.setdefault(f["size_bytes"], []).append(f)
    candidates = [grp for grp in by_size.values() if len(grp) > 1]
    total = sum(len(g) for g in candidates)
    done = 0
    groups: list[list[dict]] = []

    for grp in candidates:
        if stop_event is not None and stop_event.is_set():
            break
        size = grp[0]["size_bytes"]
        by_sample: dict[bytes, list[dict]] = {}
        for f in grp:
            hs = _sample_hash(f["full_path"], size)
            if hs is not None:
                by_sample.setdefault(hs, []).append(f)
        for sub in by_sample.values():
            if len(sub) < 2:
                continue
            # Small files: sample covered the whole content already.
            if size <= 2 * _SAMPLE:
                full_groups = [sub]
            else:
                by_full: dict[bytes, list[dict]] = {}
                for f in sub:
                    hf = _full_hash(f["full_path"], stop_event)
                    if hf is not None:
                        by_full.setdefault(hf, []).append(f)
                full_groups = [g for g in by_full.values() if len(g) > 1]
            for g in full_groups:
                seen_ids: set[tuple[int, int]] = set()
                uniq = []
                for f in g:
                    ident = _file_identity(f["full_path"])
                    if ident is not None and ident in seen_ids:
                        continue
                    if ident is not None:
                        seen_ids.add(ident)
                    uniq.append(f)
                if len(uniq) > 1:
                    groups.append(uniq)
        done += len(grp)
        if on_progress is not None:
            on_progress(done, total)
    return groups


def duplicate_items(groups: list[list[dict]], start_group_id: int = 1) -> list[JunkItem]:
    """Turn groups into JunkItems. The oldest copy (then shortest path) is marked keep=True."""
    items: list[JunkItem] = []
    for gid, g in enumerate(groups, start_group_id):
        keep = min(g, key=lambda f: (f["mtime_ts"], len(f["full_path"]), f["full_path"].lower()))
        for f in sorted(g, key=lambda f: f["full_path"].lower()):
            is_keep = f is keep
            items.append(
                JunkItem(
                    "duplicate",
                    RISK_REVIEW,
                    "file",
                    f["full_path"],
                    f["size_bytes"],
                    f["mtime_ts"],
                    "duplicate_keep" if is_keep else "duplicate_copy",
                    group=gid,
                    keep=is_keep,
                    selected=False,
                )
            )
    return items
