"""Application entry point for Scan_Files (Logical Folder Tree, Pivot & Image Inspector)."""

from __future__ import annotations

import tkinter as tk

from scan_files.win_platform import init_windows_shell


def main() -> None:
    init_windows_shell()
    from scan_files.app import FolderScannerApp

    root = tk.Tk()
    FolderScannerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
