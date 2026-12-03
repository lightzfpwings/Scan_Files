"""Custom smooth rounded Canvas controls: RoundedButton, SegmentedControl, SmoothTabNotebook, SmoothDrawer."""

from __future__ import annotations

import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
from typing import Callable

from .ui_checkbox import RoundedCheckbox
from .ui_dropdown import RoundedDropdown
from .ui_pill import RoundedPathBox, RoundedSearchBox, draw_pill_background, draw_rounded_rect
from .ui_theme import PALETTE
from .ui_widgets import ease_out_quart, ease_out_quint, lerp_hex_color

__all__ = [
    "RoundedButton",
    "RoundedCheckbox",
    "RoundedDropdown",
    "RoundedPathBox",
    "RoundedSearchBox",
    "SegmentedControl",
    "SmoothDrawer",
    "SmoothTabNotebook",
    "draw_pill_background",
    "draw_rounded_rect",
]


_BUTTON_VARIANTS: dict[str, dict[str, str]] = {
    "primary": {
        "bg": PALETTE["primary"],
        "hover_bg": PALETTE["primary_hover"],
        "press_bg": PALETTE["primary_press"],
        "border": PALETTE["primary"],
        "hover_border": PALETTE["primary_hover"],
        "fg": "#FFFFFF",
        "disabled_bg": "#A5B4FC",
        "disabled_border": "#A5B4FC",
        "disabled_fg": "#EEF2FF",
    },
    "secondary": {
        "bg": "#FFFFFF",
        "hover_bg": "#F6F8FF",
        "press_bg": "#EEF2FF",
        "border": "#D8DDE8",
        "hover_border": "#B8C4DE",
        "fg": PALETTE["text"],
        "disabled_bg": "#F4F6FA",
        "disabled_border": "#E5E8F0",
        "disabled_fg": "#A0A8B8",
    },
    "subtle": {
        "bg": "#F7F8FC",
        "hover_bg": "#EEF2FF",
        "press_bg": "#E0E7FF",
        "border": "#E2E6F0",
        "hover_border": "#C7D2FE",
        "fg": PALETTE["text_sub"],
        "disabled_bg": "#F8F9FC",
        "disabled_border": "#ECEEF4",
        "disabled_fg": "#A6AFBE",
    },
    "active_subtle": {
        "bg": "#EEF2FF",
        "hover_bg": "#E0E7FF",
        "press_bg": "#C7D2FE",
        "border": "#C7D2FE",
        "hover_border": "#A5B4FC",
        "fg": PALETTE["primary"],
        "disabled_bg": "#F8F9FC",
        "disabled_border": "#ECEEF4",
        "disabled_fg": "#A6AFBE",
    },
    "danger": {
        "bg": PALETTE["danger_soft"],
        "hover_bg": PALETTE["danger_hover"],
        "press_bg": "#FECDD3",
        "border": PALETTE["danger_border"],
        "hover_border": "#FDA4AF",
        "fg": PALETTE["danger"],
        "disabled_bg": "#FFF5F6",
        "disabled_border": "#FDE2E4",
        "disabled_fg": "#DCA3AF",
    },
    "warn": {
        "bg": PALETTE["warn_soft"],
        "hover_bg": PALETTE["warn_hover"],
        "press_bg": "#FDE68A",
        "border": PALETTE["warn_border"],
        "hover_border": "#FCD34D",
        "fg": PALETTE["warn"],
        "disabled_bg": "#FFFDF5",
        "disabled_border": "#FEF3C7",
        "disabled_fg": "#D4B483",
    },
}


class RoundedButton(tk.Canvas):
    """4x anti-aliased rounded-pill button with aligned icon, uniform typography, and 160Hz transitions."""

    def __init__(
        self,
        master: tk.Misc,
        text: str = "",
        image: tk.PhotoImage | None = None,
        command: Callable[[], None] | None = None,
        variant: str = "secondary",
        font: tkfont.Font | None = None,
        height: int = 34,
        radius: int | None = None,
        pad_x: int = 12,
        min_width: int = 0,
        state: str = "normal",
        dpi_scale: float = 1.0,
        fixed_height: bool = False,
        frame_ms: int = 6,
        parent_bg: str | None = None,
    ) -> None:
        if parent_bg is None:
            try:
                parent_bg = master.cget("background")
            except tk.TclError:
                parent_bg = PALETTE["card_bg"]
        self._dpi = max(1.0, min(2.5, dpi_scale))
        if not fixed_height and font is not None:
            height = max(height, font.metrics("linespace") + max(10, round(12 * self._dpi)))
        if height % 2 != 0:
            height += 1
        super().__init__(
            master,
            height=height,
            bg=parent_bg or PALETTE["card_bg"],
            highlightthickness=0,
            bd=0,
            cursor="hand2" if state == "normal" else "arrow",
        )
        self._text = text
        self._image = image
        self._command = command
        self._variant = variant
        self._font = font
        self._height = height
        self._radius = radius if radius is not None else max(8, round(10 * self._dpi))
        self._pad_x = pad_x
        self._min_width = min_width
        self._stroke_w = max(1.0, min(1.6, round(self._dpi * 0.95, 2)))
        self._gap = max(5, round(6 * self._dpi))
        self._frame_ms = frame_ms
        self._state = state

        self._hover_t = 0.0
        self._pressed = False
        self._anim_job: str | None = None
        self._photo_refs: list[tk.PhotoImage] = []

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Configure>", lambda _e: self._redraw())
        self._update_width()
        self._redraw()

    def _update_width(self) -> None:
        tw = self._font.measure(self._text) if (self._font and self._text) else len(self._text) * 8
        iw = (self._image.width() + (self._gap if self._text else 0)) if self._image is not None else 0
        extra = max(4, round(4 * self._dpi))
        req_w = max(self._min_width, self._pad_x * 2 + iw + tw + extra)
        super().configure(width=req_w)

    def configure(self, cnf=None, **kw):  # type: ignore[override]
        changed = False
        if "text" in kw:
            self._text = str(kw.pop("text"))
            changed = True
        if "image" in kw:
            self._image = kw.pop("image")
            changed = True
        if "command" in kw:
            self._command = kw.pop("command")
        if "variant" in kw:
            self._variant = str(kw.pop("variant"))
            changed = True
        if "state" in kw:
            self._state = str(kw.pop("state"))
            super().configure(cursor="hand2" if self._state == "normal" else "arrow")
            if self._state != "normal":
                self._hover_t = 0.0
                self._pressed = False
            changed = True
        if kw or cnf:
            super().configure(cnf, **kw)
        if changed:
            self._update_width()
            self._redraw()

    config = configure

    def cget(self, key: str):  # type: ignore[override]
        if key == "state":
            return self._state
        if key == "text":
            return self._text
        return super().cget(key)

    def _animate_hover(self, target: float, dur_ms: int) -> None:
        if self._anim_job is not None:
            try:
                self.after_cancel(self._anim_job)
            except tk.TclError:
                pass
            self._anim_job = None
        start = self._hover_t
        if abs(target - start) < 0.01:
            self._hover_t = target
            self._redraw()
            return
        t0 = time.perf_counter()
        dur_s = max(0.04, (dur_ms / 1000.0) * abs(target - start))

        def _tick() -> None:
            if not self.winfo_exists():
                self._anim_job = None
                return
            p = min(1.0, (time.perf_counter() - t0) / dur_s)
            self._hover_t = start + (target - start) * ease_out_quart(p)
            self._redraw()
            if p < 1.0:
                self._anim_job = self.after(self._frame_ms, _tick)
            else:
                self._anim_job = None

        self._anim_job = self.after(self._frame_ms, _tick)

    def _on_enter(self, _e) -> None:
        if self._state == "normal":
            self._animate_hover(1.0, 150)

    def _on_leave(self, _e) -> None:
        self._pressed = False
        if self._state == "normal":
            self._animate_hover(0.0, 210)

    def _on_press(self, _e) -> None:
        if self._state == "normal":
            self._pressed = True
            self._redraw()

    def _on_release(self, event) -> None:
        was_pressed = self._pressed
        self._pressed = False
        self._redraw()
        if was_pressed and self._state == "normal" and self._command is not None:
            if 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height():
                self._command()

    def _redraw(self) -> None:
        if not self.winfo_exists():
            return
        cur_w = self.winfo_width()
        w = cur_w if cur_w > 4 else int(self.cget("width"))
        h = self._height
        self.delete("all")
        self._photo_refs.clear()
        v = _BUTTON_VARIANTS.get(self._variant, _BUTTON_VARIANTS["secondary"])

        qt = round(self._hover_t * 14) / 14.0
        if self._state != "normal":
            bg, border, fg = v["disabled_bg"], v["disabled_border"], v["disabled_fg"]
        elif self._pressed:
            bg, border, fg = v["press_bg"], v["hover_border"], v["fg"]
        else:
            bg = lerp_hex_color(v["bg"], v["hover_bg"], qt)
            border = lerp_hex_color(v["border"], v["hover_border"], qt)
            fg = v["fg"]

        draw_pill_background(
            self,
            0,
            0,
            w,
            h,
            self._radius,
            fill=bg,
            outline=border,
            stroke_w=self._stroke_w,
            photo_refs=self._photo_refs,
        )

        cy = h / 2.0
        tw = self._font.measure(self._text) if (self._font and self._text) else 0
        iw = self._image.width() if self._image is not None else 0
        gap = self._gap if (iw and self._text) else 0
        total = iw + gap + tw
        x = (w - total) / 2.0

        if self._image is not None:
            self.create_image(x + iw / 2.0, cy, image=self._image, anchor="center")
            x += iw + gap
        if self._text:
            self.create_text(x, cy, text=self._text, fill=fg, font=self._font, anchor="w")


class SegmentedControl(tk.Canvas):
    """Animated 4x anti-aliased rounded segmented pill with gliding concentric white thumb."""

    def __init__(
        self,
        master: tk.Misc,
        variable: tk.StringVar,
        options: list[tuple[str, str, tk.PhotoImage | None, tk.PhotoImage | None]],
        command: Callable[[], None] | None = None,
        font: tkfont.Font | None = None,
        hdr_font: tkfont.Font | None = None,
        height: int = 34,
        radius: int | None = None,
        min_seg_w: int = 86,
        seg_pad: int = 20,
        dpi_scale: float = 1.0,
        fixed_height: bool = False,
        frame_ms: int = 6,
        parent_bg: str = PALETTE["card_bg"],
    ) -> None:
        self._dpi = max(1.0, min(2.5, dpi_scale))
        ref_font = hdr_font or font
        if not fixed_height and ref_font is not None:
            height = max(height, ref_font.metrics("linespace") + max(10, round(12 * self._dpi)))
        if height % 2 != 0:
            height += 1
        super().__init__(master, height=height, bg=parent_bg, highlightthickness=0, bd=0, cursor="hand2")
        self._var = variable
        self._seg_items = options
        self._command = command
        self._font = font
        self._hdr_font = hdr_font or font
        self._height = height
        self._outer_r = radius if radius is not None else max(9, round(10 * self._dpi))
        self._inset = max(3, round(3 * self._dpi))
        self._inner_r = max(4, self._outer_r - self._inset)
        self._stroke_w = max(1.0, min(1.6, round(self._dpi * 0.95, 2)))
        self._gap = max(5, round(6 * self._dpi))
        self._min_seg_w = round(min_seg_w * self._dpi) if dpi_scale > 1.05 and min_seg_w <= 100 else min_seg_w
        self._seg_pad = round(seg_pad * self._dpi) if dpi_scale > 1.05 and seg_pad <= 28 else seg_pad
        self._frame_ms = frame_ms
        self._state = "normal"

        self._seg_bounds: list[tuple[float, float]] = []
        self._thumb_x0 = float(self._inset)
        self._thumb_x1 = float(self._inset + self._min_seg_w)
        self._initialized = False
        self._anim_job: str | None = None
        self._hover_idx = -1
        self._photo_refs: list[tk.PhotoImage] = []

        self.bind("<Button-1>", self._on_click)
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", self._on_leave)
        self._var.trace_add("write", lambda *_: self._sync_to_var(animate=True))
        self._recompute_layout()
        self._sync_to_var(animate=False)

    def set_options(self, options: list[tuple[str, str, tk.PhotoImage | None, tk.PhotoImage | None]]) -> None:
        self._seg_items = options
        self._recompute_layout()
        self._sync_to_var(animate=False)

    def configure(self, cnf=None, **kw):  # type: ignore[override]
        if "state" in kw:
            self._state = str(kw.pop("state"))
            super().configure(cursor="hand2" if self._state == "normal" else "arrow")
            self._redraw()
        if kw or cnf:
            super().configure(cnf, **kw)

    config = configure

    def _recompute_layout(self) -> None:
        self._seg_bounds.clear()
        x = float(self._inset)
        for _val, text, icon_off, _icon_on in self._seg_items:
            tw = self._hdr_font.measure(text) if self._hdr_font else len(text) * 8
            iw = (icon_off.width() + self._gap) if icon_off is not None else 0
            seg_w = max(self._min_seg_w, iw + tw + self._seg_pad)
            self._seg_bounds.append((x, x + seg_w))
            x += seg_w
        super().configure(width=int(round(x + self._inset)))

    def _active_index(self) -> int:
        cur = self._var.get()
        for i, (val, *_) in enumerate(self._seg_items):
            if val == cur:
                return i
        return 0

    def _sync_to_var(self, animate: bool = True) -> None:
        if not self._seg_bounds:
            return
        idx = self._active_index()
        tx0, tx1 = self._seg_bounds[idx]
        if not animate or not self._initialized:
            self._thumb_x0, self._thumb_x1 = tx0, tx1
            self._initialized = True
            self._redraw()
            return
        if self._anim_job is not None:
            try:
                self.after_cancel(self._anim_job)
            except tk.TclError:
                pass
            self._anim_job = None
        sx0, sx1 = self._thumb_x0, self._thumb_x1
        t0 = time.perf_counter()
        dur_s = 0.24

        def _tick() -> None:
            if not self.winfo_exists():
                self._anim_job = None
                return
            p = min(1.0, (time.perf_counter() - t0) / dur_s)
            e = ease_out_quint(p)
            self._thumb_x0 = sx0 + (tx0 - sx0) * e
            self._thumb_x1 = sx1 + (tx1 - sx1) * e
            self._redraw()
            if p < 1.0:
                self._anim_job = self.after(self._frame_ms, _tick)
            else:
                self._anim_job = None

        self._anim_job = self.after(self._frame_ms, _tick)

    def _hit_index(self, x: int) -> int:
        for i, (x0, x1) in enumerate(self._seg_bounds):
            if x0 <= x <= x1:
                return i
        return -1

    def _on_click(self, event) -> None:
        if self._state != "normal":
            return
        idx = self._hit_index(event.x)
        if 0 <= idx < len(self._seg_items):
            val = self._seg_items[idx][0]
            if val != self._var.get():
                self._var.set(val)
                if self._command is not None:
                    self._command()

    def _on_motion(self, event) -> None:
        if self._state != "normal":
            return
        idx = self._hit_index(event.x)
        if idx != self._hover_idx:
            self._hover_idx = idx
            self._redraw()

    def _on_leave(self, _event) -> None:
        if self._hover_idx != -1:
            self._hover_idx = -1
            self._redraw()

    def _redraw(self) -> None:
        if not self.winfo_exists() or not self._seg_bounds:
            return
        w = int(self.cget("width"))
        h = self._height
        self.delete("all")
        self._photo_refs.clear()

        # Soft 4x anti-aliased rounded track
        draw_pill_background(
            self,
            0,
            0,
            w,
            h,
            self._outer_r,
            fill=PALETTE["pill_track"],
            outline="#DDE3EE",
            stroke_w=self._stroke_w,
            photo_refs=self._photo_refs,
        )

        active_idx = self._active_index()
        # Subtle rounded hover tint on inactive hovered segment
        if 0 <= self._hover_idx < len(self._seg_bounds) and self._hover_idx != active_idx and self._state == "normal":
            hx0, hx1 = self._seg_bounds[self._hover_idx]
            draw_pill_background(
                self,
                hx0,
                self._inset,
                hx1,
                h - self._inset,
                self._inner_r,
                fill="#E5E9F3",
                outline="",
                stroke_w=0,
                photo_refs=self._photo_refs,
            )

        # Sliding elevated concentric white pill thumb
        draw_pill_background(
            self,
            self._thumb_x0,
            self._inset,
            self._thumb_x1,
            h - self._inset,
            self._inner_r,
            fill="#FFFFFF",
            outline="#D4DCEC",
            stroke_w=self._stroke_w,
            photo_refs=self._photo_refs,
        )

        cy = h / 2.0
        for i, (_val, text, icon_off, icon_on) in enumerate(self._seg_items):
            x0, x1 = self._seg_bounds[i]
            is_act = i == active_idx
            icon = icon_on if is_act else icon_off
            fnt = self._hdr_font if is_act else self._font
            fg = PALETTE["primary"] if is_act else (PALETTE["text"] if i == self._hover_idx else PALETTE["text_sub"])
            if self._state != "normal":
                fg = PALETTE["text_faint"]

            tw = fnt.measure(text) if fnt else 0
            iw = icon.width() if icon is not None else 0
            gap = self._gap if (iw and text) else 0
            cx = (x0 + x1) / 2.0 - (iw + gap + tw) / 2.0
            if icon is not None:
                self.create_image(cx + iw / 2.0, cy, image=icon, anchor="center")
                cx += iw + gap
            self.create_text(cx, cy, text=text, fill=fg, font=fnt, anchor="w")


class SmoothTabNotebook(ttk.Frame):
    """Modern frameless Notebook with crisp 16px icons and pixel-accurate gliding rounded indicator."""

    def __init__(
        self,
        master: tk.Misc,
        font: tkfont.Font,
        hdr_font: tkfont.Font,
        dpi_scale: float = 1.0,
        frame_ms: int = 6,
    ) -> None:
        super().__init__(master, style="Card.TFrame")
        self._font = font
        self._hdr_font = hdr_font
        self._dpi = max(1.0, min(2.5, dpi_scale))
        self._frame_ms = frame_ms

        self._pages: list[dict] = []
        self._active_idx = 0
        self._hover_idx = -1
        self._tab_bounds: list[tuple[float, float]] = []
        self._ind_x0 = 0.0
        self._ind_x1 = 0.0
        self._ind_initialized = False
        self._anim_job: str | None = None
        self._change_callbacks: list[Callable] = []
        self._photo_refs: list[tk.PhotoImage] = []

        self.tab_bar_h = max(round(40 * self._dpi), hdr_font.metrics("linespace") + round(22 * self._dpi))
        self.tab_bar = tk.Canvas(self, height=self.tab_bar_h, bg="#FFFFFF", highlightthickness=0, bd=0, cursor="hand2")
        self.tab_bar.pack(fill="x")
        self.tab_bar.bind("<Button-1>", self._on_tab_click)
        self.tab_bar.bind("<Motion>", self._on_tab_motion)
        self.tab_bar.bind("<Leave>", self._on_tab_leave)
        self.tab_bar.bind("<Configure>", lambda _e: self._redraw_bar())

        self.content = ttk.Frame(self, style="Card.TFrame")
        self.content.pack(fill="both", expand=True)

    # ---- ttk.Notebook compatible API ----
    def add(
        self,
        widget: tk.Widget,
        text: str = "",
        icon_inactive: tk.PhotoImage | None = None,
        icon_active: tk.PhotoImage | None = None,
    ) -> None:
        self._pages.append({
            "widget": widget,
            "id": str(widget),
            "text": text,
            "icon_off": icon_inactive,
            "icon_on": icon_active,
        })
        self._recompute_bounds()
        if len(self._pages) == 1:
            widget.pack(in_=self.content, fill="both", expand=True)
            self._sync_indicator(animate=False)
        else:
            self._redraw_bar()

    def tabs(self) -> tuple[str, ...]:
        return tuple(p["id"] for p in self._pages)

    def tab(self, tab_id, option: str | None = None, **kw):
        idx = self.index(tab_id)
        page = self._pages[idx]
        if "text" in kw:
            page["text"] = kw["text"]
            self._recompute_bounds()
            self._sync_indicator(animate=False)
        if option == "text":
            return page["text"]
        return None

    def index(self, tab_id) -> int:
        if isinstance(tab_id, int):
            return tab_id
        s = str(tab_id)
        for i, p in enumerate(self._pages):
            if p["id"] == s or p["widget"] is tab_id:
                return i
        return 0

    def select(self, tab_id=None):
        if tab_id is None:
            return self._pages[self._active_idx]["id"] if self._pages else ""
        idx = self.index(tab_id)
        if idx == self._active_idx or not (0 <= idx < len(self._pages)):
            return self._pages[self._active_idx]["id"]
        self._pages[self._active_idx]["widget"].pack_forget()
        self._active_idx = idx
        self._pages[self._active_idx]["widget"].pack(in_=self.content, fill="both", expand=True)
        self._sync_indicator(animate=True)
        self.event_generate("<<NotebookTabChanged>>")
        for cb in self._change_callbacks:
            cb(None)
        return self._pages[self._active_idx]["id"]

    def bind(self, sequence=None, func=None, add=None):  # type: ignore[override]
        if sequence == "<<NotebookTabChanged>>" and func is not None:
            self._change_callbacks.append(func)
            return None
        return super().bind(sequence, func, add)

    def _recompute_bounds(self) -> None:
        self._tab_bounds.clear()
        x = float(round(12 * self._dpi))
        gap = max(6, round(7 * self._dpi))
        pad = round(30 * self._dpi)
        step = float(round(6 * self._dpi))
        for p in self._pages:
            tw = self._hdr_font.measure(p["text"].strip())
            iw = (p["icon_off"].width() + gap) if p["icon_off"] is not None else 0
            tab_w = iw + tw + pad
            self._tab_bounds.append((x, x + tab_w))
            x += tab_w + step

    def _sync_indicator(self, animate: bool = True) -> None:
        if not self._tab_bounds or not (0 <= self._active_idx < len(self._tab_bounds)):
            return
        tx0, tx1 = self._tab_bounds[self._active_idx]
        inset = float(round(8 * self._dpi))
        tx0 += inset
        tx1 -= inset
        if not animate or not self._ind_initialized:
            self._ind_x0, self._ind_x1 = tx0, tx1
            self._ind_initialized = True
            self._redraw_bar()
            return
        if self._anim_job is not None:
            try:
                self.tab_bar.after_cancel(self._anim_job)
            except tk.TclError:
                pass
            self._anim_job = None
        sx0, sx1 = self._ind_x0, self._ind_x1
        t0 = time.perf_counter()
        dur_s = 0.25

        def _tick() -> None:
            if not self.tab_bar.winfo_exists():
                self._anim_job = None
                return
            p = min(1.0, (time.perf_counter() - t0) / dur_s)
            e = ease_out_quint(p)
            self._ind_x0 = sx0 + (tx0 - sx0) * e
            self._ind_x1 = sx1 + (tx1 - sx1) * e
            self._redraw_bar()
            if p < 1.0:
                self._anim_job = self.tab_bar.after(self._frame_ms, _tick)
            else:
                self._anim_job = None

        self._anim_job = self.tab_bar.after(self._frame_ms, _tick)

    def _hit_tab(self, x: int) -> int:
        for i, (x0, x1) in enumerate(self._tab_bounds):
            if x0 <= x <= x1:
                return i
        return -1

    def _on_tab_click(self, event) -> None:
        idx = self._hit_tab(event.x)
        if 0 <= idx < len(self._pages):
            self.select(idx)

    def _on_tab_motion(self, event) -> None:
        idx = self._hit_tab(event.x)
        if idx != self._hover_idx:
            self._hover_idx = idx
            self._redraw_bar()

    def _on_tab_leave(self, _event) -> None:
        if self._hover_idx != -1:
            self._hover_idx = -1
            self._redraw_bar()

    def _redraw_bar(self) -> None:
        if not self.tab_bar.winfo_exists():
            return
        w = max(self.tab_bar.winfo_width(), 200)
        h = self.tab_bar_h
        self.tab_bar.delete("all")
        self._photo_refs.clear()
        self.tab_bar.create_line(0, h - 1, w, h - 1, fill=PALETTE["divider"], width=1)

        pad_y = max(5, round(5 * self._dpi))
        tab_r = max(7, round(8 * self._dpi))
        gap = max(6, round(7 * self._dpi))
        cy = (h - 2) / 2.0
        for i, p in enumerate(self._pages):
            x0, x1 = self._tab_bounds[i]
            is_act = i == self._active_idx
            is_hov = i == self._hover_idx
            if is_act:
                draw_pill_background(
                    self.tab_bar,
                    x0,
                    pad_y,
                    x1,
                    h - pad_y - 1,
                    tab_r,
                    fill=PALETTE["primary_soft"],
                    photo_refs=self._photo_refs,
                )
            elif is_hov:
                draw_pill_background(
                    self.tab_bar,
                    x0,
                    pad_y,
                    x1,
                    h - pad_y - 1,
                    tab_r,
                    fill="#F4F6FA",
                    photo_refs=self._photo_refs,
                )

            icon = p["icon_on"] if is_act else p["icon_off"]
            fnt = self._hdr_font if is_act else self._font
            fg = PALETTE["primary"] if is_act else (PALETTE["text"] if is_hov else PALETTE["text_sub"])
            label = p["text"].strip()
            tw = fnt.measure(label)
            iw = icon.width() if icon is not None else 0
            g = gap if (iw and label) else 0
            cx = (x0 + x1) / 2.0 - (iw + g + tw) / 2.0
            if icon is not None:
                self.tab_bar.create_image(cx + iw / 2.0, cy, image=icon, anchor="center")
                cx += iw + g
            self.tab_bar.create_text(cx, cy, text=label, fill=fg, font=fnt, anchor="w")

        # Smooth rounded pill underline indicator
        if self._ind_x1 > self._ind_x0 + 4:
            ind_h = max(3, round(3 * self._dpi))
            draw_rounded_rect(
                self.tab_bar, self._ind_x0, h - ind_h - 0.5, self._ind_x1, h - 0.5, ind_h / 2.0, fill=PALETTE["primary"]
            )


class SmoothDrawer(tk.Frame):
    """Collapsible drawer container with silky height expand/collapse easing."""

    def __init__(self, master: tk.Misc, frame_ms: int = 6) -> None:
        super().__init__(master, bg=PALETTE["app_bg"], height=0)
        self.pack_propagate(False)
        self._frame_ms = frame_ms
        self._is_open = False
        self._cur_h = 0.0
        self._anim_job: str | None = None
        self.inner = tk.Frame(self, bg=PALETTE["app_bg"])
        self.inner.pack(fill="x", anchor="n")

    @property
    def is_open(self) -> bool:
        return self._is_open

    def set_open(self, open_state: bool, animate: bool = True) -> None:
        self._is_open = bool(open_state)
        if self._anim_job is not None:
            try:
                self.after_cancel(self._anim_job)
            except tk.TclError:
                pass
            self._anim_job = None

        self.inner.update_idletasks()
        target_h = float(self.inner.winfo_reqheight() + 6) if self._is_open else 0.0

        if self._is_open and not self.winfo_ismapped():
            self.configure(height=max(1, round(self._cur_h)))
            self.pack(fill="x")

        if not animate:
            self._cur_h = target_h
            if self._is_open:
                self.configure(height=int(target_h))
            else:
                self.configure(height=0)
                self.pack_forget()
            return

        start_h = self._cur_h
        if abs(target_h - start_h) < 1.0:
            self._cur_h = target_h
            if not self._is_open:
                self.pack_forget()
            return

        t0 = time.perf_counter()
        dur_s = 0.22

        def _tick() -> None:
            if not self.winfo_exists():
                self._anim_job = None
                return
            p = min(1.0, (time.perf_counter() - t0) / dur_s)
            self._cur_h = start_h + (target_h - start_h) * ease_out_quart(p)
            self.configure(height=max(1, round(self._cur_h)))
            if p < 1.0:
                self._anim_job = self.after(self._frame_ms, _tick)
            else:
                self._anim_job = None
                if not self._is_open:
                    self.configure(height=0)
                    self.pack_forget()
                else:
                    self.configure(height=int(target_h))

        self._anim_job = self.after(self._frame_ms, _tick)
