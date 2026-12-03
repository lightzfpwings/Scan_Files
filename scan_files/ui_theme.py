"""Refined Nordic-Alabaster & Calm Indigo-Sapphire design system for Scan_Files."""

from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

PALETTE = {
    # Surfaces & Neutrals (Warm alabaster canvas + pure elevated cards)
    "app_bg": "#F5F6FA",
    "card_bg": "#FFFFFF",
    "card_border": "#E4E7EE",
    "card_shadow": "#E8ECF4",
    "subtle_bg": "#F8F9FC",
    "pill_track": "#EEF1F6",
    "divider": "#EAECEF",
    # Text hierarchy (soft charcoal, never harsh pure black)
    "text": "#1E2433",
    "text_sub": "#4B5568",
    "text_muted": "#7C869B",
    "text_faint": "#9CA6B8",
    # Primary Accent: Calm Indigo-Sapphire (Linear / Arc inspired)
    "primary": "#4F6BED",
    "primary_hover": "#3E5AE0",
    "primary_press": "#334BC8",
    "primary_soft": "#EEF2FF",
    "primary_soft_hover": "#E0E7FF",
    "primary_border": "#C7D2FE",
    # Semantic Soft Status Tints
    "danger": "#BE123C",
    "danger_soft": "#FFF1F2",
    "danger_hover": "#FFE4E6",
    "danger_border": "#FECDD3",
    "warn": "#B45309",
    "warn_soft": "#FFFBEB",
    "warn_hover": "#FEF3C7",
    "warn_border": "#FDE68A",
    "success": "#047857",
    "success_soft": "#ECFDF5",
    # Table selection & hover
    "select_bg": "#E8EEFF",
    "select_fg": "#1E2433",
    "hover_bg": "#F5F7FF",
}


def apply_modern_theme(root: tk.Tk, cell_font: tkfont.Font, hdr_font: tkfont.Font) -> ttk.Style:
    """Configure a refined, cohesive light theme on ttk widgets."""
    root.configure(bg=PALETTE["app_bg"])
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    row_h = max(30, cell_font.metrics("linespace") + 12)

    style.configure(".", font=cell_font, background=PALETTE["app_bg"], foreground=PALETTE["text"])
    style.configure("TFrame", background=PALETTE["app_bg"])
    style.configure("Card.TFrame", background=PALETTE["card_bg"])
    style.configure("Subtle.TFrame", background=PALETTE["subtle_bg"])
    style.configure("TLabel", background=PALETTE["app_bg"], foreground=PALETTE["text"], font=cell_font)
    style.configure("Card.TLabel", background=PALETTE["card_bg"], foreground=PALETTE["text"], font=cell_font)
    style.configure("CardTitle.TLabel", background=PALETTE["card_bg"], foreground=PALETTE["text"], font=hdr_font)
    style.configure("Muted.TLabel", background=PALETTE["card_bg"], foreground=PALETTE["text_muted"], font=cell_font)
    style.configure("AppMuted.TLabel", background=PALETTE["app_bg"], foreground=PALETTE["text_muted"], font=cell_font)

    # Clean fallback ttk buttons (used inside modal clean dialog etc.)
    style.configure(
        "TButton",
        font=cell_font,
        background=PALETTE["card_bg"],
        foreground=PALETTE["text"],
        bordercolor="#D8DDE8",
        lightcolor=PALETTE["card_bg"],
        darkcolor=PALETTE["card_bg"],
        relief="solid",
        borderwidth=1,
        padding=(10, 5),
        focuscolor="none",
    )
    style.map(
        "TButton",
        background=[("disabled", "#F3F4F8"), ("pressed", "#E6EAF2"), ("active", "#F7F8FC")],
        foreground=[("disabled", "#A0A8B8")],
        bordercolor=[("active", "#BFC7D8"), ("disabled", "#E6E9F0")],
    )

    style.configure(
        "Tool.TButton",
        font=cell_font,
        background=PALETTE["subtle_bg"],
        foreground=PALETTE["text_sub"],
        bordercolor="#E2E6EF",
        lightcolor=PALETTE["subtle_bg"],
        darkcolor=PALETTE["subtle_bg"],
        relief="solid",
        borderwidth=1,
        padding=(8, 4),
        focuscolor="none",
    )
    style.map(
        "Tool.TButton",
        background=[("disabled", "#F8F9FC"), ("pressed", "#E8ECF5"), ("active", PALETTE["primary_soft"])],
        foreground=[("disabled", "#A0A8B8"), ("active", PALETTE["primary"])],
        bordercolor=[("active", PALETTE["primary_border"])],
    )

    # Checkbuttons & Radiobuttons
    for prefix, bg in (("", PALETTE["app_bg"]), ("Card.", PALETTE["card_bg"]), ("Subtle.", PALETTE["subtle_bg"])):
        style.configure(
            f"{prefix}TCheckbutton",
            background=bg,
            foreground=PALETTE["text"],
            font=cell_font,
            indicatorcolor="#FFFFFF",
            indicatorbackground="#FFFFFF",
            focuscolor="none",
            padding=(3, 2),
        )
        style.map(
            f"{prefix}TCheckbutton",
            background=[("active", bg)],
            foreground=[("disabled", PALETTE["text_faint"])],
            indicatorcolor=[("selected", PALETTE["primary"]), ("active", PALETTE["primary_soft"])],
        )

        style.configure(
            f"{prefix}TRadiobutton",
            background=bg,
            foreground=PALETTE["text"],
            font=cell_font,
            indicatorcolor="#FFFFFF",
            focuscolor="none",
            padding=(4, 2),
        )
        style.map(
            f"{prefix}TRadiobutton",
            background=[("active", bg)],
            foreground=[("disabled", PALETTE["text_faint"])],
            indicatorcolor=[("selected", PALETTE["primary"])],
        )

    # Inputs & Comboboxes
    style.configure(
        "TEntry",
        fieldbackground="#FFFFFF",
        foreground=PALETTE["text"],
        bordercolor="#D8DDE8",
        lightcolor="#FFFFFF",
        darkcolor="#FFFFFF",
        insertcolor=PALETTE["primary"],
        padding=(8, 5),
    )
    style.map("TEntry", bordercolor=[("focus", PALETTE["primary"]), ("disabled", "#E5E8F0")])

    style.configure(
        "TCombobox",
        fieldbackground="#FFFFFF",
        background=PALETTE["subtle_bg"],
        foreground=PALETTE["text"],
        bordercolor="#D8DDE8",
        lightcolor="#FFFFFF",
        darkcolor="#FFFFFF",
        arrowcolor=PALETTE["text_muted"],
        padding=(7, 4),
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", "#FFFFFF"), ("disabled", "#F3F4F8")],
        bordercolor=[("focus", PALETTE["primary"]), ("active", "#BFC7D8")],
        arrowcolor=[("active", PALETTE["primary"])],
    )

    style.configure(
        "TSpinbox",
        fieldbackground="#FFFFFF",
        background=PALETTE["subtle_bg"],
        foreground=PALETTE["text"],
        bordercolor="#D8DDE8",
        arrowcolor=PALETTE["text_muted"],
        padding=(5, 3),
    )

    # Treeview: airy 30px rows, soft header, calm indigo selection
    style.configure(
        "Treeview",
        font=cell_font,
        rowheight=row_h,
        background="#FFFFFF",
        fieldbackground="#FFFFFF",
        foreground=PALETTE["text"],
        bordercolor=PALETTE["card_border"],
        lightcolor="#FFFFFF",
        darkcolor="#FFFFFF",
        borderwidth=0,
    )
    style.map(
        "Treeview",
        background=[("selected", PALETTE["select_bg"])],
        foreground=[("selected", PALETTE["select_fg"])],
    )
    style.configure(
        "Treeview.Heading",
        font=hdr_font,
        background=PALETTE["subtle_bg"],
        foreground=PALETTE["text_sub"],
        bordercolor=PALETTE["divider"],
        lightcolor=PALETTE["subtle_bg"],
        darkcolor=PALETTE["subtle_bg"],
        relief="flat",
        padding=(8, 7),
    )
    style.map(
        "Treeview.Heading",
        background=[("active", PALETTE["primary_soft"])],
        foreground=[("active", PALETTE["primary"])],
    )

    # Subtle PanedWindow & slim modern Scrollbars
    style.configure("TPanedwindow", background=PALETTE["card_bg"])
    style.configure("Sash", sashthickness=5, gripcount=0, background="#E8ECF4")
    for orient in ("Vertical", "Horizontal"):
        style.configure(
            f"{orient}.TScrollbar",
            background="#D4DAE6",
            troughcolor="#F8F9FC",
            bordercolor="#F8F9FC",
            lightcolor="#D4DAE6",
            darkcolor="#D4DAE6",
            arrowcolor="#8B95A8",
            relief="flat",
            width=10,
        )
        style.map(f"{orient}.TScrollbar", background=[("active", "#AAB4C8"), ("pressed", "#8C98B0")])

    # Combobox popup listbox
    root.option_add("*TCombobox*Listbox.background", "#FFFFFF")
    root.option_add("*TCombobox*Listbox.foreground", PALETTE["text"])
    root.option_add("*TCombobox*Listbox.selectBackground", PALETTE["select_bg"])
    root.option_add("*TCombobox*Listbox.selectForeground", PALETTE["select_fg"])
    root.option_add("*TCombobox*Listbox.font", cell_font)

    return style


def make_card(master: tk.Misc, pad: tuple[int, int] = (12, 8)) -> tuple[tk.Frame, ttk.Frame]:
    """Create a soft 1px-bordered white card with subtle bottom elevation tint."""
    shell = tk.Frame(master, bg=PALETTE["card_shadow"], bd=0, highlightthickness=0)
    border = tk.Frame(shell, bg=PALETTE["card_border"], bd=0, highlightthickness=0)
    border.pack(fill="both", expand=True, padx=0, pady=(0, 1))
    inner = ttk.Frame(border, style="Card.TFrame", padding=pad)
    inner.pack(fill="both", expand=True, padx=1, pady=1)
    return shell, inner
