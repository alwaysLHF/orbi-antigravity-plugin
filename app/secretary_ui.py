"""Frosted-glass Secretary Board page, New Scheduled Task dialog, and Report Viewer (PySide6)."""

from __future__ import annotations

import ctypes
from datetime import datetime, timezone
import json
import os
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
    """Brings the running Antigravity desktop window to the foreground on Windows."""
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

            if not is_agy:
                tbuf = ctypes.create_unicode_buffer(tlen + 1)
                user32.GetWindowTextW(hwnd, tbuf, tlen + 1)
                if "antigravity" in tbuf.value.lower():
                    is_agy = True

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
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def _file_preview_data_dir() -> Path:
    """Returns Antigravity's plugin_data directory for the file-preview MCP App."""
    return Path.home() / ".gemini" / "antigravity" / "plugin_data" / "file-preview"


def open_report_in_file_preview(report_path: str) -> bool:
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

    # 3. Bring Antigravity window to foreground so the user sees File Preview immediately
    _focus_antigravity_window()
    return True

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
            | Qt.WindowType.WindowStaysOnTopHint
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
                f"{t.id}:{t.status}:{t.enabled}:{t.last_run_at}:{t.last_summary}:{t.schedule_value}"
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
        _headline, rep_path = self.host._announce_secretary_briefing()
        lang = self.host.pet.lang
        if open_report_in_file_preview(rep_path):
            self.host.pet.show_bubble(tr(lang, "sec_sent_preview", name=Path(rep_path).name), 4.5)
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
        if open_report_in_file_preview(t.last_report_path):
            self.host.pet.show_bubble(tr(lang, "sec_sent_preview", name=Path(t.last_report_path).name), 4.5)
            return
        self.host.pet.show_bubble(tr(lang, "sec_no_report"), 4.0)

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
        if open_report_in_file_preview(td.last_report_path):
            self.host.pet.show_bubble(tr(lang, "sec_sent_preview", name=Path(td.last_report_path).name), 4.5)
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
        self.board.tasks_scroll.setMaximumHeight(230)
        self.board.todos_scroll.setMaximumHeight(200)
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
