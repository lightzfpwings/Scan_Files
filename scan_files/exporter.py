"""Unified exporter for Logical Folder Tree (.txt/.md/.csv), Folder Summary (.csv), and File Details (.csv)."""

from __future__ import annotations

import csv
import os
from datetime import datetime
from tkinter import filedialog, messagebox

from .table_views import get_ordered_export_files, get_ordered_export_folders
from .tree_serializer import build_tree_export_rows, render_tree_text


def export_logical_tree(app, start_node_id: str | None = None) -> None:
    """Export the current logical tree (full, pruned, or specific subtree) as .txt, .md, or .csv."""
    tree_idx = app.tree_index
    if not tree_idx.nodes:
        messagebox.showinfo(app.tr("msg_info_title"), app.tr("msg_no_export_tree"), parent=app.root)
        return

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    save_path = filedialog.asksaveasfilename(
        parent=app.root,
        title=app.tr("export_tree_title"),
        defaultextension=".txt",
        initialfile=f"{app.tr('tree_csv_prefix')}{timestamp}.txt",
        filetypes=[
            (app.tr("export_tree_txt"), "*.txt"),
            (app.tr("export_tree_md"), "*.md"),
            (app.tr("export_tree_csv"), "*.csv"),
        ],
    )
    if not save_path:
        return

    pruned = app.tree_panel.current_pruned
    folders_only = app.tree_panel.folders_only_var.get()
    ext = os.path.splitext(save_path)[1].lower()

    try:
        if ext == ".csv":
            rows = build_tree_export_rows(
                tree_idx,
                tr=app.tr,
                pruned=pruned,
                start_node_id=start_node_id,
                folders_only=folders_only,
            )
            with open(save_path, "w", newline="", encoding="utf-8-sig") as fp:
                writer = csv.writer(fp)
                writer.writerow([
                    app.tr("col_te_depth"),
                    app.tr("col_te_kind"),
                    app.tr("col_te_name"),
                    app.tr("col_te_rel"),
                    app.tr("col_te_full"),
                    app.tr("col_te_files"),
                    app.tr("col_te_direct"),
                    app.tr("col_te_matched"),
                    app.tr("col_te_size"),
                    app.tr("col_te_bytes"),
                    app.tr("col_te_dist"),
                    app.tr("col_te_issues"),
                ])
                writer.writerows(rows)
        else:
            body = render_tree_text(
                tree_idx,
                pruned=pruned,
                start_node_id=start_node_id,
                folders_only=folders_only,
            )
            with open(save_path, "w", encoding="utf-8") as fp:
                if ext == ".md":
                    fp.write(f"# {app.tr('export_tree_title')}\n\n```text\n{body}\n```\n")
                else:
                    fp.write(body + "\n")
    except OSError as exc:
        messagebox.showerror(app.tr("msg_err_title"), app.tr("msg_export_fail", err=exc), parent=app.root)
        return

    messagebox.showinfo(app.tr("msg_export_ok_title"), app.tr("msg_export_ok", path=save_path), parent=app.root)


def export_active_tab(app) -> None:
    """Export data corresponding to the currently active Notebook tab."""
    tab_idx = app.notebook.index(app.notebook.select())
    if tab_idx == 0:
        export_logical_tree(app)
        return

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if tab_idx == 1:
        if not app.filtered_folders:
            messagebox.showinfo(app.tr("msg_info_title"), app.tr("msg_no_export_dir"), parent=app.root)
            return
        save_path = filedialog.asksaveasfilename(
            parent=app.root,
            defaultextension=".csv",
            initialfile=f"{app.tr('csv_dir_prefix')}{timestamp}.csv",
            filetypes=[(app.tr("csv_filetype"), "*.csv")],
        )
        if not save_path:
            return
        try:
            rows_to_export = get_ordered_export_folders(app)
            with open(save_path, "w", newline="", encoding="utf-8-sig") as fp:
                writer = csv.writer(fp)
                writer.writerow([
                    app.tr("col_f_folder"),
                    app.tr("col_f_total"),
                    app.tr("col_f_img"),
                    app.tr("col_f_corrupt"),
                    app.tr("col_f_compressed"),
                    app.tr("col_f_base_res"),
                    app.tr("col_f_excel"),
                    app.tr("col_f_custom"),
                    app.tr("col_f_samples"),
                ])
                for d in rows_to_export:
                    writer.writerow([
                        d["folder"],
                        d["total"],
                        d["img"],
                        d["corrupt"],
                        d["compressed"],
                        d["base_res"],
                        d["excel"],
                        d["custom"],
                        d["samples"],
                    ])
        except OSError as exc:
            messagebox.showerror(app.tr("msg_err_title"), app.tr("msg_export_fail", err=exc), parent=app.root)
            return
    else:
        if not app.filtered_files:
            messagebox.showinfo(app.tr("msg_info_title"), app.tr("msg_no_export_file"), parent=app.root)
            return
        save_path = filedialog.asksaveasfilename(
            parent=app.root,
            defaultextension=".csv",
            initialfile=f"{app.tr('csv_file_prefix')}{timestamp}.csv",
            filetypes=[(app.tr("csv_filetype"), "*.csv")],
        )
        if not save_path:
            return
        try:
            rows_to_export = get_ordered_export_files(app)
            with open(save_path, "w", newline="", encoding="utf-8-sig") as fp:
                writer = csv.writer(fp)
                writer.writerow([
                    app.tr("col_d_name"),
                    app.tr("col_d_category"),
                    app.tr("col_d_res"),
                    app.tr("col_d_base_res"),
                    app.tr("col_d_meta"),
                    app.tr("col_d_size_kb"),
                    app.tr("col_d_mtime"),
                    app.tr("col_d_status"),
                    app.tr("col_d_folder"),
                    app.tr("col_d_full_path"),
                ])
                for f in rows_to_export:
                    writer.writerow([
                        f["name"],
                        f["category_label"],
                        f["res_str"],
                        f["base_res_str"],
                        f["meta_str"],
                        f["size_kb"],
                        f["mtime"],
                        f["status"],
                        f["folder"],
                        f["full_path"],
                    ])
        except OSError as exc:
            messagebox.showerror(app.tr("msg_err_title"), app.tr("msg_export_fail", err=exc), parent=app.root)
            return

    messagebox.showinfo(app.tr("msg_export_ok_title"), app.tr("msg_export_ok", path=save_path), parent=app.root)
