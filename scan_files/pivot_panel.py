"""Left-side Category Pivot panel with DPI-aware aligned header strip and unclipped fixed-ratio columns."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

from .constants import format_bytes
from .ui_controls import RoundedButton, SegmentedControl
from .ui_theme import PALETTE

# Fixed proportional ratios across the 4 Pivot columns (sum = 1.0)
PIVOT_COL_LAYOUT: tuple[tuple[str, float, str], ...] = (
    ("#0", 0.44, "w"),
    ("count", 0.16, "center"),
    ("size", 0.22, "center"),
    ("pct", 0.18, "center"),
)


def get_panel_header_height(app) -> int:
    """Compute DPI-safe shared header strip height so Left & Right Treeview headers stay pixel-aligned."""
    return max(42, app.hdr_font.metrics("linespace") + 24)


class CategoryPivotPanel(ttk.Frame):
    """2-level Category Pivot with DPI-safe fixed-proportion columns and flush header alignment."""

    def __init__(self, master: tk.Misc, app, on_selection_changed: Callable[[], None]) -> None:
        super().__init__(master, style="Card.TFrame")
        self.app = app
        self._on_selection_changed = on_selection_changed
        self.selected_groups: set[str] = set()
        self.selected_exts: set[str] = set()
        self.issue_filter: str | None = None
        self._last_sig = (frozenset(), frozenset(), None)
        self._updating = False
        self._scope_dir_id: str | None = None
        self._last_tree_w = 0

        self._build_ui()

    def _build_ui(self) -> None:
        hdr_h = get_panel_header_height(self.app)
        self.header_strip = tk.Frame(self, bg=PALETTE["subtle_bg"], height=hdr_h)
        self.header_strip.pack(fill="x")
        self.header_strip.pack_propagate(False)

        hdr_in = tk.Frame(self.header_strip, bg=PALETTE["subtle_bg"])
        hdr_in.pack(fill="both", expand=True, padx=(10, 8))

        self.lbl_title = tk.Label(
            hdr_in,
            font=self.app.hdr_font,
            bg=PALETTE["subtle_bg"],
            fg=PALETTE["text"],
            anchor="w",
        )
        self.lbl_title.pack(side="left", padx=(0, 8))

        self.scope_var = tk.StringVar(master=self, value="global")
        self.scope_seg = SegmentedControl(
            hdr_in,
            variable=self.scope_var,
            options=[("global", "", None, None), ("dir", "", None, None)],
            command=self.refresh,
            font=self.app.cell_font,
            hdr_font=self.app.hdr_font,
            height=26,
            min_seg_w=44,
            seg_pad=14,
            frame_ms=self.app._frame_ms,
            parent_bg=PALETTE["subtle_bg"],
        )
        self.scope_seg.pack(side="left")

        self.btn_reset = RoundedButton(
            hdr_in,
            image=self.app.icons.get("reset", 14),
            command=self.reset_selection,
            variant="secondary",
            font=self.app.cell_font,
            height=26,
            radius=7,
            pad_x=7,
            frame_ms=self.app._frame_ms,
            parent_bg=PALETTE["subtle_bg"],
        )
        self.btn_reset.pack(side="right")

        tk.Frame(self, height=1, bg=PALETTE["divider"]).pack(fill="x")

        table = ttk.Frame(self, style="Card.TFrame")
        table.pack(fill="both", expand=True)

        self.tree = ttk.Treeview(
            table,
            columns=("count", "size", "pct"),
            show="tree headings",
            selectmode="extended",
        )

        self.tree.tag_configure("corrupt_row", background=PALETTE["danger_soft"], foreground=PALETTE["danger"])
        self.tree.tag_configure("compress_row", background=PALETTE["warn_soft"], foreground=PALETTE["warn"])
        self.tree.tag_configure("pivot_all", foreground=PALETTE["primary"])

        sb_y = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        sb_x = ttk.Scrollbar(table, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb_y.grid(row=0, column=1, sticky="ns")
        sb_x.grid(row=1, column=0, sticky="ew")
        table.rowconfigure(0, weight=1)
        table.columnconfigure(0, weight=1)

        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Double-1>", self._on_double_click)
        self.tree.bind("<Configure>", self._on_tree_configure)

        self.lbl_hint = tk.Label(
            self,
            font=self.app.cell_font,
            bg=PALETTE["card_bg"],
            fg=PALETTE["text_muted"],
            anchor="w",
            padx=10,
            pady=4,
        )
        self.lbl_hint.pack(fill="x")

    def _compute_col_mins(self) -> dict[str, int]:
        """Compute font-measured guaranteed-unclipped minimum column widths at current DPI."""
        tr = self.app.tr
        hf = self.app.hdr_font
        cf = self.app.cell_font
        pad = self.app.dp(24)
        icon_pad = self.app.dp(46)
        return {
            "#0": max(hf.measure(tr("pivot_col_type")) + pad + 10, cf.measure("代码与数据") + icon_pad),
            "count": max(hf.measure(tr("pivot_col_count")) + pad, cf.measure("99,999") + self.app.dp(14)),
            "size": max(hf.measure(tr("pivot_col_size")) + pad, cf.measure("999.9 MB") + self.app.dp(14)),
            "pct": max(hf.measure(tr("pivot_col_pct")) + pad, cf.measure("100.0%") + self.app.dp(14)),
        }

    def get_min_required_width(self) -> int:
        """Minimum left-pane pixel width needed to display all 4 Pivot headers with zero clipping."""
        return sum(self._compute_col_mins().values()) + self.app.dp(16)

    def apply_fixed_columns(self, avail_width: int | None = None) -> None:
        """Apply DPI-safe, unclipped, fixed-proportion widths and strict alignments across all 4 columns."""
        mins = self._compute_col_mins()
        min_total = sum(mins.values())
        if avail_width is None:
            avail_width = self.tree.winfo_width() - 2
        target_total = max(min_total, avail_width if avail_width > 120 else min_total)

        # Start with proportional widths clamped to guaranteed-unclipped minimums
        widths = {col: max(mins[col], round(target_total * ratio)) for col, ratio, _ in PIVOT_COL_LAYOUT}

        # Rebalance any rounding/clamping surplus so total matches target_total cleanly
        diff = sum(widths.values()) - target_total
        if diff > 0:
            for col, _, _ in PIVOT_COL_LAYOUT:
                if diff <= 0:
                    break
                slack = widths[col] - mins[col]
                if slack > 0:
                    take = min(slack, diff)
                    widths[col] -= take
                    diff -= take
        elif diff < 0:
            widths["#0"] += -diff

        for col_id, _, anchor in PIVOT_COL_LAYOUT:
            w = widths[col_id]
            self.tree.column(col_id, width=w, minwidth=mins[col_id], anchor=anchor, stretch=False)
            self.tree.heading(col_id, anchor="center")

    def _on_tree_configure(self, event) -> None:
        if event.widget is not self.tree or event.width < 120:
            return
        if abs(event.width - self._last_tree_w) < 2:
            return
        self._last_tree_w = event.width
        self.apply_fixed_columns(avail_width=event.width - 2)

    def _on_double_click(self, event) -> str | None:
        if self.tree.identify_region(event.x, event.y) == "separator":
            self.apply_fixed_columns()
            return "break"
        return None

    def apply_language(self) -> None:
        tr = self.app.tr
        self.lbl_title.configure(text=tr("pivot_title"))
        self.btn_reset.configure(text=tr("tree_btn_reset_pivot"))
        self.scope_seg.set_options([
            ("global", tr("pivot_scope_global"), None, None),
            ("dir", tr("pivot_scope_dir"), None, None),
        ])
        self.lbl_hint.configure(text=tr("pivot_hint"))
        self.tree.heading("#0", text=tr("pivot_col_type"), anchor="center")
        self.tree.heading("count", text=tr("pivot_col_count"), anchor="center")
        self.tree.heading("size", text=tr("pivot_col_size"), anchor="center")
        self.tree.heading("pct", text=tr("pivot_col_pct"), anchor="center")
        self.apply_fixed_columns()

    def set_scope_dir(self, dir_id: str | None) -> None:
        self._scope_dir_id = dir_id
        if self.scope_var.get() == "dir":
            self.refresh()

    def clear(self) -> None:
        self.selected_groups.clear()
        self.selected_exts.clear()
        self.issue_filter = None
        self._last_sig = (frozenset(), frozenset(), None)
        self._scope_dir_id = None
        self.tree.delete(*self.tree.get_children())

    def reset_selection(self) -> None:
        self.selected_groups.clear()
        self.selected_exts.clear()
        self.issue_filter = None
        self._last_sig = (frozenset(), frozenset(), None)
        self._updating = True
        try:
            if self.tree.exists("pv::all"):
                self.tree.selection_set("pv::all")
            else:
                self.tree.selection_remove(self.tree.selection())
        finally:
            self.after_idle(lambda: setattr(self, "_updating", False))
        self._on_selection_changed()

    def _insert_node(self, parent: str, iid: str, text: str, values: tuple, icon_name: str | None = None, **kw) -> None:
        img = self.app.icons.get(icon_name, 16) if icon_name else None
        if img is not None:
            self.tree.insert(parent, tk.END, iid=iid, text=f"  {text}", image=img, values=values, **kw)
        else:
            self.tree.insert(parent, tk.END, iid=iid, text=text, values=values, **kw)

    def refresh(self) -> None:
        idx = self.app.tree_index
        tr = self.app.tr
        self._updating = True
        try:
            opened = {iid for iid in self.tree.get_children("") if self.tree.item(iid, "open")}
            self.tree.delete(*self.tree.get_children())
            if not idx.nodes:
                return

            scope_id = self._scope_dir_id if self.scope_var.get() == "dir" else None
            summary = idx.get_pivot_summary(scope_node_id=scope_id)
            tot_f = summary.total_files
            tot_b = summary.total_bytes

            self._insert_node(
                "",
                "pv::all",
                tr("pivot_all_types"),
                (tot_f, format_bytes(tot_b), "100%"),
                icon_name="all_files",
                tags=("pivot_all",),
            )

            all_issues = summary.corrupt_count + summary.compressed_count
            if all_issues > 0:
                pct_all = f"{(all_issues / tot_f * 100.0):.1f}%" if tot_f > 0 else "0%"
                self._insert_node(
                    "",
                    "pv::issue::all_issues",
                    tr("pivot_issues_hdr"),
                    (all_issues, "-", pct_all),
                    icon_name="issues",
                    open=True,
                )
                if summary.corrupt_count > 0:
                    p_b = f"{(summary.corrupt_count / tot_f * 100.0):.1f}%" if tot_f > 0 else "0%"
                    self._insert_node(
                        "pv::issue::all_issues",
                        "pv::issue::corrupt",
                        tr("type_corrupt"),
                        (summary.corrupt_count, "-", p_b),
                        icon_name="corrupt",
                        tags=("corrupt_row",),
                    )
                if summary.compressed_count > 0:
                    p_c = f"{(summary.compressed_count / tot_f * 100.0):.1f}%" if tot_f > 0 else "0%"
                    self._insert_node(
                        "pv::issue::all_issues",
                        "pv::issue::compressed",
                        tr("type_compress"),
                        (summary.compressed_count, "-", p_c),
                        icon_name="compress",
                        tags=("compress_row",),
                    )

            for g in summary.groups:
                g_iid = f"pv::grp::{g.group}"
                pct = f"{(g.count / tot_f * 100.0):.1f}%" if tot_f > 0 else "0%"
                self._insert_node(
                    "",
                    g_iid,
                    tr(f"grp_{g.group}"),
                    (g.count, format_bytes(g.size_bytes), pct),
                    icon_name=f"grp_{g.group}",
                    open=(g_iid in opened),
                )
                for ex in g.exts:
                    e_lbl = ex.ext if ex.ext else tr("no_ext")
                    e_iid = f"pv::ext::{ex.ext}"
                    e_pct = f"{(ex.count / tot_f * 100.0):.1f}%" if tot_f > 0 else "0%"
                    self._insert_node(
                        g_iid,
                        e_iid,
                        e_lbl,
                        (ex.count, format_bytes(ex.size_bytes), e_pct),
                    )

            sel_iids: list[str] = []
            for g in self.selected_groups:
                if self.tree.exists(f"pv::grp::{g}"):
                    sel_iids.append(f"pv::grp::{g}")
            for e in self.selected_exts:
                if self.tree.exists(f"pv::ext::{e}"):
                    sel_iids.append(f"pv::ext::{e}")
            if self.issue_filter and self.tree.exists(f"pv::issue::{self.issue_filter}"):
                sel_iids.append(f"pv::issue::{self.issue_filter}")
            if sel_iids:
                self.tree.selection_set(sel_iids)
            elif self.tree.exists("pv::all"):
                self.tree.selection_set("pv::all")
            self._last_sig = (frozenset(self.selected_groups), frozenset(self.selected_exts), self.issue_filter)
        finally:
            self.after_idle(lambda: setattr(self, "_updating", False))

    def _on_select(self, _event=None) -> None:
        if self._updating or not self.app.tree_index.nodes:
            return
        sel = self.tree.selection()
        new_groups: set[str] = set()
        new_exts: set[str] = set()
        new_issue: str | None = None

        if sel and "pv::all" not in sel:
            for iid in sel:
                if iid.startswith("pv::grp::"):
                    new_groups.add(iid[9:])
                elif iid.startswith("pv::ext::"):
                    new_exts.add(iid[9:])
                elif iid.startswith("pv::issue::"):
                    new_issue = iid[11:]

        new_sig = (frozenset(new_groups), frozenset(new_exts), new_issue)
        if new_sig == self._last_sig:
            return
        self._last_sig = new_sig
        self.selected_groups = new_groups
        self.selected_exts = new_exts
        self.issue_filter = new_issue
        self._on_selection_changed()
