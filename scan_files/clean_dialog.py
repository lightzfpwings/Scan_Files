"""Modal dialog for reviewing and batch-deleting corrupted or compressed images."""

from __future__ import annotations

import os
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from .win_platform import move_to_recycle_bin


def open_clean_dialog(app, initial_scope: str = "all") -> None:
    """Open the flagged-image review & safe deletion modal dialog."""
    all_flagged = [f for f in app.all_files if f["is_corrupt"] or f["is_compressed"]]
    if not all_flagged:
        messagebox.showinfo(app.tr("msg_info_title"), app.tr("msg_no_issues"), parent=app.root)
        return

    dlg = tk.Toplevel(app.root)
    dlg_w, dlg_h = 1160, 620
    try:
        app.root.update_idletasks()
        rx, ry = app.root.winfo_rootx(), app.root.winfo_rooty()
        rw, rh = app.root.winfo_width(), app.root.winfo_height()
        px = max(20, rx + (rw - dlg_w) // 2)
        py = max(20, ry + (rh - dlg_h) // 2)
        dlg.geometry(f"{dlg_w}x{dlg_h}+{px}+{py}")
    except tk.TclError:
        dlg.geometry(f"{dlg_w}x{dlg_h}")
    dlg.minsize(900, 480)
    app._apply_window_icon(dlg)
    dlg.transient(app.root)
    dlg.grab_set()

    top_bar = ttk.Frame(dlg, padding=(10, 8))
    top_bar.pack(fill="x")

    ttk.Label(top_bar, text=app.tr("cln_scope_lbl")).pack(side="left")
    scope_var = tk.StringVar(master=dlg, value=initial_scope)

    scope_radios = []
    for val, t_key in [("all", "cln_scope_all"), ("corrupt", "cln_scope_corrupt"), ("compress", "cln_scope_compress")]:
        rb = ttk.Radiobutton(
            top_bar, text=app.tr(t_key), variable=scope_var, value=val, command=lambda: populate_dlg_rows()
        )
        rb.pack(side="left", padx=(6, 8))
        scope_radios.append(rb)

    ttk.Label(top_bar, text=f" |  {app.tr('cln_hint')}").pack(side="left", padx=(6, 0))

    table_frame = ttk.Frame(dlg, padding=(10, 0))
    table_frame.pack(fill="both", expand=True)

    cols = ("checked", "issue_type", "name", "res", "base_res", "size_kb", "status", "full_path")
    tree = ttk.Treeview(table_frame, columns=cols, show="headings", selectmode="extended")
    dlg_headers = [
        ("checked", "cln_col_chk", 60, False, "text"),
        ("issue_type", "cln_col_type", 105, False, "text"),
        ("name", "cln_col_name", 170, False, "text"),
        ("res", "cln_col_res", 95, False, "res"),
        ("base_res", "cln_col_base", 95, False, "res"),
        ("size_kb", "cln_col_size", 85, True, "num"),
        ("status", "cln_col_status", 260, False, "text"),
        ("full_path", "cln_col_path", 260, False, "text"),
    ]
    num_cols_dlg = {c_id for c_id, _, _, is_num, _ in dlg_headers if is_num}
    dlg_header_labels = {c_id: app.tr(t_key) for c_id, t_key, *_ in dlg_headers}
    for c_id, _t_key, w, _, s_mode in dlg_headers:
        tree.heading(
            c_id,
            text=dlg_header_labels[c_id],
            command=lambda c=c_id, m=s_mode: app.sort_treeview(tree, c, m, header_labels=dlg_header_labels),
        )
        tree.column(c_id, width=w, stretch=False)

    ttk.Button(
        top_bar,
        text=app.tr("autofit_btn"),
        width=16,
        command=lambda: app.auto_fit_tree_columns(tree, flex_col="full_path", animate=True),
    ).pack(side="right")

    sb_y = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
    sb_x = ttk.Scrollbar(table_frame, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)
    tree.grid(row=0, column=0, sticky="nsew")
    sb_y.grid(row=0, column=1, sticky="ns")
    sb_x.grid(row=1, column=0, sticky="ew")
    table_frame.rowconfigure(0, weight=1)
    table_frame.columnconfigure(0, weight=1)

    app._bind_excel_tree_behaviors(tree, flex_col="full_path")
    app.register_tree(tree, num_cols=num_cols_dlg, compact_cols={"checked", "res", "base_res"}, flex_col="full_path")

    checked_by_path: dict[str, bool] = {f["full_path"]: bool(f["is_corrupt"]) for f in all_flagged}
    visible_items: list[dict] = []
    count_var = tk.StringVar(master=dlg)
    is_deleting = False
    is_closing_dlg = False

    def update_sel_label():
        sel_n = sum(1 for item in visible_items if checked_by_path.get(item["full_path"], False))
        count_var.set(app.tr("cln_sel_count", sel=sel_n, total=len(visible_items)))
        dlg.title(app.tr("cln_title", n=len(visible_items)))

    def populate_dlg_rows():
        if is_deleting:
            return
        sc = scope_var.get()
        visible_items.clear()
        for f in all_flagged:
            if sc == "corrupt" and not f["is_corrupt"]:
                continue
            if sc == "compress" and not f["is_compressed"]:
                continue
            visible_items.append(f)

        app._clear_tree_hover_state(tree)
        for c_id, base_text in dlg_header_labels.items():
            tree.heading(c_id, text=base_text)
        for k in list(app._sort_state.keys()):
            if k[0] == str(tree):
                del app._sort_state[k]

        tree.delete(*tree.get_children())
        dlg_tuples = []
        for idx, item in enumerate(visible_items):
            iid = str(idx)
            is_chk = checked_by_path.get(item["full_path"], False)
            t_label = app.tr("type_corrupt") if item["is_corrupt"] else app.tr("type_compress")
            r_tag = ("corrupt_row",) if item["is_corrupt"] else ("compress_row",)
            vals = (
                "☑" if is_chk else "☐",
                t_label,
                item["name"],
                item["res_str"],
                item["base_res_str"],
                item["size_kb"],
                item["status"],
                item["full_path"],
            )
            dlg_tuples.append(vals)
            tree.insert("", tk.END, iid=iid, values=vals, tags=r_tag)

        update_sel_label()
        dlg.after(30, lambda: app.auto_fit_tree_columns(tree, sample_rows=dlg_tuples, flex_col="full_path", animate=True))

    def on_tree_click(event):
        if is_deleting or tree.identify_region(event.x, event.y) != "cell":
            return
        col_id = tree.identify_column(event.x)
        row_id = tree.identify_row(event.y)
        if row_id and col_id == "#1":
            fp = visible_items[int(row_id)]["full_path"]
            checked_by_path[fp] = not checked_by_path.get(fp, False)
            tree.set(row_id, "checked", "☑" if checked_by_path[fp] else "☐")
            update_sel_label()

    def on_row_locate(event):
        if is_deleting or tree.identify_region(event.x, event.y) not in ("cell", "tree"):
            return
        col_id = tree.identify_column(event.x)
        row_id = tree.identify_row(event.y)
        if row_id and col_id != "#1":
            app._open_in_explorer(visible_items[int(row_id)]["full_path"], parent=dlg)

    tree.bind("<Button-1>", on_tree_click)
    tree.bind("<Double-1>", on_row_locate, add="+")

    def close_dlg_smooth():
        nonlocal is_closing_dlg
        if is_deleting or is_closing_dlg:
            return
        is_closing_dlg = True
        app._clear_tree_hover_state(tree)
        app._fade_window(dlg, 1.0, 0.0, duration_ms=160, on_done=dlg.destroy)

    dlg.protocol("WM_DELETE_WINDOW", close_dlg_smooth)

    def set_visible_checks(mode: str):
        if is_deleting:
            return
        for idx, item in enumerate(visible_items):
            fp = item["full_path"]
            if mode == "all":
                val = True
            elif mode == "none":
                val = False
            elif mode == "corrupt_only":
                val = bool(item["is_corrupt"])
            else:
                val = not checked_by_path.get(fp, False)
            checked_by_path[fp] = val
            tree.set(str(idx), "checked", "☑" if val else "☐")
        update_sel_label()

    ctrl_frame = ttk.Frame(dlg, padding=10)
    ctrl_frame.pack(fill="x")

    dlg_action_widgets = list(scope_radios)
    b_all = ttk.Button(ctrl_frame, text=app.tr("cln_sel_all"), width=11, command=lambda: set_visible_checks("all"))
    b_all.pack(side="left", padx=(0, 4))
    b_bad = ttk.Button(
        ctrl_frame, text=app.tr("cln_sel_corrupt"), width=12, command=lambda: set_visible_checks("corrupt_only")
    )
    b_bad.pack(side="left", padx=(0, 4))
    b_none = ttk.Button(ctrl_frame, text=app.tr("cln_sel_none"), width=11, command=lambda: set_visible_checks("none"))
    b_none.pack(side="left", padx=(0, 4))
    b_inv = ttk.Button(ctrl_frame, text=app.tr("cln_sel_inv"), width=9, command=lambda: set_visible_checks("inv"))
    b_inv.pack(side="left", padx=(0, 14))
    dlg_action_widgets.extend([b_all, b_bad, b_none, b_inv])
    ttk.Label(ctrl_frame, textvariable=count_var).pack(side="left")

    del_mode_var = tk.StringVar(master=dlg, value="recycle")
    mode_frame = ttk.Frame(dlg, padding=(10, 0, 10, 12))
    mode_frame.pack(fill="x")

    ttk.Label(mode_frame, text=app.tr("cln_del_mode")).pack(side="left")
    rb_rec = ttk.Radiobutton(mode_frame, text=app.tr("cln_mode_rec"), variable=del_mode_var, value="recycle")
    rb_rec.pack(side="left", padx=(8, 16))
    rb_perm = ttk.Radiobutton(mode_frame, text=app.tr("cln_mode_perm"), variable=del_mode_var, value="permanent")
    rb_perm.pack(side="left")
    dlg_action_widgets.extend([rb_rec, rb_perm])

    def _set_dlg_busy(busy: bool):
        st = "disabled" if busy else "normal"
        for w in dlg_action_widgets:
            try:
                w.configure(state=st)
            except tk.TclError:
                pass

    def _on_delete_done(deleted_paths: set[str], failed_msgs: list[str]):
        nonlocal is_deleting
        is_deleting = False
        if not dlg.winfo_exists():
            return
        _set_dlg_busy(False)

        if deleted_paths:
            app.on_files_deleted(deleted_paths)

        summary = app.tr("cln_res_summary", n=len(deleted_paths))
        if failed_msgs:
            preview_err = "\n".join(failed_msgs[:5])
            if len(failed_msgs) > 5:
                preview_err += "\n" + app.tr("cln_res_fail_more", n=len(failed_msgs))
            messagebox.showwarning(
                app.tr("cln_res_part_title"),
                f"{summary}\n\n{app.tr('cln_res_fail_hdr')}\n{preview_err}",
                parent=dlg,
            )
        else:
            messagebox.showinfo(app.tr("cln_res_ok_title"), summary, parent=dlg)

        close_dlg_smooth()

    def execute_delete():
        nonlocal is_deleting
        if is_deleting:
            return
        targets = [item for item in visible_items if checked_by_path.get(item["full_path"], False)]
        if not targets:
            messagebox.showwarning(app.tr("msg_warn_title"), app.tr("cln_warn_no_sel"), parent=dlg)
            return

        mode = del_mode_var.get()
        mode_desc = app.tr("cln_mode_desc_rec") if mode == "recycle" else app.tr("cln_mode_desc_perm")
        if not messagebox.askyesno(
            app.tr("cln_ask_title"),
            app.tr("cln_ask_body", n=len(targets), mode=mode_desc),
            parent=dlg,
        ):
            return

        is_deleting = True
        _set_dlg_busy(True)
        total_t = len(targets)
        cur_lang = app.lang
        target_pairs = [(item["name"], item["full_path"]) for item in targets]
        count_var.set(app.tr("cln_deleting", cur=0, total=total_t))

        def _delete_worker():
            deleted_paths: set[str] = set()
            failed_msgs: list[str] = []
            try:
                for idx, (fname, fpath) in enumerate(target_pairs, 1):
                    if mode == "recycle":
                        ok, msg = move_to_recycle_bin(fpath, lang=cur_lang)
                        if ok:
                            deleted_paths.add(fpath)
                        else:
                            failed_msgs.append(f"{fname}: {msg}")
                    else:
                        try:
                            os.remove(fpath)
                            deleted_paths.add(fpath)
                        except OSError as exc:
                            failed_msgs.append(f"{fname}: {exc}")
                    if idx % 5 == 0 or idx == total_t:
                        if not app._closing:
                            try:
                                app.root.after(
                                    0,
                                    lambda c=idx, t=total_t: count_var.set(app.tr("cln_deleting", cur=c, total=t)),
                                )
                            except tk.TclError:
                                pass
            finally:
                if not app._closing:
                    try:
                        app.root.after(0, _on_delete_done, deleted_paths, failed_msgs)
                    except tk.TclError:
                        pass

        threading.Thread(target=_delete_worker, daemon=True).start()

    btn_cancel = ttk.Button(mode_frame, text=app.tr("cln_cancel"), width=10, command=close_dlg_smooth)
    btn_cancel.pack(side="right")
    btn_confirm = tk.Button(
        mode_frame,
        text=app.tr("cln_confirm_btn"),
        bg="#DC2626",
        fg="white",
        activebackground="#B91C1C",
        activeforeground="white",
        relief="flat",
        padx=14,
        pady=4,
        command=execute_delete,
    )
    btn_confirm.pack(side="right", padx=(0, 8))
    app._bind_smooth_button_hover(btn_confirm, "#DC2626", "#B91C1C")
    dlg_action_widgets.extend([btn_cancel, btn_confirm])

    populate_dlg_rows()
    app._fade_window(dlg, 0.0, 1.0, duration_ms=250)
