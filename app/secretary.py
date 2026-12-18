"""Work Assistant & Desktop Secretary core engine for Orbit Companion (PySide6).

Manages:
1. Scheduled AI Web Tasks (Orbi-managed schedules + auto-discovered Antigravity schedule sidecars)
2. Personal Work To-Dos (with 1-click AI delegation to local Antigravity via `agentapi`)
3. Real-time result sync (watching `secretary.json` updated atomically by `secretary_report.py`)
4. Customizable Daily Briefings (user-editable `HH:MM` schedule slots, e.g., 09:30 & 18:00)
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


VALID_STATUSES = ("pending", "running", "done", "needs_attention", "failed")
TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})$")
CONV_ID_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.IGNORECASE)


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def parse_briefing_times(raw: str) -> list[str]:
    """Parses comma/space-separated HH:MM slots into sorted unique normalized strings."""
    tokens = re.split(r"[,，;\s]+", raw.strip())
    out: list[str] = []
    seen: set[str] = set()
    for tok in tokens:
        m = TIME_RE.match(tok.strip())
        if not m:
            continue
        hh, mm = int(m.group(1)), int(m.group(2))
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            norm = f"{hh:02d}:{mm:02d}"
            if norm not in seen:
                seen.add(norm)
                out.append(norm)
    out.sort()
    return out


def format_url_host(url: str) -> str:
    if not url:
        return ""
    try:
        parsed = urlparse(url if "://" in url else f"https://{url}")
        return parsed.netloc or url[:28]
    except Exception:
        return url[:28]


@dataclass
class ScheduledTask:
    id: str
    title: str
    url: str = ""
    schedule_kind: str = "daily"  # "daily" | "interval" | "manual" | "sidecar"
    schedule_value: str = "09:00"  # "HH:MM" for daily, minutes str for interval, cron for sidecar
    instructions: str = ""
    enabled: bool = True
    status: str = "pending"
    last_run_at: str = ""
    last_run_ts: float = 0.0
    last_slot_key: str = ""
    last_summary: str = ""
    last_report_path: str = ""
    last_conversation_id: str = ""
    source: str = "orbi"  # "orbi" | "sidecar"
    sidecar_id: str = ""
    created_at: str = ""
    history: list[dict[str, Any]] = field(default_factory=list)

    def schedule_display(self, lang: str) -> str:
        if self.schedule_kind == "daily":
            return f"每天 {self.schedule_value}" if lang == "zh" else f"Daily {self.schedule_value}"
        if self.schedule_kind == "weekly":
            parts = self.schedule_value.strip().split()
            wd = int(parts[0]) if parts and parts[0].isdigit() else 5
            hm = parts[1] if len(parts) >= 2 else "11:00"
            wd = max(1, min(7, wd))
            zh_days = {1: "周一", 2: "周二", 3: "周三", 4: "周四", 5: "周五", 6: "周六", 7: "周日"}
            en_days = {1: "Mon", 2: "Tue", 3: "Wed", 4: "Thu", 5: "Fri", 6: "Sat", 7: "Sun"}
            return f"每{zh_days[wd]} {hm}" if lang == "zh" else f"Every {en_days[wd]} {hm}"
        if self.schedule_kind == "interval":
            mins = max(1, int(self.schedule_value) if self.schedule_value.isdigit() else 60)
            if mins >= 60 and mins % 60 == 0:
                hrs = mins // 60
                return f"每 {hrs} 小时" if lang == "zh" else f"Every {hrs}h"
            return f"每 {mins} 分钟" if lang == "zh" else f"Every {mins}m"
        if self.schedule_kind == "sidecar":
            raw = (self.schedule_value or "").strip()
            if raw:
                expr = re.sub(r"^CRON_TZ=\S+\s+", "", raw)
                parts = expr.split()
                if len(parts) == 5:
                    minute, hour, dom, mon, dow = parts
                    if minute.isdigit() and hour.isdigit():
                        hm = f"{int(hour):02d}:{int(minute):02d}"
                        if dom == "*" and mon == "*" and dow == "*":
                            return f"每天 {hm}" if lang == "zh" else f"Daily {hm}"
                        if dom == "*" and mon == "*" and dow.isdigit():
                            wd = 7 if int(dow) in (0, 7) else max(1, min(7, int(dow)))
                            zh_days = {1: "周一", 2: "周二", 3: "周三", 4: "周四", 5: "周五", 6: "周六", 7: "周日"}
                            en_days = {1: "Mon", 2: "Tue", 3: "Wed", 4: "Thu", 5: "Fri", 6: "Sat", 7: "Sun"}
                            return f"每{zh_days[wd]} {hm}" if lang == "zh" else f"Every {en_days[wd]} {hm}"
                return expr
            return "定时自动化" if lang == "zh" else "Automation"
        return "仅手动" if lang == "zh" else "Manual"


@dataclass
class TodoItem:
    id: str
    title: str
    due_text: str = ""
    status: str = "pending"
    created_at: str = ""
    completed_at: str = ""
    last_summary: str = ""
    last_report_path: str = ""
    last_conversation_id: str = ""
    ai_delegated: bool = False
    history: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class SecretaryEvent:
    kind: str  # "briefing" | "task_done" | "task_attention" | "task_failed" | "todo_done" | "todo_attention"
    title: str
    summary: str
    report_path: str = ""
    url: str = ""


class SecretaryEngine:
    """Persistent manager for scheduled AI web tasks, work to-dos, dispatching, and custom briefings."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self._app_dir = Path(__file__).resolve().parent
        self._data_dir = data_dir or (self._app_dir / "data")
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._reports_dir = self._data_dir / "reports"
        self._reports_dir.mkdir(parents=True, exist_ok=True)
        self._path = self._data_dir / "secretary.json"
        self._report_helper = self._app_dir / "secretary_report.py"

        self.scheduled_tasks: list[ScheduledTask] = []
        self.todos: list[TodoItem] = []
        self.briefing_enabled: bool = True
        self.briefing_times: list[str] = ["09:30", "18:00"]
        self.last_briefing_slot: str = ""
        self.last_briefing_report: str = ""

        self._lock = threading.RLock()
        self._last_mtime: float = 0.0
        self._last_sidecar_sync: float = 0.0
        self._known_statuses: dict[str, str] = {}

        self.load()
        self.sync_sidecars(force=True)
        self._snapshot_statuses()

    @property
    def reports_dir(self) -> Path:
        return self._reports_dir

    def _snapshot_statuses(self) -> None:
        snap: dict[str, str] = {}
        for t in self.scheduled_tasks:
            snap[f"task:{t.id}"] = t.status
        for td in self.todos:
            snap[f"todo:{td.id}"] = td.status
        self._known_statuses = snap

    def load(self) -> None:
        with self._lock:
            if not self._path.exists():
                self.save()
                return
            try:
                raw = json.loads(self._path.read_text(encoding="utf-8"))
                self._last_mtime = self._path.stat().st_mtime
            except Exception:
                return

            self.briefing_enabled = bool(raw.get("briefing_enabled", True))
            bt = raw.get("briefing_times")
            if isinstance(bt, list):
                cleaned = parse_briefing_times(",".join(str(x) for x in bt))
                if cleaned:
                    self.briefing_times = cleaned
            self.last_briefing_slot = str(raw.get("last_briefing_slot", ""))
            self.last_briefing_report = str(raw.get("last_briefing_report", ""))

            tasks: list[ScheduledTask] = []
            for item in raw.get("scheduled_tasks", []):
                if not isinstance(item, dict) or not item.get("id"):
                    continue
                st = str(item.get("status", "pending"))
                if st not in VALID_STATUSES:
                    st = "pending"
                tasks.append(
                    ScheduledTask(
                        id=str(item["id"]),
                        title=str(item.get("title", "Untitled Task")),
                        url=str(item.get("url", "")),
                        schedule_kind=str(item.get("schedule_kind", "daily")),
                        schedule_value=str(item.get("schedule_value", "09:00")),
                        instructions=str(item.get("instructions", "")),
                        enabled=bool(item.get("enabled", True)),
                        status=st,
                        last_run_at=str(item.get("last_run_at", "")),
                        last_run_ts=float(item.get("last_run_ts", 0.0) or 0.0),
                        last_slot_key=str(item.get("last_slot_key", "")),
                        last_summary=str(item.get("last_summary", "")),
                        last_report_path=str(item.get("last_report_path", "")),
                        last_conversation_id=str(item.get("last_conversation_id", "")),
                        source=str(item.get("source", "orbi")),
                        sidecar_id=str(item.get("sidecar_id", "")),
                        created_at=str(item.get("created_at", "")),
                        history=list(item.get("history", []))[:10] if isinstance(item.get("history"), list) else [],
                    )
                )
            self.scheduled_tasks = tasks

            todos: list[TodoItem] = []
            for item in raw.get("todos", []):
                if not isinstance(item, dict) or not item.get("id"):
                    continue
                st = str(item.get("status", "pending"))
                if st not in VALID_STATUSES:
                    st = "pending"
                todos.append(
                    TodoItem(
                        id=str(item["id"]),
                        title=str(item.get("title", "")),
                        due_text=str(item.get("due_text", "")),
                        status=st,
                        created_at=str(item.get("created_at", "")),
                        completed_at=str(item.get("completed_at", "")),
                        last_summary=str(item.get("last_summary", "")),
                        last_report_path=str(item.get("last_report_path", "")),
                        last_conversation_id=str(item.get("last_conversation_id", "")),
                        ai_delegated=bool(item.get("ai_delegated", False)),
                        history=list(item.get("history", []))[:10] if isinstance(item.get("history"), list) else [],
                    )
                )
            self.todos = todos

    def save(self) -> None:
        with self._lock:
            payload = {
                "updated_at": _now_str(),
                "briefing_enabled": self.briefing_enabled,
                "briefing_times": self.briefing_times,
                "last_briefing_slot": self.last_briefing_slot,
                "last_briefing_report": self.last_briefing_report,
                "scheduled_tasks": [asdict(t) for t in self.scheduled_tasks],
                "todos": [asdict(td) for td in self.todos],
            }
            tmp = self._path.with_suffix(".json.tmp")
            try:
                tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                os.replace(tmp, self._path)
                self._last_mtime = self._path.stat().st_mtime
            except OSError:
                pass

    # -------------------------------------------------------------------------
    # Sidecar Auto-Discovery (reads native Antigravity scheduled automations)
    # -------------------------------------------------------------------------
    def sync_sidecars(self, force: bool = False) -> bool:
        now = time.time()
        if not force and (now - self._last_sidecar_sync) < 30.0:
            return False
        self._last_sidecar_sync = now

        sidecars_root = Path.home() / ".gemini" / "config" / "sidecars"
        sidecar_data_root = Path.home() / ".gemini" / "antigravity" / "sidecar_data"
        if not sidecars_root.exists():
            return False

        changed = False
        with self._lock:
            orbi_by_id = {t.id: t for t in self.scheduled_tasks if t.source == "orbi"}
            orbi_by_title = {t.title.strip(): t for t in self.scheduled_tasks if t.source == "orbi" and t.title.strip()}
            by_sid = {t.sidecar_id: t for t in self.scheduled_tasks if t.source == "sidecar" and t.sidecar_id}
            seen_sids: set[str] = set()
            linked_sids: set[str] = set()

            for sub in sidecars_root.iterdir():
                if not sub.is_dir():
                    continue
                cfg_file = sub / "sidecar.json"
                if not cfg_file.exists():
                    continue
                try:
                    cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
                except Exception:
                    continue
                if cfg.get("builtin") != "schedule":
                    continue

                sid = sub.name
                seen_sids.add(sid)
                args = cfg.get("args") or []
                cron_expr = str(args[0]) if args else ""
                prompt_text = str(args[-1]) if len(args) >= 2 else str(cfg.get("description", ""))
                disp = str(cfg.get("display_name") or sid).strip()

                # If this Antigravity automation already reports back to an existing Orbi task
                # (via `--kind task --id <id>` or matching title), link them instead of duplicating!
                linked_orbi: ScheduledTask | None = None
                id_m = re.search(r"--kind\s+task\s+--id\s+([A-Za-z0-9_-]+)", prompt_text)
                if id_m and id_m.group(1) in orbi_by_id:
                    linked_orbi = orbi_by_id[id_m.group(1)]
                elif disp in orbi_by_title:
                    linked_orbi = orbi_by_title[disp]

                if linked_orbi is not None:
                    linked_sids.add(sid)
                    if linked_orbi.sidecar_id != sid:
                        linked_orbi.sidecar_id = sid
                        changed = True
                    continue

                # Extract first URL if present in prompt
                url_m = re.search(r"https?://[^\s)\"'>]+", prompt_text)
                found_url = url_m.group(0) if url_m else ""

                # Check latest run timestamp from sidecar_data/<sid>/events or logs
                latest_run_str = ""
                data_sub = sidecar_data_root / sid
                for sub_name in ("events", "logs"):
                    d = data_sub / sub_name
                    if d.exists():
                        try:
                            files = [f for f in d.iterdir() if f.is_file()]
                            if files:
                                newest = max(files, key=lambda f: f.stat().st_mtime)
                                latest_run_str = datetime.fromtimestamp(newest.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
                        except OSError:
                            pass

                if sid in by_sid:
                    task = by_sid[sid]
                    if task.title != disp or task.schedule_value != cron_expr:
                        task.title = disp
                        task.schedule_value = cron_expr
                        task.instructions = prompt_text
                        changed = True
                    if latest_run_str and not task.last_run_at:
                        task.last_run_at = latest_run_str
                        changed = True
                else:
                    self.scheduled_tasks.append(
                        ScheduledTask(
                            id=f"sc_{sid}",
                            title=disp,
                            url=found_url,
                            schedule_kind="sidecar",
                            schedule_value=cron_expr,
                            instructions=prompt_text,
                            enabled=True,
                            status="pending",
                            last_run_at=latest_run_str,
                            last_summary=str(cfg.get("description", ""))[:120],
                            source="sidecar",
                            sidecar_id=sid,
                            created_at=_now_str(),
                        )
                    )
                    changed = True

            # Remove duplicate sidecar cards that are already linked to an Orbi task (or removed on disk)
            pruned = [
                t
                for t in self.scheduled_tasks
                if not (t.source == "sidecar" and t.sidecar_id and (t.sidecar_id in linked_sids or t.sidecar_id not in seen_sids))
            ]
            if len(pruned) != len(self.scheduled_tasks):
                self.scheduled_tasks = pruned
                changed = True

            if changed:
                self.save()
        return changed

    # -------------------------------------------------------------------------
    # CRUD: Scheduled Web Tasks & Work To-Dos
    # -------------------------------------------------------------------------
    def add_scheduled_task(
        self,
        title: str,
        url: str,
        schedule_kind: str,
        schedule_value: str,
        instructions: str,
    ) -> ScheduledTask:
        t = ScheduledTask(
            id=uuid.uuid4().hex[:8],
            title=title.strip(),
            url=url.strip(),
            schedule_kind=schedule_kind if schedule_kind in ("daily", "weekly", "interval", "manual") else "daily",
            schedule_value=schedule_value.strip() or "09:00",
            instructions=instructions.strip(),
            enabled=True,
            status="pending",
            last_run_ts=time.time() if schedule_kind == "interval" else 0.0,
            created_at=_now_str(),
        )
        with self._lock:
            self.scheduled_tasks.insert(0, t)
            self._known_statuses[f"task:{t.id}"] = t.status
            self.save()
        return t

    def toggle_task_enabled(self, task_id: str) -> ScheduledTask | None:
        with self._lock:
            for t in self.scheduled_tasks:
                if t.id == task_id:
                    t.enabled = not t.enabled
                    self.save()
                    return t
        return None

    def remove_scheduled_task(self, task_id: str) -> bool:
        with self._lock:
            before = len(self.scheduled_tasks)
            self.scheduled_tasks = [t for t in self.scheduled_tasks if t.id != task_id]
            if len(self.scheduled_tasks) != before:
                self._known_statuses.pop(f"task:{task_id}", None)
                self.save()
                return True
        return False

    def add_todo(self, title: str, due_text: str = "") -> TodoItem:
        td = TodoItem(
            id=uuid.uuid4().hex[:8],
            title=title.strip(),
            due_text=due_text.strip(),
            status="pending",
            created_at=_now_str(),
        )
        with self._lock:
            self.todos.insert(0, td)
            self._known_statuses[f"todo:{td.id}"] = td.status
            self.save()
        return td

    def toggle_todo_done(self, todo_id: str) -> TodoItem | None:
        with self._lock:
            for td in self.todos:
                if td.id == todo_id:
                    if td.status == "done":
                        td.status = "pending"
                        td.completed_at = ""
                    else:
                        td.status = "done"
                        td.completed_at = _now_str()
                    self._known_statuses[f"todo:{td.id}"] = td.status
                    self.save()
                    return td
        return None

    def remove_todo(self, todo_id: str) -> bool:
        with self._lock:
            before = len(self.todos)
            self.todos = [td for td in self.todos if td.id != todo_id]
            if len(self.todos) != before:
                self._known_statuses.pop(f"todo:{todo_id}", None)
                self.save()
                return True
        return False

    def set_briefing_config(self, enabled: bool, raw_times: str | None = None) -> list[str]:
        with self._lock:
            self.briefing_enabled = enabled
            if raw_times is not None:
                parsed = parse_briefing_times(raw_times)
                if parsed:
                    self.briefing_times = parsed
            self.save()
            return list(self.briefing_times)

    def get_task(self, task_id: str) -> ScheduledTask | None:
        with self._lock:
            for t in self.scheduled_tasks:
                if t.id == task_id:
                    return t
        return None

    def get_todo(self, todo_id: str) -> TodoItem | None:
        with self._lock:
            for td in self.todos:
                if td.id == todo_id:
                    return td
        return None

    # -------------------------------------------------------------------------
    # Dispatch to Local Antigravity (`agy -p --output-format json`)
    # -------------------------------------------------------------------------
    def _find_agy_cli(self) -> str | None:
        exe = shutil.which("agy") or shutil.which("agy.exe")
        if exe:
            return exe
        candidates = [
            Path(os.environ.get("LOCALAPPDATA", "")) / "agy" / "bin" / "agy.exe",
            Path.home() / "AppData" / "Local" / "agy" / "bin" / "agy.exe",
            Path.home() / ".local" / "bin" / "agy",
            Path("/usr/local/bin/agy"),
            Path("/opt/homebrew/bin/agy"),
        ]
        for cand in candidates:
            try:
                if cand.is_file():
                    return str(cand)
            except OSError:
                continue
        return None

    def _build_dispatch_prompt(
        self,
        kind: str,
        item_id: str,
        title: str,
        url: str,
        instructions: str,
        report_path: Path,
        lang: str,
    ) -> str:
        py_exe = sys.executable
        if py_exe.lower().endswith("pythonw.exe"):
            cand = Path(py_exe).with_name("python.exe")
            if cand.exists():
                py_exe = str(cand)

        helper = str(self._report_helper)
        data_file = str(self._path)
        rep = str(report_path)
        url_line = f"Target URL: {url}\n" if url else ""
        lang_hint = "简体中文" if lang == "zh" else "English"

        return (
            f"[Orbi Secretary Task]\n"
            f"Title: {title}\n"
            f"{url_line}"
            f"Instructions: {instructions or title}\n\n"
            f"Execution Requirements:\n"
            f"1. If a Target URL is provided, use the browser subagent to visit and inspect/perform the requested actions.\n"
            f"2. If the website requires manual login, 2FA, CAPTCHA, or payment, DO NOT bypass it — stop cleanly and report status `needs_attention` explaining exactly what the user needs to do.\n"
            f"3. Write a concise, well-structured Markdown execution report in {lang_hint} to:\n"
            f"   {rep}\n"
            f"4. MUST report the final outcome back to Orbi by running this exact command:\n"
            f'   "{py_exe}" "{helper}" --kind {kind} --id {item_id} --status <done|needs_attention|failed> '
            f'--summary "<1-sentence concise outcome in {lang_hint}>" --report "{rep}" --data-file "{data_file}"\n'
        )

    def _extract_one_line_summary(self, text: str, lang: str) -> str:
        for raw_line in text.splitlines():
            s = raw_line.strip().lstrip("#*-•> ").strip()
            if not s or s.startswith("|") or s.startswith("---"):
                continue
            if len(s) > 100:
                return s[:97] + "..."
            return s
        return "执行完成，请点「报告」查看详情" if lang == "zh" else "Completed — click Report for details"

    def _spawn_agy_async(
        self, kind: str, item_id: str, title: str, prompt: str, report_path: Path, lang: str
    ) -> tuple[bool, str]:
        agy_exe = self._find_agy_cli()
        if not agy_exe:
            err = "未找到本机 agy 命令（请确认已安装 Antigravity CLI）" if lang == "zh" else "Local agy CLI not found"
            return False, err

        full_cmd = [
            agy_exe,
            "-p",
            prompt,
            "--output-format",
            "json",
            "--print-timeout",
            "10m",
        ]

        def _worker() -> None:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            started_ts = time.time()
            try:
                proc = subprocess.run(
                    full_cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=630,
                    creationflags=flags,
                )
                stdout = (proc.stdout or "").strip()
                stderr = (proc.stderr or "").strip()

                payload: dict[str, Any] = {}
                if stdout:
                    try:
                        payload = json.loads(stdout)
                    except Exception:
                        # Try parsing the last JSON object line if extra logs preceded it
                        for line in reversed(stdout.splitlines()):
                            line = line.strip()
                            if line.startswith("{") and line.endswith("}"):
                                try:
                                    payload = json.loads(line)
                                    break
                                except Exception:
                                    pass

                conv_id = str(payload.get("conversation_id") or "").strip()
                if not conv_id:
                    cm = CONV_ID_RE.search(stdout + "\n" + stderr)
                    conv_id = cm.group(0) if cm else ""
                resp_text = str(payload.get("response") or "").strip()

                # Reload latest disk state first in case secretary_report.py already updated it!
                self.load()
                with self._lock:
                    target = self.get_task(item_id) if kind == "task" else self.get_todo(item_id)
                    if target is None:
                        return
                    if conv_id and not target.last_conversation_id:
                        target.last_conversation_id = conv_id

                    # If agent did not already write the report file during this run, save response as Markdown report!
                    if resp_text:
                        need_write_rep = (not report_path.exists()) or (report_path.stat().st_mtime < started_ts)
                        if need_write_rep:
                            try:
                                report_path.write_text(f"# {title}\n\n{resp_text}\n", encoding="utf-8")
                                target.last_report_path = str(report_path)
                            except OSError:
                                pass

                    # If secretary_report.py already transitioned status out of 'running', preserve it!
                    if target.status == "running":
                        api_status = str(payload.get("status") or "").upper()
                        if proc.returncode != 0 or (api_status and api_status != "SUCCESS"):
                            target.status = "failed"
                            err_lines = [
                                ln.strip()
                                for ln in (stderr or str(payload.get("error") or "") or stdout or f"exit {proc.returncode}").splitlines()
                                if ln.strip()
                            ]
                            msg = err_lines[0][:110] if err_lines else f"status={api_status or proc.returncode}"
                            target.last_summary = (
                                f"执行失败：{msg}" if lang == "zh" else f"Execution failed: {msg}"
                            )
                        elif not resp_text:
                            target.status = "needs_attention"
                            target.last_summary = (
                                "CLI 未返回内容（网页/登录类任务请使用 Antigravity 定时自动化或在对话中执行）"
                                if lang == "zh"
                                else "Empty CLI response (use Antigravity Automation for browser/logged-in tasks)"
                            )
                        else:
                            low = resp_text.lower()
                            needs_attn = any(
                                kw in low
                                for kw in (
                                    "needs_attention",
                                    "auth_required",
                                    "captcha",
                                    "需要登录",
                                    "请先登录",
                                    "扫码登录",
                                    "验证码",
                                    "无法连接",
                                    "无法访问",
                                )
                            )
                            target.status = "needs_attention" if needs_attn else "done"
                            target.last_summary = self._extract_one_line_summary(resp_text, lang)
                            if kind == "task":
                                target.last_run_at = _now_str()
                            elif target.status == "done":
                                target.completed_at = _now_str()
                    self.save()
            except Exception as exc:
                self.load()
                with self._lock:
                    target = self.get_task(item_id) if kind == "task" else self.get_todo(item_id)
                    if target is not None and target.status == "running":
                        target.status = "failed"
                        target.last_summary = (
                            f"执行异常：{str(exc)[:90]}" if lang == "zh" else f"Execution error: {str(exc)[:90]}"
                        )
                        self.save()

        threading.Thread(target=_worker, name=f"orbi-dispatch-{item_id}", daemon=True).start()
        return True, ""

    def dispatch_scheduled_task(self, task_id: str, lang: str = "zh") -> tuple[bool, str]:
        with self._lock:
            task = self.get_task(task_id)
            if task is None:
                return False, "Task not found"
            report_path = self._reports_dir / f"task_{task.id}.md"
            prompt = self._build_dispatch_prompt(
                kind="task",
                item_id=task.id,
                title=task.title,
                url=task.url,
                instructions=task.instructions,
                report_path=report_path,
                lang=lang,
            )
            task.status = "running"
            task.last_run_at = _now_str()
            task.last_run_ts = time.time()
            task.last_report_path = str(report_path)
            task.last_summary = "AI 正在执行网页巡检与操作..." if lang == "zh" else "AI is running web inspection..."
            self._known_statuses[f"task:{task.id}"] = "running"
            self.save()

        ok, err = self._spawn_agy_async("task", task.id, task.title, prompt, report_path, lang)
        if not ok:
            with self._lock:
                t2 = self.get_task(task_id)
                if t2:
                    t2.status = "failed"
                    t2.last_summary = err
                    self.save()
        return ok, err

    def delegate_todo_to_ai(self, todo_id: str, lang: str = "zh") -> tuple[bool, str]:
        with self._lock:
            td = self.get_todo(todo_id)
            if td is None:
                return False, "Todo not found"
            report_path = self._reports_dir / f"todo_{td.id}.md"
            url_m = re.search(r"https?://[^\s)\"'>]+", td.title)
            url = url_m.group(0) if url_m else ""
            prompt = self._build_dispatch_prompt(
                kind="todo",
                item_id=td.id,
                title=td.title,
                url=url,
                instructions=td.title,
                report_path=report_path,
                lang=lang,
            )
            td.ai_delegated = True
            td.status = "running"
            td.last_report_path = str(report_path)
            td.last_summary = "已派发给 Antigravity 执行中..." if lang == "zh" else "Delegated to Antigravity..."
            self._known_statuses[f"todo:{td.id}"] = "running"
            self.save()

        ok, err = self._spawn_agy_async("todo", td.id, td.title, prompt, report_path, lang)
        if not ok:
            with self._lock:
                td2 = self.get_todo(todo_id)
                if td2:
                    td2.status = "failed"
                    td2.last_summary = err
                    self.save()
        return ok, err

    # -------------------------------------------------------------------------
    # Pending Plan Confirmation & Modification (Human-in-the-Loop Sheet Fill)
    # -------------------------------------------------------------------------
    def pending_plan_path(self) -> Path:
        return self._reports_dir / "pending_plan_fill.json"

    def get_pending_plan(self, task_id: str | None = None) -> dict[str, Any] | None:
        path = self.pending_plan_path()
        if not path.is_file():
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
        if not isinstance(raw, dict):
            return None
        if task_id:
            rec_tid = str(raw.get("task_id") or "").strip()
            if rec_tid and rec_tid != task_id:
                return None
        return raw

    def pending_plan_sig(self, task_id: str) -> str:
        path = self.pending_plan_path()
        if not path.is_file():
            return ""
        try:
            mtime = int(path.stat().st_mtime)
            data = self.get_pending_plan(task_id)
            if not data:
                return ""
            return f"{mtime}:{data.get('status', '')}:{data.get('target_week', '')}"
        except OSError:
            return ""

    def save_pending_plan(self, data: dict[str, Any]) -> bool:
        path = self.pending_plan_path()
        try:
            self._reports_dir.mkdir(parents=True, exist_ok=True)
            payload = dict(data)
            payload["updated_at"] = _now_str()
            tmp = path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, path)
            return True
        except OSError:
            return False

    def build_plan_fill_prompt(self, task: ScheduledTask, data: dict[str, Any], lang: str = "zh") -> str:
        py_exe = sys.executable
        if py_exe.lower().endswith("pythonw.exe"):
            cand = Path(py_exe).with_name("python.exe")
            if cand.exists():
                py_exe = str(cand)

        helper = str(self._report_helper)
        data_file = str(self._path)
        rep = str(data.get("report_path") or task.last_report_path or (self._reports_dir / f"task_{task.id}.md"))
        plan_file = str(self.pending_plan_path())
        sheet_url = str(data.get("sheet_url") or task.url or "")
        sheet_name = str(data.get("sheet_name") or "目标工作表")
        target_week = str(data.get("target_week") or "下周对应工作日列")
        feedback = str(data.get("user_feedback") or "").strip()

        member_lines: list[str] = []
        for m in data.get("members") or []:
            if not isinstance(m, dict):
                continue
            name = str(m.get("name") or "").strip()
            if not name:
                continue
            plan = str(m.get("plan") or "").strip()
            if plan:
                indented = "\n  ".join(plan.splitlines())
                member_lines.append(f"- **{name}**：\n  {indented}")
            else:
                member_lines.append(f"- **{name}**：（留空，跳过不填）")
        members_block = "\n".join(member_lines) if member_lines else "（请读取 pending_plan_fill.json 中的 members 列表）"

        feedback_block = (
            f"\n【用户补充修改意见（最高优先级，务必先按此调整后再填表）】\n{feedback}\n"
            if feedback
            else "\n【用户补充修改意见】\n无额外修改，按上方已确认内容直接填入。\n"
        )

        return (
            f"[Orbi Secretary Task - Phase 2 Confirmed Fill]\n"
            f"任务：{task.title}（用户已确认计划，执行回填在线表格）\n"
            f"目标在线表格：{sheet_url} （工作表：{sheet_name}）\n"
            f"目标填写周 / 日期列：{target_week}\n"
            f"草稿 JSON 路径：{plan_file}\n"
            f"\n【用户已确认的人员计划】\n"
            f"{members_block}\n"
            f"{feedback_block}\n"
            f"【执行步骤】\n"
            f"1. 使用 browser 子代理打开目标在线表格：{sheet_url} 。如遇未登录或无编辑权限，立即停止并向 Orbi 上报 needs_attention 提示用户登录，切勿绕过认证。\n"
            f"2. 在《{sheet_name}》工作表中定位目标周「{target_week}」对应的工作日列（跳过灰色周末列，沿用表内合并单元格样式），按人员列精准找到每位成员所在行。\n"
            f"3. 若目标单元格已有非空内容且用户未在修改意见中要求覆盖，先暂停提示用户确认避免误覆盖；否则逐人填入确认后的计划（标注留空者跳过），并复核文档已保存。\n"
            f"4. 将 {plan_file} 中的 status 更新为 \"filled\"，并在报告 {rep} 末尾追加本次在线表格回填结果记录。\n"
            f"5. 完成后务必运行回调脚本更新 Orbi 秘书看板为已完成：\n"
            f'   "{py_exe}" "{helper}" --kind task --id {task.id} --status done '
            f'--summary "已按你的确认与修改将计划填入目标表格（{target_week}）" --report "{rep}" --data-file "{data_file}"\n'
        )

    def confirm_and_dispatch_plan_fill(
        self,
        task_id: str,
        feedback: str = "",
        updated_data: dict[str, Any] | None = None,
        lang: str = "zh",
    ) -> tuple[bool, str, str]:
        """Saves user confirmation/modifications and dispatches Phase-2 online sheet fill."""
        with self._lock:
            task = self.get_task(task_id)
            if task is None:
                return False, "Task not found", ""

            data = dict(updated_data) if isinstance(updated_data, dict) else dict(self.get_pending_plan(task_id) or {})
            data["task_id"] = task.id
            data["status"] = "confirmed"
            data["confirmed_at"] = _now_str()
            data["user_feedback"] = feedback.strip()
            self.save_pending_plan(data)

            report_path = Path(
                str(data.get("report_path") or task.last_report_path or (self._reports_dir / f"task_{task.id}.md"))
            )
            prompt = self.build_plan_fill_prompt(task, data, lang=lang)

            task.status = "running"
            task.last_run_at = _now_str()
            task.last_run_ts = time.time()
            task.last_report_path = str(report_path)
            task.last_summary = (
                "已收到你的确认与修改，正在填入目标表格..."
                if lang == "zh"
                else "Confirmed — filling target sheet..."
            )
            self._known_statuses[f"task:{task.id}"] = "running"
            self.save()

        ok, err = self._spawn_agy_async("task", task.id, f"{task.title}（填表）", prompt, report_path, lang)
        if not ok:
            with self._lock:
                t2 = self.get_task(task_id)
                if t2:
                    t2.status = "needs_attention"
                    t2.last_summary = (
                        "已保存修改并复制确认指令，请到 Antigravity 对话粘贴执行"
                        if lang == "zh"
                        else err
                    )
                    self.save()
        return ok, err, prompt

    # -------------------------------------------------------------------------
    # Executive Daily Briefing Generator
    # -------------------------------------------------------------------------
    def counts(self) -> dict[str, int]:
        with self._lock:
            running = sum(1 for t in self.scheduled_tasks if t.status == "running") + sum(
                1 for td in self.todos if td.status == "running"
            )
            attention = sum(1 for t in self.scheduled_tasks if t.status == "needs_attention") + sum(
                1 for td in self.todos if td.status == "needs_attention"
            )
            failed = sum(1 for t in self.scheduled_tasks if t.status == "failed") + sum(
                1 for td in self.todos if td.status == "failed"
            )
            done_tasks = sum(1 for t in self.scheduled_tasks if t.status == "done")
            open_todos = sum(1 for td in self.todos if td.status != "done")
            done_todos = sum(1 for td in self.todos if td.status == "done")
            return {
                "running": running,
                "needs_attention": attention,
                "failed": failed,
                "done_tasks": done_tasks,
                "total_tasks": len(self.scheduled_tasks),
                "open_todos": open_todos,
                "done_todos": done_todos,
            }

    def generate_briefing(self, lang: str = "zh") -> tuple[str, str]:
        """Generates a crisp 1-sentence headline + full Markdown executive briefing file."""
        c = self.counts()
        now = datetime.now()
        hour = now.hour
        if lang == "zh":
            greet = "早报" if hour < 12 else ("午间简报" if hour < 17 else "晚报")
            headline = (
                f"📋 Orbi {greet}：待办 {c['open_todos']} 项"
                f" · 定时任务 {c['done_tasks']}/{c['total_tasks']} 绿灯"
            )
            if c["needs_attention"] > 0:
                headline += f" · ⚠ {c['needs_attention']} 项待你处理"
            elif c["failed"] > 0:
                headline += f" · ❌ {c['failed']} 项失败"
        else:
            greet = "Morning Briefing" if hour < 12 else ("Midday Briefing" if hour < 17 else "Evening Briefing")
            headline = f"📋 Orbi {greet}: {c['open_todos']} open to-dos · {c['done_tasks']}/{c['total_tasks']} tasks OK"
            if c["needs_attention"] > 0:
                headline += f" · ⚠ {c['needs_attention']} need attention"
            elif c["failed"] > 0:
                headline += f" · ❌ {c['failed']} failed"

        lines: list[str] = [
            f"# Orbi {greet} ({now.strftime('%Y-%m-%d %H:%M')})",
            "",
            f"- **{'定时 AI 网页任务' if lang == 'zh' else 'Scheduled AI Tasks'}**: "
            f"{c['total_tasks']} total | {c['done_tasks']} done | {c['running']} running | "
            f"{c['needs_attention']} needs attention | {c['failed']} failed",
            f"- **{'工作待办' if lang == 'zh' else 'Work To-Dos'}**: "
            f"{c['open_todos']} open | {c['done_todos']} completed",
            "",
            f"## {'定时网页巡检与操作任务' if lang == 'zh' else 'Scheduled Web Tasks'}",
        ]
        with self._lock:
            if not self.scheduled_tasks:
                lines.append("- （暂无定时任务）" if lang == "zh" else "- (No scheduled tasks yet)")
            else:
                icon_map = {"done": "🟢", "running": "🔵", "needs_attention": "🟡", "failed": "🔴", "pending": "⚪"}
                for t in self.scheduled_tasks:
                    ic = icon_map.get(t.status, "⚪")
                    state_tag = "" if t.enabled else (" [已暂停]" if lang == "zh" else " [Paused]")
                    summary = t.last_summary or ("尚未运行" if lang == "zh" else "Not run yet")
                    run_info = f" ({t.last_run_at})" if t.last_run_at else ""
                    lines.append(f"- {ic} **{t.title}**{state_tag} · `{t.schedule_display(lang)}`{run_info}")
                    lines.append(f"  - {summary}")
                    if t.url:
                        lines.append(f"  - URL: {t.url}")

            lines.extend(["", f"## {'个人工作待办' if lang == 'zh' else 'Work To-Dos'}"])
            if not self.todos:
                lines.append("- （暂无待办事项）" if lang == "zh" else "- (No to-do items)")
            else:
                for td in self.todos:
                    chk = "[x]" if td.status == "done" else "[ ]"
                    due = f" ({td.due_text})" if td.due_text else ""
                    ai_tag = " [AI]" if td.ai_delegated else ""
                    lines.append(f"- {chk} **{td.title}**{due}{ai_tag} — `{td.status}`")
                    if td.last_summary:
                        lines.append(f"  - {td.last_summary}")

            rep_path = self._reports_dir / "daily_briefing.md"
            try:
                rep_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
                self.last_briefing_report = str(rep_path)
            except OSError:
                pass
        return headline, str(self._reports_dir / "daily_briefing.md")

    # -------------------------------------------------------------------------
    # Live Polling: External Callback Reload + Due Tasks + Custom Briefings
    # -------------------------------------------------------------------------
    def poll(self, lang: str = "zh") -> list[SecretaryEvent]:
        events: list[SecretaryEvent] = []

        # 1. Reload if external Antigravity callback updated secretary.json
        try:
            if self._path.exists():
                mtime = self._path.stat().st_mtime
                if mtime > self._last_mtime + 1e-6:
                    self.load()
                    with self._lock:
                        for t in self.scheduled_tasks:
                            prev = self._known_statuses.get(f"task:{t.id}")
                            if prev != t.status and t.status in ("done", "needs_attention", "failed"):
                                ek = (
                                    "task_done"
                                    if t.status == "done"
                                    else ("task_attention" if t.status == "needs_attention" else "task_failed")
                                )
                                events.append(
                                    SecretaryEvent(
                                        kind=ek,
                                        title=t.title,
                                        summary=t.last_summary or t.status,
                                        report_path=t.last_report_path,
                                        url=t.url,
                                    )
                                )
                        for td in self.todos:
                            prev = self._known_statuses.get(f"todo:{td.id}")
                            if prev != td.status and td.status in ("done", "needs_attention", "failed"):
                                ek = (
                                    "todo_done"
                                    if td.status == "done"
                                    else ("todo_attention" if td.status == "needs_attention" else "task_failed")
                                )
                                events.append(
                                    SecretaryEvent(
                                        kind=ek,
                                        title=td.title,
                                        summary=td.last_summary or td.status,
                                        report_path=td.last_report_path,
                                    )
                                )
                        self._snapshot_statuses()
        except OSError:
            pass

        # 2. Periodic sidecar discovery
        self.sync_sidecars(force=False)

        # 3. Check due Orbi-managed scheduled tasks
        now_dt = datetime.now()
        now_ts = time.time()
        hm = now_dt.strftime("%H:%M")
        today_slot = now_dt.strftime("%Y-%m-%d %H:%M")

        due_ids: list[str] = []
        with self._lock:
            for t in self.scheduled_tasks:
                if t.source != "orbi" or not t.enabled or t.status == "running":
                    continue
                if t.schedule_kind == "daily":
                    if t.schedule_value == hm and t.last_slot_key != today_slot:
                        t.last_slot_key = today_slot
                        due_ids.append(t.id)
                elif t.schedule_kind == "weekly":
                    parts = t.schedule_value.strip().split()
                    target_wd = int(parts[0]) if parts and parts[0].isdigit() else 5
                    target_hm = parts[1] if len(parts) >= 2 else "11:00"
                    # isoweekday(): 1=Mon .. 5=Fri .. 7=Sun
                    if now_dt.isoweekday() == target_wd and target_hm == hm and t.last_slot_key != today_slot:
                        t.last_slot_key = today_slot
                        due_ids.append(t.id)
                elif t.schedule_kind == "interval":
                    mins = max(5, int(t.schedule_value) if t.schedule_value.isdigit() else 60)
                    if t.last_run_ts > 0.0 and (now_ts - t.last_run_ts) >= mins * 60.0:
                        due_ids.append(t.id)
            if due_ids:
                self.save()

        for tid in due_ids:
            self.dispatch_scheduled_task(tid, lang=lang)

        # 4. Check custom daily briefing schedule
        if self.briefing_enabled and hm in self.briefing_times and self.last_briefing_slot != today_slot:
            with self._lock:
                self.last_briefing_slot = today_slot
                headline, rep_path = self.generate_briefing(lang)
                self.save()
            events.append(
                SecretaryEvent(
                    kind="briefing",
                    title="Orbi Briefing",
                    summary=headline,
                    report_path=rep_path,
                )
            )

        return events
