"""Filtering, chunked frame-paced rendering, and export ordering for Folder Summary & File Details tabs."""

from __future__ import annotations

import tkinter as tk

from .constants import MAX_UI_FILES
from .folder_tree_index import _match_tokens


def filter_and_render_flat_tables(app, token: int) -> tuple[list[dict], list[dict]]:
    """Apply keyword + category filters to Tab 1 (Folder Summary) and Tab 2 (File Details)."""
    kw = app.search_var.get().strip().lower()
    kw_tokens = [t for t in kw.split() if t]
    cat_key = app.get_current_filter_key()
    only_special_dir = app.only_special_dir_var.get()

    # 1. Folder Summary
    f_dirs = []
    for d in app.folder_stats:
        if cat_key == "all_issues":
            if (d["corrupt"] + d["compressed"]) == 0:
                continue
        elif cat_key == "corrupt":
            if d["corrupt"] == 0:
                continue
        elif cat_key == "compressed":
            if d["compressed"] == 0:
                continue
        else:
            if only_special_dir and d["special_total"] == 0:
                continue
            if cat_key == "special" and d["special_total"] == 0:
                continue
            elif cat_key == "img" and d["img"] == 0:
                continue
            elif cat_key == "excel" and d["excel"] == 0:
                continue
            elif cat_key == "custom" and d["custom"] == 0:
                continue
            elif cat_key == "normal" and (d["total"] - d["special_total"]) == 0:
                continue

        if kw_tokens and not _match_tokens(kw_tokens, d["names_blob"], d["folder_lower"]):
            continue
        f_dirs.append(d)

    app.filtered_folders = f_dirs
    app.tree_folders.delete(*app.tree_folders.get_children())
    dir_tuples = []
    for idx, d in enumerate(f_dirs):
        vals = (
            d["folder"],
            d["total"],
            d["img"],
            d["corrupt"],
            d["compressed"],
            d["base_res"],
            d["excel"],
            d["custom"],
            d["samples"],
        )
        dir_tuples.append(vals)
        row_tags = ("corrupt_row",) if d["corrupt"] > 0 else (("compress_row",) if d["compressed"] > 0 else ())
        app.tree_folders.insert("", tk.END, iid=f"d_{idx}", values=vals, tags=row_tags)

    # 2. File Details
    f_files = []
    for f in app.all_files:
        if cat_key == "all_issues":
            if not (f["is_corrupt"] or f["is_compressed"]):
                continue
        elif cat_key == "corrupt":
            if not f["is_corrupt"]:
                continue
        elif cat_key == "compressed":
            if not f["is_compressed"]:
                continue
        elif cat_key == "special" and f["cat_key"] == "normal":
            continue
        elif cat_key in {"img", "excel", "custom", "normal"} and f["cat_key"] != cat_key:
            continue

        if kw_tokens and not _match_tokens(kw_tokens, f["name_lower"], f["folder_lower"]):
            continue
        f_files.append(f)

    app.filtered_files = f_files
    app.tree_files.delete(*app.tree_files.get_children())

    ui_slice = f_files[:MAX_UI_FILES]
    file_tuples = []
    prepared_rows = []
    for idx, f in enumerate(ui_slice):
        vals = (
            f["name"],
            f["category_label"],
            f["res_str"],
            f["meta_str"],
            f["size_kb"],
            f["mtime"],
            f["status"],
            f["folder"],
        )
        file_tuples.append(vals)
        row_tags = ("corrupt_row",) if f["is_corrupt"] else (("compress_row",) if f["is_compressed"] else ())
        prepared_rows.append((str(idx), vals, row_tags))

    for iid, vals, tags in prepared_rows[:120]:
        app.tree_files.insert("", tk.END, iid=iid, values=vals, tags=tags)

    for start_i in range(120, len(prepared_rows), 160):
        app._pending_chunks.append((app.tree_files, prepared_rows[start_i : start_i + 160]))

    if app._pending_chunks:
        app.root.after(app._frame_ms, app._pump_chunks, token)

    if app.auto_fit_var.get():
        app.auto_fit_tree_columns(app.tree_folders, sample_rows=dir_tuples, flex_col="samples", animate=True)
        app.auto_fit_tree_columns(app.tree_files, sample_rows=file_tuples, flex_col="folder", animate=True)

    return f_dirs, f_files


def get_ordered_export_folders(app) -> list[dict]:
    ordered = []
    seen: set[int] = set()
    for iid in app.tree_folders.get_children(""):
        if iid.startswith("d_"):
            try:
                idx = int(iid[2:])
                if 0 <= idx < len(app.filtered_folders):
                    ordered.append(app.filtered_folders[idx])
                    seen.add(idx)
            except ValueError:
                pass
    if len(ordered) < len(app.filtered_folders):
        for idx, item in enumerate(app.filtered_folders):
            if idx not in seen:
                ordered.append(item)
    return ordered


def get_ordered_export_files(app) -> list[dict]:
    app._flush_pending_chunks()
    ordered = []
    seen: set[int] = set()
    for iid in app.tree_files.get_children(""):
        try:
            idx = int(iid)
            if 0 <= idx < len(app.filtered_files):
                ordered.append(app.filtered_files[idx])
                seen.add(idx)
        except ValueError:
            pass
    if len(ordered) < len(app.filtered_files):
        for idx, item in enumerate(app.filtered_files):
            if idx not in seen:
                ordered.append(item)
    return ordered
