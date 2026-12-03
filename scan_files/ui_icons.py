"""4x supersampled anti-aliased rounded duotone icon library (uniform 16px & 48px optical sizing)."""

from __future__ import annotations

import math
import tkinter as tk

from .ui_widgets import hex_to_rgba as _hex_rgba

try:
    from PIL import Image, ImageDraw, ImageTk
    _HAS_PIL_TK = True
except ImportError:
    _HAS_PIL_TK = False


class IconRegistry:
    """Renders and caches uniform, soft-rounded duotone icons via 4x Pillow supersampling."""

    def __init__(self, root: tk.Misc, dpi_scale: float = 1.0) -> None:
        self.root = root
        self._dpi_scale = max(1.0, min(2.5, dpi_scale))
        self._cache: dict[tuple[str, int, str], tk.PhotoImage] = {}

    def get(self, name: str, size: int = 16, tone: str = "default") -> tk.PhotoImage | None:
        if not _HAS_PIL_TK:
            return None
        phys_size = max(12, round(size * self._dpi_scale))
        if phys_size % 2 != 0:
            phys_size += 1
        key = (name, phys_size, tone)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        img = self._render_icon(name, phys_size, tone)
        photo = ImageTk.PhotoImage(img, master=self.root)
        self._cache[key] = photo
        return photo

    def _render_icon(self, name: str, size: int, tone: str) -> "Image.Image":
        scale = 4
        s = size * scale
        im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        w = max(2, round(s * 0.085))  # Uniform crisp rounded stroke

        # Standardized palette per icon role (harmonious soft duotone)
        fn = getattr(self, f"_draw_{name}", self._draw_file_other)
        fn(d, s, w, tone)
        return im.resize((size, size), Image.Resampling.LANCZOS)

    # ---- Folder & Hierarchy ----
    def _draw_folder(self, d, s: int, w: int, tone: str) -> None:
        fill = _hex_rgba("#FEF3C7") if tone == "default" else _hex_rgba("#DBEAFE")
        stroke = _hex_rgba("#D97706") if tone == "default" else _hex_rgba("#4F6BED")
        if tone == "danger":
            fill, stroke = _hex_rgba("#FFE4E6"), _hex_rgba("#E11D48")
        elif tone == "warn":
            fill, stroke = _hex_rgba("#FEF3C7"), _hex_rgba("#D97706")
        r = s * 0.14
        # Tab top-left
        d.rounded_rectangle([s * 0.10, s * 0.18, s * 0.48, s * 0.44], radius=r, fill=fill, outline=stroke, width=w)
        # Main folder body
        d.rounded_rectangle([s * 0.10, s * 0.28, s * 0.90, s * 0.84], radius=r, fill=fill, outline=stroke, width=w)
        # Soft inner crease
        d.line([(s * 0.14, s * 0.42), (s * 0.86, s * 0.42)], fill=_hex_rgba("#F59E0B", 90) if tone == "default" else stroke, width=max(1, w // 2))

    def _draw_folder_add(self, d, s: int, w: int, tone: str) -> None:
        fill = _hex_rgba("#EEF2FF")
        stroke = _hex_rgba("#4F6BED")
        r = s * 0.14
        d.rounded_rectangle([s * 0.12, s * 0.15, s * 0.47, s * 0.40], radius=r, fill=fill, outline=stroke, width=w)
        d.rounded_rectangle([s * 0.12, s * 0.25, s * 0.88, s * 0.82], radius=r, fill=fill, outline=stroke, width=w)
        cx, cy, arm = s * 0.50, s * 0.535, s * 0.135
        d.line([(cx - arm, cy), (cx + arm, cy)], fill=stroke, width=w)
        d.line([(cx, cy - arm), (cx, cy + arm)], fill=stroke, width=w)

    def _draw_tree(self, d, s: int, w: int, tone: str) -> None:
        stroke = _hex_rgba("#FFFFFF") if tone == "white" else _hex_rgba("#4F6BED")
        fill = _hex_rgba("#E0E7FF") if tone != "white" else _hex_rgba("#FFFFFF", 60)
        r = s * 0.11
        # Root node top-left
        d.rounded_rectangle([s * 0.14, s * 0.14, s * 0.46, s * 0.36], radius=r, fill=fill, outline=stroke, width=w)
        # Vertical trunk & 2 horizontal branches
        d.line([(s * 0.28, s * 0.36), (s * 0.28, s * 0.76)], fill=stroke, width=w)
        d.line([(s * 0.28, s * 0.52), (s * 0.50, s * 0.52)], fill=stroke, width=w)
        d.line([(s * 0.28, s * 0.76), (s * 0.50, s * 0.76)], fill=stroke, width=w)
        # Leaf nodes
        d.rounded_rectangle([s * 0.50, s * 0.42, s * 0.86, s * 0.62], radius=r, fill=fill, outline=stroke, width=w)
        d.rounded_rectangle([s * 0.50, s * 0.66, s * 0.86, s * 0.86], radius=r, fill=fill, outline=stroke, width=w)

    def _draw_tree_hero(self, d, s: int, w: int, tone: str) -> None:
        """Soft duotone 48px empty-state emblem."""
        d.ellipse([s * 0.06, s * 0.06, s * 0.94, s * 0.94], fill=_hex_rgba("#EEF2FF"), outline=_hex_rgba("#DDE4FF"), width=max(2, w // 2))
        sw = max(3, round(s * 0.055))
        stroke = _hex_rgba("#4F6BED")
        fill = _hex_rgba("#C7D2FE")
        r = s * 0.08
        d.rounded_rectangle([s * 0.24, s * 0.24, s * 0.50, s * 0.40], radius=r, fill=fill, outline=stroke, width=sw)
        d.line([(s * 0.34, s * 0.40), (s * 0.34, s * 0.70)], fill=stroke, width=sw)
        d.line([(s * 0.34, s * 0.53), (s * 0.52, s * 0.53)], fill=stroke, width=sw)
        d.line([(s * 0.34, s * 0.70), (s * 0.52, s * 0.70)], fill=stroke, width=sw)
        d.rounded_rectangle([s * 0.52, s * 0.45, s * 0.78, s * 0.61], radius=r, fill=_hex_rgba("#FFFFFF"), outline=stroke, width=sw)
        d.rounded_rectangle([s * 0.52, s * 0.63, s * 0.78, s * 0.79], radius=r, fill=_hex_rgba("#FFFFFF"), outline=stroke, width=sw)

    # ---- Semantic File Type Icons (Uniform Rounded Card Silhouette) ----
    def _draw_file_base(self, d, s: int, w: int, fill_hex: str, stroke_hex: str) -> None:
        r = s * 0.14
        d.rounded_rectangle([s * 0.16, s * 0.10, s * 0.84, s * 0.90], radius=r, fill=_hex_rgba(fill_hex), outline=_hex_rgba(stroke_hex), width=w)

    def _draw_grp_images(self, d, s: int, w: int, tone: str) -> None:
        r = s * 0.16
        d.rounded_rectangle([s * 0.12, s * 0.16, s * 0.88, s * 0.84], radius=r, fill=_hex_rgba("#EDE9FE"), outline=_hex_rgba("#7C3AED"), width=w)
        # Sun circle
        d.ellipse([s * 0.25, s * 0.28, s * 0.41, s * 0.44], fill=_hex_rgba("#8B5CF6"))
        # Soft mountain curve
        d.polygon([(s * 0.18, s * 0.76), (s * 0.46, s * 0.48), (s * 0.62, s * 0.64), (s * 0.72, s * 0.54), (s * 0.82, s * 0.76)], fill=_hex_rgba("#A78BFA"))

    def _draw_grp_spreadsheets(self, d, s: int, w: int, tone: str) -> None:
        self._draw_file_base(d, s, w, "#ECFDF5", "#059669")
        st = _hex_rgba("#059669")
        lw = max(2, round(w * 0.75))
        d.line([(s * 0.28, s * 0.38), (s * 0.72, s * 0.38)], fill=st, width=lw)
        d.line([(s * 0.28, s * 0.56), (s * 0.72, s * 0.56)], fill=st, width=lw)
        d.line([(s * 0.28, s * 0.72), (s * 0.72, s * 0.72)], fill=st, width=lw)
        d.line([(s * 0.48, s * 0.28), (s * 0.48, s * 0.74)], fill=st, width=lw)

    def _draw_grp_documents(self, d, s: int, w: int, tone: str) -> None:
        self._draw_file_base(d, s, w, "#EFF6FF", "#2563EB")
        st = _hex_rgba("#3B82F6")
        lw = max(2, round(w * 0.85))
        d.line([(s * 0.30, s * 0.34), (s * 0.70, s * 0.34)], fill=st, width=lw)
        d.line([(s * 0.30, s * 0.52), (s * 0.70, s * 0.52)], fill=st, width=lw)
        d.line([(s * 0.30, s * 0.70), (s * 0.56, s * 0.70)], fill=st, width=lw)

    def _draw_grp_media(self, d, s: int, w: int, tone: str) -> None:
        r = s * 0.20
        d.rounded_rectangle([s * 0.12, s * 0.16, s * 0.88, s * 0.84], radius=r, fill=_hex_rgba("#FDF2F8"), outline=_hex_rgba("#DB2777"), width=w)
        d.polygon([(s * 0.40, s * 0.34), (s * 0.40, s * 0.66), (s * 0.68, s * 0.50)], fill=_hex_rgba("#DB2777"))

    def _draw_grp_archives(self, d, s: int, w: int, tone: str) -> None:
        r = s * 0.16
        d.rounded_rectangle([s * 0.14, s * 0.18, s * 0.86, s * 0.84], radius=r, fill=_hex_rgba("#FEF3C7"), outline=_hex_rgba("#B45309"), width=w)
        d.line([(s * 0.14, s * 0.40), (s * 0.86, s * 0.40)], fill=_hex_rgba("#B45309"), width=w)
        d.rounded_rectangle([s * 0.40, s * 0.52, s * 0.60, s * 0.66], radius=s * 0.05, fill=_hex_rgba("#D97706"))

    def _draw_grp_code_data(self, d, s: int, w: int, tone: str) -> None:
        r = s * 0.16
        d.rounded_rectangle([s * 0.12, s * 0.16, s * 0.88, s * 0.84], radius=r, fill=_hex_rgba("#ECFEFF"), outline=_hex_rgba("#0891B2"), width=w)
        st = _hex_rgba("#0E7490")
        d.line([(s * 0.38, s * 0.36), (s * 0.24, s * 0.50), (s * 0.38, s * 0.64)], fill=st, width=w, joint="curve")
        d.line([(s * 0.62, s * 0.36), (s * 0.76, s * 0.50), (s * 0.62, s * 0.64)], fill=st, width=w, joint="curve")

    def _draw_grp_executables(self, d, s: int, w: int, tone: str) -> None:
        r = s * 0.18
        d.rounded_rectangle([s * 0.14, s * 0.14, s * 0.86, s * 0.86], radius=r, fill=_hex_rgba("#F1F5F9"), outline=_hex_rgba("#475569"), width=w)
        d.ellipse([s * 0.34, s * 0.34, s * 0.66, s * 0.66], fill=_hex_rgba("#CBD5E1"), outline=_hex_rgba("#475569"), width=w)

    def _draw_grp_custom(self, d, s: int, w: int, tone: str) -> None:
        self._draw_file_base(d, s, w, "#EEF2FF", "#4F6BED")
        d.ellipse([s * 0.36, s * 0.38, s * 0.64, s * 0.66], fill=_hex_rgba("#818CF8"))

    def _draw_grp_others(self, d, s: int, w: int, tone: str) -> None:
        self._draw_file_other(d, s, w, tone)

    def _draw_file_other(self, d, s: int, w: int, tone: str) -> None:
        self._draw_file_base(d, s, w, "#F8FAFC", "#64748B")
        d.line([(s * 0.32, s * 0.44), (s * 0.68, s * 0.44)], fill=_hex_rgba("#94A3B8"), width=max(2, round(w * 0.8)))
        d.line([(s * 0.32, s * 0.62), (s * 0.58, s * 0.62)], fill=_hex_rgba("#94A3B8"), width=max(2, round(w * 0.8)))

    # ---- Status & Pivot Icons ----
    def _draw_all_files(self, d, s: int, w: int, tone: str) -> None:
        fill, st = _hex_rgba("#EEF2FF"), _hex_rgba("#4F6BED")
        r = s * 0.10
        for x0, y0 in ((0.14, 0.14), (0.54, 0.14), (0.14, 0.54), (0.54, 0.54)):
            d.rounded_rectangle([s * x0, s * y0, s * (x0 + 0.32), s * (y0 + 0.32)], radius=r, fill=fill, outline=st, width=w)

    def _draw_corrupt(self, d, s: int, w: int, tone: str) -> None:
        d.ellipse([s * 0.10, s * 0.10, s * 0.90, s * 0.90], fill=_hex_rgba("#FFE4E6"), outline=_hex_rgba("#E11D48"), width=w)
        d.line([(s * 0.35, s * 0.35), (s * 0.65, s * 0.65)], fill=_hex_rgba("#BE123C"), width=w)
        d.line([(s * 0.65, s * 0.35), (s * 0.35, s * 0.65)], fill=_hex_rgba("#BE123C"), width=w)

    def _draw_compress(self, d, s: int, w: int, tone: str) -> None:
        d.ellipse([s * 0.10, s * 0.10, s * 0.90, s * 0.90], fill=_hex_rgba("#FEF3C7"), outline=_hex_rgba("#D97706"), width=w)
        d.line([(s * 0.50, s * 0.30), (s * 0.50, s * 0.56)], fill=_hex_rgba("#B45309"), width=w)
        d.ellipse([s * 0.44, s * 0.64, s * 0.56, s * 0.76], fill=_hex_rgba("#B45309"))

    def _draw_issues(self, d, s: int, w: int, tone: str) -> None:
        self._draw_corrupt(d, s, w, tone)

    # ---- Action & Navigation Icons (normalized 0.16..0.84 optical box) ----
    def _draw_play(self, d, s: int, w: int, tone: str) -> None:
        col = _hex_rgba("#FFFFFF") if tone == "white" else _hex_rgba("#4F6BED")
        pts = [(s * 0.30, s * 0.22), (s * 0.30, s * 0.78), (s * 0.76, s * 0.50)]
        d.polygon(pts, fill=col)
        # Soft rounded vertices so the play glyph harmonizes with rounded controls
        cr = s * 0.055
        for px, py in pts:
            d.ellipse([px - cr, py - cr, px + cr, py + cr], fill=col)
        d.line([pts[0], pts[1], pts[2], pts[0]], fill=col, width=max(2, round(cr * 1.9)), joint="curve")

    def _draw_stop(self, d, s: int, w: int, tone: str) -> None:
        col = _hex_rgba("#FFFFFF") if tone == "white" else _hex_rgba("#E11D48")
        d.rounded_rectangle([s * 0.22, s * 0.22, s * 0.78, s * 0.78], radius=s * 0.16, fill=col)

    def _draw_bolt(self, d, s: int, w: int, tone: str) -> None:
        col = _hex_rgba("#4F6BED") if tone == "active" else _hex_rgba("#64748B")
        d.polygon(
            [(s * 0.55, s * 0.16), (s * 0.27, s * 0.53), (s * 0.48, s * 0.53), (s * 0.44, s * 0.84), (s * 0.73, s * 0.47), (s * 0.52, s * 0.47)],
            fill=col,
        )

    def _draw_shield_check(self, d, s: int, w: int, tone: str) -> None:
        st = _hex_rgba("#4F6BED") if tone == "active" else _hex_rgba("#64748B")
        fill = _hex_rgba("#EEF2FF") if tone == "active" else _hex_rgba("#F1F5F9")
        d.ellipse([s * 0.16, s * 0.16, s * 0.84, s * 0.84], fill=fill, outline=st, width=w)
        d.line([(s * 0.34, s * 0.51), (s * 0.46, s * 0.63), (s * 0.67, s * 0.38)], fill=st, width=w, joint="curve")

    def _draw_settings(self, d, s: int, w: int, tone: str) -> None:
        st = _hex_rgba("#4F6BED") if tone == "active" else _hex_rgba("#526077")
        cx, cy = s * 0.50, s * 0.50
        cap_r = w * 0.48
        for i in range(6):
            ang = math.radians(i * 60)
            x1, y1 = cx + math.cos(ang) * s * 0.22, cy + math.sin(ang) * s * 0.22
            x2, y2 = cx + math.cos(ang) * s * 0.34, cy + math.sin(ang) * s * 0.34
            d.line([(x1, y1), (x2, y2)], fill=st, width=w)
            d.ellipse([x2 - cap_r, y2 - cap_r, x2 + cap_r, y2 + cap_r], fill=st)
        d.ellipse([s * 0.26, s * 0.26, s * 0.74, s * 0.74], fill=_hex_rgba("#FFFFFF"), outline=st, width=w)
        d.ellipse([s * 0.41, s * 0.41, s * 0.59, s * 0.59], fill=st)

    def _draw_export(self, d, s: int, w: int, tone: str) -> None:
        st = _hex_rgba("#526077")
        d.line([(s * 0.50, s * 0.60), (s * 0.50, s * 0.18)], fill=st, width=w)
        d.line([(s * 0.33, s * 0.36), (s * 0.50, s * 0.18), (s * 0.67, s * 0.36)], fill=st, width=w, joint="curve")
        d.line([(s * 0.18, s * 0.62), (s * 0.18, s * 0.82), (s * 0.82, s * 0.82), (s * 0.82, s * 0.62)], fill=st, width=w, joint="curve")

    def _draw_globe(self, d, s: int, w: int, tone: str) -> None:
        st = _hex_rgba("#526077")
        d.ellipse([s * 0.16, s * 0.16, s * 0.84, s * 0.84], outline=st, width=w)
        d.ellipse([s * 0.35, s * 0.16, s * 0.65, s * 0.84], outline=st, width=max(2, round(w * 0.8)))
        d.line([(s * 0.18, s * 0.50), (s * 0.82, s * 0.50)], fill=st, width=max(2, round(w * 0.8)))

    def _draw_search(self, d, s: int, w: int, tone: str) -> None:
        st = _hex_rgba("#7C869B")
        d.ellipse([s * 0.17, s * 0.17, s * 0.65, s * 0.65], outline=st, width=w)
        d.line([(s * 0.59, s * 0.59), (s * 0.83, s * 0.83)], fill=st, width=w)

    def _draw_list(self, d, s: int, w: int, tone: str) -> None:
        st = _hex_rgba("#4F6BED") if tone == "active" else _hex_rgba("#526077")
        for y in (0.26, 0.50, 0.74):
            d.ellipse([s * 0.16, s * (y - 0.055), s * 0.27, s * (y + 0.055)], fill=st)
            d.line([(s * 0.36, s * y), (s * 0.84, s * y)], fill=st, width=w)

    def _draw_chart(self, d, s: int, w: int, tone: str) -> None:
        st = _hex_rgba("#4F6BED") if tone == "active" else _hex_rgba("#64748B")
        fill = _hex_rgba("#E0E7FF") if tone == "active" else _hex_rgba("#E2E8F0")
        r = s * 0.08
        d.rounded_rectangle([s * 0.16, s * 0.52, s * 0.34, s * 0.84], radius=r, fill=fill, outline=st, width=w)
        d.rounded_rectangle([s * 0.42, s * 0.22, s * 0.60, s * 0.84], radius=r, fill=fill, outline=st, width=w)
        d.rounded_rectangle([s * 0.68, s * 0.38, s * 0.86, s * 0.84], radius=r, fill=fill, outline=st, width=w)

    def _draw_files_tab(self, d, s: int, w: int, tone: str) -> None:
        st = _hex_rgba("#4F6BED") if tone == "active" else _hex_rgba("#64748B")
        fill = _hex_rgba("#EEF2FF") if tone == "active" else _hex_rgba("#F1F5F9")
        r = s * 0.12
        d.rounded_rectangle([s * 0.20, s * 0.14, s * 0.80, s * 0.86], radius=r, fill=fill, outline=st, width=w)
        lw = max(2, round(w * 0.8))
        d.line([(s * 0.34, s * 0.38), (s * 0.66, s * 0.38)], fill=st, width=lw)
        d.line([(s * 0.34, s * 0.54), (s * 0.66, s * 0.54)], fill=st, width=lw)
        d.line([(s * 0.34, s * 0.70), (s * 0.54, s * 0.70)], fill=st, width=lw)

    def _draw_reset(self, d, s: int, w: int, tone: str) -> None:
        st = _hex_rgba("#526077")
        d.arc([s * 0.18, s * 0.18, s * 0.82, s * 0.82], start=45, end=325, fill=st, width=w)
        d.polygon([(s * 0.68, s * 0.14), (s * 0.84, s * 0.36), (s * 0.56, s * 0.34)], fill=st)

    def _draw_layers(self, d, s: int, w: int, tone: str) -> None:
        st = _hex_rgba("#526077")
        d.polygon([(s * 0.50, s * 0.16), (s * 0.84, s * 0.36), (s * 0.50, s * 0.54), (s * 0.16, s * 0.36)], fill=_hex_rgba("#EEF2FF"), outline=st, width=w)
        d.line([(s * 0.18, s * 0.58), (s * 0.50, s * 0.74), (s * 0.82, s * 0.58)], fill=st, width=w, joint="curve")
        d.line([(s * 0.18, s * 0.74), (s * 0.50, s * 0.88), (s * 0.82, s * 0.74)], fill=st, width=w, joint="curve")

    def _draw_trash(self, d, s: int, w: int, tone: str) -> None:
        st = _hex_rgba("#64748B")
        d.rounded_rectangle([s * 0.38, s * 0.16, s * 0.62, s * 0.28], radius=s * 0.05, outline=st, width=max(2, round(w * 0.85)))
        d.line([(s * 0.20, s * 0.28), (s * 0.80, s * 0.28)], fill=st, width=w)
        d.rounded_rectangle([s * 0.26, s * 0.28, s * 0.74, s * 0.84], radius=s * 0.10, fill=_hex_rgba("#F8FAFC"), outline=st, width=w)
        d.line([(s * 0.42, s * 0.44), (s * 0.42, s * 0.70)], fill=st, width=max(2, round(w * 0.8)))
        d.line([(s * 0.58, s * 0.44), (s * 0.58, s * 0.70)], fill=st, width=max(2, round(w * 0.8)))

    def _draw_filter(self, d, s: int, w: int, tone: str) -> None:
        st = _hex_rgba("#4F6BED") if tone == "active" else _hex_rgba("#526077")
        fill = _hex_rgba("#EEF2FF") if tone == "active" else _hex_rgba("#F1F5F9")
        pts = [
            (s * 0.16, s * 0.20),
            (s * 0.84, s * 0.20),
            (s * 0.58, s * 0.52),
            (s * 0.58, s * 0.80),
            (s * 0.42, s * 0.73),
            (s * 0.42, s * 0.52),
        ]
        d.polygon(pts, fill=fill)
        d.line(pts + [pts[0]], fill=st, width=max(2, round(w * 0.9)), joint="curve")

    def _draw_chevron_down(self, d, s: int, w: int, tone: str) -> None:
        st = _hex_rgba("#4F6BED") if tone == "active" else _hex_rgba("#64748B")
        d.line([(s * 0.24, s * 0.38), (s * 0.50, s * 0.64), (s * 0.76, s * 0.38)], fill=st, width=max(2, round(w * 1.05)), joint="curve")

    def _draw_close(self, d, s: int, w: int, tone: str) -> None:
        st = _hex_rgba("#4B5568") if tone == "active" else _hex_rgba("#9CA6B8")
        d.line([(s * 0.28, s * 0.28), (s * 0.72, s * 0.72)], fill=st, width=max(2, round(w * 0.95)))
        d.line([(s * 0.72, s * 0.28), (s * 0.28, s * 0.72)], fill=st, width=max(2, round(w * 0.95)))
