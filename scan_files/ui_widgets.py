"""High-refresh easing curves, color helpers, and custom Canvas SmoothProgressBar widget."""

from __future__ import annotations

import math
import time
import tkinter as tk


def ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def ease_out_quart(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 4


def ease_out_quint(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 5


def ease_in_out_sine(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 0.5 * (1.0 - math.cos(math.pi * t))


def lerp_hex_color(c1: str, c2: str, t: float) -> str:
    t = max(0.0, min(1.0, t))
    r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
    r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
    r = round(r1 + (r2 - r1) * t)
    g = round(g1 + (g2 - g1) * t)
    b = round(b1 + (b2 - b1) * t)
    return f"#{r:02X}{g:02X}{b:02X}"


def hex_to_rgba(hex_color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    """Convert a '#RRGGBB' hex color string to an (R, G, B, A) 4-tuple."""
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return (255, 255, 255, alpha)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


class SmoothProgressBar(tk.Canvas):
    """Custom rounded high-refresh shimmer progress bar."""

    def __init__(self, master: tk.Misc, height: int = 10, frame_ms: int = 6):
        try:
            parent_bg = master.cget("background")
        except tk.TclError:
            parent_bg = "#F4F6F9"
        super().__init__(
            master,
            height=height,
            bg=parent_bg if parent_bg else "#F4F6F9",
            highlightthickness=0,
            bd=0,
        )
        self._bar_h = max(6, height)
        self._frame_ms = frame_ms
        self._value = 0.0
        self._active = False
        self._done_blend = 0.0
        self._shimmer_t0 = time.perf_counter()
        self._shimmer_job: str | None = None
        self._done_job: str | None = None
        self._done_last_ts = time.perf_counter()
        self.bind("<Configure>", lambda _e: self._redraw())

    def set_value(self, value: float):
        self._value = max(0.0, min(100.0, float(value)))
        self._redraw()

    def set_active(self, active: bool):
        self._active = bool(active)
        if self._active:
            self._shimmer_t0 = time.perf_counter()
            self._animate_done_blend(0.0)
            if self._shimmer_job is None:
                self._tick_shimmer()
        else:
            if self._shimmer_job is not None:
                try:
                    self.after_cancel(self._shimmer_job)
                except tk.TclError:
                    pass
                self._shimmer_job = None
            self._animate_done_blend(1.0 if self._value >= 99.5 else 0.0)
            self._redraw()

    def _animate_done_blend(self, target: float):
        if self._done_job is not None:
            try:
                self.after_cancel(self._done_job)
            except tk.TclError:
                pass
            self._done_job = None
        self._done_last_ts = time.perf_counter()

        def _tick():
            if not self.winfo_exists():
                self._done_job = None
                return
            now = time.perf_counter()
            dt = max(0.001, min(0.05, now - self._done_last_ts))
            self._done_last_ts = now
            diff = target - self._done_blend
            if abs(diff) < 0.01:
                self._done_blend = target
                self._done_job = None
                self._redraw()
                return
            self._done_blend += diff * (1.0 - math.exp(-8.5 * dt))
            self._redraw()
            self._done_job = self.after(self._frame_ms, _tick)

        if abs(target - self._done_blend) >= 0.01:
            self._done_job = self.after(self._frame_ms, _tick)
        else:
            self._done_blend = target

    def _tick_shimmer(self):
        if not self._active or not self.winfo_exists():
            self._shimmer_job = None
            return
        self._redraw()
        self._shimmer_job = self.after(self._frame_ms, self._tick_shimmer)

    def _draw_pill(self, x0: float, y0: float, x1: float, y1: float, fill: str):
        w = x1 - x0
        h = y1 - y0
        if w <= 0.5 or h <= 0.5:
            return
        r = min(h / 2.0, w / 2.0)
        d = r * 2.0
        if w <= d + 0.5:
            self.create_oval(x0, y0, x1, y1, fill=fill, outline="")
            return
        self.create_oval(x0, y0, x0 + d, y1, fill=fill, outline="")
        self.create_oval(x1 - d, y0, x1, y1, fill=fill, outline="")
        self.create_rectangle(x0 + r, y0, x1 - r, y1, fill=fill, outline="")

    def _redraw(self):
        if not self.winfo_exists():
            return
        w = self.winfo_width()
        h = self.winfo_height()
        if w < 10 or h < 4:
            return
        self.delete("all")
        bh = min(self._bar_h, h)
        y0 = (h - bh) / 2.0
        y1 = y0 + bh

        self._draw_pill(0, y0, w, y1, "#E8ECF4")

        if self._value <= 0.05:
            return

        fill_w = min(w, max(bh, (w * self._value) / 100.0))
        base_color = lerp_hex_color("#4F6BED", "#10B981", self._done_blend)
        self._draw_pill(0, y0, fill_w, y1, base_color)

        if self._active and fill_w > bh * 2.5:
            cycle = ((time.perf_counter() - self._shimmer_t0) * 0.85) % 1.45
            band_w = max(48.0, fill_w * 0.28)
            cx = (cycle - 0.22) * (fill_w + band_w)
            s0 = max(2.0, cx - band_w * 0.5)
            s1 = min(fill_w - 2.0, cx + band_w * 0.5)
            if s1 > s0 + 4.0:
                hi_color = lerp_hex_color(base_color, "#C7D2FE", 0.52)
                self._draw_pill(s0, y0 + 1.0, s1, y1 - 1.0, hi_color)
