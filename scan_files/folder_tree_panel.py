"""Logical Folder Tree panel (Tab 0) with unified 16px duotone icons, rounded controls, and soft hero state."""

from __future__ import annotations

import time
import tkinter as tk
from tkinter import ttk

from .constants import (
    AUTO_EXPAND_MAX_DIRS,
    AUTO_EXPAND_MAX_MATCHES,
    MAX_TREE_DIRECT_FILES_INLINE,
    TREE_SORT_KEYS,
    format_bytes,
    format_share_bar,
)
from .exporter import export_logical_tree
from .folder_tree_index import DirNode, PrunedResult, norm_dir_key
from .pivot_panel import CategoryPivotPanel, get_panel_header_height
from .tree_serializer import render_tree_text
from .ui_controls import RoundedButton, RoundedCheckbox, RoundedDropdown
from .ui_theme import PALETTE
from .ui_widgets import ease_out_quint


class FolderTreePanel(ttk.Frame):
    """Split-pane Logical Folder Tree: Left CategoryPivotPanel + Right Lazy/Prunable Tree."""

    def __init__(self, master: tk.Misc, app) -> None:
        super().__init__(master, style="Card.TFrame")
        self.app = app
        self.current_pruned: PrunedResult | None = None
        self._loaded_dirs: set[str] = set()
        self._lazy_dir_ids: set[str] = set()
        self._last_paned_w = 0
        self._last_tree_w = 0
        self._tree_fit_job: str | None = None
        self._sash_anim_job: str | None = None

        self._build_panel()

    def _build_panel(self) -> None:
        self.paned = ttk.PanedWindow(self, orient="horizontal")
        self.paned.pack(fill="both", expand=True)
        self.paned.bind("<Configure>", self._on_paned_configure)
        self.paned.bind("<Double-1>", self._on_paned_double_click)

        self.pivot_panel = CategoryPivotPanel(self.paned, self.app, on_selection_changed=self.refresh_tree)
        self.paned.add(self.pivot_panel, weight=1)

        self.tree_frame = ttk.Frame(self.paned, style="Card.TFrame")
        self.paned.add(self.tree_frame, weight=3)

        # Shared DPI-aware top strip height matching CategoryPivotPanel pixel-for-pixel
        hdr_h = get_panel_header_height(self.app)
        self.header_strip = tk.Frame(self.tree_frame, bg=PALETTE["subtle_bg"], height=hdr_h)
        self.header_strip.pack(fill="x")
        self.header_strip.pack_propagate(False)

        self.header_inner = tk.Frame(self.header_strip, bg=PALETTE["subtle_bg"])
        self.header_inner.pack(fill="both", expand=True, padx=12)

        self.info_var = tk.StringVar(master=self, value="")
        self.info_lbl = tk.Label(
            self.header_inner,
            textvariable=self.info_var,
            font=self.app.cell_font,
            bg=PALETTE["subtle_bg"],
            fg=PALETTE["text_sub"],
            anchor="w",
        )
        self.info_lbl.pack(side="left", fill="x", expand=True)

        self.btn_clear_prune = RoundedButton(
            self.header_inner,
            command=self._clear_all_pruning,
            variant="active_subtle",
            font=self.app.cell_font,
            height=self.app.dp(26),
            radius=self.app.dp(8),
            pad_x=self.app.dp(9),
            dpi_scale=self.app.dpi_scale,
            frame_ms=self.app._frame_ms,
            parent_bg=PALETTE["primary_soft"],
        )

        self.ctrl_r = tk.Frame(self.header_inner, bg=PALETTE["subtle_bg"])
        self.ctrl_r.pack(side="right")

        dp = self.app.dp
        strip_ctrl_h = max(dp(28), self.app.cell_font.metrics("linespace") + dp(10))
        if strip_ctrl_h % 2 != 0:
            strip_ctrl_h += 1
        strip_r = dp(8)

        self.folders_only_var = tk.BooleanVar(master=self, value=False)
        self.chk_folders_only = RoundedCheckbox(
            self.ctrl_r,
            variable=self.folders_only_var,
            command=self.refresh_tree,
            font=self.app.cell_font,
            height=strip_ctrl_h,
            pad_x=dp(8),
            dpi_scale=self.app.dpi_scale,
            fixed_height=True,
            frame_ms=self.app._frame_ms,
            parent_bg=PALETTE["subtle_bg"],
        )
        self.chk_folders_only.pack(side="left", padx=(0, dp(8)))

        self.level_menu = tk.Menu(self, tearoff=0, font=self.app.cell_font)
        self.btn_levels = RoundedButton(
            self.ctrl_r,
            image=self.app.icons.get("layers", 15),
            command=self._popup_level_menu,
            variant="secondary",
            font=self.app.cell_font,
            height=strip_ctrl_h,
            radius=strip_r,
            pad_x=dp(10),
            dpi_scale=self.app.dpi_scale,
            fixed_height=True,
            frame_ms=self.app._frame_ms,
            parent_bg=PALETTE["subtle_bg"],
        )
        self.btn_levels.pack(side="left", padx=(0, dp(8)))

        self.sort_combo = RoundedDropdown(
            self.ctrl_r,
            chevron_default=self.app.icons.get("chevron_down", 13, "default"),
            chevron_active=self.app.icons.get("chevron_down", 13, "active"),
            font=self.app.cell_font,
            hdr_font=self.app.hdr_font,
            height=strip_ctrl_h,
            radius=strip_r,
            min_width=dp(106),
            max_width=dp(146),
            pad_x=dp(10),
            dpi_scale=self.app.dpi_scale,
            fixed_height=True,
            highlight_filtered=False,
            frame_ms=self.app._frame_ms,
            parent_bg=PALETTE["subtle_bg"],
        )
        self.sort_combo.pack(side="left")
        self.sort_combo.bind("<<ComboboxSelected>>", lambda *_: self.refresh_tree())

        tk.Frame(self.tree_frame, height=1, bg=PALETTE["divider"]).pack(fill="x")

        # Main Treeview container
        self.t_wrap = ttk.Frame(self.tree_frame, style="Card.TFrame")
        self.t_wrap.pack(fill="both", expand=True)

        cols_t = ("dist", "count", "size", "share", "issues", "mtime")
        self.tree = ttk.Treeview(self.t_wrap, columns=cols_t, show="tree headings", selectmode="browse")
        dp = self.app.dp
        self.meta_cols_t = [
            ("#0", "col_t_name", dp(250), False),
            ("dist", "col_t_dist", dp(130), False),
            ("count", "col_t_count", dp(88), True),
            ("size", "col_t_size", dp(78), True),
            ("share", "col_t_share", dp(108), True),
            ("issues", "col_t_issues", dp(160), False),
            ("mtime", "col_t_mtime", dp(118), False),
        ]
        for col_id, _key, width, _is_num in self.meta_cols_t:
            self.tree.column(col_id, width=width, stretch=False)

        sb_y = ttk.Scrollbar(self.t_wrap, orient="vertical", command=self.tree.yview)
        sb_x = ttk.Scrollbar(self.t_wrap, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb_y.grid(row=0, column=1, sticky="ns")
        sb_x.grid(row=1, column=0, sticky="ew")
        self.t_wrap.rowconfigure(0, weight=1)
        self.t_wrap.columnconfigure(0, weight=1)

        # Soft duotone empty-state hero card
        self.empty_overlay = tk.Frame(self.t_wrap, bg="#FFFFFF")
        hero_img = self.app.icons.get("tree_hero", 56)
        if hero_img is not None:
            self.lbl_empty_icon = tk.Label(self.empty_overlay, image=hero_img, bg="#FFFFFF")
        else:
            self.lbl_empty_icon = tk.Label(self.empty_overlay, text="🌳", font=("Segoe UI", 24), bg="#FFFFFF", fg=PALETTE["primary"])
        self.lbl_empty_icon.pack(pady=(0, 12))
        self.lbl_empty_title = tk.Label(
            self.empty_overlay, font=self.app.hdr_font, bg="#FFFFFF", fg=PALETTE["text"]
        )
        self.lbl_empty_title.pack(pady=(0, 5))
        self.lbl_empty_sub = tk.Label(
            self.empty_overlay, font=self.app.cell_font, bg="#FFFFFF", fg=PALETTE["text_muted"]
        )
        self.lbl_empty_sub.pack()
        self._show_empty_overlay(True)

        self.tree.bind("<<TreeviewOpen>>", self._on_tree_open)
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self.tree.bind("<Configure>", self._on_tree_configure)

        self.app._bind_excel_tree_behaviors(
            self.tree,
            flex_col="#0",
            row_dblclick_cb=self._on_tree_double_click,
            row_rightclick_cb=self._on_tree_right_click,
        )
        self.app.register_tree(
            self.tree,
            num_cols={"count", "size", "share"},
            compact_cols={"mtime"},
            flex_col="#0",
            max_col_widths={
                "#0": dp(340),
                "dist": dp(155),
                "count": dp(105),
                "size": dp(95),
                "share": dp(125),
                "issues": dp(240),
                "mtime": dp(130),
            },
        )
        self.after(60, self._init_sash_position)

    def _popup_level_menu(self) -> None:
        try:
            x = self.btn_levels.winfo_rootx()
            y = self.btn_levels.winfo_rooty() + self.btn_levels.winfo_height() + 2
            self.level_menu.tk_popup(x, y)
        except tk.TclError:
            pass

    def _calc_quarter_sash_pos(self) -> int:
        win_w = self.app.root.winfo_width()
        paned_w = self.paned.winfo_width()
        base_w = win_w if win_w > 200 else paned_w
        target = round(base_w * 0.25)
        min_left = self.pivot_panel.get_min_required_width()
        target = max(min_left, target)
        if paned_w > 340:
            target = min(target, paned_w - self.app.dp(320))
        return max(min_left, target)

    def _set_sash_to_quarter(self, animate: bool = False) -> None:
        if not self.paned.winfo_exists():
            return
        try:
            if self.paned.winfo_width() < 300:
                return
            target = self._calc_quarter_sash_pos()
            if self._sash_anim_job is not None:
                try:
                    self.paned.after_cancel(self._sash_anim_job)
                except tk.TclError:
                    pass
                self._sash_anim_job = None

            if not animate:
                self.paned.sashpos(0, target)
                self.paned.update_idletasks()
                self._fit_tree_to_viewport(animate=False)
                return

            start = int(self.paned.sashpos(0))
            if abs(target - start) <= 1:
                self.paned.sashpos(0, target)
                return

            t0 = time.perf_counter()
            dur_s = 0.22

            def _tick() -> None:
                if self.app._closing or not self.paned.winfo_exists():
                    self._sash_anim_job = None
                    return
                p = min(1.0, (time.perf_counter() - t0) / dur_s)
                cur = round(start + (target - start) * ease_out_quint(p))
                try:
                    self.paned.sashpos(0, cur)
                except tk.TclError:
                    self._sash_anim_job = None
                    return
                if p < 1.0:
                    self._sash_anim_job = self.paned.after(self.app._frame_ms, _tick)
                else:
                    self._sash_anim_job = None
                    if self.app.auto_fit_var.get():
                        self.app.auto_fit_tree_columns(self.tree, flex_col="#0", animate=True)

            self._sash_anim_job = self.paned.after(self.app._frame_ms, _tick)
        except tk.TclError:
            pass

    def _fit_tree_to_viewport(self, width: int | None = None, animate: bool = False) -> None:
        if not self.tree.winfo_exists():
            return
        vp_w = width if (width is not None and width >= 120) else self.tree.winfo_width()
        if vp_w < 120:
            return
        self.app.auto_fit_tree_columns(self.tree, flex_col="#0", animate=animate, viewport_w=vp_w)

    def _on_tree_configure(self, event) -> None:
        if event.widget is not self.tree or event.width < 120:
            return
        if abs(event.width - self._last_tree_w) < 2:
            return
        self._last_tree_w = event.width
        if not self.app.auto_fit_var.get() and self.app.tree_index.nodes:
            return
        if self._tree_fit_job is not None:
            try:
                self.after_cancel(self._tree_fit_job)
            except tk.TclError:
                pass
        w_snap = event.width
        self._tree_fit_job = self.after(15, lambda: self._fit_tree_to_viewport(width=w_snap, animate=False))

    def _init_sash_position(self) -> None:
        self._set_sash_to_quarter(animate=False)

    def _on_paned_configure(self, event) -> None:
        if event.widget is not self.paned or event.width < 300:
            return
        if abs(event.width - self._last_paned_w) < 2:
            return
        self._last_paned_w = event.width
        self._set_sash_to_quarter(animate=False)

    def _on_paned_double_click(self, event) -> str | None:
        try:
            elem = str(self.paned.identify(event.x, event.y))
            sash_x = int(self.paned.sashpos(0))
        except tk.TclError:
            return None
        if "sash" in elem.lower() or abs(event.x - sash_x) <= 10:
            self._set_sash_to_quarter(animate=True)
            return "break"
        return None

    def _show_empty_overlay(self, visible: bool) -> None:
        if visible:
            self.empty_overlay.place(relx=0.5, rely=0.47, anchor="center")
        else:
            self.empty_overlay.place_forget()

    def _clear_all_pruning(self) -> None:
        self.app.search_var.set("")
        self.app.cat_combo.current(0)
        self.pivot_panel.reset_selection()
        self.app.apply_filters()

    def apply_language(self) -> None:
        tr = self.app.tr
        self.pivot_panel.apply_language()
        self.chk_folders_only.configure(text=tr("tree_folders_only"))
        self.btn_levels.configure(text=tr("tree_btn_level_menu"))
        self.btn_clear_prune.configure(text=tr("tree_btn_clear_prune"))
        self.lbl_empty_title.configure(text=tr("tree_empty_cta_title"))
        self.lbl_empty_sub.configure(text=tr("tree_empty_cta_sub"))

        self.level_menu.delete(0, tk.END)
        self.level_menu.add_command(label=tr("tree_expand_1"), command=lambda: self.expand_to_level(1))
        self.level_menu.add_command(label=tr("tree_expand_2"), command=lambda: self.expand_to_level(2))
        self.level_menu.add_command(label=tr("tree_expand_3"), command=lambda: self.expand_to_level(3))
        self.level_menu.add_separator()
        self.level_menu.add_command(label=tr("tree_collapse_all"), command=self.collapse_all)

        cur_idx = max(0, self.sort_combo.current())
        self.sort_combo["values"] = [tr(f"tree_sort_{k}") for k in TREE_SORT_KEYS]
        self.sort_combo.current(cur_idx)

        for col_id, key, *_ in self.meta_cols_t:
            self.tree.heading(col_id, text=tr(key), anchor="center")

        if not self.app.tree_index.nodes:
            self.info_var.set(tr("tree_empty_hint"))
        self._fit_tree_to_viewport(animate=False)

    def clear(self) -> None:
        self._loaded_dirs.clear()
        self._lazy_dir_ids.clear()
        self.current_pruned = None
        self.app._clear_tree_hover_state(self.tree)
        self.tree.delete(*self.tree.get_children())
        self.pivot_panel.clear()
        self._set_header_style(pruned=False)
        self.info_var.set(self.app.tr("tree_empty_hint"))
        self._show_empty_overlay(True)

    def _set_header_style(self, pruned: bool) -> None:
        bg = PALETTE["primary_soft"] if pruned else PALETTE["subtle_bg"]
        fg = PALETTE["primary"] if pruned else PALETTE["text_sub"]
        self.header_strip.configure(bg=bg)
        self.header_inner.configure(bg=bg)
        self.info_lbl.configure(bg=bg, fg=fg)
        self.ctrl_r.configure(bg=bg)
        self.chk_folders_only.configure(bg=bg)
        self.btn_levels.configure(bg=bg)
        self.sort_combo.configure(bg=bg)
        if pruned:
            if not self.btn_clear_prune.winfo_ismapped():
                self.btn_clear_prune.pack(side="left", padx=(6, 10))
        else:
            self.btn_clear_prune.pack_forget()

    def refresh_pivot(self) -> None:
        self.pivot_panel.refresh()

    def refresh_all(self) -> None:
        self.pivot_panel.refresh()
        self.refresh_tree()

    def _get_sort_key(self) -> str:
        idx = self.sort_combo.current()
        return TREE_SORT_KEYS[idx] if 0 <= idx < len(TREE_SORT_KEYS) else "name"

    def refresh_tree(self) -> None:
        idx = self.app.tree_index
        tr = self.app.tr
        self.app._clear_tree_hover_state(self.tree)
        self.tree.delete(*self.tree.get_children())
        self._loaded_dirs.clear()
        self._lazy_dir_ids.clear()

        if not idx.nodes:
            self.current_pruned = None
            self._set_header_style(pruned=False)
            self.info_var.set(tr("tree_empty_hint"))
            self._show_empty_overlay(True)
            return

        self._show_empty_overlay(False)
        pruned = idx.prune(
            keyword=self.app.search_var.get().strip(),
            selected_groups=self.pivot_panel.selected_groups,
            selected_exts=self.pivot_panel.selected_exts,
            pivot_issue_filter=self.pivot_panel.issue_filter,
            global_cat_filter=self.app.get_current_filter_key(),
        )
        self.current_pruned = pruned

        if pruned.active:
            self._set_header_style(pruned=True)
            self.info_var.set(
                tr(
                    "tree_pruned_info",
                    files=pruned.total_matched_files,
                    dirs=pruned.total_matched_dirs,
                    size=format_bytes(pruned.total_matched_bytes),
                )
            )
            if not pruned.kept_dir_ids:
                self.tree.insert("", tk.END, iid="empty_match", text=tr("tree_no_match"), tags=("muted_row",))
                return
            auto_expand = (
                pruned.total_matched_dirs <= AUTO_EXPAND_MAX_DIRS
                and pruned.total_matched_files <= AUTO_EXPAND_MAX_MATCHES
            )
            for rid in (r for r in idx.root_ids if r in pruned.kept_dir_ids):
                self._insert_dir_node("", rid, depth_left=2 if not auto_expand else 99, auto_expand_pruned=auto_expand)
        else:
            self._set_header_style(pruned=False)
            self.info_var.set(
                tr("tree_full_info", dirs=idx.total_dirs, files=idx.total_files, size=format_bytes(idx.total_bytes))
            )
            for rid in idx.root_ids:
                self._insert_dir_node("", rid, depth_left=1, auto_expand_pruned=False)

        if self.app.auto_fit_var.get():
            self.app.auto_fit_tree_columns(self.tree, flex_col="#0", animate=False)

    def _dir_row_spec(self, node: DirNode) -> tuple[str, tk.PhotoImage | None, tuple, tuple]:
        idx = self.app.tree_index
        tr = self.app.tr
        pruned = self.current_pruned
        is_pruned = bool(pruned and pruned.active)

        if is_pruned:
            m_cnt = pruned.matched_counts.get(node.node_id, 0)  # type: ignore[union-attr]
            m_bytes = pruned.matched_bytes.get(node.node_id, 0)  # type: ignore[union-attr]
            count_str = tr("tree_match_count", m=m_cnt, t=node.subtree_files)
            size_str = format_bytes(m_bytes)
            denom = (
                pruned.matched_bytes.get(node.parent_id, 0)  # type: ignore[union-attr]
                if node.parent_id
                else pruned.total_matched_bytes  # type: ignore[union-attr]
            )
            ratio = (m_bytes / denom) if denom > 0 else 0.0
        else:
            count_str = tr("tree_dir_count", t=node.subtree_files, d=node.direct_files)
            size_str = format_bytes(node.subtree_bytes)
            parent = idx.nodes.get(node.parent_id) if node.parent_id else None
            denom = parent.subtree_bytes if parent else idx.total_bytes
            ratio = (node.subtree_bytes / denom) if denom > 0 else 0.0

        dist_str = idx.format_dir_dist_summary(node, tr)
        icon_tone = "default"
        if node.subtree_corrupt and node.subtree_compressed:
            issue_str, tags, icon_tone = tr("tree_issue_badge", b=node.subtree_corrupt, c=node.subtree_compressed), ("corrupt_row",), "danger"
        elif node.subtree_corrupt:
            issue_str, tags, icon_tone = tr("tree_issue_bad", b=node.subtree_corrupt), ("corrupt_row",), "danger"
        elif node.subtree_compressed:
            issue_str, tags, icon_tone = tr("tree_issue_comp", c=node.subtree_compressed), ("compress_row",), "warn"
        else:
            issue_str, tags = "-", ()

        if is_pruned and node.node_id in pruned.matched_dir_hits and not tags:  # type: ignore[union-attr]
            tags = ("match_row",)
            icon_tone = "active"

        icon = self.app.icons.get("folder", 16, icon_tone)
        label = f"  {node.name}" if icon is not None else node.name
        vals = (dist_str, count_str, size_str, format_share_bar(ratio), issue_str, node.latest_mtime_str)
        return label, icon, vals, tags

    def _file_row_spec(self, fid: int, parent_bytes: int) -> tuple[str, tk.PhotoImage | None, tuple, tuple]:
        f = self.app.tree_index.all_files[fid]
        tr = self.app.tr
        grp_key = f.get("type_group", "others")
        ext_lbl = f["raw_ext"] if f["raw_ext"] else tr("no_ext")
        dist_str = f"{tr(f'grp_{grp_key}')} ({ext_lbl})"
        sz_b = f["size_bytes"]
        ratio = (sz_b / parent_bytes) if parent_bytes > 0 else 0.0

        if f.get("is_corrupt"):
            tags: tuple = ("corrupt_row",)
            icon = self.app.icons.get("corrupt", 16)
        elif f.get("is_compressed"):
            tags = ("compress_row",)
            icon = self.app.icons.get("compress", 16)
        else:
            tags = ("match_row",) if (self.current_pruned and self.current_pruned.active) else ()
            icon = self.app.icons.get(f"grp_{grp_key}", 16)

        label = f"  {f['name']}" if icon is not None else f["name"]
        vals = (dist_str, "1", format_bytes(sz_b), format_share_bar(ratio), f.get("status", "-"), f.get("mtime", "-"))
        return label, icon, vals, tags

    def _sorted_child_dirs(self, node: DirNode) -> list[str]:
        idx = self.app.tree_index
        pruned = self.current_pruned
        is_pruned = bool(pruned and pruned.active)
        cids = [c for c in node.child_dir_ids if (not is_pruned or c in pruned.kept_dir_ids)]  # type: ignore[union-attr]
        sk = self._get_sort_key()
        if sk == "size":
            if is_pruned:
                cids.sort(key=lambda c: (-pruned.matched_bytes.get(c, 0), idx.nodes[c].name.lower()))  # type: ignore[union-attr]
            else:
                cids.sort(key=lambda c: (-idx.nodes[c].subtree_bytes, idx.nodes[c].name.lower()))
        elif sk == "count":
            if is_pruned:
                cids.sort(key=lambda c: (-pruned.matched_counts.get(c, 0), idx.nodes[c].name.lower()))  # type: ignore[union-attr]
            else:
                cids.sort(key=lambda c: (-idx.nodes[c].subtree_files, idx.nodes[c].name.lower()))
        elif sk == "match" and is_pruned:
            cids.sort(key=lambda c: (-pruned.matched_counts.get(c, 0), -pruned.matched_bytes.get(c, 0), idx.nodes[c].name.lower()))  # type: ignore[union-attr]
        else:
            cids.sort(key=lambda c: idx.nodes[c].name.lower())
        return cids

    def _sorted_child_files(self, node: DirNode) -> list[int]:
        if self.folders_only_var.get():
            return []
        idx = self.app.tree_index
        pruned = self.current_pruned
        is_pruned = bool(pruned and pruned.active)
        fids = list(pruned.direct_matched_files.get(node.node_id, [])) if is_pruned else list(node.direct_file_ids)  # type: ignore[union-attr]
        if self._get_sort_key() == "size":
            fids.sort(key=lambda i: (-idx.all_files[i]["size_bytes"], idx.all_files[i]["name_lower"]))
        else:
            fids.sort(key=lambda i: idx.all_files[i]["name_lower"])
        return fids

    def _has_display_children(self, node: DirNode) -> bool:
        if self._sorted_child_dirs(node):
            return True
        if not self.folders_only_var.get():
            pruned = self.current_pruned
            return bool(pruned.direct_matched_files.get(node.node_id)) if (pruned and pruned.active) else bool(node.direct_file_ids)
        return False

    def _insert_dir_node(self, parent_iid: str, nid: str, depth_left: int, auto_expand_pruned: bool) -> None:
        node = self.app.tree_index.nodes.get(nid)
        if node is None:
            return
        iid = f"dir::{nid}"
        label, icon, vals, tags = self._dir_row_spec(node)
        should_open = depth_left > 0 or auto_expand_pruned
        kw = {"image": icon} if icon is not None else {}
        self.tree.insert(parent_iid, tk.END, iid=iid, text=label, values=vals, tags=tags, open=should_open, **kw)

        if should_open:
            self._populate_dir_children(nid, depth_left=max(0, depth_left - 1), auto_expand_pruned=auto_expand_pruned)
        elif self._has_display_children(node):
            self._lazy_dir_ids.add(nid)
            self.tree.insert(iid, tk.END, iid=f"dummy::{nid}", text=self.app.tr("tree_loading"), tags=("muted_row",))

    def _populate_dir_children(self, nid: str, depth_left: int = 0, auto_expand_pruned: bool = False) -> None:
        if nid in self._loaded_dirs:
            return
        self._loaded_dirs.add(nid)
        self._lazy_dir_ids.discard(nid)
        node = self.app.tree_index.nodes.get(nid)
        if node is None:
            return
        parent_iid = f"dir::{nid}"
        dummy_iid = f"dummy::{nid}"
        if self.tree.exists(dummy_iid):
            self.tree.delete(dummy_iid)

        for cid in self._sorted_child_dirs(node):
            self._insert_dir_node(parent_iid, cid, depth_left=depth_left, auto_expand_pruned=auto_expand_pruned)

        fids = self._sorted_child_files(node)
        if not fids:
            return

        pruned = self.current_pruned
        parent_bytes = pruned.matched_bytes.get(nid, 0) if (pruned and pruned.active) else node.subtree_bytes
        for fid in fids[:MAX_TREE_DIRECT_FILES_INLINE]:
            flabel, ficon, fvals, ftags = self._file_row_spec(fid, parent_bytes)
            fkw = {"image": ficon} if ficon is not None else {}
            self.tree.insert(parent_iid, tk.END, iid=f"file::{fid}", text=flabel, values=fvals, tags=ftags, **fkw)

        if len(fids) > MAX_TREE_DIRECT_FILES_INLINE:
            rem = len(fids) - MAX_TREE_DIRECT_FILES_INLINE
            self.tree.insert(
                parent_iid,
                tk.END,
                iid=f"more::{nid}",
                text=self.app.tr("tree_more_files", n=rem),
                values=("", str(rem), "", "", "", ""),
                tags=("muted_row",),
            )

    def _on_tree_open(self, _event=None) -> None:
        to_load: list[str] = []
        focus_iid = self.tree.focus()
        if focus_iid and focus_iid.startswith("dir::") and focus_iid[5:] in self._lazy_dir_ids:
            to_load.append(focus_iid[5:])
        for nid in list(self._lazy_dir_ids):
            dir_iid = f"dir::{nid}"
            if self.tree.exists(dir_iid) and self.tree.item(dir_iid, "open") and nid not in to_load:
                to_load.append(nid)
        for nid in to_load:
            self._populate_dir_children(nid, depth_left=0, auto_expand_pruned=False)
        if to_load and self.app.auto_fit_var.get():
            self.after(20, lambda: self.app.auto_fit_tree_columns(self.tree, flex_col="#0", animate=True))

    def _on_tree_select(self, _event=None) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        iid = sel[0]
        if iid.startswith("dir::"):
            self.pivot_panel.set_scope_dir(iid[5:])
        elif iid.startswith("file::"):
            fid = int(iid[6:])
            if 0 <= fid < len(self.app.tree_index.all_files):
                self.pivot_panel.set_scope_dir(norm_dir_key(self.app.tree_index.all_files[fid]["folder"]))

    def expand_to_level(self, max_level: int) -> None:
        if not self.app.tree_index.nodes:
            return

        def _expand_rec(iid: str, cur_lvl: int) -> None:
            if not iid.startswith("dir::"):
                return
            if cur_lvl < max_level:
                self._populate_dir_children(iid[5:], depth_left=0, auto_expand_pruned=False)
                self.tree.item(iid, open=True)
                for ch in self.tree.get_children(iid):
                    _expand_rec(ch, cur_lvl + 1)
            else:
                self.tree.item(iid, open=False)

        for root_iid in self.tree.get_children(""):
            _expand_rec(root_iid, 0)
        if self.app.auto_fit_var.get():
            self.app.auto_fit_tree_columns(self.tree, flex_col="#0", animate=True)

    def collapse_all(self) -> None:
        def _close_rec(iid: str) -> None:
            self.tree.item(iid, open=False)
            for ch in self.tree.get_children(iid):
                if ch.startswith("dir::"):
                    _close_rec(ch)

        for root_iid in self.tree.get_children(""):
            _close_rec(root_iid)

    def _expand_branch(self, dir_iid: str, budget: list[int]) -> None:
        if budget[0] <= 0 or not dir_iid.startswith("dir::"):
            return
        self._populate_dir_children(dir_iid[5:], depth_left=0, auto_expand_pruned=False)
        self.tree.item(dir_iid, open=True)
        budget[0] -= 1
        for ch in self.tree.get_children(dir_iid):
            if ch.startswith("dir::"):
                self._expand_branch(ch, budget)

    def _collapse_branch(self, dir_iid: str) -> None:
        self.tree.item(dir_iid, open=False)
        for ch in self.tree.get_children(dir_iid):
            if ch.startswith("dir::"):
                self._collapse_branch(ch)

    def _on_tree_double_click(self, event) -> str | None:
        row_id = self.tree.identify_row(event.y)
        if not row_id:
            return None
        if row_id.startswith("file::"):
            fid = int(row_id[6:])
            if 0 <= fid < len(self.app.tree_index.all_files):
                self.app._open_in_explorer(self.app.tree_index.all_files[fid]["full_path"], parent=self.app.root)
            return "break"
        if row_id.startswith("more::"):
            node = self.app.tree_index.nodes.get(row_id[6:])
            if node is not None:
                self.app.jump_to_file_details_for_folder(node.path)
            return "break"
        return None

    def _copy_to_clipboard(self, text: str, status_msg: str) -> None:
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append(text)
        self.app._set_status_smooth(status_msg, pulse_bg="#EEF2FF")

    def _on_tree_right_click(self, event) -> None:
        row_id = self.tree.identify_row(event.y)
        if not row_id:
            return
        self.tree.selection_set(row_id)
        tr = self.app.tr
        menu = tk.Menu(self.tree, tearoff=0, font=self.app.cell_font)

        if row_id.startswith("dir::"):
            nid = row_id[5:]
            node = self.app.tree_index.nodes.get(nid)
            if node is None:
                return
            menu.add_command(label=tr("ctx_tree_open_dir"), command=lambda: self.app.open_folder_path(node.path))
            menu.add_command(
                label=tr("ctx_tree_filter_details"),
                command=lambda: self.app.jump_to_file_details_for_folder(node.path),
            )
            menu.add_separator()
            menu.add_command(label=tr("ctx_tree_expand_branch"), command=lambda: self._expand_branch(row_id, [150]))
            menu.add_command(label=tr("ctx_tree_collapse_branch"), command=lambda: self._collapse_branch(row_id))
            menu.add_separator()
            menu.add_command(
                label=tr("ctx_tree_copy_path"),
                command=lambda: self._copy_to_clipboard(node.path, tr("tree_copied_path", path=node.path)),
            )
            menu.add_command(label=tr("ctx_tree_copy_subtree"), command=lambda: self._copy_subtree_text(nid))
            menu.add_command(
                label=tr("ctx_tree_export_subtree"),
                command=lambda: export_logical_tree(self.app, start_node_id=nid),
            )
            menu.tk_popup(event.x_root, event.y_root)

        elif row_id.startswith("file::"):
            fid = int(row_id[6:])
            if not (0 <= fid < len(self.app.tree_index.all_files)):
                return
            f = self.app.tree_index.all_files[fid]
            menu.add_command(
                label=tr("ctx_tree_locate_file"),
                command=lambda: self.app._open_in_explorer(f["full_path"], parent=self.app.root),
            )
            menu.add_command(label=tr("ctx_tree_open_dir"), command=lambda: self.app.open_folder_path(f["folder"]))
            menu.add_separator()
            menu.add_command(
                label=tr("ctx_tree_copy_path"),
                command=lambda: self._copy_to_clipboard(f["full_path"], tr("tree_copied_path", path=f["full_path"])),
            )
            menu.tk_popup(event.x_root, event.y_root)

    def _copy_subtree_text(self, nid: str) -> None:
        text = render_tree_text(
            self.app.tree_index,
            pruned=self.current_pruned,
            start_node_id=nid,
            folders_only=self.folders_only_var.get(),
        )
        line_cnt = len(text.splitlines()) if text else 0
        self._copy_to_clipboard(text, self.app.tr("tree_copied_subtree", lines=line_cnt))
