"""4x supersampled anti-aliased RoundedCheckbox with smooth check & hover transitions."""

from __future__ import annotations

from collections import OrderedDict
import time
import tkinter as tk
import tkinter.font as tkfont
from typing import Callable

from .ui_pill import draw_pill_background, draw_rounded_rect
from .ui_theme import PALETTE
from .ui_widgets import ease_out_quart, hex_to_rgba, lerp_hex_color

try:
    from PIL import Image, ImageDraw, ImageTk
    _HAS_PIL_TK = True
except ImportError:
    _HAS_PIL_TK = False

_CHK_CACHE_MAX = 192
_CHK_CACHE: OrderedDict[tuple, tk.PhotoImage] = OrderedDict()


def _render_checkbox_box(
    master: tk.Misc,
    size: int,
    fill: str,
    outline: str,
    stroke_w: float,
    check_alpha: int,
    check_color: str,
) -> tk.PhotoImage | None:
    """Render a crisp 4x-supersampled rounded checkbox with true round-capped checkmark."""
    if not _HAS_PIL_TK or size < 10:
        return None
    try:
        root_id = id(master.winfo_toplevel())
    except tk.TclError:
        return None

    sw_key = round(stroke_w * 4)
    key = (root_id, size, fill.upper(), outline.upper(), sw_key, check_alpha, check_color.upper())
    cached = _CHK_CACHE.get(key)
    if cached is not None:
        _CHK_CACHE.move_to_end(key)
        return cached

    scale = 4
    s = size * scale
    pad = scale * 0.5
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    r_s = s * 0.28
    fill_rgba = hex_to_rgba(fill)
    out_rgba = hex_to_rgba(outline) if outline else fill_rgba
    bw_s = max(2, round(stroke_w * scale))

    if outline and outline.upper() != fill.upper():
        d.rounded_rectangle(
            [pad, pad, s - 1.0 - pad, s - 1.0 - pad],
            radius=r_s,
            fill=fill_rgba,
            outline=out_rgba,
            width=bw_s,
        )
    else:
        d.rounded_rectangle(
            [pad, pad, s - 1.0 - pad, s - 1.0 - pad],
            radius=r_s,
            fill=fill_rgba,
        )

    if check_alpha > 0:
        c_rgba = hex_to_rgba(check_color, check_alpha)
        p0 = (s * 0.26, s * 0.52)
        p1 = (s * 0.43, s * 0.69)
        p2 = (s * 0.75, s * 0.34)
        cw = max(3, round(s * 0.115))
        cap_r = cw * 0.48
        d.line([p0, p1], fill=c_rgba, width=cw)
        d.line([p1, p2], fill=c_rgba, width=cw)
        for px, py in (p0, p1, p2):
            d.ellipse([px - cap_r, py - cap_r, px + cap_r, py + cap_r], fill=c_rgba)

    down = im.resize((size, size), Image.Resampling.LANCZOS)
    photo = ImageTk.PhotoImage(down, master=master)
    _CHK_CACHE[key] = photo
    while len(_CHK_CACHE) > _CHK_CACHE_MAX:
        _CHK_CACHE.popitem(last=False)
    return photo


class RoundedCheckbox(tk.Canvas):
    """DPI-aware 4x anti-aliased rounded checkbox with smooth 160Hz check & hover animations."""

    def __init__(
        self,
        master: tk.Misc,
        text: str = "",
        variable: tk.BooleanVar | None = None,
        command: Callable[[], None] | None = None,
        font: tkfont.Font | None = None,
        height: int = 28,
        pad_x: int | None = None,
        dpi_scale: float = 1.0,
        fixed_height: bool = False,
        frame_ms: int = 6,
        parent_bg: str | None = None,
        hover_bg: str | None = None,
        state: str = "normal",
    ) -> None:
        if parent_bg is None:
            try:
                parent_bg = master.cget("background")
            except tk.TclError:
                parent_bg = PALETTE["card_bg"]
        self._dpi = max(1.0, min(2.5, dpi_scale))
        if not fixed_height and font is not None:
            height = max(height, font.metrics("linespace") + max(8, round(10 * self._dpi)))
        if height % 2 != 0:
            height += 1

        self._height = height
        self._box_s = max(16, round(16 * self._dpi))
        if self._box_s % 2 != 0:
            self._box_s += 1
        self._pad_x = pad_x if pad_x is not None else max(6, round(7 * self._dpi))
        self._gap = max(7, round(7 * self._dpi))
        self._radius = max(7, round(8 * self._dpi))
        self._stroke_w = max(1.15, min(1.85, round(self._dpi * 1.15, 2)))
        self._parent_bg = parent_bg or PALETTE["card_bg"]
        self._hover_bg = hover_bg or ("#EEF1F8" if self._parent_bg.upper() == PALETTE["subtle_bg"].upper() else "#F4F6FC")

        super().__init__(
            master,
            height=self._height,
            bg=self._parent_bg,
            highlightthickness=0,
            bd=0,
            cursor="hand2" if state == "normal" else "arrow",
        )
        self._text = text
        self._var = variable if variable is not None else tk.BooleanVar(master=self, value=False)
        self._command = command
        self._font = font
        self._frame_ms = frame_ms
        self._state = state

        self._checked = bool(self._var.get())
        self._check_t = 1.0 if self._checked else 0.0
        self._hover_t = 0.0
        self._anim_job: str | None = None
        self._photo_refs: list[tk.PhotoImage] = []

        self._var.trace_add("write", self._on_var_changed)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Configure>", lambda _e: self._redraw())
        self.bind("<Destroy>", self._on_destroy)
        self._update_width()
        self._redraw()

    def _on_destroy(self, _e=None) -> None:
        if self._anim_job is not None:
            try:
                self.after_cancel(self._anim_job)
            except tk.TclError:
                pass
            self._anim_job = None

    def _update_width(self) -> None:
        tw = self._font.measure(self._text) if (self._font and self._text) else len(self._text) * 8
        gap = self._gap if self._text else 0
        req_w = self._pad_x * 2 + self._box_s + gap + tw + max(2, round(2 * self._dpi))
        super().configure(width=req_w)

    def configure(self, cnf=None, **kw):  # type: ignore[override]
        changed = False
        if "text" in kw:
            self._text = str(kw.pop("text"))
            changed = True
        if "command" in kw:
            self._command = kw.pop("command")
        if "state" in kw:
            self._state = str(kw.pop("state"))
            super().configure(cursor="hand2" if self._state == "normal" else "arrow")
            if self._state != "normal":
                self._hover_t = 0.0
            changed = True
        if "bg" in kw or "background" in kw:
            new_bg = str(kw.get("bg", kw.get("background")))
            self._parent_bg = new_bg
            self._hover_bg = "#E2E8FF" if new_bg.upper() == PALETTE["primary_soft"].upper() else (
                "#EEF1F8" if new_bg.upper() == PALETTE["subtle_bg"].upper() else "#F4F6FC"
            )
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

    def _animate(self, target_hover: float | None = None, target_check: float | None = None, dur_ms: int = 160) -> None:
        if self._anim_job is not None:
            try:
                self.after_cancel(self._anim_job)
            except tk.TclError:
                pass
            self._anim_job = None

        sh, sc = self._hover_t, self._check_t
        th = sh if target_hover is None else target_hover
        tc = sc if target_check is None else target_check
        if abs(th - sh) < 0.01 and abs(tc - sc) < 0.01:
            self._hover_t, self._check_t = th, tc
            self._redraw()
            return

        t0 = time.perf_counter()
        dur_s = max(0.05, dur_ms / 1000.0)

        def _tick() -> None:
            if not self.winfo_exists():
                self._anim_job = None
                return
            p = min(1.0, (time.perf_counter() - t0) / dur_s)
            e = ease_out_quart(p)
            self._hover_t = sh + (th - sh) * e
            self._check_t = sc + (tc - sc) * e
            self._redraw()
            if p < 1.0:
                self._anim_job = self.after(self._frame_ms, _tick)
            else:
                self._anim_job = None

        self._anim_job = self.after(self._frame_ms, _tick)

    def _on_var_changed(self, *_) -> None:
        new_val = bool(self._var.get())
        if new_val != self._checked:
            self._checked = new_val
            self._animate(target_check=1.0 if new_val else 0.0, dur_ms=155)

    def _on_enter(self, _e) -> None:
        if self._state == "normal":
            self._animate(target_hover=1.0, dur_ms=140)

    def _on_leave(self, _e) -> None:
        if self._state == "normal":
            self._animate(target_hover=0.0, dur_ms=190)

    def _on_release(self, event) -> None:
        if self._state != "normal":
            return
        if 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height():
            self._var.set(not bool(self._var.get()))
            if self._command is not None:
                self._command()

    def _redraw(self) -> None:
        if not self.winfo_exists():
            return
        cur_w = self.winfo_width()
        w = cur_w if cur_w > 4 else int(self.cget("width"))
        h = self._height
        self.delete("all")
        self._photo_refs.clear()

        qh = round(self._hover_t * 10) / 10.0
        qc = round(self._check_t * 10) / 10.0

        # Subtle rounded hover halo behind checkbox + label for tactile click feedback
        if self._state == "normal" and qh > 0.05:
            halo_bg = lerp_hex_color(self._parent_bg, self._hover_bg, qh)
            draw_pill_background(
                self,
                0,
                0,
                w,
                h,
                self._radius,
                fill=halo_bg,
                outline="",
                stroke_w=0,
                photo_refs=self._photo_refs,
            )

        if self._state != "normal":
            box_fill = "#DCE3F2" if self._checked else "#F1F5F9"
            box_border = "#CBD5E6" if self._checked else "#DCE2EC"
            chk_alpha = 220 if self._checked else 0
            chk_color = "#FFFFFF"
            txt_fg = PALETTE["text_faint"]
        else:
            uncheck_fill = lerp_hex_color("#FFFFFF", "#F2F5FF", qh)
            check_fill = lerp_hex_color(PALETTE["primary"], PALETTE["primary_hover"], qh)
            box_fill = lerp_hex_color(uncheck_fill, check_fill, qc)

            uncheck_border = lerp_hex_color("#C5CEDE", PALETTE["primary"], qh)
            box_border = lerp_hex_color(uncheck_border, check_fill, qc)

            chk_alpha = round(255 * max(0.0, min(1.0, (qc - 0.15) / 0.85))) if qc > 0.15 else 0
            chk_color = "#FFFFFF"
            txt_fg = PALETTE["text"] if (self._checked or qh > 0.3) else PALETTE["text_sub"]

        cy = h / 2.0
        bx = float(self._pad_x)
        by = cy - self._box_s / 2.0

        box_img = _render_checkbox_box(
            self,
            self._box_s,
            fill=box_fill,
            outline=box_border,
            stroke_w=self._stroke_w,
            check_alpha=chk_alpha,
            check_color=chk_color,
        )
        if box_img is not None:
            self._photo_refs.append(box_img)
            self.create_image(bx, by, image=box_img, anchor="nw")
        else:
            draw_rounded_rect(
                self,
                bx + 1,
                by + 1,
                bx + self._box_s - 1,
                by + self._box_s - 1,
                max(3, round(self._box_s * 0.25)),
                fill=box_fill,
                outline=box_border,
                width=self._stroke_w,
            )
            if self._checked:
                s = self._box_s
                self.create_line(
                    bx + s * 0.26,
                    by + s * 0.52,
                    bx + s * 0.43,
                    by + s * 0.69,
                    bx + s * 0.75,
                    by + s * 0.34,
                    fill=chk_color,
                    width=max(2, round(s * 0.12)),
                    capstyle=tk.ROUND,
                    joinstyle=tk.ROUND,
                )

        if self._text:
            tx = bx + self._box_s + self._gap
            self.create_text(tx, cy, text=self._text, fill=txt_fg, font=self._font, anchor="w")
