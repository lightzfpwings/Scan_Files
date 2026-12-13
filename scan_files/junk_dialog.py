"""Review dialog for junk-analysis results: filter, tick, save report, and move to the Recycle Bin."""

from __future__ import annotations

from datetime import datetime
import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .constants import format_bytes
from .junk_rules import JUNK_CATEGORIES, RISK_SAFE, load_rules
from .junk_scan import JunkReport, clean_targets, keep_paths_of
from .win_platform import move_to_recycle_bin


def _reason_text(app, it) -> str:
    return app.tr(f"jk_reason_{it.reason}", group=it.group if it.group is not None else "")


def open_junk_dialog(app, report: JunkReport) -> None:
    items = report.items
    if not items:
        messagebox.showinfo(app.tr("msg_info_title"), app.tr("jk_none"), parent=app.root)
        return

    dlg = tk.Toplevel(app.root)
    dlg_w, dlg_h = 1240, 660
    try:
        app.root.update_idletasks()
        rx, ry = app.root.winfo_rootx(), app.root.winfo_rooty()
        rw, rh = app.root.winfo_width(), app.root.winfo_height()
        dlg.geometry(f"{dlg_w}x{dlg_h}+{max(20, rx + (rw - dlg_w) // 2)}+{max(20, ry + (rh - dlg_h) // 2)}")
    except tk.TclError:
        dlg.geometry(f"{dlg_w}x{dlg_h}")
    dlg.minsize(920, 480)
    app._apply_window_icon(dlg)
    dlg.transient(app.root)
    dlg.grab_set()

    # ---- top bar: risk scope + category filter ----
    top_bar = ttk.Frame(dlg, padding=(10, 8))
    top_bar.pack(fill="x")
    ttk.Label(top_bar, text=app.tr("jk_scope_lbl")).pack(side="left")
    scope_var = tk.StringVar(master=dlg, value="all")
    action_widgets: list = []
    for val, key in (("all", "jk_scope_all"), ("safe", "jk_scope_safe"), ("review", "jk_scope_review")):
        rb = ttk.Radiobutton(top_bar, text=app.tr(key), variable=scope_var, value=val, command=lambda: populate())
        rb.pack(side="left", padx=(6, 8))
        action_widgets.append(rb)

    present_cats = [c for c in JUNK_CATEGORIES if any(it.category == c for it in items)]
    cat_labels = [app.tr("jk_cat_filter_all")] + [app.tr(f"jk_cat_{c}") for c in present_cats]
    cat_combo = ttk.Combobox(top_bar, values=cat_labels, state="readonly", width=18)
    cat_combo.current(0)
    cat_combo.pack(side="left", padx=(8, 8))
    cat_combo.bind("<<ComboboxSelected>>", lambda *_: populate())
    action_widgets.append(cat_combo)
    ttk.Label(top_bar, text=f" |  {app.tr('jk_hint')}").pack(side="left", padx=(6, 0))

    # ---- table ----
    table_frame = ttk.Frame(dlg, padding=(10, 0))
    table_frame.pack(fill="both", expand=True)
    cols = ("checked", "category", "risk", "name", "size_mb", "mtime", "reason", "full_path")
    tree = ttk.Treeview(table_frame, columns=cols, show="headings", selectmode="extended")
    headers = [
        ("checked", "jk_col_chk", 56, "text"),
        ("category", "jk_col_cat", 110, "text"),
        ("risk", "jk_col_risk", 70, "text"),
        ("name", "jk_col_name", 180, "text"),
        ("size_mb", "jk_col_size", 90, "num"),
        ("mtime", "jk_col_mtime", 120, "text"),
        ("reason", "jk_col_reason", 260, "text"),
        ("full_path", "jk_col_path", 320, "text"),
    ]
    header_labels = {c: app.tr(k) for c, k, *_ in headers}
    for c_id, _k, w, mode in headers:
        tree.heading(c_id, text=header_labels[c_id],
                     command=lambda c=c_id, m=mode: app.sort_treeview(tree, c, m, header_labels=header_labels))
        tree.column(c_id, width=w, stretch=False)
    sb_y = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
    sb_x = ttk.Scrollbar(table_frame, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)
    tree.grid(row=0, column=0, sticky="nsew")
    sb_y.grid(row=0, column=1, sticky="ns")
    sb_x.grid(row=1, column=0, sticky="ew")
    table_frame.rowconfigure(0, weight=1)
    table_frame.columnconfigure(0, weight=1)
    app._bind_excel_tree_behaviors(tree, flex_col="full_path")
    app.register_tree(tree, num_cols={"size_mb"}, compact_cols={"checked", "risk", "size_mb"}, flex_col="full_path")
    tree.tag_configure("keep_row", foreground="#64748B")

    checked: dict[int, bool] = {i: bool(it.selected and not it.keep) for i, it in enumerate(items)}
    visible: list[int] = []
    count_var = tk.StringVar(master=dlg)
    state = {"busy": False, "closing": False}

    def update_label() -> None:
        sel = [i for i in visible if checked.get(i)]
        size = sum(items[i].size for i in sel)
        count_var.set(app.tr("jk_sel_count", sel=len(sel), total=len(visible), size=format_bytes(size)))
        total_size = sum(it.size for it in items if not it.keep)
        dlg.title(app.tr("jk_title", n=len(items), size=format_bytes(total_size)))

    def populate() -> None:
        if state["busy"]:
            return
        scope = scope_var.get()
        ci = cat_combo.current()
        cat = present_cats[ci - 1] if ci > 0 else None
        visible.clear()
        for i, it in enumerate(items):
            if scope == "safe" and it.risk != RISK_SAFE:
                continue
            if scope == "review" and it.risk == RISK_SAFE:
                continue
            if cat and it.category != cat:
                continue
            visible.append(i)
        app._clear_tree_hover_state(tree)
        for c_id, base in header_labels.items():
            tree.heading(c_id, text=base)
        for k in list(app._sort_state.keys()):
            if k[0] == str(tree):
                del app._sort_state[k]
        tree.delete(*tree.get_children())
        rows = []
        for i in visible:
            it = items[i]
            vals = (
                "—" if it.keep else ("☑" if checked[i] else "☐"),
                app.tr(f"jk_cat_{it.category}"),
                app.tr(f"jk_risk_{it.risk}"),
                os.path.basename(it.path.rstrip("\\/")) + (os.sep if it.kind == "dir" else ""),
                round(it.size / (1024 * 1024), 2),
                datetime.fromtimestamp(it.mtime).strftime("%Y-%m-%d %H:%M") if it.mtime else "-",
                _reason_text(app, it),
                it.path,
            )
            rows.append(vals)
            tree.insert("", tk.END, iid=str(i), values=vals, tags=("keep_row",) if it.keep else ())
        update_label()
        dlg.after(30, lambda: app.auto_fit_tree_columns(tree, sample_rows=rows[:400], flex_col="full_path", animate=True))

    def on_click(event) -> None:
        if state["busy"] or tree.identify_region(event.x, event.y) != "cell":
            return
        row = tree.identify_row(event.y)
        if row and tree.identify_column(event.x) == "#1":
            i = int(row)
            if items[i].keep:
                return
            checked[i] = not checked[i]
            tree.set(row, "checked", "☑" if checked[i] else "☐")
            update_label()

    def on_double(event) -> None:
        if state["busy"] or tree.identify_region(event.x, event.y) not in ("cell", "tree"):
            return
        row = tree.identify_row(event.y)
        if row and tree.identify_column(event.x) != "#1":
            app._open_in_explorer(items[int(row)].path, parent=dlg)

    tree.bind("<Button-1>", on_click)
    tree.bind("<Double-1>", on_double, add="+")

    def set_checks(mode: str) -> None:
        if state["busy"]:
            return
        for i in visible:
            if items[i].keep:
                continue
            if mode == "all":
                checked[i] = True
            elif mode == "none":
                checked[i] = False
            elif mode == "safe":
                checked[i] = items[i].risk == RISK_SAFE
            else:
                checked[i] = not checked[i]
            tree.set(str(i), "checked", "☑" if checked[i] else "☐")
        update_label()

    def close() -> None:
        if state["busy"] or state["closing"]:
            return
        state["closing"] = True
        app._clear_tree_hover_state(tree)
        app._fade_window(dlg, 1.0, 0.0, duration_ms=160, on_done=dlg.destroy)

    dlg.protocol("WM_DELETE_WINDOW", close)

    # ---- selection controls ----
    ctrl = ttk.Frame(dlg, padding=10)
    ctrl.pack(fill="x")
    for key, mode, w in (("jk_sel_all", "all", 10), ("jk_sel_safe", "safe", 12), ("jk_sel_none", "none", 10),
                         ("jk_sel_inv", "inv", 8)):
        b = ttk.Button(ctrl, text=app.tr(key), width=w, command=lambda m=mode: set_checks(m))
        b.pack(side="left", padx=(0, 4))
        action_widgets.append(b)
    ttk.Label(ctrl, textvariable=count_var).pack(side="left", padx=(10, 0))

    def save_report() -> None:
        path = filedialog.asksaveasfilename(
            parent=dlg, defaultextension=".json", filetypes=[("JSON", "*.json")],
            initialfile=f"junk_report_{datetime.now():%Y%m%d_%H%M%S}.json",
        )
        if path:
            for i, it in enumerate(items):
                it.selected = bool(checked.get(i)) and not it.keep
            try:
                report.save(path)
            except OSError as exc:
                messagebox.showerror(app.tr("msg_err_title"), str(exc), parent=dlg)

    bottom = ttk.Frame(dlg, padding=(10, 0, 10, 12))
    bottom.pack(fill="x")
    b_save = ttk.Button(bottom, text=app.tr("jk_save_report"), command=save_report)
    b_save.pack(side="left")
    action_widgets.append(b_save)

    def set_busy(busy: bool) -> None:
        st = "disabled" if busy else "normal"
        for w in action_widgets:
            try:
                w.configure(state=("readonly" if (w is cat_combo and not busy) else st))
            except tk.TclError:
                pass

    def on_done(results) -> None:
        state["busy"] = False
        if not dlg.winfo_exists():
            return
        set_busy(False)
        ok = [r for r in results if r.ok]
        if ok:
            app.on_paths_recycled({r.path for r in ok})
        summary = app.tr("jk_res_summary", n=len(ok), size=format_bytes(sum(r.size for r in ok)))
        failed = [r for r in results if not r.ok]
        if failed:
            lines = []
            for r in failed[:6]:
                key = f"jk_refuse_{r.message}"
                msg = app.tr(key) if key != app.tr(key) else r.message
                lines.append(f"{os.path.basename(r.path)}: {msg}")
            if len(failed) > 6:
                lines.append(app.tr("cln_res_fail_more", n=len(failed)))
            messagebox.showwarning(app.tr("cln_res_part_title"),
                                   f"{summary}\n\n{app.tr('cln_res_fail_hdr')}\n" + "\n".join(lines), parent=dlg)
        else:
            messagebox.showinfo(app.tr("cln_res_ok_title"), summary, parent=dlg)
        close()

    def execute() -> None:
        if state["busy"]:
            return
        targets = [items[i] for i in visible if checked.get(i) and not items[i].keep]
        if not targets:
            messagebox.showwarning(app.tr("msg_warn_title"), app.tr("cln_warn_no_sel"), parent=dlg)
            return
        size = format_bytes(sum(t.size for t in targets))
        if not messagebox.askyesno(app.tr("cln_ask_title"), app.tr("jk_ask_body", n=len(targets), size=size), parent=dlg):
            return
        try:
            rules, _ = load_rules()
        except ValueError as exc:
            messagebox.showerror(app.tr("msg_err_title"), str(exc), parent=dlg)
            return
        state["busy"] = True
        set_busy(True)
        lang = app.lang
        target_dicts = [t.to_dict() for t in targets]
        roots = list(report.roots)
        keep_paths = keep_paths_of(items)

        def on_item(i: int, n: int, _res) -> None:
            if (i % 10 == 0 or i == n) and not app._closing:
                try:
                    app.root.after(0, lambda c=i, t=n: count_var.set(app.tr("cln_deleting", cur=c, total=t)))
                except tk.TclError:
                    pass

        def worker() -> None:
            results = []
            try:
                results = clean_targets(target_dicts, roots=roots, rules=rules,
                                        recycle=lambda p: move_to_recycle_bin(p, lang=lang), on_item=on_item,
                                        keep_paths=keep_paths)
            finally:
                if not app._closing:
                    try:
                        app.root.after(0, on_done, results)
                    except tk.TclError:
                        pass

        threading.Thread(target=worker, daemon=True).start()

    b_cancel = ttk.Button(bottom, text=app.tr("cln_cancel"), width=10, command=close)
    b_cancel.pack(side="right")
    b_go = tk.Button(bottom, text=app.tr("jk_confirm_btn"), bg="#DC2626", fg="white", activebackground="#B91C1C",
                     activeforeground="white", relief="flat", padx=14, pady=4, command=execute)
    b_go.pack(side="right", padx=(0, 8))
    app._bind_smooth_button_hover(b_go, "#DC2626", "#B91C1C")
    action_widgets.extend([b_cancel, b_go])

    populate()
    app._fade_window(dlg, 0.0, 1.0, duration_ms=250)
