"""Excel-style Treeview alignment, #0-aware auto-fit, 8-step hover trail, and column sorting mixin."""

from __future__ import annotations

import heapq
import time
import tkinter as tk
from tkinter import ttk

from .constants import ALIGN_KEYS
from .image_inspector import safe_float, sort_key_bpp, sort_key_res
from .ui_animations import AnimationMixin
from .ui_widgets import ease_out_cubic, lerp_hex_color


class TreeBehaviorMixin(AnimationMixin):
    """Provides #0-aware Treeview alignment, Excel auto-fit, hover trails, sorting, and animations."""

    def _init_behavior_state(self) -> None:
        self._init_animation_state()
        self._registered_trees: list[dict] = []
        self._custom_col_align: dict[tuple[str, str], str] = {}
        self._col_anim_jobs: dict[str, str] = {}
        self._hover_anim_states: dict[str, dict] = {}
        self._sort_state: dict[tuple[str, str], bool] = {}
        self._hover_row_map: dict[str, str] = {}

    @staticmethod
    def _tree_has_hierarchy_col(tree: ttk.Treeview) -> bool:
        return "tree" in str(tree.cget("show"))

    def register_tree(
        self,
        tree: ttk.Treeview,
        num_cols: set[str],
        compact_cols: set[str],
        flex_col: str,
        max_col_widths: dict[str, int] | None = None,
    ):
        self._registered_trees = [r for r in self._registered_trees if r["tree"].winfo_exists()]
        self._registered_trees.append({
            "tree": tree,
            "num_cols": num_cols,
            "compact_cols": compact_cols,
            "flex_col": flex_col,
            "max_col_widths": max_col_widths or {},
        })
        self.apply_tree_alignment(tree, num_cols, compact_cols)

    def get_current_align_key(self) -> str:
        idx = self.align_combo.current()
        return ALIGN_KEYS[idx] if 0 <= idx < len(ALIGN_KEYS) else ALIGN_KEYS[0]

    def apply_tree_alignment(
        self,
        tree: ttk.Treeview,
        num_cols: set[str] | None = None,
        compact_cols: set[str] | None = None,
    ):
        if not tree.winfo_exists():
            return
        mode_key = self.get_current_align_key()
        cols = list(tree["columns"])
        last_idx = len(cols) - 1
        tree_id = str(tree)

        if num_cols is None or compact_cols is None:
            for reg in self._registered_trees:
                if reg["tree"] is tree:
                    num_cols = reg["num_cols"]
                    compact_cols = reg["compact_cols"]
                    break
            num_cols = num_cols or set()
            compact_cols = compact_cols or set()

        if self._tree_has_hierarchy_col(tree):
            tree.column("#0", anchor="w")
            tree.heading("#0", anchor="center")

        for idx, col in enumerate(cols):
            override = self._custom_col_align.get((tree_id, col))
            if override:
                anc = override
            elif mode_key == "num_center_other_left":
                anc = "center" if col in num_cols else "w"
            elif mode_key == "num_res_center_other_left":
                anc = "center" if (col in num_cols or col in compact_cols) else "w"
            elif mode_key == "center_last_left":
                anc = "w" if idx == last_idx else "center"
            elif mode_key == "all_left":
                anc = "w"
            elif mode_key == "all_center":
                anc = "center"
            else:
                anc = "e"

            tree.column(col, anchor=anc)
            tree.heading(col, anchor="center")

    def apply_alignment_to_all_trees(self, clear_overrides: bool = False):
        if clear_overrides:
            self._custom_col_align.clear()
        self._registered_trees = [r for r in self._registered_trees if r["tree"].winfo_exists()]
        for reg in self._registered_trees:
            self.apply_tree_alignment(reg["tree"], reg["num_cols"], reg["compact_cols"])

    def _set_single_column_align(self, tree: ttk.Treeview, col: str, anc: str):
        if col == "#0":
            return
        self._custom_col_align[(str(tree), col)] = anc
        self.apply_tree_alignment(tree)

    def _animate_tree_columns(
        self,
        tree: ttk.Treeview,
        target_widths: dict[str, int],
        animate: bool = True,
        duration_ms: int = 290,
    ):
        if not tree.winfo_exists():
            return
        tree_key = str(tree)
        if tree_key in self._col_anim_jobs:
            try:
                tree.after_cancel(self._col_anim_jobs.pop(tree_key))
            except tk.TclError:
                pass

        if not animate or not tree.winfo_ismapped():
            for col, w in target_widths.items():
                tree.column(col, width=w, stretch=False)
            return

        moving_cols: dict[str, tuple[int, int]] = {}
        for col, tw in target_widths.items():
            sw = int(tree.column(col, "width"))
            if abs(tw - sw) > 1:
                moving_cols[col] = (sw, tw)
            elif tw != sw:
                tree.column(col, width=tw, stretch=False)

        if not moving_cols:
            return

        last_applied = {col: sw for col, (sw, _) in moving_cols.items()}
        duration_s = max(0.06, duration_ms / 1000.0)
        t0 = time.perf_counter()
        frame_ms = self._frame_ms

        def _tick():
            if self._closing or not tree.winfo_exists():
                self._col_anim_jobs.pop(tree_key, None)
                return
            t = min(1.0, (time.perf_counter() - t0) / duration_s)
            ease = ease_out_cubic(t)
            try:
                for col, (sw, tw) in moving_cols.items():
                    cur_w = tw if t >= 1.0 else round(sw + (tw - sw) * ease)
                    if cur_w != last_applied[col]:
                        tree.column(col, width=cur_w, stretch=False)
                        last_applied[col] = cur_w
            except tk.TclError:
                self._col_anim_jobs.pop(tree_key, None)
                return

            if t < 1.0:
                self._col_anim_jobs[tree_key] = tree.after(frame_ms, _tick)
            else:
                self._col_anim_jobs.pop(tree_key, None)

        self._col_anim_jobs[tree_key] = tree.after(frame_ms, _tick)

    def _collect_visible_tree_items(self, tree: ttk.Treeview, limit: int = 240) -> list[tuple[str, int]]:
        result: list[tuple[str, int]] = []
        stack: list[tuple[str, int]] = [(cid, 0) for cid in reversed(tree.get_children(""))]
        while stack and len(result) < limit:
            iid, depth = stack.pop()
            result.append((iid, depth))
            if tree.item(iid, "open"):
                for ch in reversed(tree.get_children(iid)):
                    stack.append((ch, depth + 1))
        return result

    def auto_fit_tree_columns(
        self,
        tree: ttk.Treeview,
        only_col: str | None = None,
        sample_rows: list[tuple] | None = None,
        flex_col: str | None = None,
        animate: bool = True,
        viewport_w: int | None = None,
    ):
        if not tree.winfo_exists():
            return
        has_tree_col = self._tree_has_hierarchy_col(tree)
        cols = list(tree["columns"])
        all_cols = (["#0"] + cols) if has_tree_col else cols
        if not all_cols:
            return

        dpi_s = getattr(self, "dpi_scale", 1.0)
        target_cols = [only_col] if (only_col and only_col in all_cols) else all_cols
        max_limit = round((1100 if only_col else 520) * dpi_s)
        min_limit = round(54 * dpi_s)

        registered_caps: dict[str, int] = {}
        for reg in self._registered_trees:
            if reg["tree"] is tree:
                registered_caps = reg.get("max_col_widths", {})
                break

        visible_tree_nodes: list[tuple[str, int]] = []
        if has_tree_col and sample_rows is None:
            visible_tree_nodes = self._collect_visible_tree_items(tree, limit=240)
            rows_to_check = [tree.item(iid, "values") for iid, _ in visible_tree_nodes]
        elif sample_rows is None:
            children = tree.get_children("")
            if len(children) <= 220:
                rows_to_check = [tree.item(iid, "values") for iid in children]
            else:
                step = max(1, len(children) // 80)
                rows_to_check = [tree.item(iid, "values") for iid in (children[:140] + children[140::step])]
        else:
            if len(sample_rows) <= 220:
                rows_to_check = sample_rows
            else:
                step = max(1, len(sample_rows) // 80)
                rows_to_check = sample_rows[:140] + sample_rows[140::step]

        has_data = bool(visible_tree_nodes) if (has_tree_col and sample_rows is None) else bool(rows_to_check)
        col_index_map = {c: idx for idx, c in enumerate(cols)}
        targets: dict[str, int] = {}
        hdr_pad = round(32 * dpi_s)

        for col in target_cols:
            hdr_text = str(tree.heading(col, "text") or "")
            hdr_w = self.hdr_font.measure(hdr_text) + hdr_pad
            best_px = hdr_w

            if col == "#0":
                if visible_tree_nodes:
                    for iid, depth in visible_tree_nodes:
                        txt = str(tree.item(iid, "text") or "")
                        px = self.cell_font.measure(txt) + round((64 + depth * 20) * dpi_s)
                        if px > best_px:
                            best_px = px
                cap_0 = registered_caps.get("#0", round((1100 if only_col else 520) * dpi_s))
                targets["#0"] = max(min_limit, min(cap_0 if not only_col else max_limit, best_px))
                continue

            c_idx = col_index_map[col]
            candidates = {str(r[c_idx]) for r in rows_to_check if c_idx < len(r) and r[c_idx] != ""}
            if sample_rows and len(sample_rows) > 220:
                longest = heapq.nlargest(
                    15,
                    (str(r[c_idx]) for r in sample_rows if c_idx < len(r) and r[c_idx]),
                    key=lambda x: len(x.encode("gbk", errors="ignore")),
                )
                candidates.update(longest)

            for s in candidates:
                px = self.cell_font.measure(s) + round(26 * dpi_s)
                if px > best_px:
                    best_px = px
            col_cap = max_limit if only_col else registered_caps.get(col, max_limit)
            targets[col] = max(min_limit, min(col_cap, best_px))

        # Distribute any remaining viewport space proportionally so no single column bloats
        if not only_col:
            try:
                vp_w = viewport_w if (viewport_w is not None and viewport_w >= 120) else tree.winfo_width()
                if vp_w >= 120:
                    total_w = sum(targets.values())
                    extra = vp_w - total_w - 2
                    if extra > 0 and total_w > 0:
                        if has_data and flex_col and flex_col in targets:
                            weights = {c: (targets[c] * (1.5 if c == flex_col else 1.0)) for c in targets}
                        else:
                            weights = {c: float(targets[c]) for c in targets}
                        w_sum = sum(weights.values())
                        distributed = 0
                        for idx_c, col in enumerate(all_cols):
                            if idx_c == len(all_cols) - 1:
                                add_px = max(0, extra - distributed)
                            else:
                                add_px = round(extra * (weights[col] / w_sum))
                                distributed += add_px
                            targets[col] += add_px
            except tk.TclError:
                pass

        self._animate_tree_columns(tree, targets, animate=animate)

    def auto_fit_all_trees(self, animate: bool = True):
        self._registered_trees = [r for r in self._registered_trees if r["tree"].winfo_exists()]
        for reg in self._registered_trees:
            self.auto_fit_tree_columns(reg["tree"], flex_col=reg["flex_col"], animate=animate)

    def _clear_tree_hover_state(self, tree: ttk.Treeview):
        tree_key = str(tree)
        self._hover_row_map.pop(tree_key, None)
        st = self._hover_anim_states.get(tree_key)
        if st:
            job = st.get("job")
            if job is not None:
                try:
                    tree.after_cancel(job)
                except tk.TclError:
                    pass
                st["job"] = None
            st["rows"].clear()

    def _bind_excel_tree_behaviors(
        self,
        tree: ttk.Treeview,
        flex_col: str,
        row_dblclick_cb=None,
        row_rightclick_cb=None,
    ):
        hover_steps = 12
        tree.tag_configure("corrupt_row", background="#FFF1F2", foreground="#BE123C")
        tree.tag_configure("compress_row", background="#FFFBEB", foreground="#B45309")
        tree.tag_configure("match_row", background="#EEF2FF", foreground="#3730A3")
        tree.tag_configure("muted_row", foreground="#7C869B")

        for lv in range(1, hover_steps + 1):
            t = lv / hover_steps
            tree.tag_configure(f"normal_h_{lv}", background=lerp_hex_color("#FFFFFF", "#F3F6FF", t))
            tree.tag_configure(
                f"corrupt_h_{lv}",
                background=lerp_hex_color("#FFF1F2", "#FFE4E6", t),
                foreground=lerp_hex_color("#BE123C", "#9F1239", t),
            )
            tree.tag_configure(
                f"compress_h_{lv}",
                background=lerp_hex_color("#FFFBEB", "#FEF3C7", t),
                foreground=lerp_hex_color("#B45309", "#92400E", t),
            )
            tree.tag_configure(
                f"match_h_{lv}",
                background=lerp_hex_color("#EEF2FF", "#E0E7FF", t),
                foreground=lerp_hex_color("#3730A3", "#312E81", t),
            )

        tree_key = str(tree)
        h_state = {"rows": {}, "job": None, "last_ts": time.perf_counter()}
        self._hover_anim_states[tree_key] = h_state

        def _detect_base_kind(row_id: str) -> str:
            for tg in tree.item(row_id, "tags"):
                if tg == "corrupt_row" or tg.startswith("corrupt_h_"):
                    return "corrupt"
                if tg == "compress_row" or tg.startswith("compress_h_"):
                    return "compress"
                if tg == "match_row" or tg.startswith("match_h_"):
                    return "match"
            return "normal"

        def _apply_hover_level(row_id: str, kind: str, level: int):
            if not tree.exists(row_id):
                return
            if level <= 0:
                base_map = {"corrupt": ("corrupt_row",), "compress": ("compress_row",), "match": ("match_row",)}
                tree.item(row_id, tags=base_map.get(kind, ()))
            else:
                tree.item(row_id, tags=(f"{kind}_h_{level}",))

        def _tick_hover():
            if self._closing or not tree.winfo_exists():
                h_state["job"] = None
                h_state["rows"].clear()
                return
            now = time.perf_counter()
            dt = max(0.001, min(0.05, now - h_state["last_ts"]))
            h_state["last_ts"] = now

            rows_dict = h_state["rows"]
            still_animating = False
            to_delete = []

            for rid, item in list(rows_dict.items()):
                if not tree.exists(rid):
                    to_delete.append(rid)
                    continue
                cur, target = item["cur"], item["target"]
                step = (11.5 if target > cur else 5.2) * dt
                nxt = min(target, cur + step) if target > cur else max(target, cur - step)
                item["cur"] = nxt
                lv = round(ease_out_cubic(nxt) * hover_steps) if target > cur else round(nxt * hover_steps)
                if lv != item["lv"]:
                    _apply_hover_level(rid, item["kind"], lv)
                    item["lv"] = lv
                if abs(target - nxt) > 0.005:
                    still_animating = True
                elif target == 0.0:
                    to_delete.append(rid)

            for rid in to_delete:
                rows_dict.pop(rid, None)
            h_state["job"] = tree.after(self._frame_ms, _tick_hover) if still_animating else None

        def _set_row_hover(row_id: str, hovered: bool):
            if not row_id or not tree.exists(row_id) or "muted_row" in tree.item(row_id, "tags"):
                return
            rows_dict = h_state["rows"]
            if row_id not in rows_dict:
                if not hovered:
                    return
                rows_dict[row_id] = {"kind": _detect_base_kind(row_id), "cur": 0.0, "target": 1.0, "lv": 0}
            else:
                rows_dict[row_id]["target"] = 1.0 if hovered else 0.0
            if h_state["job"] is None and not self._closing:
                h_state["last_ts"] = time.perf_counter()
                h_state["job"] = tree.after(self._frame_ms, _tick_hover)

        def _resolve_col_id(x: int) -> str | None:
            col_ref = tree.identify_column(max(1, x))
            if not col_ref or not col_ref.startswith("#"):
                return None
            if col_ref == "#0":
                return "#0" if self._tree_has_hierarchy_col(tree) else None
            col_idx = int(col_ref[1:]) - 1
            cols = tree["columns"]
            return cols[col_idx] if 0 <= col_idx < len(cols) else None

        def _on_double_click(event):
            region = tree.identify_region(event.x, event.y)
            if region == "separator":
                target_col = _resolve_col_id(event.x - 4)
                if target_col:
                    self.auto_fit_tree_columns(tree, only_col=target_col, animate=True)
                return "break"
            if region in ("cell", "tree") and row_dblclick_cb is not None:
                return row_dblclick_cb(event)

        def _on_right_click(event):
            region = tree.identify_region(event.x, event.y)
            if region in ("heading", "separator"):
                target_col = _resolve_col_id(event.x - 2)
                if target_col:
                    menu = tk.Menu(tree, tearoff=0, font=self.cell_font)
                    if target_col != "#0":
                        menu.add_command(
                            label=self.tr("ctx_align_left"),
                            command=lambda: self._set_single_column_align(tree, target_col, "w"),
                        )
                        menu.add_command(
                            label=self.tr("ctx_align_center"),
                            command=lambda: self._set_single_column_align(tree, target_col, "center"),
                        )
                        menu.add_command(
                            label=self.tr("ctx_align_right"),
                            command=lambda: self._set_single_column_align(tree, target_col, "e"),
                        )
                        menu.add_separator()
                    menu.add_command(
                        label=self.tr("ctx_autofit_col"),
                        command=lambda: self.auto_fit_tree_columns(tree, only_col=target_col, animate=True),
                    )
                    menu.add_command(
                        label=self.tr("ctx_autofit_all"),
                        command=lambda: self.auto_fit_tree_columns(tree, flex_col=flex_col, animate=True),
                    )
                    if target_col != "#0":
                        menu.add_separator()
                        menu.add_command(
                            label=self.tr("ctx_reset_align"),
                            command=lambda: self.apply_alignment_to_all_trees(clear_overrides=True),
                        )
                    menu.tk_popup(event.x_root, event.y_root)
                return "break"
            if region in ("cell", "tree") and row_rightclick_cb is not None:
                row_rightclick_cb(event)
                return "break"

        def _on_motion(event):
            row_id = tree.identify_row(event.y)
            prev_id = self._hover_row_map.get(tree_key, "")
            if row_id == prev_id:
                return
            if prev_id:
                _set_row_hover(prev_id, False)
            if row_id:
                _set_row_hover(row_id, True)
            self._hover_row_map[tree_key] = row_id

        def _on_leave(_event):
            prev_id = self._hover_row_map.pop(tree_key, "")
            if prev_id:
                _set_row_hover(prev_id, False)

        tree.bind("<Double-1>", _on_double_click)
        tree.bind("<Button-3>", _on_right_click)
        tree.bind("<Motion>", _on_motion)
        tree.bind("<Leave>", _on_leave)

    def sort_treeview(
        self,
        tree: ttk.Treeview,
        col: str,
        sort_mode: str | bool = "text",
        header_labels: dict[str, str] | None = None,
    ):
        if tree is getattr(self, "tree_files", None):
            self._flush_pending_chunks()
        st_key = (str(tree), col)
        reverse = not self._sort_state.get(st_key, False)
        for k in list(self._sort_state.keys()):
            if k[0] == str(tree):
                del self._sort_state[k]
        self._sort_state[st_key] = reverse

        if header_labels is not None:
            for c_id, base_text in header_labels.items():
                arrow = (" ▼" if reverse else " ▲") if c_id == col else ""
                tree.heading(c_id, text=base_text + arrow)
        else:
            self._refresh_tree_headers()

        mode = "num" if sort_mode is True else ("text" if sort_mode is False else str(sort_mode))
        items = [(tree.set(k, col), k) for k in tree.get_children("")]
        if mode == "num":
            items.sort(key=lambda t: safe_float(t[0]), reverse=reverse)
        elif mode == "res":
            items.sort(key=lambda t: sort_key_res(t[0]), reverse=reverse)
        elif mode == "bpp":
            items.sort(key=lambda t: sort_key_bpp(t[0]), reverse=reverse)
        else:
            items.sort(key=lambda t: str(t[0]).lower(), reverse=reverse)
        for index, (_, k) in enumerate(items):
            tree.move(k, "", index)
