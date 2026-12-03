"""Global constants, semantic file classification, and formatting helpers."""

from __future__ import annotations

import os
import sys

MAX_UI_FILES = 5000
MAX_TREE_DIRECT_FILES_INLINE = 400
AUTO_EXPAND_MAX_DIRS = 260
AUTO_EXPAND_MAX_MATCHES = 800

EXIF_CAPABLE_GROUPS = {".jpg", ".tif", ".heic", ".heif", ".webp"}
PIL_FORMAT_TO_GROUP = {
    "JPEG": ".jpg",
    "MPO": ".jpg",
    "PNG": ".png",
    "WEBP": ".webp",
    "TIFF": ".tif",
    "GIF": ".gif",
    "BMP": ".bmp",
    "HEIF": ".heic",
    "HEIC": ".heic",
    "AVIF": ".avif",
}

FILTER_KEYS = [
    "all",
    "all_issues",
    "corrupt",
    "compressed",
    "special",
    "img",
    "excel",
    "custom",
    "normal",
]

ALIGN_KEYS = [
    "num_center_other_left",
    "num_res_center_other_left",
    "center_last_left",
    "all_left",
    "all_center",
    "all_right",
]

SCAN_MODE_FULL = "full"
SCAN_MODE_FAST = "fast_tree"

TREE_SORT_KEYS = ["name", "size", "count", "match"]

SEMANTIC_GROUP_ORDER = [
    "images",
    "spreadsheets",
    "documents",
    "media",
    "archives",
    "code_data",
    "executables",
    "custom",
    "others",
]

SEMANTIC_EXT_MAP: dict[str, str] = {}
for _grp, _exts in {
    "documents": (
        ".pdf", ".doc", ".docx", ".ppt", ".pptx", ".txt", ".md", ".rtf",
        ".odt", ".ods", ".odp", ".wps", ".dps", ".epub", ".chm", ".xps",
    ),
    "media": (
        ".mp4", ".mkv", ".mov", ".avi", ".wmv", ".flv", ".webm", ".m4v",
        ".mpg", ".mpeg", ".ts", ".mp3", ".wav", ".flac", ".aac", ".ogg",
        ".m4a", ".wma", ".opus",
    ),
    "archives": (
        ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".tgz",
        ".iso", ".cab", ".zst",
    ),
    "code_data": (
        ".py", ".pyw", ".js", ".ts", ".jsx", ".tsx", ".java", ".c", ".cpp",
        ".h", ".hpp", ".cs", ".go", ".rs", ".rb", ".php", ".swift", ".kt",
        ".html", ".htm", ".css", ".scss", ".json", ".xml", ".yaml", ".yml",
        ".toml", ".ini", ".cfg", ".conf", ".sql", ".sh", ".ps1", ".bat",
        ".log", ".db", ".sqlite", ".sqlite3", ".parquet",
    ),
    "executables": (
        ".exe", ".msi", ".dll", ".sys", ".com", ".scr", ".apk", ".appx",
        ".msix", ".jar", ".lnk",
    ),
}.items():
    for _ext in _exts:
        SEMANTIC_EXT_MAP[_ext] = _grp


def classify_semantic_group(
    ext: str,
    img_exts: set[str],
    excel_exts: set[str],
    custom_exts: set[str],
) -> str:
    """Classify a file extension into a human-friendly semantic group."""
    if ext in img_exts:
        return "images"
    if ext in excel_exts:
        return "spreadsheets"
    mapped = SEMANTIC_EXT_MAP.get(ext)
    if mapped is not None:
        return mapped
    if ext in custom_exts:
        return "custom"
    return "others"


def resource_path(rel_path: str) -> str:
    """Resolve resource paths in both source mode and PyInstaller bundle mode."""
    if hasattr(sys, "_MEIPASS"):
        base_dir = sys._MEIPASS  # type: ignore[attr-defined]
    else:
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_dir, rel_path)


def format_bytes(size_bytes: int) -> str:
    """Format byte size into compact human-readable string."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    kb = size_bytes / 1024.0
    if kb < 1024.0:
        return f"{kb:.1f} KB"
    mb = kb / 1024.0
    if mb < 1024.0:
        return f"{mb:.2f} MB"
    gb = mb / 1024.0
    if gb < 1024.0:
        return f"{gb:.2f} GB"
    return f"{gb / 1024.0:.2f} TB"


def format_share_bar(ratio: float, width: int = 6) -> str:
    """Render a refined slim horizontal share bar (e.g. '━━━━── 64.2%')."""
    clamped = max(0.0, min(1.0, ratio))
    filled = round(clamped * width)
    bar = ("━" * filled) + ("─" * (width - filled))
    return f"{bar}  {clamped * 100.0:5.1f}%"
