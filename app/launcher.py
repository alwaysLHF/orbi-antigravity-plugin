"""Cross-platform zero-setup bootstrap launcher for Orbit Companion.

Checks for app/.venv with PySide6 installed; if missing on a fresh install,
automatically creates the virtual environment and installs requirements.txt
before launching pet.py.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
VENV_DIR = APP_DIR / ".venv"
REQ_FILE = APP_DIR / "requirements.txt"
PET_SCRIPT = APP_DIR / "pet.py"


def _venv_python(gui: bool = False) -> Path:
    if sys.platform == "win32":
        name = "pythonw.exe" if gui else "python.exe"
        return VENV_DIR / "Scripts" / name
    return VENV_DIR / "bin" / "python"


def _has_pyside6(py_exe: Path) -> bool:
    if not py_exe.exists():
        return False
    try:
        res = subprocess.run(
            [str(py_exe), "-c", "import PySide6"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=8,
        )
        return res.returncode == 0
    except Exception:
        return False


def ensure_environment() -> Path:
    py = _venv_python(gui=False)
    if _has_pyside6(py):
        return py

    uv = shutil.which("uv")
    if uv:
        if not py.exists():
            subprocess.run([uv, "venv", str(VENV_DIR)], cwd=str(APP_DIR), check=True)
        subprocess.run(
            [uv, "pip", "install", "--python", str(py), "-r", str(REQ_FILE)],
            cwd=str(APP_DIR),
            check=True,
        )
    else:
        if not py.exists():
            subprocess.run([sys.executable, "-m", "venv", str(VENV_DIR)], cwd=str(APP_DIR), check=True)
        subprocess.run(
            [str(py), "-m", "pip", "install", "-r", str(REQ_FILE)],
            cwd=str(APP_DIR),
            check=True,
        )
    return py


def main() -> int:
    ensure_environment()
    args = list(sys.argv[1:])
    silent = "--silent" in args
    if silent:
        args.remove("--silent")
    foreground = "--foreground" in args
    if foreground:
        args.remove("--foreground")

    is_preview = any(a.startswith("--preview") for a in args)
    use_hidden = (silent or (sys.platform == "win32" and not foreground and not is_preview))

    py_run = _venv_python(gui=use_hidden)
    if not py_run.exists():
        py_run = _venv_python(gui=False)

    if use_hidden:
        kwargs: dict = {
            "cwd": str(APP_DIR),
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "close_fds": True,
        }
        if sys.platform == "win32":
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = 0  # SW_HIDE
            kwargs["startupinfo"] = si
            kwargs["creationflags"] = 0x08000000 | 0x00000200  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
        else:
            kwargs["start_new_session"] = True
        subprocess.Popen([str(py_run), str(PET_SCRIPT), *args], **kwargs)
        return 0

    return subprocess.call([str(py_run), str(PET_SCRIPT), *args], cwd=str(APP_DIR))


if __name__ == "__main__":
    raise SystemExit(main())
