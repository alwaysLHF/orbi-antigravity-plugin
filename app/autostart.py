"""Cross-platform single-instance lock and Windows Startup helpers for Orbit Companion."""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from pathlib import Path

MUTEX_NAME = "Local\\OrbitCompanionSingleInstance"
APP_DIR = Path(__file__).resolve().parent
DATA_DIR = APP_DIR / "data"
POSIX_LOCK_PATH = DATA_DIR / "instance.lock"
VBS_LAUNCHER = APP_DIR / "start_pet.vbs"


def get_startup_shortcut_path() -> Path | None:
    if sys.platform != "win32":
        return None
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "Orbit Companion.lnk"


def is_windows_startup_enabled() -> bool:
    lnk = get_startup_shortcut_path()
    return bool(lnk and lnk.exists())


def set_windows_startup(enabled: bool) -> bool:
    """Creates or removes the Windows Startup folder shortcut cleanly. No-op on non-Windows."""
    lnk = get_startup_shortcut_path()
    if lnk is None:
        return False
    try:
        if not enabled:
            if lnk.exists():
                lnk.unlink()
            return False

        lnk.parent.mkdir(parents=True, exist_ok=True)
        vbs_escape = lambda s: str(s).replace('"', '""')
        ps_cmd = (
            f'$ws = New-Object -ComObject WScript.Shell; '
            f'$sc = $ws.CreateShortcut("{vbs_escape(lnk)}"); '
            f'$sc.TargetPath = "{vbs_escape(VBS_LAUNCHER)}"; '
            f'$sc.WorkingDirectory = "{vbs_escape(APP_DIR)}"; '
            f'$sc.Description = "Orbit Companion Anti-Gravity Desktop Pet"; '
            f'$sc.Save()'
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_cmd],
            check=False,
            creationflags=0x08000000,  # CREATE_NO_WINDOW
            timeout=6,
        )
        return lnk.exists()
    except Exception:
        return is_windows_startup_enabled()


def is_companion_running() -> bool:
    """Fast cross-platform check whether an Orbit Companion instance is already running."""
    if sys.platform == "win32":
        try:
            from ctypes import wintypes

            kernel32 = ctypes.windll.kernel32
            kernel32.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
            kernel32.OpenMutexW.restype = wintypes.HANDLE
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel32.CloseHandle.restype = wintypes.BOOL

            handle = kernel32.OpenMutexW(0x00100000, False, MUTEX_NAME)
            if handle:
                kernel32.CloseHandle(handle)
                return True
        except Exception:
            pass
        return False

    # POSIX (macOS / Linux): non-blocking flock probe
    try:
        import fcntl

        if not POSIX_LOCK_PATH.exists():
            return False
        with open(POSIX_LOCK_PATH, "a+") as fh:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                return False
            except BlockingIOError:
                return True
    except Exception:
        return False


class SingleInstanceLock:
    """Holds a Win32 named mutex (Windows) or flock file (macOS/Linux) for process lifetime."""

    def __init__(self) -> None:
        self._handle = None
        self._posix_fp = None
        self.already_running: bool = False

    def acquire(self) -> bool:
        if sys.platform == "win32":
            try:
                from ctypes import wintypes

                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
                kernel32.CreateMutexW.restype = wintypes.HANDLE
                handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
                err = ctypes.get_last_error()
                self._handle = handle
                if err == 183:  # ERROR_ALREADY_EXISTS
                    self.already_running = True
                    return False
                return True
            except Exception:
                return True

        try:
            import fcntl

            DATA_DIR.mkdir(parents=True, exist_ok=True)
            fp = open(POSIX_LOCK_PATH, "a+")
            try:
                fcntl.flock(fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                fp.close()
                self.already_running = True
                return False
            self._posix_fp = fp
            return True
        except Exception:
            return True

    def release(self) -> None:
        if sys.platform == "win32" and self._handle:
            try:
                from ctypes import wintypes

                kernel32 = ctypes.windll.kernel32
                kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
                kernel32.CloseHandle.restype = wintypes.BOOL
                kernel32.CloseHandle(self._handle)
            except Exception:
                pass
            self._handle = None

        if self._posix_fp is not None:
            try:
                import fcntl

                fcntl.flock(self._posix_fp.fileno(), fcntl.LOCK_UN)
                self._posix_fp.close()
            except Exception:
                pass
            self._posix_fp = None
