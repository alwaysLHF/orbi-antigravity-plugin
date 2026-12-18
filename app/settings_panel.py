"""Tabbed frosted-glass Control Center with dynamic Topics array for Orbit Companion (PySide6)."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from expressions import EMOTION_ORDER, build_expression_icon
from hats import HAT_ORDER, build_hat_icon
from i18n import SUPPORTED_LANG_MODES, tr
from persona import PERSONALITY_ORDER
from themes import FINISH_ORDER
from topics import topic_display_name
from weather import POPULAR_CITIES_ZH, WEATHER_MODES

if TYPE_CHECKING:
    from pet import OrbitCompanionWindow


PANEL_QSS = """
QLabel#Title {
    color: #F4F8FF;
    font-family: "Microsoft YaHei UI";
    font-size: 11pt;
    font-weight: 600;
}
QLabel#Sub {
    color: #8EA0BC;
    font-family: "Microsoft YaHei UI";
    font-size: 8.5pt;
}
QLabel#Section {
    color: #CBD7EB;
    font-family: "Microsoft YaHei UI";
    font-size: 9pt;
    font-weight: 600;
}
QPushButton#CloseBtn {
    background: rgba(255, 255, 255, 14);
    color: #AEBBD0;
    border: none;
    border-radius: 12px;
    font-family: "Microsoft YaHei UI";
    font-size: 9pt;
    min-width: 24px;
    max-width: 24px;
    min-height: 24px;
    max-height: 24px;
}
QPushButton#CloseBtn:hover {
    background: rgba(239, 68, 68, 90);
    color: #FFFFFF;
}
QPushButton#TabBtn {
    background: rgba(255, 255, 255, 10);
    color: #96A7C2;
    border: 1px solid rgba(255, 255, 255, 16);
    border-radius: 12px;
    padding: 5px 10px;
    font-family: "Microsoft YaHei UI";
    font-size: 8.8pt;
    font-weight: 500;
}
QPushButton#TabBtn:hover {
    background: rgba(255, 255, 255, 22);
    color: #E2ECFA;
}
QPushButton#TabBtn[active="true"] {
    background: rgba(56, 189, 248, 56);
    color: #F0FBFF;
    border: 1px solid rgba(56, 189, 248, 195);
    font-weight: 600;
}
QPushButton#Chip {
    background: rgba(255, 255, 255, 14);
    color: #B8C7DE;
    border: 1px solid rgba(255, 255, 255, 22);
    border-radius: 11px;
    padding: 4px 8px;
    font-family: "Microsoft YaHei UI";
    font-size: 8.5pt;
}
QPushButton#Chip:hover {
    background: rgba(255, 255, 255, 28);
    color: #FFFFFF;
}
QPushButton#Chip[active="true"] {
    background: rgba(6, 182, 212, 62);
    color: #E6FBFF;
    border: 1px solid rgba(56, 189, 248, 195);
    font-weight: 600;
}
QPushButton#HatChip {
    background: rgba(255, 255, 255, 13);
    color: #C2D0E6;
    border: 1px solid rgba(255, 255, 255, 20);
    border-radius: 11px;
    padding: 4px 6px;
    font-family: "Microsoft YaHei UI";
    font-size: 8.2pt;
    text-align: left;
}
QPushButton#HatChip:hover {
    background: rgba(255, 255, 255, 26);
    color: #FFFFFF;
}
QPushButton#HatChip[active="true"] {
    background: rgba(6, 182, 212, 62);
    color: #E6FBFF;
    border: 1px solid rgba(56, 189, 248, 195);
    font-weight: 600;
}
QPushButton#ChipGreen {
    background: rgba(255, 255, 255, 14);
    color: #B8C7DE;
    border: 1px solid rgba(255, 255, 255, 22);
    border-radius: 11px;
    padding: 4px 8px;
    font-family: "Microsoft YaHei UI";
    font-size: 8.5pt;
}
QPushButton#ChipGreen:hover {
    background: rgba(255, 255, 255, 28);
    color: #FFFFFF;
}
QPushButton#ChipGreen[active="true"] {
    background: rgba(16, 185, 129, 62);
    color: #DCFCE7;
    border: 1px solid rgba(52, 211, 153, 195);
    font-weight: 600;
}
QPushButton#TopicTag {
    background: rgba(56, 189, 248, 34);
    color: #E2F4FF;
    border: 1px solid rgba(56, 189, 248, 125);
    border-radius: 11px;
    padding: 3px 9px;
    font-family: "Microsoft YaHei UI";
    font-size: 8.3pt;
}
QPushButton#TopicTag:hover {
    background: rgba(239, 68, 68, 72);
    color: #FFF1F2;
    border: 1px solid rgba(248, 113, 113, 175);
}
QPushButton#TogglePill {
    background: rgba(255, 255, 255, 16);
    color: #96A7C2;
    border: 1px solid rgba(255, 255, 255, 26);
    border-radius: 11px;
    padding: 3px 10px;
    font-family: "Microsoft YaHei UI";
    font-size: 8.5pt;
}
QPushButton#TogglePill:hover {
    background: rgba(255, 255, 255, 28);
    color: #FFFFFF;
}
QPushButton#TogglePill[active="true"] {
    background: rgba(56, 189, 248, 65);
    color: #E6FBFF;
    border: 1px solid rgba(56, 189, 248, 200);
    font-weight: 600;
}
QPushButton#ActionBtn {
    background: rgba(255, 255, 255, 18);
    color: #D9E6FA;
    border: 1px solid rgba(255, 255, 255, 32);
    border-radius: 11px;
    padding: 3px 10px;
    font-family: "Microsoft YaHei UI";
    font-size: 8.5pt;
}
QPushButton#ActionBtn:hover {
    background: rgba(56, 189, 248, 70);
    color: #FFFFFF;
    border: 1px solid rgba(56, 189, 248, 180);
}
QFrame#Divider {
    background: rgba(255, 255, 255, 22);
    max-height: 1px;
    min-height: 1px;
}
QLineEdit#TopicInput {
    background: rgba(255, 255, 255, 14);
    color: #F0F6FF;
    border: 1px solid rgba(255, 255, 255, 28);
    border-radius: 11px;
    padding: 4px 10px;
    font-family: "Microsoft YaHei UI";
    font-size: 8.5pt;
}
QLineEdit#TopicInput:focus {
    background: rgba(255, 255, 255, 22);
    border: 1px solid rgba(56, 189, 248, 200);
}
QComboBox#CityCombo {
    background: rgba(255, 255, 255, 14);
    color: #F0F6FF;
    border: 1px solid rgba(255, 255, 255, 28);
    border-radius: 11px;
    padding: 3px 10px;
    font-family: "Microsoft YaHei UI";
    font-size: 8.5pt;
}
QComboBox#CityCombo:focus, QComboBox#CityCombo:on {
    background: rgba(255, 255, 255, 22);
    border: 1px solid rgba(56, 189, 248, 200);
}
QComboBox#CityCombo::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 24px;
    border: none;
    background: transparent;
}
QComboBox#CityCombo::down-arrow {
    image: none;
    width: 0px;
    height: 0px;
    border: none;
}
QComboBox#CityCombo QAbstractItemView {
    background-color: rgba(15, 20, 30, 248);
    color: #E6F0FF;
    border: 1px solid rgba(56, 189, 248, 120);
    border-radius: 10px;
    selection-background-color: rgba(56, 189, 248, 95);
    selection-color: #FFFFFF;
    padding: 4px;
    outline: none;
}
QSpinBox#CustomSpin {
    background: rgba(255, 255, 255, 14);
    color: #D7E3F5;
    border: 1px solid rgba(255, 255, 255, 26);
    border-radius: 11px;
    padding: 3px 6px;
    font-family: "Microsoft YaHei UI";
    font-size: 8.5pt;
}
QSpinBox#CustomSpin:focus {
    background: rgba(255, 255, 255, 24);
    border: 1px solid rgba(56, 189, 248, 210);
    color: #FFFFFF;
}
QSpinBox#CustomSpin[active="true"] {
    background: rgba(6, 182, 212, 58);
    color: #E6FBFF;
    border: 1px solid rgba(56, 189, 248, 195);
    font-weight: 600;
}
QSpinBox#CustomSpinGreen {
    background: rgba(255, 255, 255, 14);
    color: #D7E3F5;
    border: 1px solid rgba(255, 255, 255, 26);
    border-radius: 11px;
    padding: 3px 6px;
    font-family: "Microsoft YaHei UI";
    font-size: 8.5pt;
}
QSpinBox#CustomSpinGreen:focus {
    background: rgba(255, 255, 255, 24);
    border: 1px solid rgba(52, 211, 153, 210);
    color: #FFFFFF;
}
QSpinBox#CustomSpinGreen[active="true"] {
    background: rgba(16, 185, 129, 58);
    color: #DCFCE7;
    border: 1px solid rgba(52, 211, 153, 195);
    font-weight: 600;
}
QPushButton#StepBtn {
    background: rgba(255, 255, 255, 14);
    color: #B8C7DE;
    border: 1px solid rgba(255, 255, 255, 22);
    border-radius: 11px;
    font-family: "Microsoft YaHei UI";
    font-size: 9pt;
    min-width: 24px;
    max-width: 24px;
    min-height: 24px;
    max-height: 24px;
}
QPushButton#StepBtn:hover {
    background: rgba(255, 255, 255, 30);
    color: #FFFFFF;
}
"""


class FlowLayout(QLayout):
    """Compact wrapping flow layout for dynamic topic tag pills."""

    def __init__(self, parent: QWidget | None = None, h_spacing: int = 6, v_spacing: int = 6) -> None:
        super().__init__(parent)
        self._items = []
        self._h_space = h_spacing
        self._v_space = v_spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item) -> None:  # noqa: N802
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):  # noqa: N802
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int):  # noqa: N802
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:  # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        x = rect.x()
        y = rect.y()
        line_h = 0
        for item in self._items:
            sz = item.sizeHint()
            next_x = x + sz.width() + self._h_space
            if next_x - self._h_space > rect.right() and line_h > 0:
                x = rect.x()
                y += line_h + self._v_space
                next_x = x + sz.width() + self._h_space
                line_h = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), sz))
            x = next_x
            line_h = max(line_h, sz.height())
        return y + line_h - rect.y()


class CityComboBox(QComboBox):
    """Editable city dropdown with crisp custom chevron and topmost-safe popup z-order."""

    def showPopup(self) -> None:  # noqa: N802
        super().showPopup()
        popup = self.view().window()
        if popup is not None:
            popup.raise_()
            try:
                import ctypes
                import sys

                if sys.platform == "win32":
                    from ctypes import wintypes

                    u32 = ctypes.windll.user32
                    u32.SetWindowPos.argtypes = [
                        wintypes.HWND,
                        wintypes.HWND,
                        ctypes.c_int,
                        ctypes.c_int,
                        ctypes.c_int,
                        ctypes.c_int,
                        wintypes.UINT,
                    ]
                    u32.SetWindowPos(
                        wintypes.HWND(int(popup.winId())),
                        wintypes.HWND(-1),  # HWND_TOPMOST
                        0,
                        0,
                        0,
                        0,
                        0x0002 | 0x0001 | 0x0010,  # SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
                    )
            except Exception:
                pass

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx = self.width() - 13.0
        cy = self.height() * 0.5
        pen = QPen(QColor("#96A7C2"), 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        chev = QPainterPath()
        chev.moveTo(cx - 3.6, cy - 1.6)
        chev.lineTo(cx, cy + 2.2)
        chev.lineTo(cx + 3.6, cy - 1.6)
        painter.drawPath(chev)
        painter.end()


class OrbitSettingsPanel(QWidget):
    """Frameless 2-tab frosted-glass Control Center positioned beside Orbit Companion."""

    def __init__(self, host: OrbitCompanionWindow) -> None:
        super().__init__(None)
        self.host = host
        self._drag_pos: QPoint | None = None
        self._active_tab: int = 0

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle("Orbit 控制中心")
        self.setFixedWidth(354)
        self.setStyleSheet(PANEL_QSS)

        self._water_chips: dict[int, QPushButton] = {}
        self._stand_chips: dict[int, QPushButton] = {}
        self._chatter_chips: dict[int, QPushButton] = {}
        self._finish_chips: dict[str, QPushButton] = {}
        self._hat_chips: dict[str, QPushButton] = {}
        self._mood_chips: dict[str, QPushButton] = {}
        self._weather_chips: dict[str, QPushButton] = {}
        self._personality_chips: dict[str, QPushButton] = {}
        self._scale_chips: dict[float, QPushButton] = {}
        self._lang_chips: dict[str, QPushButton] = {}
        self._rendered_topics_sig: tuple[str, tuple[str, ...]] | None = None

        self._build_ui()

        self._countdown_timer = QTimer(self)
        self._countdown_timer.setInterval(1000)
        self._countdown_timer.timeout.connect(self._refresh_countdown)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)

        # Header
        hdr = QHBoxLayout()
        hdr.setSpacing(8)
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        self.title_label = QLabel("")
        self.title_label.setObjectName("Title")
        self.vital_label = QLabel("")
        self.vital_label.setObjectName("Sub")
        self.countdown_label = QLabel("")
        self.countdown_label.setObjectName("Sub")
        title_box.addWidget(self.title_label)
        title_box.addWidget(self.vital_label)
        title_box.addWidget(self.countdown_label)
        hdr.addLayout(title_box, 1)

        close_btn = QPushButton("✕")
        close_btn.setObjectName("CloseBtn")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.hide)
        hdr.addWidget(close_btn, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(hdr)

        # Segmented 3-tab bar
        tab_row = QHBoxLayout()
        tab_row.setSpacing(6)
        self.tab_life_btn = QPushButton("")
        self.tab_life_btn.setObjectName("TabBtn")
        self.tab_life_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tab_life_btn.clicked.connect(lambda: self.switch_tab(0))

        self.tab_topics_btn = QPushButton("")
        self.tab_topics_btn.setObjectName("TabBtn")
        self.tab_topics_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tab_topics_btn.clicked.connect(lambda: self.switch_tab(1))

        self.tab_mood_btn = QPushButton("")
        self.tab_mood_btn.setObjectName("TabBtn")
        self.tab_mood_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tab_mood_btn.clicked.connect(lambda: self.switch_tab(2))

        tab_row.addWidget(self.tab_life_btn, 1)
        tab_row.addWidget(self.tab_topics_btn, 1)
        tab_row.addWidget(self.tab_mood_btn, 1)
        root.addLayout(tab_row)

        root.addWidget(self._divider())

        # Stacked pages
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_life_page())
        self.stack.addWidget(self._build_topics_look_page())
        self.stack.addWidget(self._build_mood_page())
        root.addWidget(self.stack)

        self.switch_tab(0)

    def _build_life_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 2, 0, 0)
        lay.setSpacing(10)

        # Hydration reminder
        w_hdr = QHBoxLayout()
        self.water_sec_label = QLabel("")
        self.water_sec_label.setObjectName("Section")
        w_hdr.addWidget(self.water_sec_label)
        w_hdr.addStretch(1)
        self.water_toggle_btn = self._make_toggle("", self._on_toggle_water)
        w_hdr.addWidget(self.water_toggle_btn)
        self.water_test_btn = QPushButton("")
        self.water_test_btn.setObjectName("ActionBtn")
        self.water_test_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.water_test_btn.clicked.connect(self._on_test_water)
        w_hdr.addWidget(self.water_test_btn)
        lay.addLayout(w_hdr)

        w_row = QHBoxLayout()
        w_row.setSpacing(5)
        for mins in (20, 30, 45):
            btn = QPushButton(f"{mins}m")
            btn.setObjectName("Chip")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, m=mins: self._on_set_water(m))
            self._water_chips[mins] = btn
            w_row.addWidget(btn)
        w_row.addWidget(self._make_step_btn("−", lambda: self._step_water(-5)))
        self.water_spin = self._make_custom_spin("CustomSpin", self._on_custom_water)
        w_row.addWidget(self.water_spin, 1)
        w_row.addWidget(self._make_step_btn("+", lambda: self._step_water(5)))
        lay.addLayout(w_row)

        # Stand-up reminder
        s_hdr = QHBoxLayout()
        self.stand_sec_label = QLabel("")
        self.stand_sec_label.setObjectName("Section")
        s_hdr.addWidget(self.stand_sec_label)
        s_hdr.addStretch(1)
        self.stand_toggle_btn = self._make_toggle("", self._on_toggle_stand)
        s_hdr.addWidget(self.stand_toggle_btn)
        self.stand_test_btn = QPushButton("")
        self.stand_test_btn.setObjectName("ActionBtn")
        self.stand_test_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stand_test_btn.clicked.connect(self._on_test_stand)
        s_hdr.addWidget(self.stand_test_btn)
        lay.addLayout(s_hdr)

        s_row = QHBoxLayout()
        s_row.setSpacing(5)
        for mins in (30, 45, 60):
            btn = QPushButton(f"{mins}m")
            btn.setObjectName("ChipGreen")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, m=mins: self._on_set_stand(m))
            self._stand_chips[mins] = btn
            s_row.addWidget(btn)
        s_row.addWidget(self._make_step_btn("−", lambda: self._step_stand(-5)))
        self.stand_spin = self._make_custom_spin("CustomSpinGreen", self._on_custom_stand)
        s_row.addWidget(self.stand_spin, 1)
        s_row.addWidget(self._make_step_btn("+", lambda: self._step_stand(5)))
        lay.addLayout(s_row)

        lay.addWidget(self._divider())

        # Personality & spontaneous speech interval
        p_hdr = QHBoxLayout()
        self.pers_sec_label = QLabel("")
        self.pers_sec_label.setObjectName("Section")
        p_hdr.addWidget(self.pers_sec_label)
        p_hdr.addStretch(1)
        self.chatter_toggle_btn = self._make_toggle("", self._on_toggle_chatter)
        p_hdr.addWidget(self.chatter_toggle_btn)
        self.talk_btn = QPushButton("")
        self.talk_btn.setObjectName("ActionBtn")
        self.talk_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.talk_btn.clicked.connect(self._on_talk_now)
        p_hdr.addWidget(self.talk_btn)
        lay.addLayout(p_hdr)

        p_row = QHBoxLayout()
        p_row.setSpacing(6)
        for pkey in PERSONALITY_ORDER:
            btn = QPushButton("")
            btn.setObjectName("Chip")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, k=pkey: self._on_set_personality(k))
            self._personality_chips[pkey] = btn
            p_row.addWidget(btn)
        lay.addLayout(p_row)

        c_row = QHBoxLayout()
        c_row.setSpacing(5)
        for mins in (1, 5, 15):
            btn = QPushButton(f"{mins}m")
            btn.setObjectName("Chip")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, m=mins: self._on_set_chatter_interval(m))
            self._chatter_chips[mins] = btn
            c_row.addWidget(btn)
        c_row.addWidget(self._make_step_btn("−", lambda: self._step_chatter(-1)))
        self.chatter_spin = self._make_custom_spin("CustomSpin", self._on_custom_chatter)
        self.chatter_spin.setRange(1, 180)
        c_row.addWidget(self.chatter_spin, 1)
        c_row.addWidget(self._make_step_btn("+", lambda: self._step_chatter(1)))
        lay.addLayout(c_row)

        lay.addWidget(self._divider())

        # Weather & live ambient VFX (with dedicated ON/OFF toggle + 4x2 mode grid)
        wx_hdr = QHBoxLayout()
        self.wx_sec_label = QLabel("")
        self.wx_sec_label.setObjectName("Section")
        wx_hdr.addWidget(self.wx_sec_label)
        self.wx_status_label = QLabel("")
        self.wx_status_label.setObjectName("Sub")
        wx_hdr.addSpacing(4)
        wx_hdr.addWidget(self.wx_status_label, 1)
        self.wx_toggle_btn = self._make_toggle("", self._on_toggle_weather)
        wx_hdr.addWidget(self.wx_toggle_btn)
        self.wx_report_btn = QPushButton("")
        self.wx_report_btn.setObjectName("ActionBtn")
        self.wx_report_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.wx_report_btn.clicked.connect(self._on_report_weather)
        wx_hdr.addWidget(self.wx_report_btn)
        lay.addLayout(wx_hdr)

        wx_city_row = QHBoxLayout()
        wx_city_row.setSpacing(6)
        self.wx_city_combo = CityComboBox()
        self.wx_city_combo.setObjectName("CityCombo")
        self.wx_city_combo.setEditable(True)
        self.wx_city_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.wx_city_combo.setMaxVisibleItems(10)
        self.wx_city_combo.addItem("", "")
        for cname in POPULAR_CITIES_ZH:
            self.wx_city_combo.addItem(cname, cname)
        self.wx_city_combo.activated.connect(self._on_pick_weather_city)
        self.wx_city_combo.lineEdit().returnPressed.connect(self._on_apply_weather_city)
        wx_city_row.addWidget(self.wx_city_combo, 1)
        self.wx_city_btn = QPushButton("")
        self.wx_city_btn.setObjectName("ActionBtn")
        self.wx_city_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.wx_city_btn.clicked.connect(self._on_apply_weather_city)
        wx_city_row.addWidget(self.wx_city_btn)
        lay.addLayout(wx_city_row)

        wx_grid = QGridLayout()
        wx_grid.setSpacing(5)
        for idx, wmode in enumerate(WEATHER_MODES):
            btn = QPushButton("")
            btn.setObjectName("Chip")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, m=wmode: self._on_set_weather_mode(m))
            self._weather_chips[wmode] = btn
            wx_grid.addWidget(btn, idx // 4, idx % 4)
        lay.addLayout(wx_grid)

        lay.addStretch(1)
        return page

    def _build_topics_look_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 2, 0, 0)
        lay.setSpacing(10)

        # Topics header + Live News toggle
        t_hdr = QHBoxLayout()
        self.topics_sec_label = QLabel("")
        self.topics_sec_label.setObjectName("Section")
        t_hdr.addWidget(self.topics_sec_label)
        t_hdr.addStretch(1)
        self.online_news_btn = self._make_toggle("", self._on_toggle_online_news)
        t_hdr.addWidget(self.online_news_btn)
        lay.addLayout(t_hdr)

        # Dynamic topic tags flow container
        self.topics_container = QWidget()
        self.topics_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.topics_flow = FlowLayout(self.topics_container, h_spacing=6, v_spacing=6)
        lay.addWidget(self.topics_container)

        # Add custom topic input row
        add_row = QHBoxLayout()
        add_row.setSpacing(6)
        self.topic_input = QLineEdit()
        self.topic_input.setObjectName("TopicInput")
        self.topic_input.returnPressed.connect(self._on_add_topic)
        add_row.addWidget(self.topic_input, 1)
        self.add_topic_btn = QPushButton("")
        self.add_topic_btn.setObjectName("ActionBtn")
        self.add_topic_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_topic_btn.clicked.connect(self._on_add_topic)
        add_row.addWidget(self.add_topic_btn)
        lay.addLayout(add_row)

        lay.addWidget(self._divider())

        # Shell finish
        self.finish_sec_label = QLabel("")
        self.finish_sec_label.setObjectName("Section")
        lay.addWidget(self.finish_sec_label)

        f_row = QHBoxLayout()
        f_row.setSpacing(6)
        for key in FINISH_ORDER:
            btn = QPushButton("")
            btn.setObjectName("Chip")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, k=key: self._on_set_finish(k))
            self._finish_chips[key] = btn
            f_row.addWidget(btn)
        lay.addLayout(f_row)

        # Hat Wardrobe (3x4 symmetrical grid with live rendered hat mini-icons + random button)
        self.hat_sec_label = QLabel("")
        self.hat_sec_label.setObjectName("Section")
        lay.addWidget(self.hat_sec_label)

        hat_grid = QGridLayout()
        hat_grid.setSpacing(5)
        for idx, hkey in enumerate(HAT_ORDER):
            btn = QPushButton("")
            btn.setObjectName("HatChip")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setIcon(build_hat_icon(hkey, 18))
            btn.setIconSize(QSize(18, 18))
            btn.clicked.connect(lambda checked=False, k=hkey: self._on_set_hat(k))
            self._hat_chips[hkey] = btn
            hat_grid.addWidget(btn, idx // 3, idx % 3)

        self.hat_random_btn = QPushButton("")
        self.hat_random_btn.setObjectName("ActionBtn")
        self.hat_random_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hat_random_btn.clicked.connect(self._on_random_hat)
        rand_idx = len(HAT_ORDER)
        rem_cols = 3 - (rand_idx % 3)
        hat_grid.addWidget(self.hat_random_btn, rand_idx // 3, rand_idx % 3, 1, rem_cols)
        lay.addLayout(hat_grid)

        # Size
        sz_row = QHBoxLayout()
        sz_row.setSpacing(6)
        self.size_sec_label = QLabel("")
        self.size_sec_label.setObjectName("Section")
        sz_row.addWidget(self.size_sec_label)
        sz_row.addSpacing(4)
        for scl in (0.8, 1.0, 1.25):
            btn = QPushButton("")
            btn.setObjectName("Chip")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, s=scl: self._on_set_scale(s))
            self._scale_chips[scl] = btn
            sz_row.addWidget(btn)
        sz_row.addStretch(1)
        lay.addLayout(sz_row)

        # Language
        lang_row = QHBoxLayout()
        lang_row.setSpacing(6)
        self.lang_sec_label = QLabel("")
        self.lang_sec_label.setObjectName("Section")
        lang_row.addWidget(self.lang_sec_label)
        lang_row.addSpacing(4)
        for mode in SUPPORTED_LANG_MODES:
            btn = QPushButton("")
            btn.setObjectName("Chip")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, m=mode: self._on_set_language(m))
            self._lang_chips[mode] = btn
            lang_row.addWidget(btn)
        lang_row.addStretch(1)
        lay.addLayout(lang_row)

        # 2x2 system toggles
        sw_row1 = QHBoxLayout()
        sw_row1.setSpacing(6)
        self.sync_btn = self._make_toggle("", self._on_toggle_sync)
        self.autostart_btn = self._make_toggle("", self._on_toggle_autostart)
        sw_row1.addWidget(self.sync_btn)
        sw_row1.addWidget(self.autostart_btn)
        lay.addLayout(sw_row1)

        sw_row2 = QHBoxLayout()
        sw_row2.setSpacing(6)
        self.cling_btn = self._make_toggle("", self._on_toggle_cling)
        self.top_btn = self._make_toggle("", self._on_toggle_top)
        sw_row2.addWidget(self.cling_btn)
        sw_row2.addWidget(self.top_btn)
        lay.addLayout(sw_row2)

        lay.addStretch(1)
        return page

    def _build_mood_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 2, 0, 0)
        lay.setSpacing(8)

        # Header with Lock / Random / Auto actions
        m_hdr = QHBoxLayout()
        m_hdr.setSpacing(5)
        self.mood_sec_label = QLabel("")
        self.mood_sec_label.setObjectName("Section")
        m_hdr.addWidget(self.mood_sec_label)
        m_hdr.addStretch(1)

        self.mood_lock_btn = self._make_toggle("", self._on_toggle_mood_lock)
        m_hdr.addWidget(self.mood_lock_btn)

        self.mood_random_btn = QPushButton("")
        self.mood_random_btn.setObjectName("ActionBtn")
        self.mood_random_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mood_random_btn.clicked.connect(self._on_random_mood)
        m_hdr.addWidget(self.mood_random_btn)

        self.mood_auto_btn = QPushButton("")
        self.mood_auto_btn.setObjectName("ActionBtn")
        self.mood_auto_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mood_auto_btn.clicked.connect(self._on_reset_mood_auto)
        m_hdr.addWidget(self.mood_auto_btn)
        lay.addLayout(m_hdr)

        # 3-column x 10-row gallery of all 30 hollow-line OLED expressions!
        grid = QGridLayout()
        grid.setSpacing(5)
        for idx, mkey in enumerate(EMOTION_ORDER):
            btn = QPushButton("")
            btn.setObjectName("HatChip")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setIcon(build_expression_icon(mkey, 18))
            btn.setIconSize(QSize(18, 18))
            btn.clicked.connect(lambda checked=False, k=mkey: self._on_set_mood(k))
            self._mood_chips[mkey] = btn
            grid.addWidget(btn, idx // 3, idx % 3)
        lay.addLayout(grid)

        lay.addStretch(1)
        return page

    def switch_tab(self, idx: int) -> None:
        self._active_tab = idx if idx in (0, 1, 2) else 0
        self.stack.setCurrentIndex(self._active_tab)
        for i in range(self.stack.count()):
            w = self.stack.widget(i)
            pol = QSizePolicy.Policy.Preferred if i == self._active_tab else QSizePolicy.Policy.Ignored
            w.setSizePolicy(QSizePolicy.Policy.Expanding, pol)
        self._set_active(self.tab_life_btn, self._active_tab == 0)
        self._set_active(self.tab_topics_btn, self._active_tab == 1)
        self._set_active(self.tab_mood_btn, self._active_tab == 2)
        self.stack.updateGeometry()
        self.adjustSize()

    def _divider(self) -> QFrame:
        line = QFrame()
        line.setObjectName("Divider")
        return line

    def _make_toggle(self, text: str, slot) -> QPushButton:
        btn = QPushButton(text)
        btn.setObjectName("TogglePill")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(slot)
        return btn

    def _make_step_btn(self, text: str, slot) -> QPushButton:
        btn = QPushButton(text)
        btn.setObjectName("StepBtn")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(slot)
        return btn

    def _make_custom_spin(self, obj_name: str, slot) -> QSpinBox:
        spin = QSpinBox()
        spin.setObjectName(obj_name)
        spin.setRange(1, 360)
        spin.setSuffix(" 分钟")
        spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        spin.editingFinished.connect(slot)
        return spin

    def _set_active(self, widget: QWidget, active: bool) -> None:
        widget.setProperty("active", "true" if active else "false")
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _rebuild_topic_tags(self, lang: str) -> None:
        topics = tuple(self.host.pet.topics.topics)
        sig = (lang, topics)
        if sig == self._rendered_topics_sig:
            return
        self._rendered_topics_sig = sig

        while self.topics_flow.count():
            item = self.topics_flow.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()

        for topic in topics:
            disp = topic_display_name(topic, lang)
            btn = QPushButton(f"{disp}  ×")
            btn.setObjectName("TopicTag")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(tr(lang, "topic_removed", name=disp))
            btn.clicked.connect(lambda checked=False, t=topic: self._on_remove_topic(t))
            self.topics_flow.addWidget(btn)

        h = self.topics_flow.heightForWidth(318)
        self.topics_container.setFixedHeight(max(26, h))
        self.topics_container.updateGeometry()
        self.adjustSize()

    def sync_from_host(self) -> None:
        pet = self.host.pet
        lang = pet.lang

        self.setWindowTitle(tr(lang, "panel_title"))
        self.title_label.setText(tr(lang, "panel_title"))
        self.tab_life_btn.setText(tr(lang, "tab_life"))
        self.tab_topics_btn.setText(tr(lang, "tab_topics"))
        self.tab_mood_btn.setText(tr(lang, "tab_mood"))

        self.water_sec_label.setText(tr(lang, "sec_water"))
        self.stand_sec_label.setText(tr(lang, "sec_stand"))
        self.pers_sec_label.setText(tr(lang, "sec_personality"))
        self.wx_sec_label.setText(tr(lang, "sec_weather"))
        self.topics_sec_label.setText(tr(lang, "sec_topics"))
        self.finish_sec_label.setText(tr(lang, "sec_finish"))
        self.hat_sec_label.setText(tr(lang, "sec_hat"))
        self.mood_sec_label.setText(tr(lang, "sec_mood"))
        self.size_sec_label.setText(tr(lang, "sec_size"))
        self.lang_sec_label.setText(tr(lang, "sec_lang"))

        self.water_test_btn.setText(tr(lang, "btn_preview"))
        self.stand_test_btn.setText(tr(lang, "btn_preview"))
        self.talk_btn.setText(tr(lang, "btn_talk"))
        self.wx_toggle_btn.setText(tr(lang, "state_on") if pet.weather.enabled else tr(lang, "state_off"))
        self._set_active(self.wx_toggle_btn, pet.weather.enabled)
        self.wx_report_btn.setText(tr(lang, "wx_btn_report"))
        self.wx_city_btn.setText(tr(lang, "wx_btn_update"))
        self.wx_city_combo.setItemText(0, tr(lang, "wx_city_auto_opt"))
        le = self.wx_city_combo.lineEdit()
        le.setPlaceholderText(tr(lang, "wx_city_placeholder"))
        if not le.hasFocus() and not self.wx_city_combo.view().isVisible():
            self.wx_city_combo.blockSignals(True)
            le.setText(pet.weather.city)
            self.wx_city_combo.blockSignals(False)
        for wmode, btn in self._weather_chips.items():
            btn.setText(tr(lang, f"wx_{wmode}"))
            self._set_active(btn, pet.weather.enabled and pet.weather.mode == wmode)
        self.add_topic_btn.setText(tr(lang, "btn_add"))
        self.topic_input.setPlaceholderText(tr(lang, "topic_placeholder"))

        self.online_news_btn.setText(tr(lang, "sw_online_news"))
        self._set_active(self.online_news_btn, pet.topics.online_news_enabled)

        self.chatter_toggle_btn.setText(tr(lang, "state_on") if pet.life.chatter_enabled else tr(lang, "state_off"))
        self._set_active(self.chatter_toggle_btn, pet.life.chatter_enabled)
        for pkey, btn in self._personality_chips.items():
            btn.setText(tr(lang, f"pers_{pkey}"))
            self._set_active(btn, pet.life.personality == pkey)

        self.sync_btn.setText(tr(lang, "sw_sync"))
        self.autostart_btn.setText(tr(lang, "sw_autostart"))
        self.cling_btn.setText(tr(lang, "sw_cling"))
        self.top_btn.setText(tr(lang, "sw_top"))

        suffix = tr(lang, "spin_suffix")
        tip = tr(lang, "spin_tooltip")
        for spin in (self.water_spin, self.stand_spin, self.chatter_spin):
            spin.setSuffix(suffix)
            spin.setToolTip(tip)

        c_on = pet.life.chatter_enabled
        for mins, btn in self._chatter_chips.items():
            self._set_active(btn, c_on and pet.life.chatter_interval_min == mins)
        self.chatter_spin.blockSignals(True)
        self.chatter_spin.setValue(pet.life.chatter_interval_min)
        self.chatter_spin.blockSignals(False)
        self._set_active(self.chatter_spin, c_on and pet.life.chatter_interval_min not in self._chatter_chips)

        w_on = pet.health_enabled and pet.water_enabled
        s_on = pet.health_enabled and pet.stand_enabled
        self.water_toggle_btn.setText(tr(lang, "state_on") if w_on else tr(lang, "state_off"))
        self._set_active(self.water_toggle_btn, w_on)
        self.stand_toggle_btn.setText(tr(lang, "state_on") if s_on else tr(lang, "state_off"))
        self._set_active(self.stand_toggle_btn, s_on)

        for mins, btn in self._water_chips.items():
            self._set_active(btn, w_on and pet.water_interval_min == mins)
        self.water_spin.blockSignals(True)
        self.water_spin.setValue(pet.water_interval_min)
        self.water_spin.blockSignals(False)
        self._set_active(self.water_spin, w_on and pet.water_interval_min not in self._water_chips)

        for mins, btn in self._stand_chips.items():
            self._set_active(btn, s_on and pet.stand_interval_min == mins)
        self.stand_spin.blockSignals(True)
        self.stand_spin.setValue(pet.stand_interval_min)
        self.stand_spin.blockSignals(False)
        self._set_active(self.stand_spin, s_on and pet.stand_interval_min not in self._stand_chips)

        for key, btn in self._finish_chips.items():
            btn.setText(tr(lang, f"finish_{key}"))
            self._set_active(btn, self.host.finish_key == key)

        for hkey, btn in self._hat_chips.items():
            btn.setText(tr(lang, f"hat_{hkey}"))
            self._set_active(btn, self.host.hat_key == hkey)
        self.hat_random_btn.setText(f"✦ {tr(lang, 'hat_random')}")

        for mkey, btn in self._mood_chips.items():
            btn.setText(tr(lang, f"mood_{mkey}"))
            self._set_active(btn, pet.mood == mkey)
        self.mood_lock_btn.setText(tr(lang, "mood_lock"))
        self._set_active(self.mood_lock_btn, pet.mood_locked)
        self.mood_random_btn.setText(f"✦ {tr(lang, 'mood_random')}")
        self.mood_auto_btn.setText(f"↻ {tr(lang, 'mood_auto')}")

        size_keys = {0.8: "size_s", 1.0: "size_m", 1.25: "size_l"}
        for scl, btn in self._scale_chips.items():
            btn.setText(tr(lang, size_keys[scl]))
            self._set_active(btn, abs(pet.scale - scl) < 0.05)

        for mode, btn in self._lang_chips.items():
            btn.setText(tr(lang, f"lang_{mode}"))
            self._set_active(btn, self.host.lang_mode == mode)

        self._set_active(self.sync_btn, pet.agy_sync_enabled)
        self._set_active(self.autostart_btn, self.host.auto_launch)
        self._set_active(self.cling_btn, pet.edge_cling)
        self._set_active(self.top_btn, self.host.always_on_top)

        self._rebuild_topic_tags(lang)
        self._refresh_countdown()

    def _refresh_countdown(self) -> None:
        pet = self.host.pet
        lang = pet.lang
        emo = pet.life.current_emotion_label(pet.mood, pet.is_agy_busy, lang)
        self.vital_label.setText(
            tr(
                lang,
                "vital_fmt",
                emotion=emo,
                mood=int(round(pet.life.happiness)),
                energy=int(round(pet.life.energy)),
            )
        )
        parts: list[str] = []
        if pet.health_enabled and pet.water_enabled:
            rem_w = max(1, int(math.ceil((pet.water_interval_min * 60.0 - pet.water_elapsed) / 60.0)))
            parts.append(tr(lang, "countdown_water", m=rem_w))
        if pet.health_enabled and pet.stand_enabled:
            rem_s = max(1, int(math.ceil((pet.stand_interval_min * 60.0 - pet.stand_elapsed) / 60.0)))
            parts.append(tr(lang, "countdown_stand", m=rem_s))
        self.countdown_label.setText(" · ".join(parts) if parts else tr(lang, "countdown_off"))
        self.wx_status_label.setText(
            pet.weather.status_summary(lang, lambda c: tr(lang, f"wx_cond_{c}"))
        )

    def open_beside_pet(self, tab: int | None = None) -> None:
        if tab is not None:
            self.switch_tab(tab)
        self.sync_from_host()
        self.adjustSize()

        pet = self.host.pet
        pt = QPoint(int(pet.x), int(pet.y))
        screen = QGuiApplication.screenAt(pt) or QGuiApplication.primaryScreen()
        geo = screen.availableGeometry()

        pw = self.width()
        ph = self.height()

        x = int(pet.x + pet.radius + 22)
        if x + pw > geo.right() - 12:
            x = int(pet.x - pet.radius - 22 - pw)
        x = max(geo.left() + 12, min(geo.right() - pw - 12, x))

        y = int(pet.y - ph * 0.5)
        y = max(geo.top() + 12, min(geo.bottom() - ph - 12, y))

        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()
        self._countdown_timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._countdown_timer.stop()
        super().hideEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)

        path = QPainterPath()
        path.addRoundedRect(rect, 18.0, 18.0)

        painter.setBrush(QColor(13, 17, 26, 240))
        painter.setPen(QPen(QColor(255, 255, 255, 42), 1.1))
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

    # --- Handlers ---
    def _on_toggle_water(self) -> None:
        pet = self.host.pet
        target = not (pet.health_enabled and pet.water_enabled)
        if target:
            pet.health_enabled = True
        self.host._toggle_water(target)
        self.sync_from_host()

    def _on_toggle_stand(self) -> None:
        pet = self.host.pet
        target = not (pet.health_enabled and pet.stand_enabled)
        if target:
            pet.health_enabled = True
        self.host._toggle_stand(target)
        self.sync_from_host()

    def _on_set_water(self, mins: int) -> None:
        self.host._set_water_interval(mins)
        self.sync_from_host()

    def _on_custom_water(self) -> None:
        val = self.water_spin.value()
        if val != self.host.pet.water_interval_min or not self.host.pet.water_enabled:
            self.host._set_water_interval(val)
            self.sync_from_host()

    def _step_water(self, delta: int) -> None:
        nxt = max(1, min(360, self.host.pet.water_interval_min + delta))
        self.host._set_water_interval(nxt)
        self.sync_from_host()

    def _on_set_stand(self, mins: int) -> None:
        self.host._set_stand_interval(mins)
        self.sync_from_host()

    def _on_custom_stand(self) -> None:
        val = self.stand_spin.value()
        if val != self.host.pet.stand_interval_min or not self.host.pet.stand_enabled:
            self.host._set_stand_interval(val)
            self.sync_from_host()

    def _step_stand(self, delta: int) -> None:
        nxt = max(1, min(360, self.host.pet.stand_interval_min + delta))
        self.host._set_stand_interval(nxt)
        self.sync_from_host()

    def _on_test_water(self) -> None:
        self.host.dock_open = False
        self.host.pet.trigger_reminder("water")
        self.sync_from_host()

    def _on_test_stand(self) -> None:
        self.host.dock_open = False
        self.host.pet.trigger_reminder("stand")
        self.sync_from_host()

    def _on_set_personality(self, key: str) -> None:
        self.host._select_personality(key)
        self.sync_from_host()

    def _on_toggle_chatter(self) -> None:
        self.host._toggle_chatter(not self.host.pet.life.chatter_enabled)
        self.sync_from_host()

    def _on_set_chatter_interval(self, mins: int) -> None:
        self.host._set_chatter_interval(mins)
        self.sync_from_host()

    def _on_custom_chatter(self) -> None:
        val = self.chatter_spin.value()
        if val != self.host.pet.life.chatter_interval_min or not self.host.pet.life.chatter_enabled:
            self.host._set_chatter_interval(val)
            self.sync_from_host()

    def _step_chatter(self, delta: int) -> None:
        nxt = max(1, min(180, self.host.pet.life.chatter_interval_min + delta))
        self.host._set_chatter_interval(nxt)
        self.sync_from_host()

    def _on_talk_now(self) -> None:
        self.host.dock_open = False
        self.host.pet.speak_spontaneous()
        self.sync_from_host()

    def _on_toggle_weather(self) -> None:
        self.host._toggle_weather(not self.host.pet.weather.enabled)
        self.sync_from_host()

    def _on_set_weather_mode(self, mode: str) -> None:
        self.host._select_weather_mode(mode)
        self.sync_from_host()

    def _on_pick_weather_city(self, idx: int) -> None:
        city_val = str(self.wx_city_combo.itemData(idx) or "")
        self.wx_city_combo.lineEdit().setText(city_val)
        self.host._set_weather_city(city_val)
        self.wx_city_combo.clearFocus()
        self.sync_from_host()

    def _on_apply_weather_city(self) -> None:
        raw = self.wx_city_combo.currentText().strip()
        if raw == tr(self.host.pet.lang, "wx_city_auto_opt"):
            raw = ""
        self.host._set_weather_city(raw)
        self.wx_city_combo.clearFocus()
        self.sync_from_host()

    def _on_report_weather(self) -> None:
        self.host.dock_open = False
        self.host._announce_weather()
        self.sync_from_host()

    def _on_add_topic(self) -> None:
        raw = self.topic_input.text().strip()
        if not raw:
            return
        if self.host._add_topic(raw):
            self.topic_input.clear()
            self.sync_from_host()

    def _on_remove_topic(self, topic: str) -> None:
        self.host._remove_topic(topic)
        self.sync_from_host()

    def _on_toggle_online_news(self) -> None:
        self.host._toggle_online_news(not self.host.pet.topics.online_news_enabled)
        self.sync_from_host()

    def _on_set_finish(self, key: str) -> None:
        self.host._select_finish(key)
        self.sync_from_host()

    def _on_set_hat(self, key: str) -> None:
        self.host._select_hat(key)
        self.sync_from_host()

    def _on_random_hat(self) -> None:
        self.host._select_random_hat()
        self.sync_from_host()

    def _on_set_mood(self, key: str) -> None:
        self.host._select_mood(key)
        self.sync_from_host()

    def _on_random_mood(self) -> None:
        self.host._select_random_mood()
        self.sync_from_host()

    def _on_toggle_mood_lock(self) -> None:
        self.host._toggle_mood_lock()
        self.sync_from_host()

    def _on_reset_mood_auto(self) -> None:
        self.host._reset_mood_auto()
        self.sync_from_host()

    def _on_set_scale(self, scl: float) -> None:
        self.host._select_scale(scl)
        self.sync_from_host()

    def _on_set_language(self, mode: str) -> None:
        self.host._select_language(mode)
        self.sync_from_host()

    def _on_toggle_sync(self) -> None:
        self.host._toggle_agy_sync(not self.host.pet.agy_sync_enabled)
        self.sync_from_host()

    def _on_toggle_autostart(self) -> None:
        self.host._toggle_autostart(not self.host.auto_launch)
        self.sync_from_host()

    def _on_toggle_cling(self) -> None:
        self.host._toggle_cling(not self.host.pet.edge_cling)
        self.sync_from_host()

    def _on_toggle_top(self) -> None:
        self.host._toggle_always_on_top(not self.host.always_on_top)
        self.sync_from_host()
