"""4x anti-aliased RoundedDropdown control matching RoundedButton and RoundedSearchBox."""

from __future__ import annotations

import time
import tkinter as tk
import tkinter.font as tkfont
from typing import Callable

from .ui_pill import _truncate_text_to_width, draw_pill_background
from .ui_theme import PALETTE
from .ui_widgets import ease_out_quart, lerp_hex_color


class RoundedDropdown(tk.Canvas):
    """Combobox-compatible 4x anti-aliased rounded pill selector with sleek popup list."""

    def __init__(
        self,
        master: tk.Misc,
        values: list[str] | tuple[str, ...] = (),
        prefix: str = "",
        icon_default: tk.PhotoImage | None = None,
        icon_active: tk.PhotoImage | None = None,
        chevron_default: tk.PhotoImage | None = None,
        chevron_active: tk.PhotoImage | None = None,
        font: tkfont.Font | None = None,
        hdr_font: tkfont.Font | None = None,
        height: int = 36,
        radius: int | None = None,
        min_width: int = 210,
        max_width: int = 280,
        pad_x: int | None = None,
        dpi_scale: float = 1.0,
        fixed_height: bool = True,
        highlight_filtered: bool = True,
        frame_ms: int = 6,
        parent_bg: str = PALETTE["card_bg"],
    ) -> None:
        self._dpi = max(1.0, min(2.5, dpi_scale))
        if not fixed_height and font is not None:
            height = max(height, font.metrics("linespace") + max(10, round(12 * self._dpi)))
        if height % 2 != 0:
            height += 1

        self._height = height
        self._radius = radius if radius is not None else max(8, round(10 * self._dpi))
        self._pad_x = pad_x if pad_x is not None else max(10, round(12 * self._dpi))
        self._gap = max(5, round(6 * self._dpi))
        self._stroke_w = max(1.0, min(1.6, round(self._dpi * 0.95, 2)))
        self._min_width = min_width
        self._max_width = max_width
        self._frame_ms = frame_ms

        super().__init__(
            master,
            height=self._height,
            width=self._min_width,
            bg=parent_bg,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self._values: list[str] = list(values)
        self._index: int = 0
        self._prefix = prefix.strip().rstrip(":：")
        self._icon_def = icon_default
        self._icon_act = icon_active or icon_default
        self._chev_def = chevron_default
        self._chev_act = chevron_active or chevron_default
        self._font = font
        self._hdr_font = hdr_font or font
        self._highlight_filtered = highlight_filtered
        self._state = "readonly"

        self._hover_t = 0.0
        self._anim_job: str | None = None
        self._popup: tk.Toplevel | None = None
        self._select_callbacks: list[Callable] = []
        self._photo_refs: list[tk.PhotoImage] = []

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)
        self.bind("<Configure>", lambda _e: self._redraw())
        self._update_width()
        self._redraw()

    # ---- ttk.Combobox compatible API ----
    def current(self, newindex: int | None = None) -> int:
        if newindex is None:
            return self._index
        if self._values:
            self._index = max(0, min(int(newindex), len(self._values) - 1))
        else:
            self._index = 0
        self._redraw()
        return self._index

    def get(self) -> str:
        if 0 <= self._index < len(self._values):
            return self._values[self._index]
        return ""

    def set_prefix(self, text: str) -> None:
        self._prefix = text.strip().rstrip(":：")
        self._update_width()
        self._redraw()

    def __setitem__(self, key: str, value) -> None:
        if key == "values":
            self._values = [str(v) for v in value]
            if self._values:
                self._index = max(0, min(self._index, len(self._values) - 1))
            else:
                self._index = 0
            self._update_width()
            self._redraw()
            return
        super().__setitem__(key, value)

    def __getitem__(self, key: str):
        if key == "values":
            return tuple(self._values)
        return super().__getitem__(key)

    def configure(self, cnf=None, **kw):  # type: ignore[override]
        changed = False
        if "values" in kw:
            self._values = [str(v) for v in kw.pop("values")]
            changed = True
        if "state" in kw:
            self._state = str(kw.pop("state"))
            super().configure(cursor="hand2" if self._state != "disabled" else "arrow")
            if self._state == "disabled":
                self._close_popup()
            changed = True
        if kw or cnf:
            super().configure(cnf, **kw)
        if changed:
            self._update_width()
            self._redraw()

    config = configure

    def bind(self, sequence=None, func=None, add=None):  # type: ignore[override]
        if sequence == "<<ComboboxSelected>>" and func is not None:
            self._select_callbacks.append(func)
            return None
        return super().bind(sequence, func, add)

    # ---- Sizing & animation ----
    def _update_width(self) -> None:
        fnt = self._font
        prefix_w = (fnt.measure(self._prefix) + round(16 * self._dpi)) if (fnt and self._prefix) else 0
        max_val_w = max((fnt.measure(v) for v in self._values), default=80) if fnt else 110
        icon_w = (self._icon_def.width() + self._gap) if self._icon_def is not None else 0
        chev_w = (self._chev_def.width() + self._gap) if self._chev_def is not None else round(14 * self._dpi)
        ideal = self._pad_x * 2 + icon_w + prefix_w + max_val_w + chev_w + round(8 * self._dpi)
        req_w = max(self._min_width, min(self._max_width, ideal))
        super().configure(width=req_w)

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
        if self._state != "disabled":
            self._animate_hover(1.0, 145)

    def _on_leave(self, _e) -> None:
        if self._state != "disabled":
            self._animate_hover(0.0, 195)

    def _on_click(self, _e) -> None:
        if self._state == "disabled" or not self._values:
            return
        if self._popup is not None and self._popup.winfo_exists():
            self._close_popup()
        else:
            self._open_popup()

    # ---- Popup list ----
    def _open_popup(self) -> None:
        self._close_popup()
        if not self._values or not self.winfo_exists():
            return

        top = self.winfo_toplevel()
        popup = tk.Toplevel(top)
        popup.withdraw()
        popup.overrideredirect(True)
        popup.configure(bg="#D4DCEC")
        try:
            popup.attributes("-topmost", True)
        except tk.TclError:
            pass

        inner = tk.Frame(popup, bg="#FFFFFF", bd=0, highlightthickness=0)
        inner.pack(fill="both", expand=True, padx=1, pady=1)

        pad_y = max(4, round(4 * self._dpi))
        list_frame = tk.Frame(inner, bg="#FFFFFF", bd=0)
        list_frame.pack(fill="both", expand=True, padx=max(4, round(4 * self._dpi)), pady=pad_y)

        row_pad_x = max(10, round(10 * self._dpi))
        row_pad_y = max(6, round(6 * self._dpi))

        for idx, text in enumerate(self._values):
            is_sel = idx == self._index
            row_bg = PALETTE["primary_soft"] if is_sel else "#FFFFFF"
            row_fg = PALETTE["primary"] if is_sel else PALETTE["text"]
            row_font = self._hdr_font if is_sel else self._font

            row = tk.Frame(list_frame, bg=row_bg, cursor="hand2")
            row.pack(fill="x", pady=1)

            lbl = tk.Label(
                row,
                text=text,
                font=row_font,
                bg=row_bg,
                fg=row_fg,
                anchor="w",
                padx=row_pad_x,
                pady=row_pad_y,
                cursor="hand2",
            )
            lbl.pack(side="left", fill="x", expand=True)

            chk = tk.Label(
                row,
                text="✓" if is_sel else "",
                font=self._hdr_font,
                bg=row_bg,
                fg=PALETTE["primary"],
                padx=max(8, round(8 * self._dpi)),
                cursor="hand2",
            )
            chk.pack(side="right")

            def _enter(_e, r=row, l=lbl, c=chk, sel=is_sel):
                bg = "#E4EAFF" if sel else "#F2F5FF"
                r.configure(bg=bg)
                l.configure(bg=bg)
                c.configure(bg=bg)

            def _leave(_e, r=row, l=lbl, c=chk, base=row_bg):
                r.configure(bg=base)
                l.configure(bg=base)
                c.configure(bg=base)

            def _pick(_e, i=idx):
                self._select_index(i)

            for w in (row, lbl, chk):
                w.bind("<Enter>", _enter)
                w.bind("<Leave>", _leave)
                w.bind("<Button-1>", _pick)

        popup.update_idletasks()
        cur_w = self.winfo_width() if self.winfo_width() > 4 else int(self.cget("width"))
        pop_w = max(cur_w, popup.winfo_reqwidth() + max(8, round(8 * self._dpi)))
        pop_h = popup.winfo_reqheight()

        x = self.winfo_rootx()
        y = self.winfo_rooty() + self.winfo_height() + max(4, round(4 * self._dpi))
        scr_h = self.winfo_screenheight()
        scr_w = self.winfo_screenwidth()
        if y + pop_h > scr_h - 12:
            y = max(8, self.winfo_rooty() - pop_h - max(4, round(4 * self._dpi)))
        if x + pop_w > scr_w - 8:
            x = max(8, scr_w - pop_w - 8)

        popup.geometry(f"{pop_w}x{pop_h}+{x}+{y}")
        popup.deiconify()
        popup.lift()
        popup.focus_set()
        try:
            popup.grab_set()
        except tk.TclError:
            pass

        self._popup = popup
        popup.bind("<Escape>", lambda _e: self._close_popup())
        popup.bind("<FocusOut>", self._on_popup_focus_out)

        def _on_popup_click(event):
            if self._popup is None or not self._popup.winfo_exists():
                return
            px, py = event.x_root, event.y_root
            rx = self._popup.winfo_rootx()
            ry = self._popup.winfo_rooty()
            rw = self._popup.winfo_width()
            rh = self._popup.winfo_height()
            if not (rx <= px <= rx + rw and ry <= py <= ry + rh):
                self._close_popup()

        popup.bind("<Button-1>", _on_popup_click)
        self._redraw()

    def _on_popup_focus_out(self, _e) -> None:
        if self._popup is None:
            return
        self.after(60, self._check_focus_and_close)

    def _check_focus_and_close(self) -> None:
        if self._popup is None or not self._popup.winfo_exists():
            return
        try:
            foc = self.focus_get()
            if foc is not None and foc.winfo_toplevel() is self._popup:
                return
        except (KeyError, tk.TclError):
            pass
        self._close_popup()

    def _close_popup(self) -> None:
        if self._popup is not None:
            try:
                if self._popup.winfo_exists():
                    try:
                        self._popup.grab_release()
                    except tk.TclError:
                        pass
                    self._popup.destroy()
            except tk.TclError:
                pass
            self._popup = None
        if self.winfo_exists():
            self._redraw()

    def _select_index(self, idx: int) -> None:
        changed = idx != self._index
        self._index = idx
        self._close_popup()
        if changed:
            for cb in self._select_callbacks:
                cb(None)

    # ---- Drawing ----
    def _redraw(self) -> None:
        if not self.winfo_exists():
            return
        cur_w = self.winfo_width()
        w = cur_w if cur_w > 4 else int(self.cget("width"))
        h = self._height
        self.delete("all")
        self._photo_refs.clear()

        is_open = self._popup is not None and self._popup.winfo_exists()
        is_filtered = self._highlight_filtered and self._index > 0
        qt = round(self._hover_t * 14) / 14.0

        if self._state == "disabled":
            bg, border, sw = "#F4F6FA", "#E5E8F0", self._stroke_w
        elif is_open:
            bg, border, sw = "#FFFFFF", PALETTE["primary"], self._stroke_w * 1.3
        elif is_filtered:
            bg = lerp_hex_color("#F4F6FF", "#EBF0FF", qt)
            border = lerp_hex_color("#C7D2FE", "#A5B4FC", qt)
            sw = self._stroke_w
        else:
            bg = lerp_hex_color("#FFFFFF", "#F6F8FF", qt)
            border = lerp_hex_color("#D8DDE8", "#B4C1DE", qt)
            sw = self._stroke_w

        draw_pill_background(
            self,
            0,
            0,
            w,
            h,
            self._radius,
            fill=bg,
            outline=border,
            stroke_w=sw,
            photo_refs=self._photo_refs,
        )

        cy = h / 2.0
        x = float(self._pad_x)
        accent = is_open or is_filtered

        icon = self._icon_act if accent else self._icon_def
        if icon is not None:
            iw = icon.width()
            self.create_image(x + iw / 2.0, cy, image=icon, anchor="center")
            x += iw + self._gap

        if self._prefix:
            self.create_text(x, cy, text=self._prefix, fill=PALETTE["text_muted"], font=self._font, anchor="w")
            pw = self._font.measure(self._prefix) if self._font else len(self._prefix) * 8
            x += pw + max(6, round(7 * self._dpi))
            div_h = max(10, round(h * 0.42))
            self.create_line(x, cy - div_h / 2.0, x, cy + div_h / 2.0, fill="#E2E6F0", width=1)
            x += max(7, round(8 * self._dpi))

        chev = self._chev_act if accent else self._chev_def
        chev_w = chev.width() if chev is not None else round(12 * self._dpi)
        right_edge = w - self._pad_x
        if chev is not None:
            self.create_image(right_edge - chev_w / 2.0, cy, image=chev, anchor="center")
        else:
            self.create_text(right_edge - chev_w / 2.0, cy, text="▾", fill=PALETTE["text_muted"], font=self._font)

        val_text = self.get()
        avail = max(24, int(right_edge - chev_w - self._gap - x))
        val_font = self._hdr_font if is_filtered else self._font
        shown = _truncate_text_to_width(val_text, val_font, avail)
        val_fg = PALETTE["primary"] if is_filtered else (PALETTE["text"] if self._state != "disabled" else PALETTE["text_faint"])
        self.create_text(x, cy, text=shown, fill=val_fg, font=val_font, anchor="w")
