"""Scan_Files modular application package."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .app import FolderScannerApp

__version__ = "1.1.0"

__all__ = ["FolderScannerApp", "__version__"]


def __getattr__(name: str):
    if name == "FolderScannerApp":
        from .app import FolderScannerApp

        return FolderScannerApp
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
