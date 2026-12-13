"""Windows platform utilities: DPI, 1ms high-res timer, display refresh, safe Recycle Bin."""

from __future__ import annotations

import atexit
import ctypes
import os
import subprocess
from ctypes import wintypes

from .i18n import I18N

try:
    from send2trash import send2trash as _send2trash
except ImportError:
    _send2trash = None


def init_windows_shell() -> None:
    """Enable per-monitor DPI awareness and distinct taskbar grouping on Windows."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ScanFiles.FolderScanner.1")
    except Exception:
        pass


class _DEVMODEW(ctypes.Structure):
    _fields_ = [
        ("dmDeviceName", wintypes.WCHAR * 32),
        ("dmSpecVersion", wintypes.WORD),
        ("dmDriverVersion", wintypes.WORD),
        ("dmSize", wintypes.WORD),
        ("dmDriverExtra", wintypes.WORD),
        ("dmFields", wintypes.DWORD),
        ("dmPositionX", wintypes.LONG),
        ("dmPositionY", wintypes.LONG),
        ("dmDisplayOrientation", wintypes.DWORD),
        ("dmDisplayFixedOutput", wintypes.DWORD),
        ("dmColor", ctypes.c_short),
        ("dmDuplex", ctypes.c_short),
        ("dmYResolution", ctypes.c_short),
        ("dmTTOption", ctypes.c_short),
        ("dmCollate", ctypes.c_short),
        ("dmFormName", wintypes.WCHAR * 32),
        ("dmLogPixels", wintypes.WORD),
        ("dmBitsPerPel", wintypes.DWORD),
        ("dmPelsWidth", wintypes.DWORD),
        ("dmPelsHeight", wintypes.DWORD),
        ("dmDisplayFlags", wintypes.DWORD),
        ("dmDisplayFrequency", wintypes.DWORD),
    ]


_HIGH_RES_TIMER_ACTIVE = False


def enable_high_res_timer() -> None:
    """Raise Windows timer resolution to 1ms so high-refresh animations stay smooth."""
    global _HIGH_RES_TIMER_ACTIVE
    if _HIGH_RES_TIMER_ACTIVE:
        return
    try:
        if ctypes.windll.winmm.timeBeginPeriod(1) == 0:
            _HIGH_RES_TIMER_ACTIVE = True
            atexit.register(disable_high_res_timer)
    except Exception:
        pass


def disable_high_res_timer() -> None:
    global _HIGH_RES_TIMER_ACTIVE
    if not _HIGH_RES_TIMER_ACTIVE:
        return
    try:
        ctypes.windll.winmm.timeEndPeriod(1)
    except Exception:
        pass
    _HIGH_RES_TIMER_ACTIVE = False


def detect_display_refresh_hz() -> int:
    """Detect primary display refresh rate (e.g. 60/120/144/160/240Hz)."""
    try:
        dm = _DEVMODEW()
        dm.dmSize = ctypes.sizeof(_DEVMODEW)
        if ctypes.windll.user32.EnumDisplaySettingsW(None, -1, ctypes.byref(dm)):
            hz = int(dm.dmDisplayFrequency)
            if 30 <= hz <= 480:
                return hz
    except Exception:
        pass
    return 60


class SHFILEOPSTRUCTW(ctypes.Structure):
    if ctypes.sizeof(ctypes.c_void_p) == 4:
        _pack_ = 1
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("wFunc", wintypes.UINT),
        ("pFrom", ctypes.c_void_p),
        ("pTo", ctypes.c_void_p),
        ("fFlags", wintypes.WORD),
        ("fAnyOperationsAborted", wintypes.BOOL),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", wintypes.LPCWSTR),
    ]


# Bind Win32 APIs only on Windows so the core package (scanner, junk rules, CLI, tests)
# stays importable on other platforms.
# Use private WinDLL instances: setting argtypes on the shared `ctypes.windll.shell32` function
# objects breaks other libraries (Send2Trash passes its own SHFILEOPSTRUCTW and then fails with
# "TypeError: expected LP_SHFILEOPSTRUCTW instance").
if os.name == "nt":
    _SHELL32 = ctypes.WinDLL("shell32")
    _SHELL32.SHFileOperationW.argtypes = [ctypes.POINTER(SHFILEOPSTRUCTW)]
    _SHELL32.SHFileOperationW.restype = ctypes.c_int

    _KERNEL32 = ctypes.WinDLL("kernel32")
    _KERNEL32.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
    _KERNEL32.GetDriveTypeW.restype = wintypes.UINT
else:
    _SHELL32 = None
    _KERNEL32 = None
_DRIVE_REMOTE = 4


def is_network_path(abs_path: str) -> bool:
    """Check whether a path is on a UNC network share or mapped remote drive."""
    if abs_path.startswith("\\\\"):
        return True
    drive, _ = os.path.splitdrive(abs_path)
    if drive and _KERNEL32 is not None:
        try:
            if _KERNEL32.GetDriveTypeW(drive + "\\") == _DRIVE_REMOTE:
                return True
        except Exception:
            pass
    return False


def move_to_recycle_bin(file_path: str, lang: str = "zh") -> tuple[bool, str]:
    """Safely move a file or folder to the Windows Recycle Bin without silent permanent deletion."""
    d = I18N.get(lang, I18N["zh"])
    abs_path = os.path.abspath(os.path.normpath(file_path))
    if not os.path.exists(abs_path):
        return False, d["rec_not_exist"]

    if is_network_path(abs_path):
        return False, d["rec_net_unsupported"]

    if _SHELL32 is None:
        # Non-Windows (development/tests): Send2Trash uses the desktop trash.
        if _send2trash is None:
            return False, d["rec_fail"].format(code="send2trash")
        try:
            _send2trash(abs_path)
        except Exception as exc:
            return False, str(exc)
        return (True, d["rec_ok"]) if not os.path.exists(abs_path) else (False, d["rec_fail"].format(code="send2trash"))

    # Windows: always use our own SHFileOperation call. Unlike Send2Trash it sets
    # FOF_WANTNUKEWARNING, so an item that cannot go to the Recycle Bin (too large, drive without
    # a Recycle Bin) triggers a confirmation instead of being silently deleted for good.
    if len(abs_path) >= 260:
        return False, d["rec_long_path"]

    buf = ctypes.create_unicode_buffer(abs_path + "\0\0")
    op = SHFILEOPSTRUCTW()
    op.hwnd = 0
    op.wFunc = 3  # FO_DELETE
    op.pFrom = ctypes.addressof(buf)
    op.pTo = None
    # FOF_WANTNUKEWARNING (0x4000) prevents silent permanent delete on drives without Recycle Bin
    op.fFlags = 0x0040 | 0x0010 | 0x0004 | 0x0400 | 0x4000

    res = _SHELL32.SHFileOperationW(ctypes.byref(op))
    if op.fAnyOperationsAborted:
        return False, d["rec_aborted"]
    if res != 0 or os.path.exists(abs_path):
        return False, d["rec_fail"].format(code=res)
    return True, d["rec_ok"]


def launch_explorer_select(full_path: str) -> None:
    """Open Windows Explorer and highlight a specific file."""
    norm = os.path.normpath(full_path)
    subprocess.Popen(f'explorer.exe /select,"{norm}"')
