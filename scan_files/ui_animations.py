"""High-refresh UI animation mixin (window fade, status pulse, button hover, damped progress)."""

from __future__ import annotations

import math
import time
import tkinter as tk

from .ui_widgets import ease_in_out_sine, ease_out_cubic, lerp_hex_color


class AnimationMixin:
    """Provides frame-rate-independent window, status, button, and progress animations."""

    def _init_animation_state(self) -> None:
        self._fade_anim_jobs: dict[str, str] = {}
        self._btn_anim_jobs: dict[str, str] = {}
        self._status_anim_job: str | None = None
        self._prog_cur = 0.0
        self._prog_target = 0.0
        self._prog_last_ts = time.perf_counter()
        self._prog_anim_job: str | None = None

    def _fade_window(self, win: tk.Misc, start_a: float, end_a: float, duration_ms: int = 260, on_done=None):
        win_key = str(win)
        prev_job = self._fade_anim_jobs.pop(win_key, None)
        if prev_job is not None:
            try:
                win.after_cancel(prev_job)
            except tk.TclError:
                pass

        try:
            win.attributes("-alpha", max(0.0, min(1.0, start_a)))
        except tk.TclError:
            if on_done:
                on_done()
            return

        duration_s = max(0.05, duration_ms / 1000.0)
        t0 = time.perf_counter()
        frame_ms = self._frame_ms

        def _tick():
            if (self._closing and win is not self.root) or not win.winfo_exists():
                self._fade_anim_jobs.pop(win_key, None)
                return
            t = min(1.0, (time.perf_counter() - t0) / duration_s)
            cur = start_a + (end_a - start_a) * ease_out_cubic(t)
            try:
                win.attributes("-alpha", max(0.0, min(1.0, cur)))
            except tk.TclError:
                self._fade_anim_jobs.pop(win_key, None)
                return
            if t < 1.0:
                self._fade_anim_jobs[win_key] = win.after(frame_ms, _tick)
            else:
                self._fade_anim_jobs.pop(win_key, None)
                if on_done:
                    on_done()

        self._fade_anim_jobs[win_key] = win.after(frame_ms, _tick)

    def _set_status_smooth(self, text: str, pulse_bg: str | None = None):
        self.status_var.set(text)
        if not pulse_bg or self._closing or not hasattr(self, "status_label"):
            return
        if self._status_anim_job is not None:
            try:
                self.root.after_cancel(self._status_anim_job)
            except tk.TclError:
                pass
            self._status_anim_job = None

        base_bg = "#FFFFFF"
        muted_fg = "#64748B"
        final_fg = "#475569"
        dur_bg_s = 0.44
        dur_fg_s = 0.24
        t0 = time.perf_counter()
        frame_ms = self._frame_ms

        def _tick():
            if self._closing or not self.status_label.winfo_exists():
                self._status_anim_job = None
                return
            elapsed = time.perf_counter() - t0
            tb = min(1.0, elapsed / dur_bg_s)
            tf = min(1.0, elapsed / dur_fg_s)
            cur_bg = lerp_hex_color(pulse_bg, base_bg, ease_in_out_sine(tb))
            cur_fg = lerp_hex_color(muted_fg, final_fg, ease_out_cubic(tf))
            try:
                self.status_label.configure(bg=cur_bg, fg=cur_fg)
            except tk.TclError:
                self._status_anim_job = None
                return
            if tb < 1.0 or tf < 1.0:
                self._status_anim_job = self.root.after(frame_ms, _tick)
            else:
                self._status_anim_job = None

        self._status_anim_job = self.root.after(frame_ms, _tick)

    def _bind_smooth_button_hover(self, btn: tk.Button, normal_bg: str, hover_bg: str, duration_ms: int = 150):
        btn_key = str(btn)
        cur_t = [0.0]

        def _animate_to(target_t: float):
            prev = self._btn_anim_jobs.pop(btn_key, None)
            if prev is not None:
                try:
                    btn.after_cancel(prev)
                except tk.TclError:
                    pass

            start_t = cur_t[0]
            if abs(target_t - start_t) < 0.01:
                cur_t[0] = target_t
                try:
                    btn.configure(bg=lerp_hex_color(normal_bg, hover_bg, target_t))
                except tk.TclError:
                    pass
                return

            dur_s = max(0.03, (duration_ms / 1000.0) * abs(target_t - start_t))
            t0 = time.perf_counter()
            frame_ms = self._frame_ms

            def _tick():
                if self._closing or not btn.winfo_exists():
                    self._btn_anim_jobs.pop(btn_key, None)
                    return
                p = min(1.0, (time.perf_counter() - t0) / dur_s)
                val = start_t + (target_t - start_t) * ease_out_cubic(p)
                cur_t[0] = val
                try:
                    btn.configure(bg=lerp_hex_color(normal_bg, hover_bg, val))
                except tk.TclError:
                    self._btn_anim_jobs.pop(btn_key, None)
                    return
                if p < 1.0:
                    self._btn_anim_jobs[btn_key] = btn.after(frame_ms, _tick)
                else:
                    self._btn_anim_jobs.pop(btn_key, None)

            self._btn_anim_jobs[btn_key] = btn.after(frame_ms, _tick)

        btn.bind("<Enter>", lambda _e: _animate_to(1.0) if str(btn.cget("state")) == "normal" else None, add="+")
        btn.bind("<Leave>", lambda _e: _animate_to(0.0), add="+")

    def _set_progress_target(self, target: float, snap: bool = False):
        self._prog_target = max(0.0, min(100.0, target))
        if snap:
            if self._prog_anim_job is not None:
                try:
                    self.root.after_cancel(self._prog_anim_job)
                except tk.TclError:
                    pass
                self._prog_anim_job = None
            self._prog_cur = self._prog_target
            self.progress_var.set(self._prog_cur)
            if hasattr(self, "progressbar"):
                self.progressbar.set_value(self._prog_cur)
            return
        if self._prog_anim_job is None:
            self._prog_last_ts = time.perf_counter()
            self._tick_progress_anim()

    def _tick_progress_anim(self):
        if self._closing:
            return
        now = time.perf_counter()
        dt = max(0.001, min(0.05, now - self._prog_last_ts))
        self._prog_last_ts = now

        diff = self._prog_target - self._prog_cur
        if abs(diff) < 0.04:
            self._prog_cur = self._prog_target
            self.progress_var.set(self._prog_cur)
            if hasattr(self, "progressbar"):
                self.progressbar.set_value(self._prog_cur)
            self._prog_anim_job = None
            return

        blend = 1.0 - math.exp(-11.0 * dt)
        self._prog_cur += diff * blend
        self.progress_var.set(self._prog_cur)
        if hasattr(self, "progressbar"):
            self.progressbar.set_value(self._prog_cur)
        self._prog_anim_job = self.root.after(self._frame_ms, self._tick_progress_anim)
