"""Lightweight Antigravity lifecycle hook bridge for Orbit Companion.

Writes live work-status updates to data/agy_status.json and silently launches
Orbit Companion on new conversations when auto_launch is enabled and no
instance is currently running.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from autostart import is_companion_running

APP_DIR = Path(__file__).resolve().parent
DATA_DIR = APP_DIR / "data"
STATUS_PATH = DATA_DIR / "agy_status.json"
SETTINGS_PATH = DATA_DIR / "settings.json"
MANUAL_QUIT_PATH = DATA_DIR / "manual_quit.json"

# Maps tool names -> (normalized state, i18n labelKey)
TOOL_STATE_MAP: dict[str, tuple[str, str]] = {
    "read_file": ("reading", "agy_reading"),
    "view_file": ("reading", "agy_reading"),
    "view_file_outline": ("reading", "agy_reading_outline"),
    "view_code_item": ("reading", "agy_reading"),
    "grep_search": ("reading", "agy_reading_search"),
    "find_by_name": ("reading", "agy_reading_files"),
    "list_dir": ("reading", "agy_reading_files"),
    "edit_file": ("coding", "agy_coding_edit"),
    "write_file": ("coding", "agy_coding_write"),
    "write_to_file": ("coding", "agy_coding_write"),
    "replace_file_content": ("coding", "agy_coding_edit"),
    "multi_replace_file_content": ("coding", "agy_coding_edit"),
    "run_command": ("running", "agy_running"),
    "command_status": ("running", "agy_running"),
    "search_web": ("searching", "agy_searching"),
    "read_url_content": ("searching", "agy_searching"),
    "ask_question": ("waiting", "agy_waiting"),
    "invoke_subagent": ("working", "agy_subagent"),
    "run_workflow": ("working", "agy_subagent"),
}


def _classify_event(event: str, payload: dict) -> tuple[str, str, str]:
    """Returns (state, label_key, tool_name)."""
    if event == "SessionStart":
        return "greeting", "agy_greeting", ""

    if event == "PreInvocation":
        inv = payload.get("invocationNum", 0)
        return "thinking", ("agy_thinking" if inv == 0 else "agy_thinking_next"), ""

    if event == "PreToolUse":
        tool_call = payload.get("toolCall") or {}
        tool_name = str(tool_call.get("name") or "").lower()
        if tool_name in TOOL_STATE_MAP:
            st, lkey = TOOL_STATE_MAP[tool_name]
            return st, lkey, tool_name
        if "browser" in tool_name:
            return "searching", "agy_browser", tool_name
        if "image" in tool_name:
            return "coding", "agy_coding_image", tool_name
        return "working", "agy_working", tool_name

    if event == "PostToolUse":
        tool_call = payload.get("toolCall") or {}
        tool_name = str(tool_call.get("name") or "").lower()
        if payload.get("error"):
            return "warning", "agy_warning", tool_name
        return "thinking", "agy_thinking_result", tool_name

    if event == "Stop":
        reason = str(payload.get("terminationReason") or "")
        if reason == "ERROR" or payload.get("error"):
            return "error", "agy_error", ""
        if reason == "USER_CANCELED":
            return "canceled", "agy_canceled", ""
        return "done", "agy_done", ""

    return "idle", "", ""


def _write_status_atomic(record: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path = DATA_DIR / f".agy_status.{os.getpid()}.tmp"
    data = json.dumps(record, ensure_ascii=False)
    try:
        tmp_path.write_text(data, encoding="utf-8")
        for _ in range(4):
            try:
                os.replace(tmp_path, STATUS_PATH)
                return
            except PermissionError:
                time.sleep(0.008)
    finally:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass


def _is_auto_launch_enabled() -> bool:
    try:
        if SETTINGS_PATH.exists():
            data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            if isinstance(data.get("auto_launch"), bool):
                return data["auto_launch"]
    except Exception:
        pass
    # Opt-in on fresh installs to avoid silent background launches without explicit user action
    return False


def _was_manually_dismissed(conv_id: str) -> bool:
    try:
        if not MANUAL_QUIT_PATH.exists():
            return False
        data = json.loads(MANUAL_QUIT_PATH.read_text(encoding="utf-8"))
        quit_ts = float(data.get("timestamp") or 0.0)
        quit_conv = str(data.get("conversationId") or "")
        # Respect manual quit within the same conversation, or within 10 minutes
        if conv_id and quit_conv and conv_id == quit_conv:
            return True
        if (time.time() - quit_ts) < 600.0:
            return True
    except Exception:
        pass
    return False


def _maybe_auto_launch(event: str, payload: dict) -> None:
    """Silently launches Orbit Companion on SessionStart or turn start if not running."""
    if event not in ("SessionStart", "PreInvocation"):
        return
    if event == "PreInvocation" and int(payload.get("invocationNum", 0)) != 0:
        return
    if not _is_auto_launch_enabled():
        return
    if is_companion_running():
        return

    conv_id = str(payload.get("conversationId") or "")
    if _was_manually_dismissed(conv_id):
        return

    if sys.platform == "win32":
        py_gui = APP_DIR / ".venv" / "Scripts" / "pythonw.exe"
        py_cli = APP_DIR / ".venv" / "Scripts" / "python.exe"
        runner = py_gui if py_gui.exists() else (py_cli if py_cli.exists() else None)
    else:
        py_unix = APP_DIR / ".venv" / "bin" / "python"
        runner = py_unix if py_unix.exists() else None

    pet_script = APP_DIR / "pet.py"
    if runner is None or not pet_script.exists():
        return

    try:
        kwargs: dict = {
            "cwd": str(APP_DIR),
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "close_fds": True,
        }
        if sys.platform == "win32":
            # Never combine DETACHED_PROCESS with CREATE_NO_WINDOW (Microsoft docs: mutually exclusive).
            # CREATE_NO_WINDOW + SW_HIDE guarantees zero terminal popup even when uv's venv trampoline spawns python.exe.
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = 0  # SW_HIDE
            kwargs["startupinfo"] = si
            kwargs["creationflags"] = 0x08000000 | 0x00000200  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
        else:
            kwargs["start_new_session"] = True
        subprocess.Popen([str(runner), str(pet_script)], **kwargs)
    except Exception:
        pass


def main() -> int:
    fallback_event = ""
    if len(sys.argv) >= 3 and sys.argv[1] == "--event":
        fallback_event = sys.argv[2]

    payload: dict = {}
    try:
        raw = sys.stdin.read()
        if raw.strip():
            payload = json.loads(raw)
    except Exception:
        payload = {}

    event = str(payload.get("hookEventName") or fallback_event or "")
    state, label_key, tool_name = _classify_event(event, payload)

    try:
        record = {
            "state": state,
            "labelKey": label_key,
            "tool": tool_name,
            "event": event,
            "conversationId": str(payload.get("conversationId") or ""),
            "timestamp": time.time(),
            "pid": os.getpid(),
        }
        _write_status_atomic(record)
        _maybe_auto_launch(event, payload)
    except Exception:
        pass

    # Strictly observe-only: omit "decision" on PreToolUse so normal Antigravity permission checks remain untouched
    if event == "Stop":
        sys.stdout.write('{"decision": "stop"}\n')
    else:
        sys.stdout.write("{}\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
