"""Modern main layout using RoundedButton, SegmentedControl, SmoothDrawer, and SmoothTabNotebook."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .clean_dialog import open_clean_dialog
from .constants import ALIGN_KEYS, FILTER_KEYS, SCAN_MODE_FAST, SCAN_MODE_FULL
from .exporter import export_active_tab
from .folder_tree_panel import FolderTreePanel
from .image_inspector import HAS_PILLOW
from .ui_controls import (
    RoundedButton,
    RoundedCheckbox,
    RoundedDropdown,
    RoundedPathBox,
    RoundedSearchBox,
    SegmentedControl,
    SmoothDrawer,
    SmoothTabNotebook,
)
from .ui_theme import PALETTE, make_card
from .ui_widgets import SmoothProgressBar


def build_main_ui(app) -> None:
    """Build the clean rounded header card, animated drawers, search bar, footer, and 3-Tab workspace."""
    _build_header_card(app)
    _build_collapsible_drawers(app)
    _build_filter_bar(app)
    # Pack bottom bar before expandable workspace so footer is never clipped during drawer animations
    _build_bottom_bar(app)
    _build_workspace_tabs(app)


def _build_header_card(app) -> None:
    dp = app.dp
    line_h = max(app.cell_font.metrics("linespace"), app.hdr_font.metrics("linespace"))
    bar_h = max(dp(36), line_h + dp(14))
    if bar_h % 2 != 0:
        bar_h += 1
    bar_r = dp(10)
    gap_sm = dp(6)
    gap_md = dp(8)
    gap_lg = dp(12)

    app.w_header_card, header = make_card(app.root, pad=(dp(12), dp(9)))
    app.w_header_card.pack(fill="x", padx=dp(14), pady=(dp(12), dp(6)))

    # Left: Rounded folder picker + anti-aliased rounded path box + folder count toggle
    left = ttk.Frame(header, style="Card.TFrame")
    left.pack(side="left", fill="x", expand=True)

    app.w_btn_add_dir = RoundedButton(
        left,
        image=app.icons.get("folder_add", 16),
        command=app.add_folder,
        variant="secondary",
        font=app.cell_font,
        height=bar_h,
        radius=bar_r,
        pad_x=dp(12),
        dpi_scale=app.dpi_scale,
        fixed_height=True,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    app.w_btn_add_dir.pack(side="left", padx=(0, gap_md))

    app.folder_summary_var = tk.StringVar(master=app.root, value="")
    app.w_lbl_folder_summary = RoundedPathBox(
        left,
        textvariable=app.folder_summary_var,
        command=app.toggle_dirs_drawer,
        font=app.cell_font,
        height=bar_h,
        radius=bar_r,
        pad_x=dp(12),
        dpi_scale=app.dpi_scale,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    app.w_lbl_folder_summary.pack(side="left", fill="x", expand=True, padx=(0, gap_md))

    app.w_btn_manage_dirs = RoundedButton(
        left,
        image=app.icons.get("list", 16),
        command=app.toggle_dirs_drawer,
        variant="subtle",
        font=app.cell_font,
        height=bar_h,
        radius=bar_r,
        pad_x=dp(11),
        dpi_scale=app.dpi_scale,
        fixed_height=True,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    app.w_btn_manage_dirs.pack(side="left", padx=(0, gap_lg))

    # Center-right: Animated Segmented Scan Mode Toggle (exact same height & outer radius)
    app.scan_mode_var = tk.StringVar(master=app.root, value=SCAN_MODE_FULL)
    app.w_mode_segment = SegmentedControl(
        header,
        variable=app.scan_mode_var,
        options=[
            (SCAN_MODE_FAST, "", app.icons.get("bolt", 16, "default"), app.icons.get("bolt", 16, "active")),
            (
                SCAN_MODE_FULL,
                "",
                app.icons.get("shield_check", 16, "default"),
                app.icons.get("shield_check", 16, "active"),
            ),
        ],
        command=app.on_scan_mode_changed,
        font=app.cell_font,
        hdr_font=app.hdr_font,
        height=bar_h,
        radius=bar_r,
        dpi_scale=app.dpi_scale,
        fixed_height=True,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    app.w_mode_segment.pack(side="left", padx=(0, gap_lg))

    # Right: Primary Rounded CTA + Stop (dynamic) + Settings + Export + Lang (uniform 16dp icons)
    right = ttk.Frame(header, style="Card.TFrame")
    right.pack(side="right")

    app.btn_scan = RoundedButton(
        right,
        image=app.icons.get("play", 16, "white"),
        command=app.start_scan,
        variant="primary",
        font=app.hdr_font,
        height=bar_h,
        radius=bar_r,
        pad_x=dp(14),
        dpi_scale=app.dpi_scale,
        fixed_height=True,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    app.btn_scan.pack(side="left", padx=(0, gap_sm))

    app.btn_stop = RoundedButton(
        right,
        image=app.icons.get("stop", 16),
        command=app.stop_scan,
        variant="danger",
        font=app.hdr_font,
        height=bar_h,
        radius=bar_r,
        pad_x=dp(13),
        state="disabled",
        dpi_scale=app.dpi_scale,
        fixed_height=True,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )

    app.w_btn_settings = RoundedButton(
        right,
        image=app.icons.get("settings", 16),
        command=app.toggle_settings_drawer,
        variant="subtle",
        font=app.cell_font,
        height=bar_h,
        radius=bar_r,
        pad_x=dp(11),
        dpi_scale=app.dpi_scale,
        fixed_height=True,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    app.w_btn_settings.pack(side="left", padx=(0, gap_sm))

    app.w_btn_export = RoundedButton(
        right,
        image=app.icons.get("export", 16),
        command=lambda: export_active_tab(app),
        variant="subtle",
        font=app.cell_font,
        height=bar_h,
        radius=bar_r,
        pad_x=dp(11),
        dpi_scale=app.dpi_scale,
        fixed_height=True,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    app.w_btn_export.pack(side="left", padx=(0, gap_sm))

    app.w_btn_lang = RoundedButton(
        right,
        image=app.icons.get("globe", 16),
        command=app.toggle_language,
        variant="subtle",
        font=app.cell_font,
        height=bar_h,
        radius=bar_r,
        pad_x=dp(11),
        dpi_scale=app.dpi_scale,
        fixed_height=True,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    app.w_btn_lang.pack(side="left")


def _build_collapsible_drawers(app) -> None:
    app.w_drawer_host = ttk.Frame(app.root)
    app.w_drawer_host.pack(fill="x", padx=app.dp(14))

    # 1. Animated Folder List Drawer
    app.w_dirs_drawer = SmoothDrawer(app.w_drawer_host, frame_ms=app._frame_ms)
    dirs_card, dirs_in = make_card(app.w_dirs_drawer.inner, pad=(12, 8))
    dirs_card.pack(fill="x", pady=(0, 6))

    hdr_d = ttk.Frame(dirs_in, style="Card.TFrame")
    hdr_d.pack(fill="x", pady=(0, 6))
    app.w_lbl_dirs_title = ttk.Label(hdr_d, style="CardTitle.TLabel")
    app.w_lbl_dirs_title.pack(side="left")

    body_d = ttk.Frame(dirs_in, style="Card.TFrame")
    body_d.pack(fill="x")

    lb_border = tk.Frame(body_d, bg="#D8DDE8", bd=0)
    lb_border.pack(side="left", fill="both", expand=True)
    lb_inner = ttk.Frame(lb_border, style="Card.TFrame")
    lb_inner.pack(fill="both", expand=True, padx=1, pady=1)

    app.dir_listbox = tk.Listbox(
        lb_inner,
        height=3,
        selectmode=tk.EXTENDED,
        font=app.cell_font,
        bg="#FFFFFF",
        fg=PALETTE["text"],
        selectbackground=PALETTE["select_bg"],
        selectforeground=PALETTE["select_fg"],
        relief="flat",
        bd=0,
        highlightthickness=0,
    )
    sb_d = ttk.Scrollbar(lb_inner, orient="vertical", command=app.dir_listbox.yview)
    app.dir_listbox.configure(yscrollcommand=sb_d.set)
    app.dir_listbox.pack(side="left", fill="both", expand=True, padx=4, pady=2)
    sb_d.pack(side="right", fill="y")

    btns_d = ttk.Frame(body_d, style="Card.TFrame")
    btns_d.pack(side="right", padx=(10, 0), fill="y")
    app.w_btn_rm_dir = RoundedButton(
        btns_d,
        command=app.remove_selected_folders,
        variant="subtle",
        font=app.cell_font,
        height=app.dp(30),
        radius=app.dp(8),
        min_width=app.dp(96),
        dpi_scale=app.dpi_scale,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    app.w_btn_rm_dir.pack(pady=(0, app.dp(5)))
    app.w_btn_clr_dir = RoundedButton(
        btns_d,
        command=app.clear_folders,
        variant="subtle",
        font=app.cell_font,
        height=app.dp(30),
        radius=app.dp(8),
        min_width=app.dp(96),
        dpi_scale=app.dpi_scale,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    app.w_btn_clr_dir.pack()

    # 2. Animated Advanced Settings Drawer
    app.w_settings_drawer = SmoothDrawer(app.w_drawer_host, frame_ms=app._frame_ms)
    cfg_card, cfg_in = make_card(app.w_settings_drawer.inner, pad=(14, 10))
    cfg_card.pack(fill="x", pady=(0, 6))
    cfg_in.columnconfigure(0, weight=5)
    cfg_in.columnconfigure(2, weight=6)

    # Left: File Extensions
    col_l = ttk.Frame(cfg_in, style="Card.TFrame")
    col_l.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
    col_l.columnconfigure(1, weight=1)

    app.w_lbl_sec_ext = ttk.Label(col_l, style="CardTitle.TLabel")
    app.w_lbl_sec_ext.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))

    app.w_lbl_img_ext = ttk.Label(col_l, style="Card.TLabel")
    app.w_lbl_img_ext.grid(row=1, column=0, sticky="w", pady=3)
    app.img_exts_var = tk.StringVar(
        master=app.root,
        value=".jpg, .jpeg, .jfif, .png, .bmp, .gif, .webp, .tif, .tiff, .svg, .heic, .heif, .avif, .ico",
    )
    ttk.Entry(col_l, textvariable=app.img_exts_var).grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=3)

    app.w_lbl_xls_ext = ttk.Label(col_l, style="Card.TLabel")
    app.w_lbl_xls_ext.grid(row=2, column=0, sticky="w", pady=3)
    app.excel_exts_var = tk.StringVar(master=app.root, value=".xlsx, .xls, .xlsm, .xlsb, .csv, .et")
    ttk.Entry(col_l, textvariable=app.excel_exts_var).grid(row=2, column=1, sticky="ew", padx=(8, 0), pady=3)

    app.w_lbl_cus_ext = ttk.Label(col_l, style="Card.TLabel")
    app.w_lbl_cus_ext.grid(row=3, column=0, sticky="w", pady=3)
    app.custom_exts_var = tk.StringVar(master=app.root, value=".pdf, .docx, .doc, .pptx")
    ttk.Entry(col_l, textvariable=app.custom_exts_var).grid(row=3, column=1, sticky="ew", padx=(8, 0), pady=3)

    ext_foot = ttk.Frame(col_l, style="Card.TFrame")
    ext_foot.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(6, 0))
    app.ignore_temp_var = tk.BooleanVar(master=app.root, value=True)
    app.w_chk_temp = RoundedCheckbox(
        ext_foot,
        variable=app.ignore_temp_var,
        font=app.cell_font,
        height=app.dp(28),
        pad_x=app.dp(4),
        dpi_scale=app.dpi_scale,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    app.w_chk_temp.pack(side="left")
    app.w_lbl_engine = ttk.Label(ext_foot, style="Muted.TLabel")
    app.w_lbl_engine.pack(side="right")

    tk.Frame(cfg_in, width=1, bg=PALETTE["divider"]).grid(row=0, column=1, sticky="ns", pady=2)

    # Right: Image Quality & Table Preferences
    col_r = ttk.Frame(cfg_in, style="Card.TFrame")
    col_r.grid(row=0, column=2, sticky="nsew", padx=(14, 0))

    app.w_lbl_sec_img = ttk.Label(col_r, style="CardTitle.TLabel")
    app.w_lbl_sec_img.pack(anchor="w", pady=(0, 6))

    chk_row = ttk.Frame(col_r, style="Card.TFrame")
    chk_row.pack(fill="x", pady=(0, 6))
    app.check_corrupt_var = tk.BooleanVar(master=app.root, value=True)
    app.w_chk_corrupt = RoundedCheckbox(
        chk_row,
        variable=app.check_corrupt_var,
        command=app.on_toggle_corrupt_check,
        font=app.cell_font,
        height=app.dp(28),
        pad_x=app.dp(4),
        dpi_scale=app.dpi_scale,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    app.w_chk_corrupt.pack(side="left", padx=(0, app.dp(10)))

    app.check_compress_var = tk.BooleanVar(master=app.root, value=True)
    app.w_chk_comp = RoundedCheckbox(
        chk_row,
        variable=app.check_compress_var,
        command=app.on_toggle_compress_check,
        font=app.cell_font,
        height=app.dp(28),
        pad_x=app.dp(4),
        dpi_scale=app.dpi_scale,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    app.w_chk_comp.pack(side="left", padx=(0, app.dp(10)))

    app.check_meta_var = tk.BooleanVar(master=app.root, value=True)
    app.w_chk_meta = RoundedCheckbox(
        chk_row,
        variable=app.check_meta_var,
        command=app.recompute_analysis,
        font=app.cell_font,
        height=app.dp(28),
        pad_x=app.dp(4),
        dpi_scale=app.dpi_scale,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    app.w_chk_meta.pack(side="left")

    param_row = ttk.Frame(col_r, style="Card.TFrame")
    param_row.pack(fill="x", pady=(0, 8))
    app.w_lbl_res_th = ttk.Label(param_row, style="Card.TLabel")
    app.w_lbl_res_th.pack(side="left")
    app.res_thresh_var = tk.IntVar(master=app.root, value=50)
    app.w_spn_res = ttk.Spinbox(param_row, from_=10, to=90, increment=5, textvariable=app.res_thresh_var, width=5)
    app.w_spn_res.pack(side="left", padx=(4, 12))

    app.w_lbl_bpp_th = ttk.Label(param_row, style="Card.TLabel")
    app.w_lbl_bpp_th.pack(side="left")
    app.bpp_thresh_var = tk.IntVar(master=app.root, value=35)
    app.w_spn_bpp = ttk.Spinbox(param_row, from_=0, to=80, increment=5, textvariable=app.bpp_thresh_var, width=5)
    app.w_spn_bpp.pack(side="left", padx=(4, 12))

    app.w_btn_recomp = RoundedButton(
        param_row,
        command=app.recompute_analysis,
        variant="subtle",
        font=app.cell_font,
        height=app.dp(30),
        radius=app.dp(8),
        pad_x=app.dp(10),
        dpi_scale=app.dpi_scale,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    app.w_btn_recomp.pack(side="left")

    tk.Frame(col_r, height=1, bg=PALETTE["divider"]).pack(fill="x", pady=(2, 8))

    view_h = max(app.dp(30), app.cell_font.metrics("linespace") + app.dp(10))
    if view_h % 2 != 0:
        view_h += 1

    view_row = ttk.Frame(col_r, style="Card.TFrame")
    view_row.pack(fill="x")
    app.w_lbl_align = ttk.Label(view_row, style="Card.TLabel")
    app.w_lbl_align.pack(side="left")
    app.align_combo = RoundedDropdown(
        view_row,
        chevron_default=app.icons.get("chevron_down", 13, "default"),
        chevron_active=app.icons.get("chevron_down", 13, "active"),
        font=app.cell_font,
        hdr_font=app.hdr_font,
        height=view_h,
        radius=app.dp(8),
        min_width=app.dp(200),
        max_width=app.dp(250),
        pad_x=app.dp(10),
        dpi_scale=app.dpi_scale,
        fixed_height=True,
        highlight_filtered=False,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    app.align_combo.pack(side="left", padx=(app.dp(6), app.dp(10)))
    app.align_combo.bind(
        "<<ComboboxSelected>>", lambda *_: app.apply_alignment_to_all_trees(clear_overrides=True)
    )

    app.auto_fit_var = tk.BooleanVar(master=app.root, value=True)
    app.w_chk_autofit = RoundedCheckbox(
        view_row,
        variable=app.auto_fit_var,
        font=app.cell_font,
        height=view_h,
        pad_x=app.dp(6),
        dpi_scale=app.dpi_scale,
        fixed_height=True,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    app.w_chk_autofit.pack(side="left", padx=(0, app.dp(8)))

    app.w_btn_autofit = RoundedButton(
        view_row,
        command=lambda: app.auto_fit_all_trees(animate=True),
        variant="subtle",
        font=app.cell_font,
        height=view_h,
        radius=app.dp(8),
        pad_x=app.dp(10),
        dpi_scale=app.dpi_scale,
        fixed_height=True,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    app.w_btn_autofit.pack(side="left")

    view_row2 = ttk.Frame(col_r, style="Card.TFrame")
    view_row2.pack(fill="x", pady=(6, 0))
    app.only_special_dir_var = tk.BooleanVar(master=app.root, value=True)
    app.w_chk_only_sp = RoundedCheckbox(
        view_row2,
        variable=app.only_special_dir_var,
        command=app.apply_filters,
        font=app.cell_font,
        height=app.dp(28),
        pad_x=app.dp(4),
        dpi_scale=app.dpi_scale,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    app.w_chk_only_sp.pack(side="left")


def _build_filter_bar(app) -> None:
    dp = app.dp
    line_h = max(app.cell_font.metrics("linespace"), app.hdr_font.metrics("linespace"))
    bar2_h = max(dp(36), line_h + dp(14))
    if bar2_h % 2 != 0:
        bar2_h += 1
    bar2_r = dp(10)
    gap_md = dp(10)

    # Full-width card matching header card & workspace card edges pixel-for-pixel
    app.w_filter_card, bar = make_card(app.root, pad=(dp(12), dp(8)))
    app.w_filter_card.pack(fill="x", padx=dp(14), pady=(0, dp(6)))

    # Left: Full-width expandable rounded search capsule (zero empty void across the row)
    search_box = RoundedSearchBox(
        bar,
        width=dp(320),
        height=bar2_h,
        radius=bar2_r,
        dpi_scale=app.dpi_scale,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    search_box.pack(side="left", fill="x", expand=True, padx=(0, gap_md))
    app.w_search_box = search_box
    s_in = search_box.inner

    search_ico = app.icons.get("search", 16)
    app.w_lbl_search = tk.Label(s_in, image=search_ico, bg="#FFFFFF") if search_ico else tk.Label(
        s_in, text="🔍", bg="#FFFFFF", fg=PALETTE["text_muted"], font=app.cell_font
    )
    app.w_lbl_search.pack(side="left", padx=(0, dp(6)))

    app.search_var = tk.StringVar(master=app.root)
    app.search_var.trace_add("write", app._on_search_input)
    app.w_search_entry = tk.Entry(
        s_in,
        textvariable=app.search_var,
        font=app.cell_font,
        bg="#FFFFFF",
        fg=PALETTE["text"],
        insertbackground=PALETTE["primary"],
        relief="flat",
        bd=0,
    )
    app.w_search_entry.pack(side="left", fill="both", expand=True)
    search_box.attach_entry(app.w_search_entry)

    app.w_search_placeholder = tk.Label(
        s_in,
        font=app.cell_font,
        bg="#FFFFFF",
        fg=PALETTE["text_faint"],
        cursor="xterm",
    )
    app.w_search_placeholder.bind("<Button-1>", lambda _e: app.w_search_entry.focus_set())

    close_def = app.icons.get("close", 14, "default")
    close_act = app.icons.get("close", 14, "active")
    if close_def is not None:
        app.w_btn_clear_search = tk.Label(s_in, image=close_def, bg="#FFFFFF", cursor="hand2", padx=dp(4))
        app.w_btn_clear_search.bind("<Enter>", lambda _e: app.w_btn_clear_search.configure(image=close_act))
        app.w_btn_clear_search.bind("<Leave>", lambda _e: app.w_btn_clear_search.configure(image=close_def))
        app.w_btn_clear_search.bind("<Button-1>", lambda _e: app.search_var.set(""))
    else:
        app.w_btn_clear_search = tk.Button(
            s_in,
            text="✕",
            font=app.cell_font,
            bg="#FFFFFF",
            fg=PALETTE["text_faint"],
            activebackground="#F3F4F8",
            activeforeground=PALETTE["text"],
            relief="flat",
            bd=0,
            cursor="hand2",
            padx=dp(4),
            command=lambda: app.search_var.set(""),
        )

    def _sync_placeholder(*_):
        if app.search_var.get():
            app.w_search_placeholder.place_forget()
            if not app.w_btn_clear_search.winfo_ismapped():
                app.w_btn_clear_search.pack(side="right", before=app.w_search_entry)
        else:
            app.w_btn_clear_search.pack_forget()
            app.w_search_placeholder.place(in_=app.w_search_entry, x=2, rely=0.5, anchor="w")

    app.search_var.trace_add("write", _sync_placeholder)
    app._sync_search_placeholder = _sync_placeholder
    app.root.after(40, _sync_placeholder)

    # Middle-Right: Unified anti-aliased RoundedDropdown matching exact row height & radius
    app.cat_combo = RoundedDropdown(
        bar,
        icon_default=app.icons.get("filter", 16, "default"),
        icon_active=app.icons.get("filter", 16, "active"),
        chevron_default=app.icons.get("chevron_down", 14, "default"),
        chevron_active=app.icons.get("chevron_down", 14, "active"),
        font=app.cell_font,
        hdr_font=app.hdr_font,
        height=bar2_h,
        radius=bar2_r,
        min_width=dp(220),
        max_width=dp(280),
        pad_x=dp(12),
        dpi_scale=app.dpi_scale,
        fixed_height=True,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    app.cat_combo.pack(side="left", padx=(0, gap_md))
    app.cat_combo.bind("<<ComboboxSelected>>", lambda *_: app.apply_filters())

    # Right contextual rounded pills (uniform 16dp icons, exact same height & radius)
    app.w_right_filter = ttk.Frame(bar, style="Card.TFrame")
    app.w_right_filter.pack(side="right")

    app.w_btn_clear_res = RoundedButton(
        app.w_right_filter,
        image=app.icons.get("trash", 16),
        command=app.clear_results,
        variant="subtle",
        font=app.cell_font,
        height=bar2_h,
        radius=bar2_r,
        pad_x=dp(11),
        state="disabled",
        dpi_scale=app.dpi_scale,
        fixed_height=True,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )
    app.w_btn_clear_res.pack(side="right")

    app.btn_junk = RoundedButton(
        app.w_right_filter,
        image=app.icons.get("issues", 16),
        command=app.start_junk_analysis,
        variant="subtle",
        font=app.cell_font,
        height=bar2_h,
        radius=bar2_r,
        pad_x=dp(11),
        state="disabled",
        dpi_scale=app.dpi_scale,
        fixed_height=True,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )

    app.btn_clean_compress = RoundedButton(
        app.w_right_filter,
        image=app.icons.get("compress", 16),
        command=lambda: open_clean_dialog(app, initial_scope="compress"),
        variant="warn",
        font=app.cell_font,
        height=bar2_h,
        radius=bar2_r,
        pad_x=dp(11),
        state="disabled",
        dpi_scale=app.dpi_scale,
        fixed_height=True,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )

    app.btn_clean_corrupt = RoundedButton(
        app.w_right_filter,
        image=app.icons.get("corrupt", 16),
        command=lambda: open_clean_dialog(app, initial_scope="corrupt"),
        variant="danger",
        font=app.cell_font,
        height=bar2_h,
        radius=bar2_r,
        pad_x=dp(11),
        state="disabled",
        dpi_scale=app.dpi_scale,
        fixed_height=True,
        frame_ms=app._frame_ms,
        parent_bg=PALETTE["card_bg"],
    )


def _build_workspace_tabs(app) -> None:
    """Elevated rounded-feel workspace card hosting the 3-Tab SmoothTabNotebook."""
    ws_shell, ws_in = make_card(app.root, pad=(0, 0))
    ws_shell.pack(fill="both", expand=True, padx=app.dp(14), pady=(0, app.dp(6)))

    app.notebook = SmoothTabNotebook(
        ws_in, font=app.cell_font, hdr_font=app.hdr_font, dpi_scale=app.dpi_scale, frame_ms=app._frame_ms
    )
    app.notebook.pack(fill="both", expand=True)

    # Tab 0 (Default): Logical Folder Tree & Category Pivot
    app.tree_panel = FolderTreePanel(app.notebook.content, app)
    app.notebook.add(
        app.tree_panel,
        text="",
        icon_inactive=app.icons.get("tree", 16, "default"),
        icon_active=app.icons.get("tree", 16, "default"),
    )

    # Tab 1: Folder Summary
    app.tab_folders = ttk.Frame(app.notebook.content, style="Card.TFrame")
    app.notebook.add(
        app.tab_folders,
        text="",
        icon_inactive=app.icons.get("chart", 16, "default"),
        icon_active=app.icons.get("chart", 16, "active"),
    )
    cols_f = ("folder", "total", "img", "corrupt", "compressed", "base_res", "excel", "custom", "samples")
    app.tree_folders = ttk.Treeview(app.tab_folders, columns=cols_f, show="headings")
    app.meta_cols_f = [
        ("folder", "col_f_folder", 300, False, "text"),
        ("total", "col_f_total", 80, True, "num"),
        ("img", "col_f_img", 80, True, "num"),
        ("corrupt", "col_f_corrupt", 95, True, "num"),
        ("compressed", "col_f_compressed", 95, True, "num"),
        ("base_res", "col_f_base_res", 130, False, "res"),
        ("excel", "col_f_excel", 95, True, "num"),
        ("custom", "col_f_custom", 95, True, "num"),
        ("samples", "col_f_samples", 300, False, "text"),
    ]
    num_cols_f = {col for col, _, _, is_num, _ in app.meta_cols_f if is_num}
    for col, _, width, _, sort_mode in app.meta_cols_f:
        app.tree_folders.heading(
            col, command=lambda c=col, m=sort_mode: app.sort_treeview(app.tree_folders, c, m)
        )
        app.tree_folders.column(col, width=width, stretch=False)
    _grid_tree_with_scrollbars(app.tab_folders, app.tree_folders)
    app._bind_excel_tree_behaviors(app.tree_folders, flex_col="samples", row_dblclick_cb=app.on_double_click_folder)
    app.register_tree(app.tree_folders, num_cols=num_cols_f, compact_cols={"base_res"}, flex_col="samples")

    # Tab 2: File Details
    app.tab_files = ttk.Frame(app.notebook.content, style="Card.TFrame")
    app.notebook.add(
        app.tab_files,
        text="",
        icon_inactive=app.icons.get("files_tab", 16, "default"),
        icon_active=app.icons.get("files_tab", 16, "active"),
    )
    cols_d = ("name", "category", "res", "meta", "size_kb", "mtime", "status", "folder")
    app.tree_files = ttk.Treeview(app.tab_files, columns=cols_d, show="headings")
    app.meta_cols_d = [
        ("name", "col_d_name", 185, False, "text"),
        ("category", "col_d_category", 90, False, "text"),
        ("res", "col_d_res", 105, False, "res"),
        ("meta", "col_d_meta", 160, False, "bpp"),
        ("size_kb", "col_d_size_kb", 85, True, "num"),
        ("mtime", "col_d_mtime", 130, False, "text"),
        ("status", "col_d_status", 280, False, "text"),
        ("folder", "col_d_folder", 240, False, "text"),
    ]
    num_cols_d = {col for col, _, _, is_num, _ in app.meta_cols_d if is_num}
    for col, _, width, _, sort_mode in app.meta_cols_d:
        app.tree_files.heading(
            col, command=lambda c=col, m=sort_mode: app.sort_treeview(app.tree_files, c, m)
        )
        app.tree_files.column(col, width=width, stretch=False)
    _grid_tree_with_scrollbars(app.tab_files, app.tree_files)
    app._bind_excel_tree_behaviors(app.tree_files, flex_col="folder", row_dblclick_cb=app.on_double_click_file)
    app.register_tree(app.tree_files, num_cols=num_cols_d, compact_cols={"res", "mtime"}, flex_col="folder")


def _grid_tree_with_scrollbars(container: ttk.Frame, tree: ttk.Treeview) -> None:
    sb_y = ttk.Scrollbar(container, orient="vertical", command=tree.yview)
    sb_x = ttk.Scrollbar(container, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)
    tree.grid(row=0, column=0, sticky="nsew")
    sb_y.grid(row=0, column=1, sticky="ns")
    sb_x.grid(row=1, column=0, sticky="ew")
    container.rowconfigure(0, weight=1)
    container.columnconfigure(0, weight=1)


def _build_bottom_bar(app) -> None:
    bottom_frame = ttk.Frame(app.root)
    bottom_frame.pack(fill="x", side="bottom")

    app.progress_var = tk.DoubleVar(master=app.root, value=0.0)
    app.progressbar = SmoothProgressBar(bottom_frame, height=5, frame_ms=app._frame_ms)
    app.progressbar.pack(fill="x", padx=14, pady=(0, 3))

    tk.Frame(bottom_frame, height=1, bg=PALETTE["divider"]).pack(fill="x")
    app.status_var = tk.StringVar(master=app.root, value="")
    app.status_label = tk.Label(
        bottom_frame,
        textvariable=app.status_var,
        font=app.cell_font,
        bg="#FFFFFF",
        fg=PALETTE["text_sub"],
        anchor="w",
        padx=14,
        pady=5,
    )
    app.status_label.pack(fill="x")


def refresh_folder_summary(app) -> None:
    n = len(app.target_folders)
    app.w_btn_manage_dirs.configure(text=app.tr("btn_manage_dirs", n=n))
    if n == 0:
        app.folder_summary_var.set(app.tr("folder_none_selected"))
        app.w_lbl_folder_summary.configure(fg=PALETTE["text_muted"])
    elif n == 1:
        app.folder_summary_var.set(app.target_folders[0])
        app.w_lbl_folder_summary.configure(fg=PALETTE["text"])
    else:
        app.folder_summary_var.set(app.tr("folder_multi_summary", first=app.target_folders[0], n=n))
        app.w_lbl_folder_summary.configure(fg=PALETTE["text"])


def apply_app_language(app, animate_cols: bool = True) -> None:
    tr = app.tr
    app.root.title(tr("app_title"))
    app.w_btn_lang.configure(text=tr("lang_btn"))
    app.w_btn_add_dir.configure(text=tr("btn_add_dir"))
    app.w_btn_export.configure(text=tr("btn_export"))
    app.w_btn_settings.configure(
        text=tr("btn_settings_open" if app.w_settings_drawer.is_open else "btn_settings")
    )
    app.btn_scan.configure(text=tr("btn_scan"))
    app.btn_stop.configure(text=tr("btn_stop"))

    app.w_mode_segment.set_options([
        (
            SCAN_MODE_FAST,
            tr("scan_mode_fast"),
            app.icons.get("bolt", 16, "default"),
            app.icons.get("bolt", 16, "active"),
        ),
        (
            SCAN_MODE_FULL,
            tr("scan_mode_full"),
            app.icons.get("shield_check", 16, "default"),
            app.icons.get("shield_check", 16, "active"),
        ),
    ])

    app.w_lbl_dirs_title.configure(text=tr("sec1_title"))
    app.w_btn_rm_dir.configure(text=tr("btn_rm_dir"))
    app.w_btn_clr_dir.configure(text=tr("btn_clr_dir"))
    refresh_folder_summary(app)

    app.w_lbl_sec_ext.configure(text=tr("settings_sec_ext"))
    app.w_lbl_sec_img.configure(text=tr("settings_sec_img"))
    app.w_lbl_engine.configure(text=tr("engine_pil") if HAS_PILLOW else tr("engine_std"))
    app.w_lbl_img_ext.configure(text=tr("lbl_img_ext"))
    app.w_lbl_xls_ext.configure(text=tr("lbl_xls_ext"))
    app.w_lbl_cus_ext.configure(text=tr("lbl_cus_ext"))
    app.w_chk_temp.configure(text=tr("chk_ignore_temp"))

    app.w_chk_corrupt.configure(text=tr("chk_corrupt"))
    app.w_chk_comp.configure(text=tr("chk_compress"))
    app.w_chk_meta.configure(text=tr("chk_meta"))
    app.w_lbl_res_th.configure(text=tr("lbl_res_thresh"))
    app.w_lbl_bpp_th.configure(text=tr("lbl_bpp_thresh"))
    app.w_btn_recomp.configure(text=tr("btn_recompute"))

    app.w_lbl_align.configure(text=tr("lbl_align"))
    align_idx = max(0, app.align_combo.current())
    app.align_combo["values"] = [tr(f"align_{k}") for k in ALIGN_KEYS]
    app.align_combo.current(align_idx)
    app.w_chk_autofit.configure(text=tr("autofit_chk"))
    app.w_btn_autofit.configure(text=tr("autofit_btn"))
    app.w_chk_only_sp.configure(text=tr("chk_only_special_dir"))

    app.w_search_placeholder.configure(text=tr("search_placeholder"))
    app.cat_combo.set_prefix(tr("lbl_cat_filter"))
    cat_idx = max(0, app.cat_combo.current())
    app.cat_combo["values"] = [tr(f"filter_{k}") for k in FILTER_KEYS]
    app.cat_combo.current(cat_idx)

    app._refresh_clean_buttons()

    app.notebook.tab(app.tree_panel, text=tr("tab_tree"))
    app.notebook.tab(app.tab_folders, text=tr("tab_folders"))
    app.notebook.tab(app.tab_files, text=tr("tab_files"))
    app.tree_panel.apply_language()
    app._refresh_tree_headers()

    if not app.all_files and not app.tree_index.nodes and not app.is_scanning:
        app._set_status_smooth(tr("st_ready"), pulse_bg="#EEF2FF" if animate_cols else None)
        if animate_cols:
            app.auto_fit_all_trees(animate=True)
