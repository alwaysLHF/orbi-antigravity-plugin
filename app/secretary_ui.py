"""Frosted-glass Secretary Board page, New Scheduled Task dialog, and Report Viewer (PySide6)."""

from __future__ import annotations

import ctypes
from datetime import datetime, timezone
import html
import json
import os
import re
import subprocess
import time
import webbrowser
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from i18n import tr
from secretary import ScheduledTask, TodoItem, format_url_host

if TYPE_CHECKING:
    from pet import OrbitCompanionWindow


STATUS_COLORS = {
    "pending": "#64748B",
    "running": "#38BDF8",
    "done": "#34D399",
    "needs_attention": "#FBBF24",
    "failed": "#F87171",
}


def _focus_antigravity_window() -> bool:
    """Activates the Antigravity window once (normal foreground switch, never WS_EX_TOPMOST)."""
    if os.name != "nt":
        return False
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        GW_OWNER = 4
        SW_RESTORE = 9

        matches: list[int] = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def _enum_cb(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            if user32.GetWindow(hwnd, GW_OWNER):
                return True
            tlen = user32.GetWindowTextLengthW(hwnd)
            if tlen <= 0:
                return True

            is_agy = False
            pid = ctypes.c_ulong(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value:
                hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
                if hproc:
                    try:
                        buf = ctypes.create_unicode_buffer(512)
                        size = ctypes.c_ulong(len(buf))
                        if kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
                            if Path(buf.value).name.lower() == "antigravity.exe":
                                is_agy = True
                    finally:
                        kernel32.CloseHandle(hproc)

            if is_agy:
                matches.append(int(hwnd))
                return False
            return True

        user32.EnumWindows(_enum_cb, 0)
        if not matches:
            return False

        hwnd = matches[0]
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        # Ensure normal non-topmost z-order while bringing it forward once on explicit user click
        from ctypes import wintypes

        user32.SetWindowPos.argtypes = [
            wintypes.HWND,
            wintypes.HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        user32.SetWindowPos.restype = wintypes.BOOL
        user32.SetWindowPos(wintypes.HWND(hwnd), wintypes.HWND(-2), 0, 0, 0, 0, 0x0001 | 0x0002)
        user32.SetForegroundWindow(wintypes.HWND(hwnd))
        return True
    except Exception:
        return False


def _file_preview_data_dir() -> Path:
    """Returns Antigravity's plugin_data directory for the file-preview MCP App."""
    return Path.home() / ".gemini" / "antigravity" / "plugin_data" / "file-preview"


def open_report_in_file_preview(report_path: str, focus_agy: bool = True) -> bool:
    """Hands a Markdown report directly to Antigravity's built-in '📄 文件预览' (file-preview) plugin."""
    if not report_path:
        return False
    rp = Path(report_path)
    if not rp.is_file():
        return False

    abs_str = str(rp.resolve())
    data_dir = _file_preview_data_dir()
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        return False

    # 1. Queue atomic pending_open.json so file-preview auto-opens the report
    pending_file = data_dir / "pending_open.json"
    pending_tmp = data_dir / "pending_open.json.tmp"
    payload = {"path": abs_str, "ts": time.time(), "source": "orbit-companion"}
    try:
        pending_tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(pending_tmp, pending_file)
    except OSError:
        return False

    # 2. Pin to #1 in recent.json so even an already-idle or pre-reload panel lists it at top
    recent_file = data_dir / "recent.json"
    recent_tmp = data_dir / "recent.json.tmp"
    try:
        existing: list[dict] = []
        if recent_file.is_file():
            raw = json.loads(recent_file.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                existing = [item for item in raw if isinstance(item, dict)]
        filtered = [
            item
            for item in existing
            if str(item.get("path", "")).lower() != abs_str.lower()
        ]
        filtered.insert(
            0,
            {
                "path": abs_str,
                "fileName": rp.name,
                "ext": rp.suffix.lower(),
                "size": rp.stat().st_size,
                "openedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            },
        )
        recent_tmp.write_text(
            json.dumps(filtered[:30], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(recent_tmp, recent_file)
    except Exception:
        pass

    # 3. Optionally bring Antigravity window to foreground (non-topmost)
    if focus_agy:
        _focus_antigravity_window()
    return True


def _format_inline_md(text: str) -> str:
    """Renders inline Markdown (code, links, bold, italic, <br>) to clean HTML."""
    # Preserve explicit <br> / <br/> tags inside table cells
    placeholder_br = "\x00BR\x00"
    s = re.sub(r"<br\s*/?>", placeholder_br, text, flags=re.IGNORECASE)

    # Protect inline code spans first
    code_spans: list[str] = []

    def _repl_code(m: re.Match) -> str:
        idx = len(code_spans)
        code_spans.append(f"<code>{html.escape(m.group(1))}</code>")
        return f"\x00CODE{idx}\x00"

    s = re.sub(r"`([^`]+)`", _repl_code, s)

    # Protect Markdown links [label](url)
    links: list[str] = []

    def _repl_link(m: re.Match) -> str:
        idx = len(links)
        lbl = html.escape(m.group(1))
        href = html.escape(m.group(2).strip(), quote=True)
        links.append(f'<a href="{href}">{lbl}</a>')
        return f"\x00LINK{idx}\x00"

    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", _repl_link, s)

    s = html.escape(s)
    # Bold & italic
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<!\*)\*([^*]+?)\*(?!\*)", r"<i>\1</i>", s)

    # Restore links, code spans, and <br/>
    for idx, val in enumerate(links):
        s = s.replace(f"\x00LINK{idx}\x00", val)
    for idx, val in enumerate(code_spans):
        s = s.replace(f"\x00CODE{idx}\x00", val)
    s = s.replace(placeholder_br, "<br/>")
    return s


def _split_md_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def _is_table_sep(line: str) -> bool:
    cells = _split_md_table_row(line)
    if not cells:
        return False
    return all(bool(re.match(r"^:?-{2,}:?$", c.replace(" ", ""))) for c in cells)


def _markdown_to_hd_html(md_text: str) -> str:
    """Converts GFM Markdown (including multi-line tables, links, blockquotes, lists) to crisp dark-theme HTML."""
    lines = md_text.splitlines()
    out: list[str] = []
    i = 0
    n = len(lines)
    in_ul = False
    in_ol = False

    def _close_lists() -> None:
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    while i < n:
        raw = lines[i]
        stripped = raw.strip()

        # Fenced code block
        if stripped.startswith("```"):
            _close_lists()
            code_lines: list[str] = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1
            out.append(f"<pre>{html.escape(chr(10).join(code_lines))}</pre>")
            continue

        # Blank line
        if not stripped:
            _close_lists()
            i += 1
            continue

        # Horizontal rule
        if re.match(r"^(-{3,}|\*{3,}|_{3,})$", stripped):
            _close_lists()
            out.append("<hr/>")
            i += 1
            continue

        # Headings
        hm = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if hm:
            _close_lists()
            lvl = len(hm.group(1))
            out.append(f"<h{lvl}>{_format_inline_md(hm.group(2))}</h{lvl}>")
            i += 1
            continue

        # GFM Table
        if "|" in stripped and i + 1 < n and "|" in lines[i + 1] and _is_table_sep(lines[i + 1]):
            _close_lists()
            headers = _split_md_table_row(lines[i])
            seps = _split_md_table_row(lines[i + 1])
            aligns: list[str] = []
            for sc in seps:
                sc_c = sc.replace(" ", "")
                if sc_c.startswith(":") and sc_c.endswith(":"):
                    aligns.append("center")
                elif sc_c.endswith(":"):
                    aligns.append("right")
                else:
                    aligns.append("left")

            t_html = ['<table cellspacing="0" cellpadding="7" width="100%"><thead><tr>']
            for ci, hcell in enumerate(headers):
                al = aligns[ci] if ci < len(aligns) else "left"
                t_html.append(f'<th align="{al}">{_format_inline_md(hcell)}</th>')
            t_html.append("</tr></thead><tbody>")
            i += 2
            row_idx = 0
            while i < n and lines[i].strip() and "|" in lines[i]:
                cells = _split_md_table_row(lines[i])
                bg = "#121824" if (row_idx % 2 == 0) else "#161E2E"
                t_html.append(f'<tr style="background-color: {bg};">')
                for ci in range(max(len(headers), len(cells))):
                    al = aligns[ci] if ci < len(aligns) else "left"
                    val = cells[ci] if ci < len(cells) else ""
                    t_html.append(f'<td align="{al}" valign="top">{_format_inline_md(val)}</td>')
                t_html.append("</tr>")
                row_idx += 1
                i += 1
            t_html.append("</tbody></table>")
            out.append("".join(t_html))
            continue

        # Blockquote
        if stripped.startswith(">"):
            _close_lists()
            bq_lines: list[str] = []
            while i < n and lines[i].strip().startswith(">"):
                bq_lines.append(lines[i].strip().lstrip(">").strip())
                i += 1
            inner = "<br/>".join(_format_inline_md(x) for x in bq_lines)
            out.append(f"<blockquote>{inner}</blockquote>")
            continue

        # Unordered list
        um = re.match(r"^[-*+]\s+(.*)$", stripped)
        if um:
            if in_ol:
                out.append("</ol>")
                in_ol = False
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            out.append(f"<li>{_format_inline_md(um.group(1))}</li>")
            i += 1
            continue

        # Ordered list
        om = re.match(r"^\d+\.\s+(.*)$", stripped)
        if om:
            if in_ul:
                out.append("</ul>")
                in_ul = False
            if not in_ol:
                out.append("<ol>")
                in_ol = True
            out.append(f"<li>{_format_inline_md(om.group(1))}</li>")
            i += 1
            continue

        # Paragraph
        _close_lists()
        out.append(f"<p>{_format_inline_md(stripped)}</p>")
        i += 1

    _close_lists()
    body = "\n".join(out)
    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
body {{
  background-color: #0D111A;
  color: #E5EDF8;
  font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
  font-size: 10pt;
  line-height: 1.6;
  margin: 0;
  padding: 6px 10px 16px 10px;
}}
h1 {{
  color: #F8FAFC;
  font-size: 16pt;
  font-weight: 700;
  margin: 6px 0 12px 0;
  padding-bottom: 6px;
  border-bottom: 1px solid #263247;
}}
h2 {{
  color: #F1F5F9;
  font-size: 12.5pt;
  font-weight: 700;
  margin: 18px 0 10px 0;
  padding-bottom: 4px;
  border-bottom: 1px solid #1E293B;
}}
h3 {{
  color: #CBD5E1;
  font-size: 11pt;
  font-weight: 600;
  margin: 14px 0 6px 0;
}}
p {{
  margin: 6px 0;
}}
ul, ol {{
  margin: 6px 0 10px 0;
  padding-left: 22px;
}}
li {{
  margin: 4px 0;
}}
a {{
  color: #60A5FA;
  text-decoration: none;
}}
code {{
  background-color: #1E293B;
  color: #93C5FD;
  padding: 1px 5px;
  font-family: "Cascadia Code", "Consolas", monospace;
  font-size: 9pt;
}}
pre {{
  background-color: #111827;
  color: #CBD5E1;
  border: 1px solid #263247;
  padding: 10px;
  font-family: "Cascadia Code", "Consolas", monospace;
  font-size: 9pt;
}}
blockquote {{
  background-color: #1C1F2A;
  border-left: 3px solid #FBBF24;
  margin: 10px 0;
  padding: 8px 12px;
  color: #FDE68A;
}}
hr {{
  border: none;
  border-top: 1px solid #243044;
  margin: 14px 0;
}}
table {{
  border-collapse: collapse;
  margin: 10px 0 14px 0;
  border: 1px solid #263247;
}}
th {{
  background-color: #1A2333;
  color: #F1F5F9;
  font-weight: 700;
  border: 1px solid #2B3950;
  padding: 8px 10px;
}}
td {{
  border: 1px solid #222D40;
  padding: 7px 10px;
  color: #DDE7F5;
}}
</style>
</head>
<body>
{body}
</body>
</html>"""

DIALOG_QSS = """
QLabel#DlgTitle {
    color: #F4F8FF;
    font-family: "Microsoft YaHei UI";
    font-size: 11pt;
    font-weight: 700;
}
QLabel#DlgSub {
    color: #96A7C2;
    font-family: "Microsoft YaHei UI";
    font-size: 8.5pt;
}
QLabel#DlgField {
    color: #D2E0F5;
    font-family: "Microsoft YaHei UI";
    font-size: 8.5pt;
    font-weight: 600;
}
QLineEdit, QTextEdit, QTextBrowser, QComboBox {
    background-color: rgba(255, 255, 255, 11);
    color: #F2F7FF;
    border: 1px solid rgba(255, 255, 255, 28);
    border-radius: 10px;
    padding: 6px 10px;
    font-family: "Microsoft YaHei UI";
    font-size: 8.5pt;
}
QLineEdit:focus, QTextEdit:focus, QComboBox:focus {
    border: 1px solid rgba(56, 189, 248, 185);
}
QComboBox QAbstractItemView {
    background-color: rgb(16, 21, 32);
    color: #E2ECFA;
    selection-background-color: rgba(56, 189, 248, 65);
    border: 1px solid rgba(255, 255, 255, 36);
}
QPushButton#DlgPrimary {
    background-color: rgba(56, 189, 248, 64);
    color: #E0F7FF;
    border: 1px solid rgba(56, 189, 248, 195);
    border-radius: 12px;
    padding: 6px 14px;
    font-family: "Microsoft YaHei UI";
    font-size: 8.5pt;
    font-weight: 600;
}
QPushButton#DlgPrimary:hover {
    background-color: rgba(56, 189, 248, 92);
}
QPushButton#DlgGhost {
    background-color: rgba(255, 255, 255, 11);
    color: #CBD7EB;
    border: 1px solid rgba(255, 255, 255, 24);
    border-radius: 12px;
    padding: 6px 12px;
    font-family: "Microsoft YaHei UI";
    font-size: 8.5pt;
}
QPushButton#DlgGhost:hover {
    background-color: rgba(255, 255, 255, 22);
    color: #FFFFFF;
}
"""


class _FrostedDialog(QDialog):
    """Base frameless dark frosted-glass modal dialog."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._drag_pos: QPoint | None = None
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Dialog
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setStyleSheet(DIALOG_QSS)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.raise_()
        self.activateWindow()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        path = QPainterPath()
        path.addRoundedRect(rect, 16.0, 16.0)
        painter.setBrush(QColor(13, 17, 26, 246))
        painter.setPen(QPen(QColor(255, 255, 255, 48), 1.1))
        painter.drawPath(path)
        painter.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_pos = None
        super().mouseReleaseEvent(event)


class NewScheduledTaskDialog(_FrostedDialog):
    """Compact form to create a scheduled AI web inspection/operation task."""

    def __init__(self, lang: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.lang = lang
        self.setFixedWidth(368)
        self.result_data: dict[str, str] | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(8)

        title_lbl = QLabel(tr(lang, "sec_dlg_new_title"))
        title_lbl.setObjectName("DlgTitle")
        lay.addWidget(title_lbl)

        lbl_name = QLabel(tr(lang, "sec_dlg_name"))
        lbl_name.setObjectName("DlgField")
        lay.addWidget(lbl_name)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText(tr(lang, "sec_dlg_name_ph"))
        lay.addWidget(self.name_edit)

        lbl_url = QLabel(tr(lang, "sec_dlg_url"))
        lbl_url.setObjectName("DlgField")
        lay.addWidget(lbl_url)
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText(tr(lang, "sec_dlg_url_ph"))
        lay.addWidget(self.url_edit)

        lbl_sched = QLabel(tr(lang, "sec_dlg_sched"))
        lbl_sched.setObjectName("DlgField")
        lay.addWidget(lbl_sched)
        s_row = QHBoxLayout()
        s_row.setSpacing(6)
        self.kind_combo = QComboBox()
        self.kind_combo.addItem(tr(lang, "sec_dlg_kind_daily"), "daily")
        self.kind_combo.addItem(tr(lang, "sec_dlg_kind_weekly"), "weekly")
        self.kind_combo.addItem(tr(lang, "sec_dlg_kind_interval"), "interval")
        self.kind_combo.addItem(tr(lang, "sec_dlg_kind_manual"), "manual")
        self.kind_combo.currentIndexChanged.connect(self._on_kind_changed)
        s_row.addWidget(self.kind_combo, 1)

        self.val_edit = QLineEdit("09:00")
        self.val_edit.setPlaceholderText(tr(lang, "sec_dlg_val_ph"))
        self.val_edit.setFixedWidth(118)
        s_row.addWidget(self.val_edit)
        lay.addLayout(s_row)

        lbl_inst = QLabel(tr(lang, "sec_dlg_inst"))
        lbl_inst.setObjectName("DlgField")
        lay.addWidget(lbl_inst)
        self.inst_edit = QTextEdit()
        self.inst_edit.setPlaceholderText(tr(lang, "sec_dlg_inst_ph"))
        self.inst_edit.setFixedHeight(86)
        lay.addWidget(self.inst_edit)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel_btn = QPushButton(tr(lang, "sec_dlg_cancel"))
        cancel_btn.setObjectName("DlgGhost")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        btns.addWidget(cancel_btn)

        ok_btn = QPushButton(tr(lang, "sec_dlg_create"))
        ok_btn.setObjectName("DlgPrimary")
        ok_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        ok_btn.clicked.connect(self._on_submit)
        btns.addWidget(ok_btn)
        lay.addLayout(btns)

    def _on_kind_changed(self) -> None:
        kind = str(self.kind_combo.currentData() or "daily")
        if kind == "daily":
            self.val_edit.setEnabled(True)
            if not self.val_edit.text().strip() or self.val_edit.text().strip().isdigit() or " " in self.val_edit.text():
                self.val_edit.setText("09:00")
        elif kind == "weekly":
            self.val_edit.setEnabled(True)
            if " " not in self.val_edit.text().strip():
                self.val_edit.setText("5 11:00")
        elif kind == "interval":
            self.val_edit.setEnabled(True)
            if ":" in self.val_edit.text() or not self.val_edit.text().strip():
                self.val_edit.setText("120")
        else:
            self.val_edit.setEnabled(False)

    def _on_submit(self) -> None:
        title = self.name_edit.text().strip()
        if not title:
            self.name_edit.setFocus()
            return
        self.result_data = {
            "title": title,
            "url": self.url_edit.text().strip(),
            "schedule_kind": str(self.kind_combo.currentData() or "daily"),
            "schedule_value": self.val_edit.text().strip() or "09:00",
            "instructions": self.inst_edit.toPlainText().strip() or title,
        }
        self.accept()


class ReportViewerWindow(QWidget):
    """Standalone, non-topmost, resizable HD Markdown report viewer right inside Orbi."""

    def __init__(self) -> None:
        super().__init__(None)
        self._drag_pos: QPoint | None = None
        self._lang: str = "zh"
        self._report_path: str = ""
        self._fallback_summary: str = ""
        self._url: str = ""
        self._raw_md: str = ""
        self._raw_mode: bool = False

        # Standard non-topmost top-level Window on Windows taskbar
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowMinimizeButtonHint
            | Qt.WindowType.WindowMaximizeButtonHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumSize(680, 480)
        self.setStyleSheet(SECRETARY_QSS + DIALOG_QSS)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(8)

        # Header bar
        hdr = QHBoxLayout()
        hdr.setSpacing(6)
        self.title_lbl = QLabel("报告预览")
        self.title_lbl.setObjectName("WinTitle")
        hdr.addWidget(self.title_lbl, 1)

        self.mode_btn = QPushButton("📝 源码")
        self.mode_btn.setObjectName("MiniBtn")
        self.mode_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mode_btn.clicked.connect(self._toggle_raw_mode)
        hdr.addWidget(self.mode_btn)

        self.refresh_btn = QPushButton("↻ 刷新")
        self.refresh_btn.setObjectName("MiniBtn")
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.clicked.connect(self.reload_content)
        hdr.addWidget(self.refresh_btn)

        self.max_btn = QPushButton("▢")
        self.max_btn.setObjectName("WinIconBtn")
        self.max_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.max_btn.clicked.connect(self._toggle_maximize)
        hdr.addWidget(self.max_btn)

        min_btn = QPushButton("—")
        min_btn.setObjectName("WinIconBtn")
        min_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        min_btn.clicked.connect(self.showMinimized)
        hdr.addWidget(min_btn)

        close_btn = QPushButton("✕")
        close_btn.setObjectName("WinCloseBtn")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.hide)
        hdr.addWidget(close_btn)
        root.addLayout(hdr)

        # Path + Search toolbar
        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.path_lbl = QLabel("")
        self.path_lbl.setObjectName("DlgSub")
        self.path_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        bar.addWidget(self.path_lbl, 1)

        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("TopicInput")
        self.search_edit.setFixedWidth(210)
        self.search_edit.setPlaceholderText("🔍 搜索关键词，回车定位...")
        self.search_edit.returnPressed.connect(self._find_next)
        bar.addWidget(self.search_edit)

        find_btn = QPushButton("查找")
        find_btn.setObjectName("MiniBtn")
        find_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        find_btn.clicked.connect(self._find_next)
        bar.addWidget(find_btn)
        root.addLayout(bar)

        div = QFrame()
        div.setObjectName("Divider")
        root.addWidget(div)

        # Crisp Markdown / HTML viewer
        self.browser = QTextBrowser()
        self.browser.setOpenExternalLinks(True)
        self.browser.setStyleSheet(
            "QTextBrowser { background-color: #0D111A; color: #E5EDF8; "
            "border: 1px solid rgba(255,255,255,22); border-radius: 10px; padding: 8px 10px; }"
        )
        root.addWidget(self.browser, 1)

        # Footer action bar + resize grip
        foot = QHBoxLayout()
        foot.setSpacing(6)

        self.agy_btn = QPushButton("📂 切到 Antigravity 文件预览")
        self.agy_btn.setObjectName("DlgGhost")
        self.agy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.agy_btn.clicked.connect(self._open_in_agy_preview)
        foot.addWidget(self.agy_btn)

        self.folder_btn = QPushButton("📁 打开所在文件夹")
        self.folder_btn.setObjectName("DlgGhost")
        self.folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.folder_btn.clicked.connect(self._reveal_in_explorer)
        foot.addWidget(self.folder_btn)

        self.url_btn = QPushButton("🌐 打开网址")
        self.url_btn.setObjectName("DlgGhost")
        self.url_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.url_btn.clicked.connect(lambda: webbrowser.open(self._url) if self._url else None)
        foot.addWidget(self.url_btn)

        self.copy_btn = QPushButton("📋 复制全文")
        self.copy_btn.setObjectName("DlgGhost")
        self.copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_btn.clicked.connect(self._copy_all)
        foot.addWidget(self.copy_btn)

        foot.addStretch(1)

        done_btn = QPushButton("关闭")
        done_btn.setObjectName("DlgPrimary")
        done_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        done_btn.clicked.connect(self.hide)
        foot.addWidget(done_btn)

        grip = QSizeGrip(self)
        grip.setFixedSize(14, 14)
        foot.addWidget(grip, 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)
        root.addLayout(foot)

    def open_report(
        self,
        lang: str,
        title: str,
        report_path: str,
        subtitle: str = "",
        fallback_summary: str = "",
        url: str = "",
    ) -> None:
        self._lang = lang
        self._report_path = report_path
        self._fallback_summary = fallback_summary
        self._url = url
        self._raw_mode = False

        display_title = title or (Path(report_path).name if report_path else "报告预览")
        self.setWindowTitle(f"Orbi · {display_title}")
        self.title_lbl.setText(f"📄 {display_title}")
        self.path_lbl.setText(report_path or subtitle)
        self.url_btn.setVisible(bool(url))
        self.folder_btn.setVisible(bool(report_path and Path(report_path).exists()))
        self.agy_btn.setVisible(bool(report_path and Path(report_path).exists()))
        self.copy_btn.setText("📋 复制全文" if lang == "zh" else "📋 Copy All")
        self.mode_btn.setText("📝 查看源码" if lang == "zh" else "📝 Raw MD")
        self.refresh_btn.setText("↻ 刷新" if lang == "zh" else "↻ Reload")
        self.search_edit.setPlaceholderText("🔍 搜索关键词，回车定位..." if lang == "zh" else "🔍 Find text (Enter)...")

        self.reload_content()

        if not self.isVisible():
            screen = QGuiApplication.primaryScreen()
            if screen:
                geo = screen.availableGeometry()
                w = min(1020, int(geo.width() * 0.84))
                h = min(760, int(geo.height() * 0.84))
                self.resize(w, h)
                x = geo.center().x() - w // 2
                y = geo.center().y() - h // 2
                self.move(max(geo.left() + 16, x), max(geo.top() + 16, y))
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def reload_content(self) -> None:
        md_text = ""
        if self._report_path:
            rp = Path(self._report_path)
            if rp.is_file():
                try:
                    md_text = rp.read_text(encoding="utf-8")
                except OSError:
                    md_text = ""
        if not md_text:
            md_text = self._fallback_summary or tr(self._lang, "sec_no_report")
        self._raw_md = md_text
        self._render_view()

    def _render_view(self) -> None:
        if self._raw_mode:
            self.browser.setPlainText(self._raw_md)
        else:
            self.browser.setHtml(_markdown_to_hd_html(self._raw_md))

    def _toggle_raw_mode(self) -> None:
        self._raw_mode = not self._raw_mode
        if self._lang == "zh":
            self.mode_btn.setText("✨ 渲染预览" if self._raw_mode else "📝 查看源码")
        else:
            self.mode_btn.setText("✨ Preview" if self._raw_mode else "📝 Raw MD")
        self._render_view()

    def _find_next(self) -> None:
        q = self.search_edit.text().strip()
        if not q:
            return
        if not self.browser.find(q):
            cur = self.browser.textCursor()
            cur.movePosition(cur.MoveOperation.Start)
            self.browser.setTextCursor(cur)
            self.browser.find(q)

    def _open_in_agy_preview(self) -> None:
        if self._report_path:
            open_report_in_file_preview(self._report_path, focus_agy=True)

    def _reveal_in_explorer(self) -> None:
        if not self._report_path:
            return
        rp = Path(self._report_path)
        if not rp.exists():
            return
        try:
            if os.name == "nt":
                subprocess.Popen(["explorer", "/select,", str(rp.resolve())])
            else:
                webbrowser.open(rp.parent.as_uri())
        except Exception:
            pass

    def _copy_all(self) -> None:
        cb = QGuiApplication.clipboard()
        if cb and self._raw_md:
            cb.setText(self._raw_md)
            self.copy_btn.setText("✓ 已复制" if self._lang == "zh" else "✓ Copied")

    def _toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
            self.max_btn.setText("▢")
        else:
            self.showMaximized()
            self.max_btn.setText("❐")

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        path = QPainterPath()
        radius = 0.0 if self.isMaximized() else 16.0
        path.addRoundedRect(rect, radius, radius)
        painter.setBrush(QColor(13, 17, 26, 250))
        painter.setPen(QPen(QColor(255, 255, 255, 44), 1.1))
        painter.drawPath(path)
        painter.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() <= 46 and not self.isMaximized():
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_pos = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.position().y() <= 46:
            self._toggle_maximize()
            event.accept()


class SecretaryReportDialog(_FrostedDialog):
    """Clean Markdown viewer for task execution reports and daily executive briefings."""

    def __init__(
        self,
        lang: str,
        title: str,
        subtitle: str,
        report_path: str = "",
        fallback_summary: str = "",
        url: str = "",
        conv_id: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.lang = lang
        self._url = url
        self._conv_id = conv_id
        self.setFixedSize(460, 420)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(8)

        t_lbl = QLabel(title or tr(lang, "sec_dlg_report_title"))
        t_lbl.setObjectName("DlgTitle")
        t_lbl.setWordWrap(True)
        lay.addWidget(t_lbl)

        if subtitle:
            s_lbl = QLabel(subtitle)
            s_lbl.setObjectName("DlgSub")
            s_lbl.setWordWrap(True)
            lay.addWidget(s_lbl)

        browser = QTextBrowser()
        browser.setOpenExternalLinks(True)
        md_text = ""
        if report_path:
            rp = Path(report_path)
            if rp.exists():
                try:
                    md_text = rp.read_text(encoding="utf-8")
                except OSError:
                    md_text = ""
        if not md_text:
            md_text = fallback_summary or tr(lang, "sec_no_report")
        browser.setMarkdown(md_text)
        lay.addWidget(browser, 1)

        btns = QHBoxLayout()
        btns.setSpacing(6)
        if url:
            url_btn = QPushButton(f"🌐 {tr(lang, 'sec_dlg_open_url')}")
            url_btn.setObjectName("DlgGhost")
            url_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            url_btn.clicked.connect(lambda: webbrowser.open(url))
            btns.addWidget(url_btn)
        if conv_id:
            self._copy_btn = QPushButton(f"📋 {tr(lang, 'sec_dlg_copy_conv')}")
            self._copy_btn.setObjectName("DlgGhost")
            self._copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._copy_btn.clicked.connect(self._on_copy_conv)
            btns.addWidget(self._copy_btn)
        btns.addStretch(1)
        close_btn = QPushButton(tr(lang, "sec_dlg_close"))
        close_btn.setObjectName("DlgPrimary")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.accept)
        btns.addWidget(close_btn)
        lay.addLayout(btns)

    def _on_copy_conv(self) -> None:
        cb = QGuiApplication.clipboard()
        if cb and self._conv_id:
            cb.setText(self._conv_id)
            self._copy_btn.setText(f"✓ {tr(self.lang, 'sec_dlg_copied')}")


class PlanConfirmDialog(_FrostedDialog):
    """Interactive frosted-glass dialog to review, edit each member's plan, add modification notes, and confirm fill."""

    def __init__(
        self,
        lang: str,
        plan_data: dict,
        initial_feedback: str = "",
        on_open_report=None,
        on_copy_prompt=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.lang = lang
        self._plan_data = dict(plan_data)
        self._on_open_report = on_open_report
        self._on_copy_prompt = on_copy_prompt
        self.action: str = "cancel"  # "confirm" | "save" | "cancel"
        self.result_data: dict | None = None

        self.setFixedSize(560, 620)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(8)

        title_lbl = QLabel(tr(lang, "sec_plan_dlg_title"))
        title_lbl.setObjectName("DlgTitle")
        lay.addWidget(title_lbl)

        sub_lbl = QLabel(tr(lang, "sec_plan_dlg_sub"))
        sub_lbl.setObjectName("DlgSub")
        sub_lbl.setWordWrap(True)
        lay.addWidget(sub_lbl)

        # Target week + Sheet URL row
        w_row = QHBoxLayout()
        w_row.setSpacing(6)
        w_lbl = QLabel(tr(lang, "sec_plan_dlg_week"))
        w_lbl.setObjectName("DlgField")
        w_row.addWidget(w_lbl)
        self.week_edit = QLineEdit(str(plan_data.get("target_week") or ""))
        self.week_edit.setPlaceholderText("2026-12-28 ~ 2026-12-31")
        w_row.addWidget(self.week_edit, 1)

        sheet_url = str(plan_data.get("sheet_url") or "")
        if sheet_url:
            open_btn = QPushButton(f"🌐 {tr(lang, 'sec_dlg_open_url')}")
            open_btn.setObjectName("DlgGhost")
            open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            open_btn.clicked.connect(lambda: webbrowser.open(sheet_url))
            w_row.addWidget(open_btn)
        lay.addLayout(w_row)

        # Per-member editable list
        m_lbl = QLabel(tr(lang, "sec_plan_dlg_members"))
        m_lbl.setObjectName("DlgField")
        lay.addWidget(m_lbl)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        inner_lay = QVBoxLayout(inner)
        inner_lay.setContentsMargins(0, 0, 4, 0)
        inner_lay.setSpacing(7)

        self._member_editors: list[tuple[dict, QTextEdit]] = []
        members = plan_data.get("members") or []
        for raw_m in members:
            if not isinstance(raw_m, dict):
                continue
            name = str(raw_m.get("name") or "").strip()
            if not name:
                continue
            submitted = bool(raw_m.get("submitted", True))
            note = str(raw_m.get("note") or "").strip()

            m_card = QFrame()
            m_card.setStyleSheet(
                "QFrame { background-color: rgba(255,255,255,9); border: 1px solid rgba(255,255,255,20); border-radius: 10px; }"
            )
            mc_lay = QVBoxLayout(m_card)
            mc_lay.setContentsMargins(9, 6, 9, 7)
            mc_lay.setSpacing(4)

            hdr = QHBoxLayout()
            hdr.setSpacing(6)
            n_lbl = QLabel(name)
            n_lbl.setStyleSheet("color: #F2F7FF; font-weight: 700; font-size: 8.6pt; background: transparent; border: none;")
            hdr.addWidget(n_lbl)

            st_text = tr(lang, "sec_plan_status_ok" if submitted else "sec_plan_status_missing")
            st_col = "#34D399" if submitted else "#FBBF24"
            st_lbl = QLabel(st_text + (f" · {note}" if note else ""))
            st_lbl.setStyleSheet(f"color: {st_col}; font-size: 7.5pt; background: transparent; border: none;")
            hdr.addWidget(st_lbl, 1)
            mc_lay.addLayout(hdr)

            edit = QTextEdit()
            edit.setPlainText(str(raw_m.get("plan") or ""))
            edit.setPlaceholderText(tr(lang, "sec_plan_dlg_member_ph"))
            edit.setFixedHeight(56)
            mc_lay.addWidget(edit)

            self._member_editors.append((dict(raw_m), edit))
            inner_lay.addWidget(m_card)

        inner_lay.addStretch(1)
        scroll.setWidget(inner)
        lay.addWidget(scroll, 1)

        # Modification notes textbox (bottom feedback area)
        fb_lbl = QLabel(tr(lang, "sec_plan_dlg_feedback"))
        fb_lbl.setObjectName("DlgField")
        lay.addWidget(fb_lbl)

        self.feedback_edit = QTextEdit()
        self.feedback_edit.setPlaceholderText(tr(lang, "sec_plan_dlg_feedback_ph"))
        self.feedback_edit.setPlainText(initial_feedback or str(plan_data.get("user_feedback") or ""))
        self.feedback_edit.setFixedHeight(60)
        lay.addWidget(self.feedback_edit)

        # Action buttons
        btns = QHBoxLayout()
        btns.setSpacing(6)

        if self._on_open_report:
            rep_btn = QPushButton(f"📄 {tr(lang, 'sec_btn_report')}")
            rep_btn.setObjectName("DlgGhost")
            rep_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            rep_btn.clicked.connect(self._on_open_report)
            btns.addWidget(rep_btn)

        save_btn = QPushButton(f"💾 {tr(lang, 'sec_plan_dlg_save')}")
        save_btn.setObjectName("DlgGhost")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._on_save_only)
        btns.addWidget(save_btn)

        if self._on_copy_prompt:
            self._copy_btn = QPushButton(f"📋 {tr(lang, 'sec_plan_dlg_copy')}")
            self._copy_btn.setObjectName("DlgGhost")
            self._copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._copy_btn.clicked.connect(self._on_copy_clicked)
            btns.addWidget(self._copy_btn)

        btns.addStretch(1)

        cancel_btn = QPushButton(tr(lang, "sec_dlg_cancel"))
        cancel_btn.setObjectName("DlgGhost")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        btns.addWidget(cancel_btn)

        ok_btn = QPushButton(f"✅ {tr(lang, 'sec_plan_dlg_confirm')}")
        ok_btn.setObjectName("DlgPrimary")
        ok_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        ok_btn.clicked.connect(self._on_confirm)
        btns.addWidget(ok_btn)
        lay.addLayout(btns)

    def _collect_data(self) -> dict:
        out = dict(self._plan_data)
        out["target_week"] = self.week_edit.text().strip() or str(self._plan_data.get("target_week") or "")
        out["user_feedback"] = self.feedback_edit.toPlainText().strip()
        updated_members: list[dict] = []
        for meta, ed in self._member_editors:
            rec = dict(meta)
            rec["plan"] = ed.toPlainText().strip()
            updated_members.append(rec)
        out["members"] = updated_members
        return out

    def _on_save_only(self) -> None:
        self.result_data = self._collect_data()
        self.action = "save"
        self.accept()

    def _on_copy_clicked(self) -> None:
        if self._on_copy_prompt:
            self._on_copy_prompt(self._collect_data())

    def _on_confirm(self) -> None:
        self.result_data = self._collect_data()
        self.action = "confirm"
        self.accept()


SECRETARY_QSS = """
QLabel#WinTitle {
    color: #F4F8FF;
    font-family: "Microsoft YaHei UI";
    font-size: 11.5pt;
    font-weight: 700;
}
QLabel#Section {
    color: #DCE8F8;
    font-family: "Microsoft YaHei UI";
    font-size: 8.8pt;
    font-weight: 600;
}
QLabel#Sub {
    color: #96A7C2;
    font-family: "Microsoft YaHei UI";
    font-size: 8.2pt;
}
QFrame#Divider {
    background-color: rgba(255, 255, 255, 22);
    max-height: 1px;
    min-height: 1px;
}
QPushButton#WinIconBtn {
    background-color: rgba(255, 255, 255, 10);
    color: #B4C2D8;
    border: 1px solid rgba(255, 255, 255, 22);
    border-radius: 12px;
    min-width: 24px;
    max-width: 24px;
    min-height: 24px;
    max-height: 24px;
    font-size: 9pt;
}
QPushButton#WinIconBtn:hover {
    background-color: rgba(255, 255, 255, 24);
    color: #FFFFFF;
}
QPushButton#WinCloseBtn {
    background-color: rgba(255, 255, 255, 10);
    color: #B4C2D8;
    border: 1px solid rgba(255, 255, 255, 22);
    border-radius: 12px;
    min-width: 24px;
    max-width: 24px;
    min-height: 24px;
    max-height: 24px;
    font-size: 9pt;
}
QPushButton#WinCloseBtn:hover {
    background-color: rgba(239, 68, 68, 95);
    border-color: rgba(248, 113, 113, 180);
    color: #FFFFFF;
}
QPushButton#TogglePill {
    background-color: rgba(255, 255, 255, 10);
    color: #9BAEC8;
    border: 1px solid rgba(255, 255, 255, 24);
    border-radius: 11px;
    padding: 3px 10px;
    font-family: "Microsoft YaHei UI";
    font-size: 8pt;
    font-weight: 600;
}
QPushButton#TogglePill[active="true"] {
    background-color: rgba(56, 189, 248, 52);
    color: #E0F7FF;
    border: 1px solid rgba(56, 189, 248, 195);
}
QPushButton#ActionBtn {
    background-color: rgba(255, 255, 255, 11);
    color: #DCE8F8;
    border: 1px solid rgba(255, 255, 255, 24);
    border-radius: 11px;
    padding: 3px 10px;
    font-family: "Microsoft YaHei UI";
    font-size: 8pt;
    font-weight: 600;
}
QPushButton#ActionBtn:hover {
    background-color: rgba(56, 189, 248, 52);
    border-color: rgba(56, 189, 248, 165);
    color: #FFFFFF;
}
QLineEdit#TopicInput {
    background-color: rgba(255, 255, 255, 10);
    color: #F2F7FF;
    border: 1px solid rgba(255, 255, 255, 24);
    border-radius: 11px;
    padding: 5px 10px;
    font-family: "Microsoft YaHei UI";
    font-size: 8.2pt;
}
QLineEdit#TopicInput:focus {
    border: 1px solid rgba(56, 189, 248, 185);
}
QFrame#SecCard {
    background-color: rgba(255, 255, 255, 9);
    border: 1px solid rgba(255, 255, 255, 20);
    border-radius: 12px;
}
QFrame#SecCard[status="running"] {
    border: 1px solid rgba(56, 189, 248, 120);
    background-color: rgba(56, 189, 248, 16);
}
QFrame#SecCard[status="needs_attention"] {
    border: 1px solid rgba(251, 191, 36, 155);
    background-color: rgba(251, 191, 36, 18);
}
QFrame#SecCard[status="failed"] {
    border: 1px solid rgba(248, 113, 113, 145);
    background-color: rgba(248, 113, 113, 16);
}
QLabel#CardTitle {
    color: #F2F7FF;
    font-family: "Microsoft YaHei UI";
    font-size: 8.6pt;
    font-weight: 600;
}
QLabel#CardTitle[done="true"] {
    color: #7D8FA9;
    text-decoration: line-through;
}
QLabel#CardSub {
    color: #93A4BE;
    font-family: "Microsoft YaHei UI";
    font-size: 7.8pt;
}
QLabel#CardPill {
    background-color: rgba(255, 255, 255, 12);
    color: #CBD7EB;
    border-radius: 7px;
    padding: 1px 6px;
    font-family: "Microsoft YaHei UI";
    font-size: 7.4pt;
}
QPushButton#MiniBtn {
    background-color: rgba(255, 255, 255, 11);
    color: #D2DFF2;
    border: 1px solid rgba(255, 255, 255, 20);
    border-radius: 8px;
    padding: 2px 7px;
    font-family: "Microsoft YaHei UI";
    font-size: 7.6pt;
}
QPushButton#MiniBtn:hover {
    background-color: rgba(56, 189, 248, 52);
    border-color: rgba(56, 189, 248, 160);
    color: #FFFFFF;
}
QPushButton#MiniDanger {
    background-color: transparent;
    color: #8E9EB5;
    border: none;
    border-radius: 7px;
    padding: 2px 5px;
    font-size: 8.5pt;
}
QPushButton#MiniDanger:hover {
    background-color: rgba(239, 68, 68, 55);
    color: #FECACA;
}
QFrame#ConfirmBox {
    background-color: rgba(251, 191, 36, 16);
    border: 1px solid rgba(251, 191, 36, 110);
    border-radius: 10px;
}
QLabel#ConfirmBanner {
    color: #FDE68A;
    font-family: "Microsoft YaHei UI";
    font-size: 7.7pt;
    font-weight: 600;
    background: transparent;
}
QPushButton#ConfirmPrimaryBtn {
    background-color: rgba(52, 211, 153, 62);
    color: #ECFDF5;
    border: 1px solid rgba(52, 211, 153, 195);
    border-radius: 8px;
    padding: 2px 9px;
    font-family: "Microsoft YaHei UI";
    font-size: 7.7pt;
    font-weight: 600;
}
QPushButton#ConfirmPrimaryBtn:hover {
    background-color: rgba(52, 211, 153, 96);
    color: #FFFFFF;
}
QLineEdit#ConfirmInput {
    background-color: rgba(13, 17, 26, 185);
    color: #F2F7FF;
    border: 1px solid rgba(251, 191, 36, 95);
    border-radius: 8px;
    padding: 4px 8px;
    font-family: "Microsoft YaHei UI";
    font-size: 7.8pt;
}
QLineEdit#ConfirmInput:focus {
    border: 1px solid rgba(56, 189, 248, 200);
}
QPushButton#TodoCheck {
    background-color: rgba(255, 255, 255, 10);
    color: #93A4BE;
    border: 1px solid rgba(255, 255, 255, 34);
    border-radius: 9px;
    min-width: 18px;
    max-width: 18px;
    min-height: 18px;
    max-height: 18px;
    font-size: 8pt;
    font-weight: 700;
}
QPushButton#TodoCheck[done="true"] {
    background-color: rgba(52, 211, 153, 72);
    border-color: rgba(52, 211, 153, 195);
    color: #D1FAE5;
}
QScrollArea#SecScroll {
    background: transparent;
    border: none;
}
QScrollArea#SecScroll QWidget#SecScrollInner {
    background: transparent;
}
"""


class SecretaryBoardWidget(QWidget):
    """Tab 0: Unified Desktop Secretary Board (Briefings + Scheduled AI Web Tasks + Work To-Dos)."""

    def __init__(self, host: OrbitCompanionWindow, on_changed) -> None:
        super().__init__()
        self.host = host
        self._on_changed = on_changed
        self._rendered_sig: str = ""
        self._feedback_drafts: dict[str, str] = {}
        self.setStyleSheet(SECRETARY_QSS)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 0)
        lay.setSpacing(8)

        # 1. Briefing Bar & Custom Times
        b_hdr = QHBoxLayout()
        b_hdr.setSpacing(5)
        self.brief_sec_label = QLabel("")
        self.brief_sec_label.setObjectName("Section")
        b_hdr.addWidget(self.brief_sec_label)
        b_hdr.addStretch(1)
        self.brief_toggle_btn = QPushButton("")
        self.brief_toggle_btn.setObjectName("TogglePill")
        self.brief_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.brief_toggle_btn.clicked.connect(self._on_toggle_briefing)
        b_hdr.addWidget(self.brief_toggle_btn)

        self.brief_now_btn = QPushButton("")
        self.brief_now_btn.setObjectName("ActionBtn")
        self.brief_now_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.brief_now_btn.clicked.connect(self._on_brief_now)
        b_hdr.addWidget(self.brief_now_btn)
        lay.addLayout(b_hdr)

        self.overview_label = QLabel("")
        self.overview_label.setObjectName("Sub")
        lay.addWidget(self.overview_label)

        bt_row = QHBoxLayout()
        bt_row.setSpacing(5)
        self.brief_times_edit = QLineEdit()
        self.brief_times_edit.setObjectName("TopicInput")
        self.brief_times_edit.returnPressed.connect(self._on_save_briefing_times)
        bt_row.addWidget(self.brief_times_edit, 1)

        self.brief_save_btn = QPushButton("")
        self.brief_save_btn.setObjectName("ActionBtn")
        self.brief_save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.brief_save_btn.clicked.connect(self._on_save_briefing_times)
        bt_row.addWidget(self.brief_save_btn)
        lay.addLayout(bt_row)

        div1 = QFrame()
        div1.setObjectName("Divider")
        lay.addWidget(div1)

        # 2. Scheduled AI Web Tasks Section
        st_hdr = QHBoxLayout()
        st_hdr.setSpacing(6)
        self.sched_sec_label = QLabel("")
        self.sched_sec_label.setObjectName("Section")
        st_hdr.addWidget(self.sched_sec_label)
        st_hdr.addStretch(1)
        self.add_task_btn = QPushButton("")
        self.add_task_btn.setObjectName("ActionBtn")
        self.add_task_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_task_btn.clicked.connect(self._on_new_task)
        st_hdr.addWidget(self.add_task_btn)
        lay.addLayout(st_hdr)

        self.tasks_scroll = QScrollArea()
        self.tasks_scroll.setObjectName("SecScroll")
        self.tasks_scroll.setWidgetResizable(True)
        self.tasks_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tasks_scroll.setMaximumHeight(192)
        self.tasks_scroll.setMinimumHeight(68)
        self.tasks_inner = QWidget()
        self.tasks_inner.setObjectName("SecScrollInner")
        self.tasks_box = QVBoxLayout(self.tasks_inner)
        self.tasks_box.setContentsMargins(0, 0, 2, 0)
        self.tasks_box.setSpacing(6)
        self.tasks_scroll.setWidget(self.tasks_inner)
        lay.addWidget(self.tasks_scroll)

        div2 = QFrame()
        div2.setObjectName("Divider")
        lay.addWidget(div2)

        # 3. Personal Work To-Dos Section
        self.todo_sec_label = QLabel("")
        self.todo_sec_label.setObjectName("Section")
        lay.addWidget(self.todo_sec_label)

        td_row = QHBoxLayout()
        td_row.setSpacing(5)
        self.todo_input = QLineEdit()
        self.todo_input.setObjectName("TopicInput")
        self.todo_input.returnPressed.connect(self._on_add_todo)
        td_row.addWidget(self.todo_input, 1)

        self.todo_due_input = QLineEdit()
        self.todo_due_input.setObjectName("TopicInput")
        self.todo_due_input.setFixedWidth(74)
        self.todo_due_input.returnPressed.connect(self._on_add_todo)
        td_row.addWidget(self.todo_due_input)

        self.todo_add_btn = QPushButton("")
        self.todo_add_btn.setObjectName("ActionBtn")
        self.todo_add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.todo_add_btn.clicked.connect(self._on_add_todo)
        td_row.addWidget(self.todo_add_btn)
        lay.addLayout(td_row)

        self.todos_scroll = QScrollArea()
        self.todos_scroll.setObjectName("SecScroll")
        self.todos_scroll.setWidgetResizable(True)
        self.todos_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.todos_scroll.setMaximumHeight(168)
        self.todos_scroll.setMinimumHeight(64)
        self.todos_inner = QWidget()
        self.todos_inner.setObjectName("SecScrollInner")
        self.todos_box = QVBoxLayout(self.todos_inner)
        self.todos_box.setContentsMargins(0, 0, 2, 0)
        self.todos_box.setSpacing(5)
        self.todos_scroll.setWidget(self.todos_inner)
        lay.addWidget(self.todos_scroll)

        lay.addStretch(1)

    def _set_active_prop(self, widget: QWidget, active: bool) -> None:
        widget.setProperty("active", "true" if active else "false")
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _clear_layout(self, box: QVBoxLayout) -> None:
        while box.count():
            item = box.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()

    def _make_task_card(self, task: ScheduledTask, lang: str) -> QFrame:
        card = QFrame()
        card.setObjectName("SecCard")
        card.setProperty("status", task.status if task.enabled else "pending")
        clay = QVBoxLayout(card)
        clay.setContentsMargins(9, 7, 9, 7)
        clay.setSpacing(4)

        # Row 1: status dot + title + schedule pill + status label
        top = QHBoxLayout()
        top.setSpacing(6)

        dot = QLabel("●")
        dot_col = STATUS_COLORS.get(task.status, "#64748B") if task.enabled else "#475569"
        dot.setStyleSheet(f"color: {dot_col}; font-size: 9pt; background: transparent;")
        top.addWidget(dot)

        t_lbl = QLabel(task.title)
        t_lbl.setObjectName("CardTitle")
        t_lbl.setWordWrap(False)
        top.addWidget(t_lbl, 1)

        pill = QLabel(task.schedule_display(lang))
        pill.setObjectName("CardPill")
        top.addWidget(pill)

        st_key = f"sec_st_{task.status}" if task.enabled else "sec_st_paused"
        st_lbl = QLabel(tr(lang, st_key))
        st_lbl.setStyleSheet(f"color: {dot_col}; font-size: 7.5pt; font-weight: 600; background: transparent;")
        top.addWidget(st_lbl)
        clay.addLayout(top)

        # Row 2: summary / host / last run time
        sub_parts: list[str] = []
        if task.last_run_at:
            sub_parts.append(task.last_run_at[-5:] if len(task.last_run_at) >= 5 else task.last_run_at)
        if task.last_summary:
            sub_parts.append(task.last_summary)
        elif task.url:
            sub_parts.append(format_url_host(task.url))
        elif task.instructions:
            sub_parts.append(task.instructions[:64])
        if sub_parts:
            sub = QLabel(" · ".join(sub_parts))
            sub.setObjectName("CardSub")
            sub.setWordWrap(True)
            clay.addWidget(sub)

        # Row 3: quick intervention buttons
        act = QHBoxLayout()
        act.setSpacing(4)
        is_retry = task.status in ("failed", "needs_attention")
        run_btn = QPushButton(f"{'↻' if is_retry else '▶'} {tr(lang, 'sec_btn_retry' if is_retry else 'sec_btn_run')}")
        run_btn.setObjectName("MiniBtn")
        run_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        run_btn.clicked.connect(lambda checked=False, tid=task.id: self._on_run_task(tid))
        act.addWidget(run_btn)

        if task.source == "orbi":
            pause_btn = QPushButton(
                f"{'⏸' if task.enabled else '▶'} {tr(lang, 'sec_btn_pause' if task.enabled else 'sec_btn_resume')}"
            )
            pause_btn.setObjectName("MiniBtn")
            pause_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            pause_btn.clicked.connect(lambda checked=False, tid=task.id: self._on_toggle_task(tid))
            act.addWidget(pause_btn)

        rep_btn = QPushButton(f"📄 {tr(lang, 'sec_btn_report')}")
        rep_btn.setObjectName("MiniBtn")
        rep_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        rep_btn.clicked.connect(lambda checked=False, tid=task.id: self._on_open_task_report(tid))
        act.addWidget(rep_btn)

        if task.url:
            url_btn = QPushButton(f"🌐 {tr(lang, 'sec_btn_url')}")
            url_btn.setObjectName("MiniBtn")
            url_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            url_btn.clicked.connect(lambda checked=False, u=task.url: webbrowser.open(u))
            act.addWidget(url_btn)

        act.addStretch(1)
        if task.source == "orbi":
            del_btn = QPushButton("×")
            del_btn.setObjectName("MiniDanger")
            del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            del_btn.clicked.connect(lambda checked=False, tid=task.id: self._on_delete_task(tid))
            act.addWidget(del_btn)
        clay.addLayout(act)

        # Row 4 (when pending confirmation): inline Confirm button + modification feedback textbox below it
        pending_plan = self.host.secretary.get_pending_plan(task.id)
        if pending_plan and str(pending_plan.get("status") or "") == "pending_confirmation":
            cbox = QFrame()
            cbox.setObjectName("ConfirmBox")
            c_lay = QVBoxLayout(cbox)
            c_lay.setContentsMargins(8, 6, 8, 7)
            c_lay.setSpacing(5)

            c_top = QHBoxLayout()
            c_top.setSpacing(5)
            m_cnt = len(pending_plan.get("members") or [])
            wk = str(pending_plan.get("target_week") or "")
            banner = QLabel(f"⚠ {tr(lang, 'sec_plan_banner', count=m_cnt, week=wk)}")
            banner.setObjectName("ConfirmBanner")
            c_top.addWidget(banner, 1)

            edit_btn = QPushButton(f"📝 {tr(lang, 'sec_plan_btn_edit')}")
            edit_btn.setObjectName("MiniBtn")
            edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            c_top.addWidget(edit_btn)

            confirm_btn = QPushButton(f"✅ {tr(lang, 'sec_plan_btn_confirm')}")
            confirm_btn.setObjectName("ConfirmPrimaryBtn")
            confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            c_top.addWidget(confirm_btn)
            c_lay.addLayout(c_top)

            fb_edit = QLineEdit()
            fb_edit.setObjectName("ConfirmInput")
            fb_edit.setPlaceholderText(tr(lang, "sec_plan_feedback_ph"))
            initial_fb = self._feedback_drafts.get(task.id, str(pending_plan.get("user_feedback") or ""))
            if initial_fb:
                fb_edit.setText(initial_fb)
            fb_edit.textChanged.connect(lambda text, tid=task.id: self._feedback_drafts.__setitem__(tid, text))
            fb_edit.returnPressed.connect(lambda tid=task.id, inp=fb_edit: self._on_confirm_plan_inline(tid, inp.text()))
            c_lay.addWidget(fb_edit)

            edit_btn.clicked.connect(lambda checked=False, tid=task.id, inp=fb_edit: self._on_edit_plan_dialog(tid, inp.text()))
            confirm_btn.clicked.connect(lambda checked=False, tid=task.id, inp=fb_edit: self._on_confirm_plan_inline(tid, inp.text()))
            clay.addWidget(cbox)

        return card

    def _make_todo_card(self, td: TodoItem, lang: str) -> QFrame:
        card = QFrame()
        card.setObjectName("SecCard")
        card.setProperty("status", td.status)
        clay = QVBoxLayout(card)
        clay.setContentsMargins(8, 6, 8, 6)
        clay.setSpacing(3)

        row = QHBoxLayout()
        row.setSpacing(6)

        chk = QPushButton("✓" if td.status == "done" else "")
        chk.setObjectName("TodoCheck")
        chk.setProperty("done", "true" if td.status == "done" else "false")
        chk.setCursor(Qt.CursorShape.PointingHandCursor)
        chk.clicked.connect(lambda checked=False, tid=td.id: self._on_toggle_todo(tid))
        row.addWidget(chk)

        t_lbl = QLabel(td.title)
        t_lbl.setObjectName("CardTitle")
        t_lbl.setProperty("done", "true" if td.status == "done" else "false")
        t_lbl.setWordWrap(True)
        row.addWidget(t_lbl, 1)

        if td.due_text:
            due_lbl = QLabel(td.due_text)
            due_lbl.setObjectName("CardPill")
            row.addWidget(due_lbl)

        if td.status != "done":
            ai_btn = QPushButton(f"🤖 {tr(lang, 'sec_btn_ai')}")
            ai_btn.setObjectName("MiniBtn")
            ai_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            ai_btn.clicked.connect(lambda checked=False, tid=td.id: self._on_delegate_todo(tid))
            row.addWidget(ai_btn)

        if td.last_report_path or td.last_summary:
            rep_btn = QPushButton("📄")
            rep_btn.setObjectName("MiniBtn")
            rep_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            rep_btn.clicked.connect(lambda checked=False, tid=td.id: self._on_open_todo_report(tid))
            row.addWidget(rep_btn)

        del_btn = QPushButton("×")
        del_btn.setObjectName("MiniDanger")
        del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        del_btn.clicked.connect(lambda checked=False, tid=td.id: self._on_delete_todo(tid))
        row.addWidget(del_btn)
        clay.addLayout(row)

        if td.last_summary:
            col = STATUS_COLORS.get(td.status, "#93A4BE")
            sub = QLabel(f"● {td.last_summary}")
            sub.setStyleSheet(f"color: {col}; font-size: 7.6pt; background: transparent; padding-left: 24px;")
            sub.setWordWrap(True)
            clay.addWidget(sub)

        return card

    def sync_from_host(self, force_rebuild: bool = False) -> None:
        sec = self.host.secretary
        lang = self.host.pet.lang
        c = sec.counts()

        self.brief_sec_label.setText(tr(lang, "sec_briefing"))
        self.brief_toggle_btn.setText(tr(lang, "state_on") if sec.briefing_enabled else tr(lang, "state_off"))
        self._set_active_prop(self.brief_toggle_btn, sec.briefing_enabled)
        self.brief_now_btn.setText(f"📢 {tr(lang, 'sec_briefing_now')}")
        self.brief_save_btn.setText(tr(lang, "sec_briefing_save"))
        self.brief_times_edit.setPlaceholderText(tr(lang, "sec_briefing_ph"))
        if not self.brief_times_edit.hasFocus():
            self.brief_times_edit.setText(", ".join(sec.briefing_times))

        if c["needs_attention"] > 0:
            self.overview_label.setText(
                tr(
                    lang,
                    "sec_overview_attn",
                    done=c["done_tasks"],
                    total=c["total_tasks"],
                    attn=c["needs_attention"],
                    todos=c["open_todos"],
                )
            )
            self.overview_label.setStyleSheet("color: #FBBF24; font-weight: 600;")
        else:
            self.overview_label.setText(
                tr(
                    lang,
                    "sec_overview_fmt",
                    done=c["done_tasks"],
                    total=c["total_tasks"],
                    todos=c["open_todos"],
                )
            )
            self.overview_label.setStyleSheet("")

        self.sched_sec_label.setText(tr(lang, "sec_sched_title"))
        self.add_task_btn.setText(tr(lang, "sec_sched_add"))
        self.todo_sec_label.setText(tr(lang, "sec_todo_title"))
        self.todo_input.setPlaceholderText(tr(lang, "sec_todo_ph"))
        self.todo_due_input.setPlaceholderText(tr(lang, "sec_todo_due_ph"))
        self.todo_add_btn.setText(tr(lang, "btn_add"))

        # Rebuild card lists only when data or language actually changed
        sig = (
            f"{lang}|"
            + ";".join(
                f"{t.id}:{t.status}:{t.enabled}:{t.last_run_at}:{t.last_summary}:{t.schedule_value}:{sec.pending_plan_sig(t.id)}"
                for t in sec.scheduled_tasks
            )
            + "||"
            + ";".join(f"{td.id}:{td.status}:{td.due_text}:{td.last_summary}" for td in sec.todos)
        )
        if not force_rebuild and sig == self._rendered_sig:
            return
        self._rendered_sig = sig

        self._clear_layout(self.tasks_box)
        if not sec.scheduled_tasks:
            empty = QLabel(tr(lang, "sec_sched_empty"))
            empty.setObjectName("CardSub")
            empty.setWordWrap(True)
            self.tasks_box.addWidget(empty)
        else:
            for t in sec.scheduled_tasks:
                self.tasks_box.addWidget(self._make_task_card(t, lang))
        self.tasks_box.addStretch(1)

        self._clear_layout(self.todos_box)
        if not sec.todos:
            empty_td = QLabel(tr(lang, "sec_todo_empty"))
            empty_td.setObjectName("CardSub")
            empty_td.setWordWrap(True)
            self.todos_box.addWidget(empty_td)
        else:
            # Show open to-dos first, completed to-dos below
            ordered = sorted(sec.todos, key=lambda x: (1 if x.status == "done" else 0))
            for td in ordered:
                self.todos_box.addWidget(self._make_todo_card(td, lang))
        self.todos_box.addStretch(1)

    # --- Handlers ---
    def _on_toggle_briefing(self) -> None:
        self.host._toggle_secretary_briefing()
        self.sync_from_host()
        self._on_changed()

    def _on_save_briefing_times(self) -> None:
        self.host._update_secretary_briefing_times(self.brief_times_edit.text())
        self.brief_times_edit.clearFocus()
        self.sync_from_host()
        self._on_changed()

    def _on_brief_now(self) -> None:
        headline, rep_path = self.host._announce_secretary_briefing()
        lang = self.host.pet.lang
        if rep_path and Path(rep_path).is_file():
            self.host.open_report_viewer(
                title="Orbi 每日简报" if lang == "zh" else "Orbi Daily Briefing",
                report_path=rep_path,
                fallback_summary=headline,
            )
            return
        self.host.pet.show_bubble(tr(lang, "sec_no_report"), 4.0)

    def _on_new_task(self) -> None:
        dlg = NewScheduledTaskDialog(self.host.pet.lang, parent=self.window())
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_data:
            d = dlg.result_data
            self.host._add_scheduled_task(
                d["title"], d["url"], d["schedule_kind"], d["schedule_value"], d["instructions"]
            )
            self.sync_from_host(force_rebuild=True)
            self._on_changed()

    def _on_run_task(self, task_id: str) -> None:
        self.host._run_scheduled_task(task_id)
        self.sync_from_host(force_rebuild=True)
        self._on_changed()

    def _on_toggle_task(self, task_id: str) -> None:
        self.host.secretary.toggle_task_enabled(task_id)
        self.sync_from_host(force_rebuild=True)
        self._on_changed()

    def _on_delete_task(self, task_id: str) -> None:
        self.host.secretary.remove_scheduled_task(task_id)
        self.sync_from_host(force_rebuild=True)
        self._on_changed()

    def _on_open_task_report(self, task_id: str) -> None:
        t = self.host.secretary.get_task(task_id)
        if t is None:
            return
        lang = self.host.pet.lang
        if t.last_report_path and Path(t.last_report_path).is_file():
            self.host.open_report_viewer(
                title=t.title,
                report_path=t.last_report_path,
                subtitle=t.last_run_at,
                fallback_summary=t.last_summary,
                url=t.url,
            )
            return
        self.host.pet.show_bubble(tr(lang, "sec_no_report"), 4.0)

    def _on_confirm_plan_inline(self, task_id: str, feedback_text: str) -> None:
        self._feedback_drafts.pop(task_id, None)
        self.host._confirm_plan_fill(task_id, feedback=feedback_text.strip(), updated_data=None)
        self.sync_from_host(force_rebuild=True)
        self._on_changed()

    def _on_edit_plan_dialog(self, task_id: str, inline_feedback: str) -> None:
        sec = self.host.secretary
        task = sec.get_task(task_id)
        plan_data = sec.get_pending_plan(task_id)
        if task is None or not plan_data:
            return
        lang = self.host.pet.lang

        def _copy_prompt(collected: dict) -> None:
            sec.save_pending_plan(collected)
            prompt = sec.build_plan_fill_prompt(task, collected, lang=lang)
            cb = QGuiApplication.clipboard()
            if cb:
                cb.setText(prompt)
            _focus_antigravity_window()
            self.host.pet.show_bubble(tr(lang, "sec_plan_copied_toast"), 4.5)

        dlg = PlanConfirmDialog(
            lang=lang,
            plan_data=plan_data,
            initial_feedback=inline_feedback,
            on_open_report=lambda: self._on_open_task_report(task_id),
            on_copy_prompt=_copy_prompt,
            parent=self.window(),
        )
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_data:
            if dlg.action == "save":
                sec.save_pending_plan(dlg.result_data)
                self._feedback_drafts[task_id] = str(dlg.result_data.get("user_feedback") or "")
                self.host.pet.show_bubble(tr(lang, "sec_plan_saved_toast"), 3.2)
                self.sync_from_host(force_rebuild=True)
                self._on_changed()
            elif dlg.action == "confirm":
                self._feedback_drafts.pop(task_id, None)
                fb = str(dlg.result_data.get("user_feedback") or "")
                self.host._confirm_plan_fill(task_id, feedback=fb, updated_data=dlg.result_data)
                self.sync_from_host(force_rebuild=True)
                self._on_changed()

    def _on_add_todo(self) -> None:
        txt = self.todo_input.text().strip()
        if not txt:
            return
        due = self.todo_due_input.text().strip()
        self.host._add_secretary_todo(txt, due)
        self.todo_input.clear()
        self.todo_due_input.clear()
        self.sync_from_host(force_rebuild=True)
        self._on_changed()

    def _on_toggle_todo(self, todo_id: str) -> None:
        self.host._toggle_secretary_todo(todo_id)
        self.sync_from_host(force_rebuild=True)
        self._on_changed()

    def _on_delegate_todo(self, todo_id: str) -> None:
        self.host._delegate_secretary_todo(todo_id)
        self.sync_from_host(force_rebuild=True)
        self._on_changed()

    def _on_delete_todo(self, todo_id: str) -> None:
        self.host.secretary.remove_todo(todo_id)
        self.sync_from_host(force_rebuild=True)
        self._on_changed()

    def _on_open_todo_report(self, todo_id: str) -> None:
        td = self.host.secretary.get_todo(todo_id)
        if td is None:
            return
        lang = self.host.pet.lang
        if td.last_report_path and Path(td.last_report_path).is_file():
            self.host.open_report_viewer(
                title=td.title,
                report_path=td.last_report_path,
                fallback_summary=td.last_summary,
            )
            return
        self.host.pet.show_bubble(tr(lang, "sec_no_report"), 4.0)


class SecretaryWindow(QWidget):
    """Standalone desktop Secretary Board window that lives on the Windows Taskbar."""

    def __init__(self, host: OrbitCompanionWindow) -> None:
        super().__init__(None)
        self.host = host
        self._drag_pos: QPoint | None = None
        self._pinned: bool = False

        # Standard top-level Window (NOT Tool!) so it shows natively on the Windows Taskbar
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowMinimizeButtonHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle("Orbi 秘书看板")
        self.setFixedWidth(430)
        self.setMinimumHeight(560)
        self.setStyleSheet(SECRETARY_QSS)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)

        # Header bar with title, Pin toggle, Minimize (to taskbar), Close
        hdr = QHBoxLayout()
        hdr.setSpacing(6)
        self.title_label = QLabel("Orbi 秘书看板")
        self.title_label.setObjectName("WinTitle")
        hdr.addWidget(self.title_label, 1)

        self.pin_btn = QPushButton("")
        self.pin_btn.setObjectName("TogglePill")
        self.pin_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pin_btn.clicked.connect(self._on_toggle_pin)
        hdr.addWidget(self.pin_btn)

        min_btn = QPushButton("—")
        min_btn.setObjectName("WinIconBtn")
        min_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        min_btn.clicked.connect(self.showMinimized)
        hdr.addWidget(min_btn)

        close_btn = QPushButton("✕")
        close_btn.setObjectName("WinCloseBtn")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.hide)
        hdr.addWidget(close_btn)
        root.addLayout(hdr)

        div = QFrame()
        div.setObjectName("Divider")
        root.addWidget(div)

        self.board = SecretaryBoardWidget(self.host, on_changed=self._on_board_changed)
        self.board.tasks_scroll.setMaximumHeight(285)
        self.board.todos_scroll.setMaximumHeight(175)
        root.addWidget(self.board, 1)

    def _on_board_changed(self) -> None:
        self.host._sync_secretary_dock_line()

    def _on_toggle_pin(self) -> None:
        self._pinned = not self._pinned
        flags = (
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowMinimizeButtonHint
        )
        if self._pinned:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        was_vis = self.isVisible()
        pos = self.pos()
        self.setWindowFlags(flags)
        self.move(pos)
        if was_vis:
            self.show()
            self.raise_()
            self.activateWindow()
        self.sync_from_host()

    def sync_from_host(self, force_rebuild: bool = False) -> None:
        lang = self.host.pet.lang
        title = tr(lang, "sec_win_title")
        self.setWindowTitle(title)
        self.title_label.setText(title)
        self.pin_btn.setText(f"📌 {tr(lang, 'sec_pin')}")
        self.pin_btn.setProperty("active", "true" if self._pinned else "false")
        self.pin_btn.style().unpolish(self.pin_btn)
        self.pin_btn.style().polish(self.pin_btn)
        self.board.sync_from_host(force_rebuild=force_rebuild)

    def open_board(self) -> None:
        self.sync_from_host(force_rebuild=True)
        self.adjustSize()
        if not self.isVisible():
            screen = QGuiApplication.primaryScreen()
            if screen:
                geo = screen.availableGeometry()
                x = geo.center().x() - self.width() // 2
                y = geo.center().y() - self.height() // 2
                self.move(max(geo.left() + 16, x), max(geo.top() + 16, y))
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        path = QPainterPath()
        path.addRoundedRect(rect, 18.0, 18.0)
        painter.setBrush(QColor(13, 17, 26, 244))
        painter.setPen(QPen(QColor(255, 255, 255, 44), 1.1))
        painter.drawPath(path)
        painter.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_pos = None
        super().mouseReleaseEvent(event)
