"""Original industrial shell finishes and gravity presets for Orbit Companion."""

from dataclasses import dataclass
from enum import Enum


class GravityMode(Enum):
    ZERO_G = "zero_g"
    ANTI_G = "anti_g"
    NORMAL_G = "normal_g"

    @property
    def label(self) -> str:
        return {
            GravityMode.ZERO_G: "0G 失重漂浮",
            GravityMode.ANTI_G: "-G 反重力上浮",
            GravityMode.NORMAL_G: "+G 正常重力",
        }[self]

    @property
    def badge(self) -> str:
        return {
            GravityMode.ZERO_G: "0G",
            GravityMode.ANTI_G: "-G",
            GravityMode.NORMAL_G: "+G",
        }[self]

    def next_mode(self) -> "GravityMode":
        order = [GravityMode.ZERO_G, GravityMode.ANTI_G, GravityMode.NORMAL_G]
        return order[(order.index(self) + 1) % len(order)]


@dataclass(frozen=True)
class ShellFinish:
    key: str
    name: str
    short_name: str
    # 3D metallic / ceramic housing stops
    shell_highlight: str
    shell_mid: str
    shell_shadow: str
    shell_rim: str
    shell_border: str
    # Recessed dark OLED surface & self-emissive palette
    oled_center: str
    oled_edge: str
    oled_core: str
    oled_glow: str
    oled_accent: str
    cheek_glow: str


FINISHES: dict[str, ShellFinish] = {
    "titanium": ShellFinish(
        key="titanium",
        name="钛空银",
        short_name="钛空银",
        shell_highlight="#F8FAFC",
        shell_mid="#CBD5E1",
        shell_shadow="#7A8699",
        shell_rim="#E8EFF8",
        shell_border="#FFFFFF",
        oled_center="#0E1420",
        oled_edge="#05070C",
        oled_core="#E6FBFF",
        oled_glow="#00C8FF",
        oled_accent="#38BDF8",
        cheek_glow="#FF7DA8",
    ),
    "obsidian": ShellFinish(
        key="obsidian",
        name="曜石黑",
        short_name="曜石黑",
        shell_highlight="#586175",
        shell_mid="#262C3B",
        shell_shadow="#10131B",
        shell_rim="#4B556B",
        shell_border="#7B87A1",
        oled_center="#0B101A",
        oled_edge="#030508",
        oled_core="#DDF6FF",
        oled_glow="#0EA5E9",
        oled_accent="#38BDF8",
        cheek_glow="#FF75A0",
    ),
    "glacier": ShellFinish(
        key="glacier",
        name="晴空蓝",
        short_name="晴空蓝",
        shell_highlight="#ECF8FF",
        shell_mid="#93CEEE",
        shell_shadow="#4C82AD",
        shell_rim="#D4F0FF",
        shell_border="#FFFFFF",
        oled_center="#0C1422",
        oled_edge="#050810",
        oled_core="#E8FDFF",
        oled_glow="#22D3EE",
        oled_accent="#67E8F9",
        cheek_glow="#FF85B3",
    ),
    "pearl": ShellFinish(
        key="pearl",
        name="陶瓷白",
        short_name="陶瓷白",
        shell_highlight="#FFFFFF",
        shell_mid="#E8EDF4",
        shell_shadow="#B0BAC9",
        shell_rim="#FFFFFF",
        shell_border="#FFFFFF",
        oled_center="#0D131E",
        oled_edge="#05070B",
        oled_core="#E3FFF9",
        oled_glow="#14E0C0",
        oled_accent="#2DD4BF",
        cheek_glow="#FF8AA8",
    ),
}

FINISH_ORDER = list(FINISHES.keys())


CLICK_PHRASES: dict[GravityMode, list[str]] = {
    GravityMode.ZERO_G: [
        "Hi，我在轨待命",
        "0G 悬浮巡航中",
        "右键可唤出控制条",
        "失重状态很舒服",
        "轻轻甩我一下试试",
    ],
    GravityMode.ANTI_G: [
        "反重力力场已稳定",
        "顶部轨道视野不错",
        "正在克服地球引力",
        "双击可切换重力模式",
    ],
    GravityMode.NORMAL_G: [
        "已切换常规重力",
        "随时准备出发",
        "要不要切回 0G 漂浮？",
        "任务栏上坐得很稳",
    ],
}

BOUNCE_PHRASES: list[str] = [
    "缓冲力场已介入",
    "速度有点快哦",
    "精准反弹",
    "有点转晕啦",
]

MODE_SWITCH_PHRASES: dict[GravityMode, str] = {
    GravityMode.ZERO_G: "0G 失重漂浮",
    GravityMode.ANTI_G: "-G 反重力上浮",
    GravityMode.NORMAL_G: "+G 正常重力",
}
