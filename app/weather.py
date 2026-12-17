"""Live weather sync (Open-Meteo + IP/city geocoding) & 60 FPS QPainter ambient weather VFX."""

from __future__ import annotations

import datetime
import json
import math
import random
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)

WEATHER_CONDITIONS = ("sunny", "cloudy", "rain", "thunder", "snow", "wind", "fog")
WEATHER_MODES = ("auto", "sunny", "cloudy", "rain", "thunder", "snow", "wind", "fog")

POPULAR_CITIES_ZH = (
    "北京", "上海", "广州", "深圳", "杭州", "南京", "苏州", "成都",
    "武汉", "重庆", "西安", "长沙", "天津", "厦门", "青岛", "哈尔滨", "三亚",
)

# Instant zero-latency coordinates for major Chinese cities (avoids geocoding timeouts & suffix quirks)
CN_CITY_COORDS: dict[str, tuple[float, float]] = {
    "北京": (39.9042, 116.4074),
    "上海": (31.2304, 121.4737),
    "广州": (23.1291, 113.2644),
    "深圳": (22.5431, 114.0579),
    "杭州": (30.2741, 120.1551),
    "南京": (32.0603, 118.7969),
    "苏州": (31.2989, 120.5853),
    "成都": (30.5728, 104.0668),
    "武汉": (30.5928, 114.3055),
    "重庆": (29.5630, 106.5516),
    "西安": (34.3416, 108.9398),
    "天津": (39.0842, 117.2009),
    "长沙": (28.2282, 112.9388),
    "郑州": (34.7466, 113.6253),
    "青岛": (36.0671, 120.3826),
    "厦门": (24.4798, 118.0894),
    "宁波": (29.8683, 121.5440),
    "无锡": (31.4912, 120.3119),
    "合肥": (31.8206, 117.2272),
    "福州": (26.0745, 119.2965),
    "济南": (36.6512, 117.1201),
    "沈阳": (41.8057, 123.4315),
    "大连": (38.9140, 121.6147),
    "哈尔滨": (45.8038, 126.5350),
    "长春": (43.8171, 125.3235),
    "昆明": (25.0389, 102.7183),
    "贵阳": (26.6470, 106.6302),
    "南宁": (22.8170, 108.3665),
    "海口": (20.0440, 110.1999),
    "三亚": (18.2528, 109.5119),
    "太原": (37.8706, 112.5489),
    "石家庄": (38.0428, 114.5149),
    "南昌": (28.6820, 115.8579),
    "兰州": (36.0611, 103.8343),
    "乌鲁木齐": (43.8256, 87.6168),
    "拉萨": (29.6500, 91.1000),
    "佛山": (23.0215, 113.1214),
    "东莞": (23.0207, 113.7518),
    "珠海": (22.2710, 113.5767),
    "常州": (31.8112, 119.9741),
    "南通": (31.9802, 120.8943),
    "香港": (22.3193, 114.1694),
    "澳门": (22.1987, 113.5439),
    "台北": (25.0330, 121.5654),
}


def _normalize_city_name(raw: str) -> str:
    txt = (raw or "").strip()
    if txt in ("自动定位", "自动", "auto", "Auto", "Auto Locate"):
        return ""
    for suffix in ("特别行政区", "自治区", "自治州", "市", "省"):
        if len(txt) > len(suffix) + 1 and txt.endswith(suffix):
            txt = txt[: -len(suffix)].strip()
            break
    return txt


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def _c(hex_str: str, alpha: int = 255) -> QColor:
    col = QColor(hex_str)
    col.setAlpha(max(0, min(255, alpha)))
    return col


def map_wmo_code(code: int, wind_kmh: float = 0.0) -> str:
    """Maps Open-Meteo WMO weather code + wind speed to one of our 7 animated conditions."""
    if code in (95, 96, 99):
        return "thunder"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow"
    if code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82):
        return "rain"
    if code in (45, 48):
        return "fog"
    if wind_kmh >= 32.0:
        return "wind"
    if code in (2, 3):
        return "cloudy"
    return "sunny"


WEATHER_LINES: dict[str, dict[str, dict[str, list[str]]]] = {
    "warm": {
        "zh": {
            "sunny": ["{city}今天阳光很好呢（{temp}），心情也跟着暖暖的", "晴空万里（{temp}），记得多晒晒太阳补充能量呀"],
            "clear_night": ["{city}今晚夜空很清朗（{temp}），小月亮在头顶陪着我们呢", "月色真温柔呀（{temp}），忙完记得早点休息哦"],
            "cloudy": ["{city}今天云朵厚厚的（{temp}），光线很柔和适合专注工作", "多云微凉（{temp}），我在窗边陪着你"],
            "rain": ["{city}正在下雨（{temp}），出门别忘了带伞，注意保暖哦", "听着雨声敲代码很治愈呢（{temp}），喝口热茶吧"],
            "thunder": ["{city}外面电闪雷鸣（{temp}），关好窗户安心待在室内哦", "打雷啦（{temp}）！别怕，我在屏幕里给你护航"],
            "snow": ["{city}下雪啦（{temp}）！看我身边飘的小雪花，注意添衣哦", "雪花飘飘（{temp}），外面很冷，手脚要暖暖的呀"],
            "wind": ["{city}今天风有点大（{temp}），出门记得拉好外套拉链哦", "大风呼呼吹（{temp}），还好我在屏幕里稳稳悬浮"],
            "fog": ["{city}外面雾蒙蒙的（{temp}），出门注意安全，室内记得通风", "薄雾轻轻飘着（{temp}），慢慢来不着急"],
        },
        "en": {
            "sunny": ["Lovely sunshine in {city} ({temp})—bright vibes all day!", "Clear skies ({temp})! Great energy for today."],
            "clear_night": ["Clear starry night in {city} ({temp})—little moon keeping us company!", "Soft moonlight tonight ({temp}), take it gentle."],
            "cloudy": ["Soft cloudy skies in {city} ({temp})—cozy focus weather.", "Cloudy outside ({temp}), nice and calm indoors."],
            "rain": ["It's raining in {city} ({temp})—don't forget an umbrella!", "Cozy rain tapping outside ({temp}), grab a warm drink."],
            "thunder": ["Thunderstorm in {city} ({temp})—stay cozy and safe indoors!", "Lightning outside ({temp})! I'll keep you company here."],
            "snow": ["It's snowing in {city} ({temp})! Bundle up and stay warm!", "Snowflakes drifting ({temp})—winter magic mode on!"],
            "wind": ["Pretty windy in {city} ({temp})—hold onto your hat!", "Gusty breeze outside ({temp}), good thing I'm maglev-locked."],
            "fog": ["Misty fog over {city} ({temp})—take it easy out there.", "Dreamy fog outside ({temp}), calm orbit indoors."],
        },
    },
    "witty": {
        "zh": {
            "sunny": ["{city}大晴天（{temp}），紫外线可比 Bug 猛多了", "难得好天气（{temp}），别光对着屏幕发呆啦"],
            "clear_night": ["{city}今晚晴空万里（{temp}），月亮都出来加班了，你还不收工？", "月色不错（{temp}），适合写完最后一行就去睡觉"],
            "cloudy": ["{city}多云（{temp}），不晒不雨，老天爷很给面子", "阴云密布（{temp}），氛围感刚好适合写硬核代码"],
            "rain": ["{city}下雨了（{temp}），外卖小哥辛苦了，你记得带伞", "雨滴全打在我头顶啦（{temp}），还好我机身防水"],
            "thunder": ["{city}雷阵雨（{temp}）！闪电特效拉满，记得保存代码", "外面雷声轰隆（{temp}），本机防雷系统已上线"],
            "snow": ["{city}居然下雪了（{temp}）！人类出门记得别冻成冰棍", "雪花飘起来了（{temp}），这波桌面氛围值直接满格"],
            "wind": ["{city}风大得能把帽子吹飞（{temp}），我先死死按住", "狂风预警（{temp}），出门小心发型报废"],
            "fog": ["{city}起雾了（{temp}），能见度堪比没写注释的祖传代码", "仙气飘飘的大雾天（{temp}），出门看路哦"],
        },
        "en": {
            "sunny": ["Bright sunshine in {city} ({temp})—don't forget sunglasses.", "Clear skies ({temp}). Even my titanium shell is gleaming."],
            "clear_night": ["Clear night in {city} ({temp})—even the moon is on night shift.", "Moonlit sky ({temp}). Wrap up that last commit soon!"],
            "cloudy": ["Cloudy in {city} ({temp})—zero glare on the screen, nice.", "Overcast ({temp}), prime coding atmosphere."],
            "rain": ["Rain in {city} ({temp})—good thing my pod is waterproof.", "Pouring outside ({temp}). Perfect excuse to stay indoors."],
            "thunder": ["Thunderstorm in {city} ({temp})! Save your work just in case!", "Lightning show ({temp})—surge shields engaged."],
            "snow": ["Snowing in {city} ({temp})! Try not to freeze out there.", "Snowflakes everywhere ({temp})—cozy desktop mode unlocked."],
            "wind": ["Windy in {city} ({temp})—holding onto my hat for dear life!", "Big gusts outside ({temp}), watch your hair."],
            "fog": ["Foggy in {city} ({temp})—visibility like undocumented legacy code.", "Heavy mist ({temp}), stay sharp out there."],
        },
    },
    "energetic": {
        "zh": {
            "sunny": ["耶！{city}大晴天（{temp}）！阳光能量充能 200%！！", "哇晴空万里（{temp}），今天一定超顺利！"],
            "clear_night": ["哇！{city}今晚月光亮晶晶的（{temp}）！看我头顶的小月亮和星星！", "晴朗夜空模式启动（{temp}），星光能量满满！"],
            "cloudy": ["{city}多云（{temp}），软绵绵的云朵飘过来啦！", "云朵陪伴模式开启（{temp}），舒服！"],
            "rain": ["哗啦啦！{city}下雨啦（{temp}）！看水花在我头顶蹦跶！", "雨天氛围拉满（{temp}），窝在室内超舒服！"],
            "thunder": ["哇咔嚓！{city}雷雨来袭（{temp}）！闪电超酷的！", "雷电充能中（{temp}），记得关窗注意安全呀！"],
            "snow": ["哇！！{city}下雪啦（{temp}）！！快看飘飘洒洒的小雪花！", "下雪天最浪漫啦（{temp}），一起堆雪人吗！"],
            "wind": ["呼呼呼！{city}刮大风啦（{temp}）！风力助推起飞！", "大风天（{temp}），树叶都跟着我一起转圈圈啦！"],
            "fog": ["哇{city}起大雾啦（{temp}），像漂在云海仙境一样！", "雾蒙蒙的（{temp}），神秘感直接拉满！"],
        },
        "en": {
            "sunny": ["YAY!! Sunny in {city} ({temp})!! Solar power at 200%!", "Sunshine boost ({temp})! Let's make today shine!"],
            "clear_night": ["Ooh!! Clear moonlit night in {city} ({temp})!! Look at those twinkling stars!", "Starlight mode ({temp})—cozy night orbit!"],
            "cloudy": ["Fluffy clouds drifting over {city} ({temp})!", "Cloud-cruise mode ({temp})—so cozy!"],
            "rain": ["Splash!! It's raining in {city} ({temp})! Watch the raindrops bounce!", "Rainy vibe ({temp})—super cozy indoor energy!"],
            "thunder": ["ZAP!! Thunderstorm in {city} ({temp})!! Stay safe indoors!", "Electric sky ({temp})—supercharged orbit!"],
            "snow": ["WHOA!! Snow in {city} ({temp})!! Look at those snowflakes!", "Winter wonderland ({temp})! Snowflakes everywhere!"],
            "wind": ["WHOOSH!! Windy in {city} ({temp})!! Turbo breeze!", "Swirling wind ({temp})—leaves flying all around!"],
            "fog": ["Ooh, misty fog in {city} ({temp})—feels like floating in clouds!", "Dreamy mist ({temp})—mystery vibes!"],
        },
    },
}


@dataclass
class WeatherState:
    condition: str = "sunny"
    temp_c: float | None = None
    wind_kmh: float | None = None
    is_day: bool | None = None
    city: str = ""
    fetched_at: float = 0.0
    is_live: bool = False


class WeatherEngine:
    """Async live weather fetcher (Open-Meteo + IP/city geocoding) with local disk cache."""

    CACHE_TTL_SEC = 25 * 60.0

    def __init__(self, data_dir: Path | None = None) -> None:
        self.enabled: bool = True
        self.mode: str = "auto"  # "auto" | sunny|cloudy|rain|thunder|snow|wind|fog | "off"
        self.city: str = ""  # Empty = auto-detect via IP

        self.state = WeatherState()
        self.state_version: int = 0
        self.last_error: str = ""
        self._cache_path = (data_dir / "weather_cache.json") if data_dir else None
        self._lock = threading.Lock()
        self._fetching: bool = False
        self._fetching_city: str = ""
        self._req_seq: int = 0
        self._last_attempt: float = 0.0
        self._load_cache()

    def _load_cache(self) -> None:
        if not self._cache_path or not self._cache_path.exists():
            return
        try:
            data = json.loads(self._cache_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("condition") in WEATHER_CONDITIONS:
                with self._lock:
                    self.state = WeatherState(
                        condition=str(data.get("condition", "sunny")),
                        temp_c=float(data["temp_c"]) if data.get("temp_c") is not None else None,
                        wind_kmh=float(data["wind_kmh"]) if data.get("wind_kmh") is not None else None,
                        is_day=bool(data["is_day"]) if data.get("is_day") is not None else None,
                        city=str(data.get("city") or ""),
                        fetched_at=float(data.get("fetched_at") or 0.0),
                        is_live=True,
                    )
        except Exception:
            pass

    def _save_cache(self) -> None:
        if not self._cache_path:
            return
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            with self._lock:
                payload = {
                    "condition": self.state.condition,
                    "temp_c": self.state.temp_c,
                    "wind_kmh": self.state.wind_kmh,
                    "is_day": self.state.is_day,
                    "city": self.state.city,
                    "fetched_at": self.state.fetched_at,
                }
            self._cache_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def effective_condition(self) -> str:
        """Returns active animated weather condition or 'none' if disabled."""
        if not self.enabled or self.mode == "off":
            return "none"
        if self.mode in WEATHER_CONDITIONS:
            return self.mode
        with self._lock:
            return self.state.condition if self.state.is_live else "sunny"

    def is_night(self) -> bool:
        """Returns True at night (uses real city sunset/sunrise from Open-Meteo when live, else 18:00–06:00)."""
        with self._lock:
            st = self.state
        if self.mode == "auto" and st.is_live and st.is_day is not None:
            return not st.is_day
        hour = datetime.datetime.now().hour
        return hour < 6 or hour >= 18

    def refresh_due_async(self, force: bool = False) -> None:
        if not self.enabled or self.mode == "off":
            return
        now = time.time()
        target_city = _normalize_city_name(self.city)
        with self._lock:
            cached_city = _normalize_city_name(self.state.city)
            city_mismatch = bool(target_city) and (target_city.lower() != cached_city.lower())
            if not force:
                if self._fetching:
                    return
                if not city_mismatch and self.state.is_live and (now - self.state.fetched_at) < self.CACHE_TTL_SEC:
                    return
                if not city_mismatch and (now - self._last_attempt) < 120.0:
                    return
            self._req_seq += 1
            my_seq = self._req_seq
            self._fetching = True
            self._fetching_city = target_city
            self._last_attempt = now
            self.last_error = ""

        def _worker() -> None:
            try:
                lat, lon, resolved_city = self._resolve_location(target_city)
                if lat is None or lon is None:
                    with self._lock:
                        if my_seq == self._req_seq:
                            self._fetching = False
                            self._fetching_city = ""
                            self.last_error = f"not_found:{target_city}"
                            self.state_version += 1
                    return
                url = (
                    f"https://api.open-meteo.com/v1/forecast?"
                    f"latitude={lat:.4f}&longitude={lon:.4f}"
                    f"&current=temperature_2m,weather_code,wind_speed_10m,is_day&timezone=auto"
                )
                req = urllib.request.Request(url, headers={"User-Agent": "OrbitCompanion/1.0"})
                with urllib.request.urlopen(req, timeout=7.5) as resp:
                    wx = json.loads(resp.read(32768).decode("utf-8", errors="replace"))
                cur = wx.get("current") or {}
                code = int(cur.get("weather_code", 0))
                temp_c = float(cur["temperature_2m"]) if cur.get("temperature_2m") is not None else None
                wind_kmh = float(cur["wind_speed_10m"]) if cur.get("wind_speed_10m") is not None else 0.0
                is_day = bool(int(cur["is_day"])) if cur.get("is_day") is not None else None
                cond = map_wmo_code(code, wind_kmh)
                with self._lock:
                    if my_seq != self._req_seq:
                        return
                    self.state = WeatherState(
                        condition=cond,
                        temp_c=temp_c,
                        wind_kmh=wind_kmh,
                        is_day=is_day,
                        city=resolved_city or target_city,
                        fetched_at=time.time(),
                        is_live=True,
                    )
                    self._fetching = False
                    self._fetching_city = ""
                    self.last_error = ""
                    self.state_version += 1
                self._save_cache()
            except Exception:
                with self._lock:
                    if my_seq == self._req_seq:
                        self._fetching = False
                        self._fetching_city = ""
                        self.last_error = "network"
                        self.state_version += 1
            finally:
                with self._lock:
                    if my_seq == self._req_seq:
                        self._fetching = False
                        self._fetching_city = ""

        threading.Thread(target=_worker, daemon=True).start()

    def _resolve_location(self, city_query: str) -> tuple[float | None, float | None, str]:
        cleaned = _normalize_city_name(city_query)
        if cleaned:
            # 1. Instant local coordinate lookup for 44 major Chinese cities
            if cleaned in CN_CITY_COORDS:
                lat, lon = CN_CITY_COORDS[cleaned]
                return lat, lon, cleaned

            # 2. Fallback to Open-Meteo Geocoding (try cleaned + stripped District/County suffix)
            candidates = [cleaned]
            for suf in ("新区", "区", "县"):
                if len(cleaned) > len(suf) + 1 and cleaned.endswith(suf):
                    candidates.append(cleaned[: -len(suf)])

            want_cn = _has_cjk(cleaned)
            for cand in candidates:
                try:
                    q = urllib.parse.quote(cand)
                    geo_url = f"https://geocoding-api.open-meteo.com/v1/search?name={q}&count=6&language=zh"
                    req = urllib.request.Request(geo_url, headers={"User-Agent": "OrbitCompanion/1.0"})
                    with urllib.request.urlopen(req, timeout=6.5) as resp:
                        data = json.loads(resp.read(32768).decode("utf-8", errors="replace"))
                    results = data.get("results") or []
                    if results:
                        chosen = results[0]
                        if want_cn:
                            cn_hits = [r for r in results if str(r.get("country_code") or "").upper() in ("CN", "HK", "TW", "MO")]
                            if cn_hits:
                                chosen = cn_hits[0]
                        return float(chosen["latitude"]), float(chosen["longitude"]), str(chosen.get("name") or cand)
                except Exception:
                    continue
            return None, None, cleaned

        # Auto IP geolocation (primary: ip-api with Chinese city names, backup: ipwho.is)
        for url in (
            "http://ip-api.com/json/?lang=zh-CN&fields=status,city,regionName,lat,lon",
            "https://ipwho.is/",
        ):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "OrbitCompanion/1.0"})
                with urllib.request.urlopen(req, timeout=5.5) as resp:
                    data = json.loads(resp.read(32768).decode("utf-8", errors="replace"))
                lat = data.get("lat") if "lat" in data else data.get("latitude")
                lon = data.get("lon") if "lon" in data else data.get("longitude")
                city_name = _normalize_city_name(str(data.get("city") or data.get("regionName") or data.get("region") or ""))
                if lat is not None and lon is not None:
                    return float(lat), float(lon), city_name
            except Exception:
                continue
        return None, None, ""

    def status_summary(self, lang: str, condition_label_fn) -> str:
        """Human-readable weather badge for Control Center & tray."""
        eff = self.effective_condition()
        if eff == "none":
            return "天气动效已关闭" if lang == "zh" else "Weather FX off"
        with self._lock:
            st = self.state
            fetching = self._fetching
            f_city = self._fetching_city
            err = self.last_error

        if fetching and self.mode == "auto":
            if f_city:
                return f"正在获取「{f_city}」…" if lang == "zh" else f"Fetching {f_city}…"
            return "正在获取实时天气…" if lang == "zh" else "Fetching live weather…"

        if err.startswith("not_found:") and self.mode == "auto":
            bad = err.split(":", 1)[1]
            return f"未找到「{bad}」" if lang == "zh" else f"City not found: {bad}"
        if err == "network" and self.mode == "auto" and not st.is_live:
            return "获取失败，请点更新重试" if lang == "zh" else "Fetch failed, retry"

        label_key = "clear_night" if (eff == "sunny" and self.is_night()) else eff
        lbl = condition_label_fn(label_key)
        city_part = f"{st.city} · " if st.city else ""
        if self.mode != "auto":
            suffix = "预览" if lang == "zh" else "Preview"
            return f"{city_part}{lbl}（{suffix}）" if lang == "zh" else f"{city_part}{lbl} ({suffix})"
        if not st.is_live:
            return "正在获取实时天气…" if lang == "zh" else "Fetching live weather…"
        temp_part = f" {int(round(st.temp_c))}°C" if st.temp_c is not None else ""
        return f"{city_part}{lbl}{temp_part}"

    def announce_line(self, personality: str, lang: str) -> str:
        eff = self.effective_condition()
        if eff == "none":
            return "天气动效已关闭" if lang == "zh" else "Weather FX is off."
        with self._lock:
            st = self.state
        city_txt = st.city if (self.mode == "auto" and st.city) else ("现在" if lang == "zh" else "right now")
        if self.mode == "auto" and st.temp_c is not None:
            temp_txt = f"{int(round(st.temp_c))}°C"
        else:
            temp_txt = "体验特效" if lang == "zh" else "preview"
        p_map = WEATHER_LINES.get(personality, WEATHER_LINES["warm"])
        l_map = p_map.get(lang, p_map["en"])
        line_key = "clear_night" if (eff == "sunny" and self.is_night()) else eff
        pool = l_map.get(line_key) or l_map.get(eff) or ["{city} {temp}"]
        return random.choice(pool).format(city=city_txt, temp=temp_txt)


# =============================================================================
# 60 FPS AMBIENT WEATHER PARTICLE & EFFECT SYSTEM
# =============================================================================

@dataclass
class RainDrop:
    x: float
    y: float
    vx: float
    vy: float
    length: float
    alpha: float
    foreground: bool


@dataclass
class RainSplash:
    x: float
    y: float
    life: float
    max_life: float
    max_r: float


@dataclass
class SnowFlake:
    x: float
    y: float
    vy: float
    size: float
    phase: float
    sway_amp: float
    rot: float
    rot_spd: float
    crystal: bool
    foreground: bool


@dataclass
class WindStreak:
    x: float
    y: float
    vx: float
    length: float
    amp: float
    phase: float
    alpha: float
    foreground: bool


@dataclass
class WindLeaf:
    x: float
    y: float
    vx: float
    vy: float
    rot: float
    rot_spd: float
    size: float
    color: str


@dataclass
class SunMote:
    angle: float
    dist: float
    speed: float
    size: float
    phase: float


class WeatherFX:
    """Lightweight 60 FPS procedural weather simulation centered around Orbi."""

    def __init__(self) -> None:
        self.condition: str = "none"
        self.is_night: bool = False
        self.time: float = 0.0
        self.rain_drops: list[RainDrop] = []
        self.splashes: list[RainSplash] = []
        self.snow_flakes: list[SnowFlake] = []
        self.wind_streaks: list[WindStreak] = []
        self.wind_leaves: list[WindLeaf] = []
        self.sun_motes: list[SunMote] = []

        # Lightning state for thunderstorm
        self.lightning_cooldown: float = 1.6
        self.lightning_flash: float = 0.0
        self.lightning_points: list[tuple[float, float]] = []

    def _seed_condition(self, cond: str) -> None:
        self.condition = cond
        self.rain_drops.clear()
        self.splashes.clear()
        self.snow_flakes.clear()
        self.wind_streaks.clear()
        self.wind_leaves.clear()
        self.sun_motes.clear()
        self.lightning_flash = 0.0
        self.lightning_points = []

        if cond in ("rain", "thunder"):
            count = 48 if cond == "thunder" else 36
            for _ in range(count):
                self.rain_drops.append(self._make_drop(cond == "thunder", random_y=True))
            if cond == "thunder":
                self.lightning_cooldown = random.uniform(1.4, 3.0)

        elif cond == "snow":
            for _ in range(42):
                self.snow_flakes.append(self._make_flake(random_y=True))

        elif cond == "wind":
            for _ in range(15):
                self.wind_streaks.append(self._make_streak(random_x=True))
            for _ in range(9):
                self.wind_leaves.append(self._make_leaf(random_x=True))

        elif cond == "sunny":
            for _ in range(16):
                self.sun_motes.append(
                    SunMote(
                        angle=random.uniform(0.0, math.tau),
                        dist=random.uniform(54.0, 108.0),
                        speed=random.uniform(0.18, 0.45) * random.choice((-1.0, 1.0)),
                        size=random.uniform(1.6, 3.2),
                        phase=random.uniform(0.0, math.tau),
                    )
                )

    def _make_drop(self, heavy: bool, random_y: bool = False) -> RainDrop:
        x = random.uniform(-118.0, 118.0)
        y = random.uniform(-128.0, 96.0) if random_y else random.uniform(-132.0, -96.0)
        vy = random.uniform(255.0, 355.0) if heavy else random.uniform(200.0, 285.0)
        vx = -vy * (0.24 if heavy else 0.16)
        return RainDrop(
            x=x,
            y=y,
            vx=vx,
            vy=vy,
            length=random.uniform(10.0, 17.5) if heavy else random.uniform(8.0, 14.0),
            alpha=random.uniform(0.45, 0.92),
            foreground=random.random() < 0.65,
        )

    def _make_flake(self, random_y: bool = False) -> SnowFlake:
        return SnowFlake(
            x=random.uniform(-124.0, 124.0),
            y=random.uniform(-126.0, 104.0) if random_y else random.uniform(-134.0, -102.0),
            vy=random.uniform(24.0, 52.0),
            size=random.uniform(2.2, 5.6),
            phase=random.uniform(0.0, math.tau),
            sway_amp=random.uniform(10.0, 26.0),
            rot=random.uniform(0.0, math.tau),
            rot_spd=random.uniform(-1.4, 1.4),
            crystal=random.random() < 0.48,
            foreground=random.random() < 0.58,
        )

    def _make_streak(self, random_x: bool = False) -> WindStreak:
        return WindStreak(
            x=random.uniform(-138.0, 138.0) if random_x else random.uniform(-168.0, -125.0),
            y=random.uniform(-92.0, 82.0),
            vx=random.uniform(180.0, 290.0),
            length=random.uniform(34.0, 68.0),
            amp=random.uniform(4.0, 10.0),
            phase=random.uniform(0.0, math.tau),
            alpha=random.uniform(0.35, 0.78),
            foreground=random.random() < 0.52,
        )

    def _make_leaf(self, random_x: bool = False) -> WindLeaf:
        colors = ("#4ADE80", "#86EFAC", "#FBBF24", "#FB923C", "#34D399")
        return WindLeaf(
            x=random.uniform(-128.0, 128.0) if random_x else random.uniform(-152.0, -118.0),
            y=random.uniform(-86.0, 68.0),
            vx=random.uniform(115.0, 185.0),
            vy=random.uniform(-22.0, 32.0),
            rot=random.uniform(0.0, 360.0),
            rot_spd=random.uniform(-280.0, 280.0),
            size=random.uniform(3.8, 6.2),
            color=random.choice(colors),
        )

    def _spawn_lightning(self) -> None:
        self.lightning_flash = 1.0
        sx = random.uniform(-52.0, 52.0)
        sy = -98.0
        pts = [(sx, sy)]
        cur_x, cur_y = sx, sy
        for _ in range(5):
            cur_x += random.uniform(-22.0, 22.0)
            cur_y += random.uniform(22.0, 34.0)
            pts.append((cur_x, cur_y))
        self.lightning_points = pts

    def step(
        self,
        dt: float,
        condition: str,
        scale: float = 1.0,  # noqa: ARG002
        hat_clearance: float = 0.0,
        is_night: bool = False,
    ) -> None:
        self.is_night = is_night
        if condition != self.condition:
            self._seed_condition(condition)
        if condition == "none":
            return

        self.time += dt

        if condition in ("rain", "thunder"):
            heavy = condition == "thunder"
            top_hit_y = -(44.0 + hat_clearance * 0.65)
            for i, d in enumerate(self.rain_drops):
                d.x += d.vx * dt
                d.y += d.vy * dt
                # Cute splash ripple when a raindrop taps Orbi's top crown!
                if d.foreground and abs(d.x) < 38.0 and (top_hit_y - 4.0) <= d.y <= (top_hit_y + 10.0):
                    if len(self.splashes) < 12:
                        self.splashes.append(RainSplash(x=d.x, y=top_hit_y, life=0.28, max_life=0.28, max_r=8.5))
                    self.rain_drops[i] = self._make_drop(heavy, random_y=False)
                elif d.y > 106.0 or d.x < -142.0:
                    self.rain_drops[i] = self._make_drop(heavy, random_y=False)

            alive_splashes: list[RainSplash] = []
            for sp in self.splashes:
                sp.life -= dt
                if sp.life > 0:
                    alive_splashes.append(sp)
            self.splashes = alive_splashes

            if heavy:
                if self.lightning_flash > 0.0:
                    self.lightning_flash = max(0.0, self.lightning_flash - dt * 3.2)
                self.lightning_cooldown -= dt
                if self.lightning_cooldown <= 0.0:
                    self._spawn_lightning()
                    self.lightning_cooldown = random.uniform(2.6, 5.8)

        elif condition == "snow":
            for i, f in enumerate(self.snow_flakes):
                f.y += f.vy * dt
                f.phase += dt * 1.65
                f.rot += f.rot_spd * dt
                if f.y > 112.0:
                    self.snow_flakes[i] = self._make_flake(random_y=False)

        elif condition == "wind":
            for i, st in enumerate(self.wind_streaks):
                st.x += st.vx * dt
                st.phase += dt * 5.2
                if st.x - st.length > 145.0:
                    self.wind_streaks[i] = self._make_streak(random_x=False)
            for i, lf in enumerate(self.wind_leaves):
                lf.x += lf.vx * dt
                lf.y += (lf.vy + math.sin(self.time * 4.5 + i) * 34.0) * dt
                lf.rot += lf.rot_spd * dt
                if lf.x > 142.0 or abs(lf.y) > 115.0:
                    self.wind_leaves[i] = self._make_leaf(random_x=False)

        elif condition == "sunny":
            for m in self.sun_motes:
                m.angle += m.speed * dt
                m.phase += dt * 2.2

    def trigger_preview_flash(self, hat_clearance: float = 0.0) -> None:  # noqa: ARG002
        """Forces an immediate lightning bolt for static preview renders."""
        if self.condition == "thunder":
            self._spawn_lightning()
            self.lightning_flash = 0.92


def weather_top_clearance(condition: str) -> float:
    """Extra vertical sky clearance (at scale=1.0) above Orbi+hat for the overhead sun."""
    return 32.0 if condition == "sunny" else 0.0


# =============================================================================
# 2-LAYER WEATHER QPAINTER RENDERERS (BACK + FRONT WITH SOFT RADIAL EDGE FADE)
# =============================================================================

def _edge_fade(lx: float, ly: float, max_r: float = 132.0) -> float:
    """Smooth radial vignette fade so weather particles never clip harshly at window borders."""
    d = math.hypot(lx * 0.92, ly * 1.02)
    if d >= max_r:
        return 0.0
    if d <= max_r * 0.62:
        return 1.0
    return max(0.0, (max_r - d) / (max_r * 0.38))


def _draw_fluffy_cloud(
    painter: QPainter,
    cx: float,
    cy: float,
    w: float,
    h: float,
    top_hex: str,
    bot_hex: str,
    alpha: int = 220,
) -> None:
    p = QPainterPath()
    p.setFillRule(Qt.FillRule.WindingFill)
    p.addRoundedRect(QRectF(cx - w * 0.5, cy - h * 0.12, w, h * 0.58), h * 0.29, h * 0.29)
    p.addEllipse(QPointF(cx - w * 0.24, cy - h * 0.14), w * 0.24, h * 0.38)
    p.addEllipse(QPointF(cx + w * 0.02, cy - h * 0.28), w * 0.28, h * 0.46)
    p.addEllipse(QPointF(cx + w * 0.26, cy - h * 0.10), w * 0.22, h * 0.34)
    p = p.simplified()

    grad = QLinearGradient(cx, cy - h * 0.72, cx, cy + h * 0.48)
    grad.setColorAt(0.0, _c(top_hex, alpha))
    grad.setColorAt(1.0, _c(bot_hex, alpha))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(grad))
    painter.drawPath(p)


def _draw_snowflake_crystal(painter: QPainter, x: float, y: float, r: float, rot: float, alpha: int) -> None:
    painter.save()
    painter.translate(x, y)
    painter.rotate(math.degrees(rot))
    pen = QPen(QColor(235, 248, 255, alpha), max(1.0, r * 0.26))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    for k in range(3):
        a = k * (math.pi / 3.0)
        dx = math.cos(a) * r
        dy = math.sin(a) * r
        painter.drawLine(QPointF(-dx, -dy), QPointF(dx, dy))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 255, 255, min(255, alpha + 30)))
    painter.drawEllipse(QPointF(0.0, 0.0), r * 0.24, r * 0.24)
    painter.restore()


def draw_weather_back(
    painter: QPainter,
    cx: float,
    cy: float,
    fx: WeatherFX,
    scale: float,
    hat_clearance: float = 0.0,
) -> None:
    """Layer 1: Ambient sky glow, sunbeams, storm/fluffy clouds, lightning, and rear particles."""
    cond = fx.condition
    if cond == "none":
        return

    s = scale
    painter.save()
    painter.translate(cx, cy)

    if cond == "sunny":
        pulse = 0.90 + 0.10 * math.sin(fx.time * 2.0)
        sky_y = -(74.0 + hat_clearance * 0.85) * s
        orb_x = 30.0 * s + math.sin(fx.time * 0.6) * 3.0 * s
        orb_y = sky_y - 4.0 * s + math.cos(fx.time * 0.8) * 2.5 * s

        if fx.is_night:
            # Clear night: luminous golden-silver crescent moon + soft moonlight beam + twinkling stars!
            beam = QPainterPath()
            beam.moveTo(orb_x - 10.0 * s, orb_y + 8.0 * s)
            beam.lineTo(orb_x + 11.0 * s, orb_y + 8.0 * s)
            beam.lineTo(42.0 * s, 26.0 * s)
            beam.lineTo(-44.0 * s, 26.0 * s)
            beam.closeSubpath()
            bgrad = QLinearGradient(orb_x, orb_y, -6.0 * s, 28.0 * s)
            bgrad.setColorAt(0.0, _c("#E0F2FE", int(48 * pulse)))
            bgrad.setColorAt(0.55, _c("#93C5FD", int(20 * pulse)))
            bgrad.setColorAt(1.0, _c("#3B82F6", 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(bgrad))
            painter.drawPath(beam)

            # Soft silvery lunar halo
            halo_r = 34.0 * s
            halo = QRadialGradient(QPointF(orb_x, orb_y), halo_r)
            halo.setColorAt(0.0, _c("#FEF9C3", int(150 * pulse)))
            halo.setColorAt(0.45, _c("#BAE6FD", int(62 * pulse)))
            halo.setColorAt(1.0, _c("#38BDF8", 0))
            painter.setBrush(QBrush(halo))
            painter.drawEllipse(QPointF(orb_x, orb_y), halo_r, halo_r)

            # Crisp sculpted crescent moon (outer circle minus offset inner circle)
            moon_r = 13.0 * s
            outer_c = QPainterPath()
            outer_c.addEllipse(QPointF(orb_x, orb_y), moon_r, moon_r)
            cut_c = QPainterPath()
            cut_c.addEllipse(QPointF(orb_x + 5.8 * s, orb_y - 3.6 * s), moon_r * 0.86, moon_r * 0.86)
            crescent = outer_c.subtracted(cut_c)

            mgrad = QRadialGradient(QPointF(orb_x - 5.0 * s, orb_y + 3.0 * s), moon_r * 1.65)
            mgrad.setColorAt(0.0, _c("#FFFDF0"))
            mgrad.setColorAt(0.55, _c("#FDE68A"))
            mgrad.setColorAt(1.0, _c("#F59E0B"))
            painter.setPen(QPen(_c("#FEF3C7", 170), 0.7 * s))
            painter.setBrush(QBrush(mgrad))
            painter.drawPath(crescent)

            # Twinkling 4-point little stars around the night sky above Orbi
            for idx, (sx_o, sy_o, sr) in enumerate(
                ((-22.0, -10.0, 4.2), (-6.0, -20.0, 3.2), (56.0, -14.0, 3.8), (-38.0, 4.0, 2.8), (12.0, -24.0, 2.6))
            ):
                tw = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(fx.time * 2.8 + idx * 1.4))
                sx_p = sx_o * s
                sy_p = sky_y + sy_o * s
                r_out = sr * (0.75 + 0.25 * tw) * s
                r_in = r_out * 0.28
                star = QPainterPath()
                star.moveTo(sx_p, sy_p - r_out)
                star.lineTo(sx_p + r_in, sy_p - r_in)
                star.lineTo(sx_p + r_out, sy_p)
                star.lineTo(sx_p + r_in, sy_p + r_in)
                star.lineTo(sx_p, sy_p + r_out)
                star.lineTo(sx_p - r_in, sy_p + r_in)
                star.lineTo(sx_p - r_out, sy_p)
                star.lineTo(sx_p - r_in, sy_p - r_in)
                star.closeSubpath()
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(_c("#FEF9C3", int(235 * tw)))
                painter.drawPath(star)
        else:
            # Daytime: cute glowing mini sun floating UP ABOVE Orbi's head (upper-right sky!)
            sun_x, sun_y = orb_x, orb_y

            # Soft golden sunbeam cone slanting warmly down from the sun onto Orbi
            beam = QPainterPath()
            beam.moveTo(sun_x - 10.0 * s, sun_y + 8.0 * s)
            beam.lineTo(sun_x + 12.0 * s, sun_y + 8.0 * s)
            beam.lineTo(44.0 * s, 28.0 * s)
            beam.lineTo(-48.0 * s, 28.0 * s)
            beam.closeSubpath()
            bgrad = QLinearGradient(sun_x, sun_y, -8.0 * s, 30.0 * s)
            bgrad.setColorAt(0.0, _c("#FEF08A", int(58 * pulse)))
            bgrad.setColorAt(0.55, _c("#FDE047", int(24 * pulse)))
            bgrad.setColorAt(1.0, _c("#F59E0B", 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(bgrad))
            painter.drawPath(beam)

            # Warm glowing halo around the overhead sun itself
            halo_r = 36.0 * s
            halo = QRadialGradient(QPointF(sun_x, sun_y), halo_r)
            halo.setColorAt(0.0, _c("#FEF9C3", int(195 * pulse)))
            halo.setColorAt(0.45, _c("#FBBF24", int(88 * pulse)))
            halo.setColorAt(1.0, _c("#F59E0B", 0))
            painter.setBrush(QBrush(halo))
            painter.drawEllipse(QPointF(sun_x, sun_y), halo_r, halo_r)

            # Short crisp rotating sun rays around the overhead sun orb
            num_rays = 8
            base_ang = fx.time * 0.45
            for i in range(num_rays):
                ang = base_ang + i * (math.tau / num_rays)
                r0 = 15.5 * s
                r1 = (22.5 + 2.2 * math.sin(fx.time * 2.6 + i)) * s
                rpen = QPen(_c("#FDE047", int(215 * pulse)), 2.2 * s)
                rpen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(rpen)
                painter.drawLine(
                    QPointF(sun_x + math.cos(ang) * r0, sun_y + math.sin(ang) * r0),
                    QPointF(sun_x + math.cos(ang) * r1, sun_y + math.sin(ang) * r1),
                )

            # Glowing golden sun core sphere
            sun_r = 12.2 * s
            sgrad = QRadialGradient(QPointF(sun_x - 3.5 * s, sun_y - 3.5 * s), sun_r * 1.45)
            sgrad.setColorAt(0.0, _c("#FFFBEB"))
            sgrad.setColorAt(0.45, _c("#FDE047"))
            sgrad.setColorAt(1.0, _c("#F59E0B"))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(sgrad))
            painter.drawEllipse(QPointF(sun_x, sun_y), sun_r, sun_r)

    elif cond == "cloudy":
        # Soft drifting 2.5D layered clouds floating calmly around Orbi
        d1 = math.sin(fx.time * 0.55) * 14.0 * s
        d2 = math.cos(fx.time * 0.42) * 16.0 * s
        cloud_y = -(54.0 + hat_clearance * 0.45) * s
        _draw_fluffy_cloud(painter, -38.0 * s + d1, cloud_y, 76.0 * s, 32.0 * s, "#F8FAFC", "#CBD5E1", alpha=165)
        _draw_fluffy_cloud(painter, 36.0 * s + d2, cloud_y + 16.0 * s, 68.0 * s, 28.0 * s, "#F1F5F9", "#94A3B8", alpha=145)
        _draw_fluffy_cloud(painter, -46.0 * s - d2 * 0.6, 36.0 * s, 60.0 * s, 24.0 * s, "#E2E8F0", "#94A3B8", alpha=110)

    elif cond in ("rain", "thunder"):
        heavy = cond == "thunder"
        # Cool stormy atmosphere glow + hovering rain cloud above Orbi
        cloud_y = -(72.0 + hat_clearance * 0.52) * s
        drift = math.sin(fx.time * 0.7) * 8.0 * s

        # Brief dramatic lightning sky flash & forked electric bolt behind Orbi
        if heavy and fx.lightning_flash > 0.04:
            fl = fx.lightning_flash
            fgrad = QRadialGradient(QPointF(0.0, -24.0 * s), 125.0 * s)
            fgrad.setColorAt(0.0, _c("#E0F2FE", int(155 * fl)))
            fgrad.setColorAt(0.5, _c("#38BDF8", int(75 * fl)))
            fgrad.setColorAt(1.0, _c("#0284C7", 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(fgrad))
            painter.drawEllipse(QPointF(0.0, -24.0 * s), 125.0 * s, 125.0 * s)

            if len(fx.lightning_points) >= 2:
                bolt = QPainterPath()
                bolt.moveTo(fx.lightning_points[0][0] * s, fx.lightning_points[0][1] * s)
                for bx, by in fx.lightning_points[1:]:
                    bolt.lineTo(bx * s, by * s)
                glow_pen = QPen(_c("#38BDF8", int(180 * fl)), 6.5 * s)
                glow_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                glow_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(glow_pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(bolt)
                core_pen = QPen(_c("#FEF9C3", int(250 * fl)), 2.2 * s)
                core_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                core_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(core_pen)
                painter.drawPath(bolt)

        # Hovering rain / thunder clouds
        top_c = "#64748B" if heavy else "#94A3B8"
        bot_c = "#1E293B" if heavy else "#475569"
        _draw_fluffy_cloud(painter, -26.0 * s + drift, cloud_y, 78.0 * s, 32.0 * s, top_c, bot_c, alpha=175)
        _draw_fluffy_cloud(painter, 28.0 * s - drift * 0.7, cloud_y + 6.0 * s, 72.0 * s, 28.0 * s, top_c, bot_c, alpha=160)

        # Background rain streaks
        for d in fx.rain_drops:
            if d.foreground:
                continue
            fade = _edge_fade(d.x, d.y)
            if fade <= 0.04:
                continue
            alpha = int(140 * d.alpha * fade)
            ang_dx = (d.vx / max(1.0, d.vy)) * d.length
            pen = QPen(_c("#7DD3FC", alpha), 1.15 * s)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawLine(
                QPointF(d.x * s, d.y * s),
                QPointF((d.x + ang_dx) * s, (d.y + d.length) * s),
            )

    elif cond == "snow":
        # Subtle frosted icy winter aura + background bokeh snowflakes
        icy = QRadialGradient(QPointF(0.0, 0.0), 115.0 * s)
        icy.setColorAt(0.0, _c("#BAE6FD", 45))
        icy.setColorAt(0.65, _c("#7DD3FC", 18))
        icy.setColorAt(1.0, _c("#38BDF8", 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(icy))
        painter.drawEllipse(QPointF(0.0, 0.0), 115.0 * s, 115.0 * s)

        for f in fx.snow_flakes:
            if f.foreground:
                continue
            lx = f.x + math.sin(f.phase) * f.sway_amp
            fade = _edge_fade(lx, f.y)
            if fade <= 0.04:
                continue
            alpha = int(170 * fade)
            if f.crystal:
                _draw_snowflake_crystal(painter, lx * s, f.y * s, f.size * s, f.rot, alpha)
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(235, 248, 255, alpha))
                painter.drawEllipse(QPointF(lx * s, f.y * s), f.size * 0.55 * s, f.size * 0.55 * s)

    elif cond == "wind":
        for st in fx.wind_streaks:
            if st.foreground:
                continue
            fade = _edge_fade(st.x, st.y, max_r=142.0)
            if fade <= 0.04:
                continue
            _draw_wind_ribbon(painter, st, s, fade * 0.72)

    elif cond == "fog":
        # Dreamy layered soft mist clouds with smooth Gaussian-like radial falloff
        for idx, (by, bw, bh, spd, alp) in enumerate(
            (
                (-38.0, 225.0, 68.0, 0.45, 76),
                (4.0, 250.0, 78.0, -0.38, 92),
                (42.0, 235.0, 70.0, 0.52, 84),
            )
        ):
            ox = math.sin(fx.time * spd + idx * 1.9) * 18.0 * s
            painter.save()
            painter.translate(ox, by * s)
            painter.scale(1.0, bh / bw)
            rad = bw * 0.52 * s
            mg = QRadialGradient(QPointF(0.0, 0.0), rad)
            mg.setColorAt(0.0, _c("#E2E8F0", alp))
            mg.setColorAt(0.35, _c("#CBD5E1", int(alp * 0.52)))
            mg.setColorAt(0.70, _c("#CBD5E1", int(alp * 0.14)))
            mg.setColorAt(1.0, _c("#CBD5E1", 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(mg))
            painter.drawEllipse(QPointF(0.0, 0.0), rad, rad)
            painter.restore()

    painter.restore()


def _draw_wind_ribbon(painter: QPainter, st: WindStreak, s: float, opacity: float) -> None:
    p = QPainterPath()
    x0 = (st.x - st.length) * s
    x1 = st.x * s
    y0 = st.y * s
    xm = (x0 + x1) * 0.5
    dy = math.sin(st.phase) * st.amp * s
    p.moveTo(x0, y0)
    p.cubicTo(x0 + (x1 - x0) * 0.33, y0 - dy, x0 + (x1 - x0) * 0.66, y0 + dy, x1, y0 - dy * 0.35)
    # Add graceful tiny spiral curl at leading tip
    p.quadTo(x1 + 5.0 * s, y0 - dy * 0.8 - 4.5 * s, xm + (x1 - xm) * 0.82, y0 - dy * 0.5 - 6.0 * s)

    grad = QLinearGradient(x0, y0, x1, y0)
    grad.setColorAt(0.0, _c("#BAE6FD", 0))
    grad.setColorAt(0.45, _c("#E0F2FE", min(255, int(235 * st.alpha * opacity))))
    grad.setColorAt(1.0, _c("#7DD3FC", 0))
    pen = QPen(QBrush(grad), 2.15 * s)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(p)


def draw_weather_front(
    painter: QPainter,
    cx: float,
    cy: float,
    fx: WeatherFX,
    scale: float,
    hat_clearance: float = 0.0,
) -> None:
    """Layer 2: Foreground gleaming raindrops, crown splashes, sparkling snowflakes, leaves & sunlit motes."""
    cond = fx.condition
    if cond == "none":
        return

    s = scale
    painter.save()
    painter.translate(cx, cy)

    if cond == "sunny":
        # Gentle sparkling sunlit motes (day) or soft silver starlight motes (night)
        sky_y = -(74.0 + hat_clearance * 0.85)
        c_core = "#E0F2FE" if fx.is_night else "#FEF9C3"
        c_mid = "#93C5FD" if fx.is_night else "#FBBF24"
        c_out = "#3B82F6" if fx.is_night else "#F59E0B"
        for m in fx.sun_motes:
            lx = math.cos(m.angle) * (m.dist * 0.72) + 12.0
            ly = sky_y * 0.45 + math.sin(m.angle) * (m.dist * 0.55)
            twinkle = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(m.phase))
            fade = _edge_fade(lx, ly, max_r=122.0)
            alpha = int(155 * twinkle * fade)
            if alpha <= 6:
                continue
            r = m.size * s
            g = QRadialGradient(QPointF(lx * s, ly * s), r * 2.0)
            g.setColorAt(0.0, _c(c_core, alpha))
            g.setColorAt(0.5, _c(c_mid, int(alpha * 0.42)))
            g.setColorAt(1.0, _c(c_out, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(g))
            painter.drawEllipse(QPointF(lx * s, ly * s), r * 2.0, r * 2.0)

    elif cond == "cloudy":
        # Subtle wispy foreground mist curling gently across the bottom edge
        ox = math.sin(fx.time * 0.6) * 14.0 * s
        _draw_fluffy_cloud(painter, 42.0 * s + ox, 44.0 * s, 52.0 * s, 20.0 * s, "#FFFFFF", "#CBD5E1", alpha=95)

    elif cond in ("rain", "thunder"):
        # Crisp glistening foreground raindrops
        for d in fx.rain_drops:
            if not d.foreground:
                continue
            fade = _edge_fade(d.x, d.y)
            if fade <= 0.04:
                continue
            alpha = min(255, int(245 * d.alpha * fade))
            ang_dx = (d.vx / max(1.0, d.vy)) * d.length
            grad = QLinearGradient(d.x * s, d.y * s, (d.x + ang_dx) * s, (d.y + d.length) * s)
            grad.setColorAt(0.0, _c("#7DD3FC", int(alpha * 0.12)))
            grad.setColorAt(1.0, _c("#E0F7FF", alpha))
            pen = QPen(QBrush(grad), 1.85 * s)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawLine(
                QPointF(d.x * s, d.y * s),
                QPointF((d.x + ang_dx) * s, (d.y + d.length) * s),
            )

        # Tiny luminous water splash arcs bouncing off Orbi's crown!
        for sp in fx.splashes:
            prog = 1.0 - (sp.life / sp.max_life)
            alpha = int(210 * (1.0 - prog))
            rx = (2.5 + sp.max_r * prog) * s
            ry = (1.4 + sp.max_r * 0.35 * prog) * s
            painter.setPen(QPen(_c("#E0F7FF", alpha), 1.2 * s))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawArc(
                QRectF(sp.x * s - rx, sp.y * s - ry, rx * 2.0, ry * 2.0),
                15 * 16,
                150 * 16,
            )

    elif cond == "snow":
        for f in fx.snow_flakes:
            if not f.foreground:
                continue
            lx = f.x + math.sin(f.phase) * f.sway_amp
            fade = _edge_fade(lx, f.y)
            if fade <= 0.04:
                continue
            alpha = int(235 * fade)
            if f.crystal:
                _draw_snowflake_crystal(painter, lx * s, f.y * s, f.size * s, f.rot, alpha)
            else:
                g = QRadialGradient(QPointF(lx * s, f.y * s), f.size * 1.15 * s)
                g.setColorAt(0.0, QColor(255, 255, 255, alpha))
                g.setColorAt(0.6, QColor(224, 242, 254, int(alpha * 0.6)))
                g.setColorAt(1.0, QColor(224, 242, 254, 0))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(g))
                painter.drawEllipse(QPointF(lx * s, f.y * s), f.size * 1.15 * s, f.size * 1.15 * s)

    elif cond == "wind":
        for st in fx.wind_streaks:
            if not st.foreground:
                continue
            fade = _edge_fade(st.x, st.y, max_r=142.0)
            if fade <= 0.04:
                continue
            _draw_wind_ribbon(painter, st, s, fade)

        # Tiny swirling leaves carried by the breeze
        for lf in fx.wind_leaves:
            fade = _edge_fade(lf.x, lf.y, max_r=136.0)
            if fade <= 0.05:
                continue
            painter.save()
            painter.translate(lf.x * s, lf.y * s)
            painter.rotate(lf.rot)
            lr = lf.size * s
            leaf = QPainterPath()
            leaf.moveTo(-lr, 0.0)
            leaf.quadTo(0.0, -lr * 0.72, lr, 0.0)
            leaf.quadTo(0.0, lr * 0.72, -lr, 0.0)
            leaf.closeSubpath()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_c(lf.color, int(225 * fade)))
            painter.drawPath(leaf)
            painter.restore()

    elif cond == "fog":
        # Subtle translucent foreground haze drifting slowly across the bottom
        ox = math.cos(fx.time * 0.42) * 22.0 * s
        fg = QRadialGradient(QPointF(ox, 34.0 * s), 98.0 * s)
        fg.setColorAt(0.0, _c("#F1F5F9", 68))
        fg.setColorAt(0.6, _c("#CBD5E1", 28))
        fg.setColorAt(1.0, _c("#CBD5E1", 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(fg))
        painter.drawEllipse(QPointF(ox, 34.0 * s), 98.0 * s, 32.0 * s)

    painter.restore()
