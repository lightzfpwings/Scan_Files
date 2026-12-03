"""4x supersampled anti-aliased rounded pill renderer, RoundedPathBox, and RoundedSearchBox."""

from __future__ import annotations

from collections import OrderedDict
import time
import tkinter as tk
import tkinter.font as tkfont
from typing import Callable

from .ui_theme import PALETTE
from .ui_widgets import ease_out_quart, hex_to_rgba, lerp_hex_color

try:
    from PIL import Image, ImageDraw, ImageTk
    _HAS_PIL_TK = True
except ImportError:
    _HAS_PIL_TK = False

_PILL_CACHE_MAX = 256
_PILL_CACHE: OrderedDict[tuple, tk.PhotoImage] = OrderedDict()


def draw_rounded_rect(
    canvas: tk.Canvas,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    radius: float,
    fill: str,
    outline: str = "",
    width: float = 1.0,
) -> int:
    """Vector Tk Canvas fallback for rounded rectangles when Pillow is unavailable."""
    r = max(0.0, min(radius, (x1 - x0) / 2.0, (y1 - y0) / 2.0))
    pts = [
        x0 + r, y0,
        x0 + r, y0,
        x1 - r, y0,
        x1 - r, y0,
        x1, y0,
        x1, y0 + r,
        x1, y0 + r,
        x1, y1 - r,
        x1, y1 - r,
        x1, y1,
        x1 - r, y1,
        x1 - r, y1,
        x0 + r, y1,
        x0 + r, y1,
        x0, y1,
        x0, y1 - r,
        x0, y1 - r,
        x0, y0 + r,
        x0, y0 + r,
        x0, y0,
    ]
    return canvas.create_polygon(
        pts,
        smooth=True,
        splinesteps=28,
        fill=fill,
        outline=outline,
        width=width if outline else 0,
    )


def render_rounded_pill(
    master: tk.Misc,
    width: int,
    height: int,
    radius: float,
    fill: str,
    outline: str = "",
    stroke_w: float = 1.0,
) -> tk.PhotoImage | None:
    """Render a silky 4x-supersampled anti-aliased RGBA rounded rectangle with LRU caching."""
    if not _HAS_PIL_TK or width < 4 or height < 4:
        return None
    try:
        root_id = id(master.winfo_toplevel())
    except tk.TclError:
        return None

    r_key = round(max(0.0, radius) * 4)
    sw_key = round(max(0.0, stroke_w) * 4) if outline else 0
    outline_norm = outline.upper() if outline else ""
    fill_norm = fill.upper()
    if outline_norm == fill_norm:
        outline_norm = ""
        sw_key = 0

    key = (root_id, width, height, r_key, fill_norm, outline_norm, sw_key)
    cached = _PILL_CACHE.get(key)
    if cached is not None:
        _PILL_CACHE.move_to_end(key)
        return cached

    scale = 4 if (width * height) <= 140_000 else 3
    sw_px = width * scale
    sh_px = height * scale
    pad = max(1.0, scale * 0.5)
    im = Image.new("RGBA", (sw_px, sh_px), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    r_s = max(0.0, min(radius * scale, (sw_px - 2.0 * pad) / 2.0, (sh_px - 2.0 * pad) / 2.0))
    fill_rgba = hex_to_rgba(fill_norm)
    if outline_norm and stroke_w > 0:
        out_rgba = hex_to_rgba(outline_norm)
        bw_s = max(2, round(stroke_w * scale))
        d.rounded_rectangle(
            [pad, pad, sw_px - 1.0 - pad, sh_px - 1.0 - pad],
            radius=r_s,
            fill=fill_rgba,
            outline=out_rgba,
            width=bw_s,
        )
    else:
        d.rounded_rectangle(
            [pad, pad, sw_px - 1.0 - pad, sh_px - 1.0 - pad],
            radius=r_s,
            fill=fill_rgba,
        )

    down = im.resize((width, height), Image.Resampling.LANCZOS)
    photo = ImageTk.PhotoImage(down, master=master)
    _PILL_CACHE[key] = photo
    while len(_PILL_CACHE) > _PILL_CACHE_MAX:
        _PILL_CACHE.popitem(last=False)
    return photo


def draw_pill_background(
    canvas: tk.Canvas,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    radius: float,
    fill: str,
    outline: str = "",
    stroke_w: float = 1.0,
    photo_refs: list[tk.PhotoImage] | None = None,
) -> int:
    """Draw a 4x anti-aliased rounded pill on canvas, falling back to smooth polygon without Pillow."""
    w = max(4, int(round(x1 - x0)))
    h = max(4, int(round(y1 - y0)))
    img = render_rounded_pill(canvas, w, h, radius, fill, outline=outline, stroke_w=stroke_w)
    if img is not None:
        if photo_refs is not None:
            photo_refs.append(img)
        return canvas.create_image(x0, y0, image=img, anchor="nw")
    return draw_rounded_rect(canvas, x0 + 1, y0 + 1, x1 - 1, y1 - 1, radius, fill=fill, outline=outline, width=stroke_w)


def _truncate_text_to_width(text: str, font: tkfont.Font | None, max_w: int) -> str:
    """Ellipsize text cleanly to fit inside max_w pixels without overflowing rounded edges."""
    if not text or font is None or max_w <= 16:
        return text
    if font.measure(text) <= max_w:
        return text
    ell = "..."
    ell_w = font.measure(ell)
    if max_w <= ell_w:
        return ell
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if font.measure(text[:mid]) + ell_w <= max_w:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + ell


class RoundedPathBox(tk.Canvas):
    """Expandable anti-aliased rounded path display pill with smooth 160Hz hover/active transitions."""

    def __init__(
        self,
        master: tk.Misc,
        textvariable: tk.StringVar,
        command: Callable[[], None] | None = None,
        font: tkfont.Font | None = None,
        height: int = 34,
        radius: int | None = None,
        pad_x: int | None = None,
        dpi_scale: float = 1.0,
        frame_ms: int = 6,
        parent_bg: str = PALETTE["card_bg"],
    ) -> None:
        self._dpi = max(1.0, min(2.5, dpi_scale))
        self._height = height
        self._radius = radius if radius is not None else max(8, round(10 * self._dpi))
        self._pad_x = pad_x if pad_x is not None else max(10, round(12 * self._dpi))
        self._stroke_w = max(1.0, min(1.6, round(self._dpi * 0.95, 2)))
        super().__init__(
            master,
            height=self._height,
            width=max(140, round(180 * self._dpi)),
            bg=parent_bg,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self._var = textvariable
        self._command = command
        self._font = font
        self._fg = PALETTE["text_muted"]
        self._frame_ms = frame_ms
        self._hover_t = 0.0
        self._pressed = False
        self._active = False
        self._anim_job: str | None = None
        self._photo_refs: list[tk.PhotoImage] = []

        self._var.trace_add("write", lambda *_: self._redraw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Configure>", lambda _e: self._redraw())
        self._redraw()

    def set_active(self, active: bool) -> None:
        val = bool(active)
        if val != self._active:
            self._active = val
            self._redraw()

    def configure(self, cnf=None, **kw):  # type: ignore[override]
        changed = False
        if "fg" in kw:
            self._fg = str(kw.pop("fg"))
            changed = True
        if "foreground" in kw:
            self._fg = str(kw.pop("foreground"))
            changed = True
        if "command" in kw:
            self._command = kw.pop("command")
        if kw or cnf:
            super().configure(cnf, **kw)
        if changed:
            self._redraw()

    config = configure

    def cget(self, key: str):  # type: ignore[override]
        if key in ("fg", "foreground"):
            return self._fg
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
        self._animate_hover(1.0, 150)

    def _on_leave(self, _e) -> None:
        self._pressed = False
        self._animate_hover(0.0, 210)

    def _on_press(self, _e) -> None:
        self._pressed = True
        self._redraw()

    def _on_release(self, event) -> None:
        was_pressed = self._pressed
        self._pressed = False
        self._redraw()
        if was_pressed and self._command is not None:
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

        qt = round(self._hover_t * 14) / 14.0
        if self._pressed:
            bg, border = "#E8EEFF", "#A5B4FC"
        elif self._active:
            bg = lerp_hex_color("#EEF2FF", "#E4EAFF", qt)
            border = lerp_hex_color("#C7D2FE", "#A5B4FC", qt)
        else:
            bg = lerp_hex_color("#F7F8FC", "#F2F5FF", qt)
            border = lerp_hex_color("#E2E6F0", "#C7D2FE", qt)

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

        raw = self._var.get()
        avail = max(24, w - self._pad_x * 2)
        shown = _truncate_text_to_width(raw, self._font, avail)
        cy = h / 2.0
        self.create_text(self._pad_x, cy, text=shown, fill=self._fg, font=self._font, anchor="w")


class RoundedSearchBox(tk.Canvas):
    """Anti-aliased rounded search input capsule with smooth hover & focus ring transitions."""

    def __init__(
        self,
        master: tk.Misc,
        width: int = 330,
        height: int = 34,
        radius: int | None = None,
        dpi_scale: float = 1.0,
        frame_ms: int = 6,
        parent_bg: str = PALETTE["app_bg"],
    ) -> None:
        self._dpi = max(1.0, min(2.5, dpi_scale))
        self._width = width
        self._height = height
        self._radius = radius if radius is not None else max(8, round(10 * self._dpi))
        self._stroke_w = max(1.0, min(1.6, round(self._dpi * 0.95, 2)))
        self._frame_ms = frame_ms
        super().__init__(
            master,
            width=self._width,
            height=self._height,
            bg=parent_bg,
            highlightthickness=0,
            bd=0,
        )
        self._hover_t = 0.0
        self._focused = False
        self._anim_job: str | None = None
        self._photo_refs: list[tk.PhotoImage] = []
        self._pill_id: int | None = None

        self.inner = tk.Frame(self, bg="#FFFFFF", bd=0, highlightthickness=0)
        self._inset_x = max(9, round(10 * self._dpi))
        self._inset_y = max(4, round(4 * self._dpi))
        self._win_id = self.create_window(
            self._inset_x,
            self._height / 2.0,
            window=self.inner,
            anchor="w",
            width=max(40, self._width - self._inset_x * 2),
            height=max(16, self._height - self._inset_y * 2),
        )

        self.bind("<Enter>", lambda _e: self._animate_hover(1.0, 140))
        self.bind("<Leave>", lambda _e: self._animate_hover(0.0, 190))
        self.bind("<Configure>", lambda _e: self._redraw())
        self._redraw()

    def attach_entry(self, entry: tk.Entry) -> None:
        entry.bind("<FocusIn>", lambda _e: self._set_focus(True), add="+")
        entry.bind("<FocusOut>", lambda _e: self._set_focus(False), add="+")
        entry.bind("<Enter>", lambda _e: self._animate_hover(1.0, 140), add="+")

    def _set_focus(self, focused: bool) -> None:
        if focused != self._focused:
            self._focused = focused
            self._redraw()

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

    def _redraw(self) -> None:
        if not self.winfo_exists():
            return
        cur_w = self.winfo_width()
        w = cur_w if cur_w > 4 else self._width
        h = self._height
        if self._pill_id is not None:
            self.delete(self._pill_id)
            self._pill_id = None
        self._photo_refs.clear()

        qt = round(self._hover_t * 14) / 14.0
        if self._focused:
            border = PALETTE["primary"]
            sw = self._stroke_w * 1.35
        else:
            border = lerp_hex_color("#D8DDE8", "#B4C1DE", qt)
            sw = self._stroke_w

        self._pill_id = draw_pill_background(
            self,
            0,
            0,
            w,
            h,
            self._radius,
            fill="#FFFFFF",
            outline=border,
            stroke_w=sw,
            photo_refs=self._photo_refs,
        )
        self.tag_lower(self._pill_id)
        self.coords(self._win_id, self._inset_x, h / 2.0)
        self.itemconfigure(
            self._win_id,
            width=max(40, w - self._inset_x * 2),
            height=max(16, h - self._inset_y * 2),
        )
