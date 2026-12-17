"""Dynamic topic array, curated bilingual knowledge bank, and async RSS news engine."""

from __future__ import annotations

import html
import json
import random
import re
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import deque
from dataclasses import dataclass
from pathlib import Path

BUILTIN_TOPICS = ("life", "knowledge", "tech_news", "world_news")
DEFAULT_TOPICS = ["life", "knowledge", "tech_news", "world_news", "AI"]


@dataclass
class ThoughtItem:
    text: str
    mood: str = "curious"
    url: str | None = None
    topic: str = ""


KNOWLEDGE_BANK: dict[str, list[str]] = {
    "zh": [
        "宇航员在国际空间站每天能看到 16 次日出和日落",
        "蜂蜜几乎不会变质，考古学家曾发现三千年前仍可食用的蜂蜜",
        "章鱼有三颗心脏、九个大脑，而且血液是蓝色的",
        "蔡格尼克效应：大脑对“未完成的事”记得比已完成的事更牢",
        "香蕉其实是一种浆果，而草莓在植物学上反而不算浆果",
        "土星的平均密度比水还小，如果有足够大的海洋它能浮起来",
        "每工作 20 分钟向 6 米外看 20 秒，能明显缓解眼部疲劳",
        "人类的大脑虽然只占体重约 2%，却消耗了全身约 20% 的能量",
        "海獭睡觉时会手牵手，防止被水流冲散",
        "金星上的一天（自转周期）比它的一年（公转周期）还要长",
        "番茄工作法最初是以发明者厨房里的番茄形机械计时器命名的",
        "蓝鲸的心脏大约有一辆小型汽车那么大，心跳声 3 公里外都能听到",
        "北极熊的皮肤其实是黑色的，透明空心毛发散射光线才显得白",
        "散步 10 分钟带来的创意提升，往往比坐在桌前硬想半小时更明显",
        "木星上的大红斑风暴已经持续刮了至少三百多年",
        "蝴蝶是用脚来品尝食物味道的",
        "声音在水里的传播速度大约是空气里的 4 倍",
        "多巴胺其实更偏向“期待奖励”时的动力，而不是得到奖励本身",
        "电脑里最早的“Bug”记录之一，真是一只卡进继电器里的飞蛾",
        "微小的正向反馈（比如喝水打卡）会显著提高大脑的持续专注力",
        "在零重力环境下，蜡烛火焰会变成一个安静的蓝色小球",
        "猫头鹰的眼球其实是管状的，不能转动，所以脖子能转 270 度",
    ],
    "en": [
        "Astronauts on the ISS witness 16 sunrises and sunsets every single day.",
        "Honey practically never spoils—3,000-year-old jars found in tombs were still edible.",
        "Octopuses have three hearts, nine brains, and blue copper-based blood.",
        "Zeigarnik effect: your brain remembers unfinished tasks much better than completed ones.",
        "Botanically, bananas are berries while strawberries are not.",
        "Saturn's average density is lower than water—it would float in a giant ocean.",
        "The 20-20-20 rule: every 20 minutes, look 20 feet away for 20 seconds to rest your eyes.",
        "Your brain is ~2% of your body weight yet uses around 20% of your energy.",
        "Sea otters hold hands while sleeping so they don't drift apart.",
        "A day on Venus (one rotation) is longer than a year on Venus (one orbit).",
        "A 10-minute walk often sparks more creative ideas than 30 minutes stuck at a desk.",
        "In zero gravity, a candle flame burns as a tiny, quiet blue sphere.",
        "One of the earliest logged computer 'bugs' was an actual moth stuck in a relay.",
        "Sound travels roughly four times faster through water than through air.",
        "Dopamine drives anticipation and momentum even more than the reward itself.",
        "Jupiter's Great Red Spot storm has been raging for over 300 years.",
        "Polar bears actually have black skin under transparent light-scattering fur.",
        "Butterflies taste with tiny sensors located on their feet.",
    ],
}


WRAP_TEMPLATES: dict[str, dict[str, dict[str, list[str]]]] = {
    "warm": {
        "zh": {
            "knowledge": [
                "分享一个小知识：{body}",
                "刚想到一个有趣的冷知识：{body}",
                "放松一下脑子：{body}",
            ],
            "news": [
                "你关注的「{topic}」有新动态：{body}",
                "刚刷到一条「{topic}」资讯：{body}",
            ],
            "custom_offline": [
                "你最近也在关注「{topic}」呀，开启联网后我可以帮你留意新鲜事",
                "记着你喜欢的「{topic}」呢，有灵感随时记下来吧",
            ],
        },
        "en": {
            "knowledge": [
                "Little fun fact for you: {body}",
                "Quick brain breather: {body}",
            ],
            "news": [
                "Fresh in [{topic}]: {body}",
                "Spotted in [{topic}]: {body}",
            ],
            "custom_offline": [
                "Keeping [{topic}] on my radar—turn on live news to fetch updates!",
            ],
        },
    },
    "witty": {
        "zh": {
            "knowledge": [
                "考考你，知道吗：{body}",
                "冷知识时间到，别说我没教你：{body}",
                "今日无用但有趣的知识 +1：{body}",
            ],
            "news": [
                "顺手帮你盯了眼「{topic}」圈：{body}",
                "「{topic}」最新情报送达：{body}",
            ],
            "custom_offline": [
                "本机记着你爱看「{topic}」，连上网我就能帮你当情报员了",
            ],
        },
        "en": {
            "knowledge": [
                "Pop quiz—did you know? {body}",
                "Today's oddly cool fact: {body}",
            ],
            "news": [
                "Kept an eye on [{topic}] for you: {body}",
                "Incoming from [{topic}]: {body}",
            ],
            "custom_offline": [
                "Noted [{topic}] on my watch list—enable live news for fresh headlines.",
            ],
        },
    },
    "energetic": {
        "zh": {
            "knowledge": [
                "哇！超酷的冷知识加载完毕：{body}",
                "叮咚！今日脑洞能量：{body}",
            ],
            "news": [
                "哇！「{topic}」有新鲜事啦：{body}",
                "速报！「{topic}」最新动态：{body}",
            ],
            "custom_offline": [
                "耶！「{topic}」已加入我的兴趣雷达！开启联网就能追热点啦！",
            ],
        },
        "en": {
            "knowledge": [
                "Ooh!! Super cool fact: {body}",
                "Brain spark incoming! {body}",
            ],
            "news": [
                "Ooh! Fresh [{topic}] news: {body}",
                "Breaking from [{topic}]: {body}",
            ],
            "custom_offline": [
                "Yay! [{topic}] is on my radar—turn on live news for updates!",
            ],
        },
    },
}


def topic_display_name(topic: str, lang: str) -> str:
    if topic == "life":
        return "生活" if lang == "zh" else "Life"
    if topic == "knowledge":
        return "冷知识" if lang == "zh" else "Fun Facts"
    if topic == "tech_news":
        return "科技新闻" if lang == "zh" else "Tech News"
    if topic == "world_news":
        return "综合新闻" if lang == "zh" else "News"
    if topic.startswith("http://") or topic.startswith("https://"):
        host = urllib.parse.urlparse(topic).netloc.replace("www.", "")
        return host[:18] or "RSS"
    return topic


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def _clean_headline(raw: str, max_len: int) -> str:
    txt = html.unescape(raw or "")
    txt = re.sub(r"<[^>]+>", "", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    # Strip overly long trailing publisher tag like " - Some Long News Outlet"
    for sep in (" - ", " | ", " — "):
        if sep in txt:
            left, right = txt.rsplit(sep, 1)
            if len(left) >= 12 and len(right) <= 24:
                txt = left.strip()
                break
    if len(txt) > max_len:
        txt = txt[: max_len - 1].rstrip() + "…"
    return txt


def _build_rss_urls(topic: str, lang: str) -> list[str]:
    """Builds prioritized verified free public RSS URLs for built-in and custom topics."""
    if topic.startswith("http://") or topic.startswith("https://"):
        return [topic]

    use_zh = _has_cjk(topic) or (topic in ("tech_news", "world_news") and lang == "zh")
    if topic == "tech_news":
        if use_zh:
            return [
                "https://www.ithome.com/rss/",
                "https://sspai.com/feed",
                "https://36kr.com/feed",
                "https://www.ruanyifeng.com/blog/atom.xml",
            ]
        return [
            "https://hnrss.org/frontpage",
            "https://www.ithome.com/rss/",
        ]

    if topic == "world_news":
        if use_zh:
            return [
                "https://www.chinanews.com.cn/rss/scroll-news.xml",
                "https://www.ithome.com/rss/",
            ]
        return [
            "https://hnrss.org/frontpage",
            "https://www.chinanews.com.cn/rss/scroll-news.xml",
        ]

    # Arbitrary custom keyword: pull broad live pools so keyword filtering finds fresh matches reliably
    q = urllib.parse.quote(topic)
    if use_zh:
        return [
            "https://www.ithome.com/rss/",
            "https://www.chinanews.com.cn/rss/scroll-news.xml",
            "https://www.chinanews.com.cn/rss/finance.xml",
            "https://36kr.com/feed",
            "https://www.ifanr.com/feed",
            "https://sspai.com/feed",
        ]
    return [
        f"https://hnrss.org/newest?q={q}",
        "https://hnrss.org/frontpage",
        "https://www.ithome.com/rss/",
    ]


def _sanitize_xml(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="replace")
    # Strip illegal XML 1.0 control characters and escape stray ampersands common in Chinese RSS feeds
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    text = re.sub(r"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)", "&amp;", text)
    return text.encode("utf-8")


def _strip_cdata(text: str) -> str:
    txt = (text or "").strip()
    if txt.startswith("<![CDATA[") and txt.endswith("]]>"):
        txt = txt[9:-3]
    return html.unescape(txt).strip()


def _extract_entries_fallback(xml_text: str) -> list[tuple[str, str, str]]:
    """Resilient regex extractor used only when a feed has malformed XML tags (e.g. 36kr)."""
    entries: list[tuple[str, str, str]] = []
    blocks = re.findall(r"<(?:item|entry)\b[^>]*>(.*?)</(?:item|entry)>", xml_text, flags=re.DOTALL | re.IGNORECASE)
    for block in blocks:
        m_title = re.search(r"<title\b[^>]*>(.*?)</title>", block, flags=re.DOTALL | re.IGNORECASE)
        m_desc = re.search(r"<(?:description|summary)\b[^>]*>(.*?)</(?:description|summary)>", block, flags=re.DOTALL | re.IGNORECASE)
        m_link = re.search(r"<link\b[^>]*>(.*?)</link>", block, flags=re.DOTALL | re.IGNORECASE)
        link = _strip_cdata(m_link.group(1)) if m_link else ""
        if not link:
            m_href = re.search(r'<link\b[^>]*href=["\']([^"\']+)["\']', block, flags=re.IGNORECASE)
            link = (m_href.group(1).strip() if m_href else "")
        title = _strip_cdata(m_title.group(1)) if m_title else ""
        desc = _strip_cdata(m_desc.group(1)) if m_desc else ""
        if title:
            entries.append((title, desc, link))
    return entries


def _keyword_match_score(kw_lower: str, title: str, desc: str) -> int:
    """Scores relevance of an RSS entry to a custom keyword (supports exact & Chinese compound phrases)."""
    title_l = title.lower()
    desc_l = desc[:320].lower()
    haystack = f"{title_l} {desc_l}"

    # 1. Explicit multi-token split (space / comma / slash)
    tokens = [tok for tok in re.split(r"[\s,/、]+", kw_lower) if tok]
    if not tokens:
        return 1

    score = 0
    for tok in tokens:
        if tok in title_l:
            score += 12
        elif tok in desc_l:
            score += 7
    if score > 0:
        return score

    # 2. Compound CJK phrase fallback (e.g. "新能源汽车" -> match meaningful 2-3 char segments like "新能源", "汽车")
    cjk_runs = re.findall(r"[\u4e00-\u9fff]{4,}", kw_lower)
    if not cjk_runs:
        return 0

    sub_terms: set[str] = set()
    for run in cjk_runs:
        n = len(run)
        # Prioritize head/tail 2-char and 3-char semantic parts (e.g. 新能源 + 汽车, 人工 + 智能)
        sub_terms.add(run[:2])
        sub_terms.add(run[-2:])
        if n >= 5:
            sub_terms.add(run[:3])
            sub_terms.add(run[-3:])
        if n >= 6:
            mid = n // 2
            sub_terms.add(run[mid - 1 : mid + 1])

    hit_terms = 0
    for sub in sub_terms:
        if sub in title_l:
            score += 4
            hit_terms += 1
        elif sub in haystack:
            score += 2
            hit_terms += 1
    return score if hit_terms >= 1 else 0


def _fetch_rss_items(
    urls: list[str],
    keyword: str | None = None,
    max_items: int = 12,
    timeout: float = 4.2,
) -> list[dict[str, str]]:
    kw_lower = (keyword or "").strip().lower()
    scored: list[tuple[int, dict[str, str]]] = []
    seen_titles: set[str] = set()

    for url in urls:
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) OrbitCompanion/1.0"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read(655360)
            sanitized = _sanitize_xml(raw)
            entries: list[tuple[str, str, str]] = []
            try:
                root = ET.fromstring(sanitized)
                nodes = root.findall(".//item")
                if not nodes:
                    nodes = root.findall(".//{http://www.w3.org/2005/Atom}entry")
                for node in nodes:
                    title = (
                        node.findtext("title")
                        or node.findtext("{http://www.w3.org/2005/Atom}title")
                        or ""
                    ).strip()
                    desc = (
                        node.findtext("description")
                        or node.findtext("{http://www.w3.org/2005/Atom}summary")
                        or ""
                    ).strip()
                    link = (
                        node.findtext("link")
                        or node.findtext("{http://www.w3.org/2005/Atom}link")
                        or ""
                    ).strip()
                    if not link:
                        link_el = node.find("{http://www.w3.org/2005/Atom}link")
                        if link_el is not None:
                            link = str(link_el.attrib.get("href") or "").strip()
                    if title:
                        entries.append((title, desc, link))
            except ET.ParseError:
                entries = _extract_entries_fallback(sanitized.decode("utf-8", errors="replace"))

            for title, desc, link in entries:
                if not title or title in seen_titles:
                    continue

                rel = 1
                if kw_lower:
                    rel = _keyword_match_score(kw_lower, title, desc)
                    if rel <= 0:
                        continue

                seen_titles.add(title)
                scored.append((rel, {"title": title, "url": link}))
                if not kw_lower and len(scored) >= max_items:
                    return [item for _, item in scored[:max_items]]

            # For built-in aggregate feeds without keyword filter, one healthy feed is enough per topic
            if not kw_lower and len(scored) >= 6:
                return [item for _, item in scored[:max_items]]
            # Stop early if we already gathered plenty of strong exact matches
            if kw_lower and sum(1 for s_val, _ in scored if s_val >= 7) >= max_items:
                break
        except Exception:
            continue

    if kw_lower and scored:
        scored.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in scored[:max_items]]


class TopicEngine:
    """Manages user's custom topic array, offline knowledge, and async cached RSS feeds."""

    CACHE_TTL_SEC = 35 * 60.0  # Refresh live RSS topics every 35 minutes

    def __init__(self, data_dir: Path | None = None) -> None:
        self.topics: list[str] = list(DEFAULT_TOPICS)
        # Privacy-first default for fresh public installs; users can opt in via Control Center
        self.online_news_enabled: bool = False

        self._cache_path = (data_dir / "topic_cache.json") if data_dir else None
        self._lock = threading.Lock()
        self._feed_cache: dict[str, dict] = {}
        self._fetching: set[str] = set()
        self._recent_bodies: deque[str] = deque(maxlen=24)
        # Randomize starting topic offset on launch so spontaneous chatter doesn't always begin on 'life'
        self._topic_cursor: int = random.randint(0, 999)

        self._load_cache()

    @staticmethod
    def _cache_key(topic: str, lang: str) -> str:
        return f"{topic}::{lang}" if topic in ("tech_news", "world_news") else topic

    def _load_cache(self) -> None:
        if not self._cache_path or not self._cache_path.exists():
            return
        try:
            data = json.loads(self._cache_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                with self._lock:
                    self._feed_cache = data
        except Exception:
            pass

    def _save_cache(self) -> None:
        if not self._cache_path:
            return
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            with self._lock:
                snapshot = dict(self._feed_cache)
            self._cache_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def set_topics(self, topics: list[str]) -> None:
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in topics:
            t = str(raw).strip()
            if not t:
                continue
            key = t.lower()
            if key not in seen:
                seen.add(key)
                cleaned.append(t)
        self.topics = cleaned if cleaned else ["life"]

    def add_topic(self, raw: str, lang: str = "zh") -> str | None:
        t = str(raw).strip()
        if not t:
            return None
        is_url = t.startswith("http://") or t.startswith("https://")
        if not is_url and len(t) > 24:
            return None
        alias_map = {
            "生活": "life",
            "life": "life",
            "冷知识": "knowledge",
            "知识": "knowledge",
            "fun facts": "knowledge",
            "knowledge": "knowledge",
            "科技新闻": "tech_news",
            "科技": "tech_news",
            "tech news": "tech_news",
            "tech_news": "tech_news",
            "综合新闻": "world_news",
            "新闻": "world_news",
            "news": "world_news",
            "world_news": "world_news",
        }
        canonical = alias_map.get(t.lower(), t)
        if any(existing.lower() == canonical.lower() for existing in self.topics):
            return None
        if len(self.topics) >= 14:
            return None
        self.topics.append(canonical)
        if canonical not in ("life", "knowledge"):
            self.refresh_topic_async(canonical, lang)
        return canonical

    def remove_topic(self, topic: str) -> bool:
        before = len(self.topics)
        self.topics = [t for t in self.topics if t != topic]
        return len(self.topics) < before

    def refresh_due_async(self, lang: str) -> None:
        if not self.online_news_enabled:
            return
        now = time.time()
        for topic in list(self.topics):
            if topic in ("life", "knowledge"):
                continue
            cache_key = self._cache_key(topic, lang)
            with self._lock:
                entry = self._feed_cache.get(cache_key)
                is_stale = (not entry) or (now - float(entry.get("fetched_at", 0.0)) > self.CACHE_TTL_SEC)
            if is_stale:
                self.refresh_topic_async(topic, lang)

    def refresh_topic_async(self, topic: str, lang: str) -> None:
        if not self.online_news_enabled or topic in ("life", "knowledge"):
            return
        cache_key = self._cache_key(topic, lang)
        with self._lock:
            if cache_key in self._fetching:
                return
            self._fetching.add(cache_key)

        def _worker() -> None:
            try:
                urls = _build_rss_urls(topic, lang)
                kw_filter = None if topic in ("tech_news", "world_news") or topic.startswith(("http://", "https://")) else topic
                items = _fetch_rss_items(urls, keyword=kw_filter, max_items=12)
                with self._lock:
                    if items:
                        self._feed_cache[cache_key] = {
                            "fetched_at": time.time(),
                            "items": items,
                        }
                    else:
                        # Record attempt time (shorter retry backoff: 8 min)
                        existing = self._feed_cache.get(cache_key) or {}
                        self._feed_cache[cache_key] = {
                            "fetched_at": time.time() - (self.CACHE_TTL_SEC - 480.0),
                            "items": existing.get("items") or [],
                        }
                self._save_cache()
            finally:
                with self._lock:
                    self._fetching.discard(cache_key)

        threading.Thread(target=_worker, daemon=True).start()

    def _wrap(self, personality: str, lang: str, kind: str, **kwargs: str) -> str:
        p_map = WRAP_TEMPLATES.get(personality, WRAP_TEMPLATES["warm"])
        l_map = p_map.get(lang, p_map["en"])
        pool = l_map.get(kind) or ["{body}"]
        return random.choice(pool).format(**kwargs)

    def pick_thought(self, personality: str, lang: str, life_fallback) -> ThoughtItem:
        """Selects a diverse thought from the user's active topics array."""
        if not self.topics:
            mood, line = life_fallback()
            return ThoughtItem(text=line, mood=mood, topic="life")

        # Keep live feeds fresh in background
        self.refresh_due_async(lang)

        # Rotate fairly with mild randomness so all user topics get airtime
        idx = self._topic_cursor % len(self.topics)
        self._topic_cursor += 1
        ordered = self.topics[idx:] + self.topics[:idx]

        # Try chosen topic first, falling back smoothly if an online feed hasn't loaded yet
        for topic in ordered:
            item = self._produce_for_topic(topic, personality, lang, life_fallback)
            if item is not None:
                return item

        mood, line = life_fallback()
        return ThoughtItem(text=line, mood=mood, topic="life")

    def _produce_for_topic(self, topic: str, personality: str, lang: str, life_fallback) -> ThoughtItem | None:
        if topic == "life":
            mood, line = life_fallback()
            return ThoughtItem(text=line, mood=mood, topic="life")

        if topic == "knowledge":
            bank = KNOWLEDGE_BANK.get(lang, KNOWLEDGE_BANK["en"])
            candidates = [f for f in bank if f not in self._recent_bodies]
            fact = random.choice(candidates if candidates else bank)
            self._recent_bodies.append(fact)
            text = self._wrap(personality, lang, "knowledge", body=fact)
            mood = "curious" if personality != "energetic" else "starry"
            return ThoughtItem(text=text, mood=mood, topic="knowledge")

        # Live news / custom keyword topic
        disp = topic_display_name(topic, lang)
        if not self.online_news_enabled:
            if topic in ("tech_news", "world_news"):
                return None
            text = self._wrap(personality, lang, "custom_offline", topic=disp)
            return ThoughtItem(text=text, mood="curious", topic=topic)

        cache_key = self._cache_key(topic, lang)
        with self._lock:
            entry = self._feed_cache.get(cache_key)
            items = list(entry.get("items") or []) if entry else []

        if not items:
            self.refresh_topic_async(topic, lang)
            if topic not in ("tech_news", "world_news") and not topic.startswith(("http://", "https://")):
                # Graceful in-character reflection while feed loads or if niche topic has no recent headline
                text = self._wrap(personality, lang, "custom_offline", topic=disp)
                return ThoughtItem(text=text, mood="curious", topic=topic)
            return None

        max_len = 36 if (_has_cjk(items[0]["title"]) or lang == "zh") else 68
        fresh = [it for it in items if it["title"] not in self._recent_bodies]
        chosen = random.choice(fresh if fresh else items)
        self._recent_bodies.append(chosen["title"])

        headline = _clean_headline(chosen["title"], max_len=max_len)
        text = self._wrap(personality, lang, "news", topic=disp, body=headline)
        mood = "curious" if personality == "warm" else ("cool" if personality == "witty" else "starry")
        return ThoughtItem(text=text, mood=mood, url=chosen.get("url") or None, topic=topic)
