"""Thin FolderScannerApp orchestrator coordinating scan modes, logical tree, and table views."""

from __future__ import annotations

from collections import deque
import os
import threading
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox

from .constants import FILTER_KEYS, MAX_UI_FILES, SCAN_MODE_FAST, SCAN_MODE_FULL, resource_path
from .folder_tree_index import FolderTreeIndex
from .i18n import translate
from .image_analyzer import build_folder_stats, evaluate_all_images
from .junk_dialog import open_junk_dialog
from .junk_rules import load_rules
from .junk_scan import build_report
from .scanner import ScanProgress, scan_folders_worker, verify_unchecked_worker
from .table_views import filter_and_render_flat_tables
from .tree_behaviors import TreeBehaviorMixin
from .ui_icons import IconRegistry
from .ui_layout import apply_app_language, build_main_ui, refresh_folder_summary
from .ui_theme import apply_modern_theme
from .win_platform import (
    detect_display_refresh_hz,
    disable_high_res_timer,
    enable_high_res_timer,
    launch_explorer_select,
)


class FolderScannerApp(TreeBehaviorMixin):
    def __init__(self, root: tk.Tk):
        self.root = root
        self.lang = "zh"
        self._closing = False
        self._icon_path = resource_path(os.path.join("assets", "app_icon.ico"))

        try:
            self.dpi_scale = max(1.0, min(2.5, float(self.root.winfo_fpixels("1i")) / 96.0))
        except tk.TclError:
            self.dpi_scale = 1.0

        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        init_w = min(self.dp(1360), max(self.dp(1000), sw - 80))
        init_h = min(self.dp(840), max(self.dp(640), sh - 100))
        min_w = min(self.dp(1060), max(self.dp(840), sw - 100))
        min_h = min(self.dp(650), max(self.dp(540), sh - 120))
        self.root.geometry(f"{init_w}x{init_h}")
        self.root.minsize(min_w, min_h)
        self._apply_window_icon(self.root)

        self.cell_font = tkfont.Font(root=self.root, family="Microsoft YaHei UI", size=9)
        self.hdr_font = tkfont.Font(root=self.root, family="Microsoft YaHei UI", size=9, weight="bold")
        apply_modern_theme(self.root, self.cell_font, self.hdr_font)
        self.icons = IconRegistry(self.root, dpi_scale=self.dpi_scale)

        self.target_folders: list[str] = []
        self.folder_stats: list[dict] = []
        self.all_files: list[dict] = []
        self.filtered_folders: list[dict] = []
        self.filtered_files: list[dict] = []
        self.dir_base_res_map: dict[str, str] = {}
        self.tree_index = FolderTreeIndex()

        self.is_scanning = False
        self._stop_event = threading.Event()
        self._was_stopped_early = False
        self._last_scan_mode = SCAN_MODE_FULL
        self._scan_progress = ScanProgress()

        enable_high_res_timer()
        self._refresh_hz = detect_display_refresh_hz()
        self._frame_ms = max(4, min(16, int(round(1000.0 / min(self._refresh_hz, 180)))))

        self._init_behavior_state()
        self._search_debounce_job: str | None = None
        self._resize_debounce_job: str | None = None
        self._last_root_w = 0
        self._render_token = 0
        self._pending_chunks: deque = deque()

        build_main_ui(self)
        apply_app_language(self, animate_cols=False)
        self.apply_alignment_to_all_trees()
        self._sync_scan_mode_controls()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close_window)
        self.root.bind("<Configure>", self._on_root_configure)
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)
        self._fade_window(self.root, 0.0, 1.0, duration_ms=280)
        self.root.after(60, lambda: self.auto_fit_all_trees(animate=False))
        self.root.after(90, lambda: self._sync_tab_indicator(animate=False))

    def dp(self, px: float) -> int:
        """Scale logical pixel sizes cleanly to current Windows DPI scaling."""
        return max(1, round(px * self.dpi_scale))

    def _apply_window_icon(self, win: tk.Misc) -> None:
        if self._icon_path and os.path.isfile(self._icon_path):
            try:
                win.iconbitmap(default=self._icon_path) if win is self.root else win.iconbitmap(self._icon_path)
            except tk.TclError:
                pass

    def tr(self, key: str, **kwargs) -> str:
        return translate(self.lang, key, **kwargs)

    def get_current_filter_key(self) -> str:
        idx = self.cat_combo.current()
        return FILTER_KEYS[idx] if 0 <= idx < len(FILTER_KEYS) else FILTER_KEYS[0]

    # ---- Multi-tab indicator & window events ----
    def _sync_tab_indicator(self, animate: bool = True) -> None:
        if self._closing or not hasattr(self, "notebook"):
            return
        try:
            self.notebook._sync_indicator(animate=animate)
        except tk.TclError:
            pass

    def _on_tab_changed(self, _event=None) -> None:
        if self._closing:
            return
        self._sync_tab_indicator(animate=True)
        if not self.auto_fit_var.get():
            return
        try:
            tab_idx = self.notebook.index(self.notebook.select())
        except tk.TclError:
            return
        if tab_idx == 0:
            self.auto_fit_tree_columns(self.tree_panel.tree, flex_col="#0", animate=True)
        elif tab_idx == 1:
            self.auto_fit_tree_columns(self.tree_folders, flex_col="samples", animate=True)
        else:
            self.auto_fit_tree_columns(self.tree_files, flex_col="folder", animate=True)

    def _on_close_window(self) -> None:
        if self._closing:
            return
        self._closing = True
        self._stop_event.set()

        def _finish_destroy():
            disable_high_res_timer()
            try:
                self.root.destroy()
            except tk.TclError:
                pass

        self._fade_window(self.root, 1.0, 0.0, duration_ms=170, on_done=_finish_destroy)

    def _on_root_configure(self, event) -> None:
        if event.widget is not self.root or self._closing:
            return
        if abs(event.width - self._last_root_w) < 12:
            return
        self._last_root_w = event.width
        self._sync_tab_indicator(animate=False)
        if not self.auto_fit_var.get():
            return
        if self._resize_debounce_job is not None:
            try:
                self.root.after_cancel(self._resize_debounce_job)
            except tk.TclError:
                pass
        self._resize_debounce_job = self.root.after(80, lambda: self.auto_fit_all_trees(animate=True))

    # ---- Language & Scan Mode ----
    def toggle_language(self) -> None:
        self.lang = "en" if self.lang == "zh" else "zh"
        apply_app_language(self, animate_cols=True)
        if self.all_files and not self.is_scanning:
            self.recompute_analysis()
        elif self.tree_index.nodes and not self.is_scanning:
            self.tree_panel.refresh_all()

    def _refresh_tree_headers(self) -> None:
        for col, key, *_ in self.meta_cols_f:
            st_key = (str(self.tree_folders), col)
            arrow = (" ▼" if self._sort_state[st_key] else " ▲") if st_key in self._sort_state else ""
            self.tree_folders.heading(col, text=self.tr(key) + arrow)

        for col, key, *_ in self.meta_cols_d:
            st_key = (str(self.tree_files), col)
            arrow = (" ▼" if self._sort_state[st_key] else " ▲") if st_key in self._sort_state else ""
            self.tree_files.heading(col, text=self.tr(key) + arrow)

    def _sync_scan_mode_controls(self) -> None:
        is_fast = self.scan_mode_var.get() == SCAN_MODE_FAST
        state = "disabled" if (is_fast or self.is_scanning) else "normal"
        for w in (self.w_chk_corrupt, self.w_chk_comp, self.w_chk_meta, self.w_spn_res, self.w_spn_bpp):
            w.configure(state=state)

    def on_scan_mode_changed(self) -> None:
        self._sync_scan_mode_controls()
        if not self.all_files or self.is_scanning:
            return
        if self.scan_mode_var.get() == SCAN_MODE_FULL:
            self._maybe_verify_missing_images()
        else:
            self.recompute_analysis()

    # ---- Animated Collapsible Drawers ----
    def toggle_dirs_drawer(self, force: bool | None = None, animate: bool = True) -> None:
        new_state = (not self.w_dirs_drawer.is_open) if force is None else bool(force)
        self.w_dirs_drawer.set_open(new_state, animate=animate)
        if hasattr(self.w_lbl_folder_summary, "set_active"):
            self.w_lbl_folder_summary.set_active(new_state)
        self.w_btn_manage_dirs.configure(
            variant="active_subtle" if new_state else "subtle",
            image=self.icons.get("list", 16, "active" if new_state else "default"),
        )

    def toggle_settings_drawer(self, force: bool | None = None, animate: bool = True) -> None:
        new_state = (not self.w_settings_drawer.is_open) if force is None else bool(force)
        self.w_settings_drawer.set_open(new_state, animate=animate)
        self.w_btn_settings.configure(
            text=self.tr("btn_settings_open" if new_state else "btn_settings"),
            variant="active_subtle" if new_state else "subtle",
            image=self.icons.get("settings", 16, "active" if new_state else "default"),
        )

    # ---- Target folder list ----
    @staticmethod
    def _parse_exts(raw_str: str) -> set[str]:
        result = set()
        for part in raw_str.replace("；", ",").replace("，", ",").replace(";", ",").split(","):
            ext = part.strip().lower()
            if ext:
                result.add(ext if ext.startswith(".") else "." + ext)
        return result

    def add_folder(self) -> None:
        selected = filedialog.askdirectory(parent=self.root, title=self.tr("dlg_pick_dir"))
        if selected:
            norm_path = os.path.normpath(selected)
            if os.path.normcase(norm_path) not in {os.path.normcase(p) for p in self.target_folders}:
                self.target_folders.append(norm_path)
                self.dir_listbox.insert(tk.END, norm_path)
                refresh_folder_summary(self)

    def remove_selected_folders(self) -> None:
        if self.is_scanning:
            return
        for idx in reversed(self.dir_listbox.curselection()):
            self.dir_listbox.delete(idx)
            del self.target_folders[idx]
        refresh_folder_summary(self)
        if not self.target_folders:
            self.clear_results()

    def clear_folders(self) -> None:
        if self.is_scanning:
            return
        self.dir_listbox.delete(0, tk.END)
        self.target_folders.clear()
        refresh_folder_summary(self)
        self.clear_results()

    def clear_results(self) -> None:
        if self.is_scanning:
            return
        if self._search_debounce_job is not None:
            try:
                self.root.after_cancel(self._search_debounce_job)
            except tk.TclError:
                pass
            self._search_debounce_job = None

        self._render_token += 1
        self._pending_chunks.clear()
        self.all_files.clear()
        self.folder_stats.clear()
        self.filtered_folders.clear()
        self.filtered_files.clear()
        self.dir_base_res_map.clear()
        self.tree_index.clear()

        self._was_stopped_early = False
        self._scan_progress = ScanProgress()
        self.progressbar.set_active(False)
        self._set_progress_target(0.0, snap=False)

        self._sort_state.clear()
        self._clear_tree_hover_state(self.tree_folders)
        self._clear_tree_hover_state(self.tree_files)
        self.tree_folders.delete(*self.tree_folders.get_children())
        self.tree_files.delete(*self.tree_files.get_children())
        self.tree_panel.clear()
        self._refresh_tree_headers()
        self._refresh_clean_buttons()
        self._set_status_smooth(self.tr("st_ready"), pulse_bg="#E0F2FE")
        if self.auto_fit_var.get():
            self.auto_fit_all_trees(animate=True)

    def _set_busy_state(self, busy: bool) -> None:
        ctrl_state = "disabled" if busy else "normal"
        for w in (
            self.btn_scan, self.w_btn_recomp, self.w_btn_export,
            self.w_mode_segment,
            self.w_btn_add_dir, self.w_btn_rm_dir, self.w_btn_clr_dir,
        ):
            w.configure(state=ctrl_state)
        self.btn_stop.configure(state="normal" if busy else "disabled")
        if busy:
            self.btn_scan.pack_forget()
            self.btn_stop.pack(side="left", padx=(0, self.dp(6)), before=self.w_btn_settings)
        else:
            self.btn_stop.pack_forget()
            if not self.btn_scan.winfo_ismapped():
                self.btn_scan.pack(side="left", padx=(0, self.dp(6)), before=self.w_btn_settings)
        self._sync_scan_mode_controls()
        if hasattr(self, "progressbar"):
            self.progressbar.set_active(busy)
        if busy:
            self.btn_clean_corrupt.configure(state="disabled")
            self.btn_clean_compress.configure(state="disabled")
            self.btn_junk.configure(state="disabled")
            self.w_btn_clear_res.configure(state="disabled")
        else:
            self._refresh_clean_buttons()

    # ---- Scan & On-Demand Verification ----
    def start_scan(self) -> None:
        if self.is_scanning:
            return
        if not self.target_folders:
            messagebox.showwarning(self.tr("msg_warn_title"), self.tr("msg_no_folder"), parent=self.root)
            return

        img_exts = self._parse_exts(self.img_exts_var.get())
        excel_exts = self._parse_exts(self.excel_exts_var.get())
        custom_exts = self._parse_exts(self.custom_exts_var.get())
        ignore_temp = self.ignore_temp_var.get()
        scan_mode = self.scan_mode_var.get()
        verify_corrupt = self.check_corrupt_var.get()
        check_compress = self.check_compress_var.get()

        self.is_scanning = True
        self._last_scan_mode = scan_mode
        self._stop_event.clear()
        self._was_stopped_early = False
        self._scan_progress = ScanProgress()
        self._set_progress_target(0.0, snap=True)
        self._set_busy_state(True)

        roots_copy = list(self.target_folders)

        def _worker():
            dir_records, all_files, stopped, err = scan_folders_worker(
                roots_copy,
                img_exts=img_exts,
                excel_exts=excel_exts,
                custom_exts=custom_exts,
                ignore_temp=ignore_temp,
                scan_mode=scan_mode,
                verify_corrupt=verify_corrupt,
                check_compress=check_compress,
                stop_event=self._stop_event,
                is_closing=lambda: self._closing,
                progress=self._scan_progress,
            )
            if not self._closing:
                self.root.after(0, self._on_scan_complete, roots_copy, dir_records, all_files, stopped, err)

        threading.Thread(target=_worker, daemon=True).start()
        self.root.after(50, self._poll_progress)

    def stop_scan(self) -> None:
        if self.is_scanning:
            self._stop_event.set()
            self._set_status_smooth(self.tr("st_stopping"), pulse_bg="#FEF3C7")

    def _poll_progress(self) -> None:
        if self.is_scanning and not self._closing:
            p = self._scan_progress
            if self._last_scan_mode == SCAN_MODE_FAST:
                self.status_var.set(self.tr("st_scanning_fast", dirs=p.dirs, n=p.files))
            else:
                self.status_var.set(self.tr("st_scanning", dirs=p.dirs, n=p.files, bad=p.corrupt))
            est = 92.0 * (1.0 - 1.0 / (1.0 + (p.files + p.dirs) / 350.0))
            self._set_progress_target(max(4.0, est))
            self.root.after(50, self._poll_progress)

    def _on_scan_complete(
        self,
        roots: list[str],
        dir_records: list[dict],
        all_files: list[dict],
        stopped: bool = False,
        scan_err: Exception | None = None,
    ) -> None:
        self.all_files = all_files
        self._was_stopped_early = stopped
        self.is_scanning = False
        self._set_progress_target(100.0)
        self._evaluate_and_rebuild_models(roots=roots, dir_records=dir_records)
        self._set_busy_state(False)
        self.apply_filters(status_pulse="#FEF3C7" if stopped else "#ECFDF5", refresh_pivot=True)
        if scan_err is not None:
            messagebox.showerror(self.tr("msg_err_title"), self.tr("msg_scan_err", err=scan_err), parent=self.root)

    def _maybe_verify_missing_images(self) -> None:
        verify_integrity = self.check_corrupt_var.get()
        need_compress = self.check_compress_var.get()
        if not verify_integrity and not need_compress:
            self.recompute_analysis()
            return

        unchecked_specs = [
            (idx, f["full_path"], f["raw_ext"], f["size_bytes"])
            for idx, f in enumerate(self.all_files)
            if f["cat_key"] == "img"
            and (f.get("img_info") is None or (verify_integrity and not f["img_info"].get("corrupt_checked")))
        ]
        if not unchecked_specs:
            self.recompute_analysis()
            return

        self.is_scanning = True
        self._stop_event.clear()
        self._set_busy_state(True)
        self._set_progress_target(0.0, snap=True)

        def _on_prog(cur: int, total: int, pct: float):
            if not self._closing:
                self.root.after(
                    0,
                    lambda c=cur, t=total, p=pct: (
                        self.status_var.set(self.tr("st_verifying_imgs", cur=c, total=t)),
                        self._set_progress_target(p),
                    ),
                )

        def _worker():
            updates, stopped, err = verify_unchecked_worker(
                unchecked_specs,
                verify_integrity=verify_integrity,
                stop_event=self._stop_event,
                is_closing=lambda: self._closing,
                on_progress=_on_prog,
            )
            if not self._closing:
                self.root.after(0, self._on_verify_complete, updates, stopped, err)

        threading.Thread(target=_worker, daemon=True).start()

    def on_toggle_corrupt_check(self) -> None:
        if not self.all_files or self.is_scanning:
            return
        if self.check_corrupt_var.get():
            self._maybe_verify_missing_images()
        else:
            self.recompute_analysis()

    def on_toggle_compress_check(self) -> None:
        if not self.all_files or self.is_scanning:
            return
        if self.check_compress_var.get():
            self._maybe_verify_missing_images()
        else:
            self.recompute_analysis()

    def _on_verify_complete(self, updates: list[tuple[int, str, dict]], stopped: bool, verify_err: Exception | None):
        for idx, fpath, new_info in updates:
            if 0 <= idx < len(self.all_files) and self.all_files[idx]["full_path"] == fpath:
                self.all_files[idx]["img_info"] = new_info
        if stopped:
            self._was_stopped_early = True
        self._last_scan_mode = SCAN_MODE_FULL
        self.is_scanning = False
        self._set_progress_target(100.0)
        self._evaluate_and_rebuild_models(rebuild_tree=False)
        self._set_busy_state(False)
        self.apply_filters(status_pulse="#ECFDF5", refresh_pivot=True)
        if verify_err is not None:
            messagebox.showerror(self.tr("msg_err_title"), self.tr("msg_scan_err", err=verify_err), parent=self.root)

    # ---- Evaluation, Filtering & Cross-Tab Actions ----
    def _evaluate_and_rebuild_models(
        self,
        roots: list[str] | None = None,
        dir_records: list[dict] | None = None,
        rebuild_tree: bool = True,
        refresh_tree_issues: bool = True,
    ) -> None:
        is_fast = self.scan_mode_var.get() == SCAN_MODE_FAST
        try:
            res_limit = max(5, min(95, int(self.res_thresh_var.get()))) / 100.0
        except (ValueError, tk.TclError):
            res_limit = 0.50
        try:
            bpp_limit = max(0, min(90, int(self.bpp_thresh_var.get()))) / 100.0
        except (ValueError, tk.TclError):
            bpp_limit = 0.35

        self.dir_base_res_map = evaluate_all_images(
            self.all_files,
            use_corrupt=(not is_fast) and self.check_corrupt_var.get(),
            use_compress=(not is_fast) and self.check_compress_var.get(),
            check_meta=(not is_fast) and self.check_meta_var.get(),
            res_ratio_limit=res_limit,
            bpp_ratio_limit=bpp_limit,
            lang=self.lang,
            tr=self.tr,
            fast_tree_mode=is_fast,
        )
        self.folder_stats = build_folder_stats(self.all_files, self.dir_base_res_map, self.tr)

        if rebuild_tree and roots is not None and dir_records is not None:
            self.tree_index.build(roots, dir_records, self.all_files)
        elif refresh_tree_issues and self.tree_index.nodes:
            self.tree_index.refresh_issues()

    def recompute_analysis(self) -> None:
        if not self.all_files or self.is_scanning:
            return
        self._evaluate_and_rebuild_models(rebuild_tree=False)
        self._refresh_clean_buttons()
        self.apply_filters(status_pulse="#E0F2FE", refresh_pivot=True)

    def on_files_deleted(self, deleted_paths: set[str]) -> None:
        self.all_files = [f for f in self.all_files if f["full_path"] not in deleted_paths]
        self._evaluate_and_rebuild_models(rebuild_tree=False, refresh_tree_issues=False)
        self.tree_index.rebuild_after_file_change(list(self.target_folders), self.all_files)
        self._refresh_clean_buttons()
        self.apply_filters(refresh_pivot=True)

    def start_junk_analysis(self) -> None:
        """Run rule-based junk + duplicate analysis over the current scan results, then open the review dialog."""
        if self.is_scanning or not (self.all_files or self.tree_index.nodes):
            return
        try:
            rules, used_cfg = load_rules()
        except ValueError as exc:
            messagebox.showerror(self.tr("msg_err_title"), str(exc), parent=self.root)
            return

        self.is_scanning = True
        self._stop_event.clear()
        self._set_busy_state(True)
        self._set_progress_target(0.0, snap=True)
        self._set_status_smooth(self.tr("jk_analyzing"), pulse_bg="#E0F2FE")

        roots = list(self.target_folders)
        dir_records = list(self.tree_index.dir_records)
        files = list(self.all_files)
        progress = self._scan_progress

        def on_phase(phase: str, done: int, total: int) -> None:
            if phase == "dupes" and total and not self._closing:
                self.root.after(
                    0,
                    lambda d=done, t=total: (
                        self.status_var.set(self.tr("jk_dupes_progress", cur=d, total=t)),
                        self._set_progress_target(100.0 * d / t),
                    ),
                )

        def _worker():
            rep, err = None, None
            try:
                rep = build_report(
                    roots, dir_records, files, rules=rules, config_path=used_cfg,
                    progress=progress, stop_event=self._stop_event, on_phase=on_phase,
                )
            except Exception as exc:  # surfaced to the user below
                err = exc
            if not self._closing:
                self.root.after(0, self._on_junk_analysis_done, rep, err)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_junk_analysis_done(self, report, err: Exception | None) -> None:
        self.is_scanning = False
        self._set_progress_target(100.0)
        self._set_busy_state(False)
        self.apply_filters(status_pulse="#ECFDF5")
        if err is not None:
            messagebox.showerror(self.tr("msg_err_title"), self.tr("msg_scan_err", err=err), parent=self.root)
            return
        if report is not None:
            open_junk_dialog(self, report)

    def on_paths_recycled(self, removed_paths: set[str]) -> None:
        """Drop recycled files and folders (with everything under them) from the in-memory model."""
        keys = {os.path.normcase(os.path.normpath(p)) for p in removed_paths}

        def gone(path: str) -> bool:
            cur = os.path.normcase(os.path.normpath(path))
            while True:
                if cur in keys:
                    return True
                parent = os.path.dirname(cur)
                if parent == cur or not parent:
                    return False
                cur = parent

        self.all_files = [f for f in self.all_files if not gone(f["full_path"])]
        dir_records = [d for d in self.tree_index.dir_records if not gone(d["path"])]
        self._evaluate_and_rebuild_models(roots=list(self.target_folders), dir_records=dir_records)
        self._refresh_clean_buttons()
        self.apply_filters(refresh_pivot=True)

    def _refresh_clean_buttons(self) -> None:
        bad_cnt = sum(1 for f in self.all_files if f["is_corrupt"])
        comp_cnt = sum(1 for f in self.all_files if f["is_compressed"])
        has_res = bool(self.all_files or self.tree_index.nodes or self._was_stopped_early)
        self.btn_clean_corrupt.configure(
            text=self.tr("btn_clean_corrupt", n=bad_cnt),
            state="normal" if (bad_cnt > 0 and not self.is_scanning) else "disabled",
        )
        self.btn_clean_compress.configure(
            text=self.tr("btn_clean_compress", n=comp_cnt),
            state="normal" if (comp_cnt > 0 and not self.is_scanning) else "disabled",
        )
        self.btn_clean_compress.pack_forget()
        self.btn_clean_corrupt.pack_forget()
        self.btn_junk.pack_forget()
        gap = self.dp(6)
        has_scan = bool(self.all_files or self.tree_index.nodes)
        self.btn_junk.configure(
            text=self.tr("btn_junk"),
            state="normal" if (has_scan and not self.is_scanning) else "disabled",
        )
        if has_scan:
            self.btn_junk.pack(side="right", padx=(0, gap))
        if comp_cnt > 0:
            self.btn_clean_compress.pack(side="right", padx=(0, gap))
        if bad_cnt > 0:
            self.btn_clean_corrupt.pack(side="right", padx=(0, gap))

        self.w_btn_clear_res.configure(
            text=self.tr("btn_clear_results"),
            state="normal" if (has_res and not self.is_scanning) else "disabled",
        )

    def _on_search_input(self, *_) -> None:
        if self._search_debounce_job is not None:
            try:
                self.root.after_cancel(self._search_debounce_job)
            except tk.TclError:
                pass
        self._search_debounce_job = self.root.after(85, self.apply_filters)

    def _flush_pending_chunks(self) -> None:
        while self._pending_chunks:
            tree, batch = self._pending_chunks.popleft()
            for iid, vals, tags in batch:
                tree.insert("", tk.END, iid=iid, values=vals, tags=tags)

    def _pump_chunks(self, token: int) -> None:
        if self._closing or token != self._render_token or not self._pending_chunks:
            return
        tree, batch = self._pending_chunks.popleft()
        for iid, vals, tags in batch:
            tree.insert("", tk.END, iid=iid, values=vals, tags=tags)
        if self._pending_chunks:
            self.root.after(self._frame_ms, self._pump_chunks, token)

    def apply_filters(self, status_pulse: str | None = None, refresh_pivot: bool = False) -> None:
        self._search_debounce_job = None
        self._render_token += 1
        token = self._render_token
        self._pending_chunks.clear()
        self._sort_state.clear()
        self._clear_tree_hover_state(self.tree_folders)
        self._clear_tree_hover_state(self.tree_files)
        self._refresh_tree_headers()

        if refresh_pivot:
            self.tree_panel.refresh_pivot()
        self.tree_panel.refresh_tree()

        f_dirs, f_files = filter_and_render_flat_tables(self, token)

        total_bad = sum(1 for x in self.all_files if x["is_corrupt"])
        total_comp = sum(1 for x in self.all_files if x["is_compressed"])
        trunc_note = self.tr("st_trunc", max_n=MAX_UI_FILES) if len(f_files) > MAX_UI_FILES else ""
        if self._scan_progress.skipped_dirs:
            trunc_note += self.tr("jk_skipped_note", n=self._scan_progress.skipped_dirs)
        stop_note = self.tr("st_stopped_tag") if self._was_stopped_early else ""
        mode_tag = self.tr("st_mode_fast_tag") if self._last_scan_mode == SCAN_MODE_FAST else ""
        if self.all_files or self.tree_index.nodes or self._was_stopped_early:
            self._set_status_smooth(
                self.tr(
                    "st_done",
                    stop=stop_note,
                    mode_tag=mode_tag,
                    dirs=self.tree_index.total_dirs or len(f_dirs),
                    files=len(f_files),
                    bad=total_bad,
                    comp=total_comp,
                    trunc=trunc_note,
                ),
                pulse_bg=status_pulse,
            )

    def jump_to_file_details_for_folder(self, folder_path: str) -> None:
        self.search_var.set(folder_path)
        self.notebook.select(self.tab_files)
        self.apply_filters(status_pulse="#E0F2FE")

    def open_folder_path(self, folder_path: str) -> None:
        if folder_path and os.path.isdir(folder_path):
            try:
                os.startfile(folder_path)
            except OSError as exc:
                messagebox.showwarning(
                    self.tr("msg_warn_title"), self.tr("msg_open_fail", path=folder_path, err=exc), parent=self.root
                )

    def _open_in_explorer(self, full_path: str, parent: tk.Misc | None = None) -> None:
        norm = os.path.normpath(full_path)
        if not os.path.exists(norm):
            return
        try:
            launch_explorer_select(norm)
        except OSError as exc:
            messagebox.showwarning(
                self.tr("msg_warn_title"), self.tr("msg_open_fail", path=norm, err=exc), parent=parent or self.root
            )

    def on_double_click_folder(self, _event) -> None:
        sel = self.tree_folders.selection()
        if not sel:
            return
        row_id = sel[0]
        folder_path = ""
        if row_id.startswith("d_"):
            try:
                idx = int(row_id[2:])
                if 0 <= idx < len(self.filtered_folders):
                    folder_path = self.filtered_folders[idx]["folder"]
            except ValueError:
                pass
        if not folder_path:
            vals = self.tree_folders.item(row_id, "values")
            folder_path = vals[0] if vals else ""
        self.open_folder_path(folder_path)

    def on_double_click_file(self, _event) -> None:
        sel = self.tree_files.selection()
        if not sel:
            return
        try:
            idx = int(sel[0])
        except ValueError:
            return
        if 0 <= idx < len(self.filtered_files):
            self._open_in_explorer(self.filtered_files[idx]["full_path"], parent=self.root)
