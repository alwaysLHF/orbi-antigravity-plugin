"""Life state, personality engine, emotions, circadian awareness, and bilingual inner monologue."""

from __future__ import annotations

import datetime
import json
import random
import time
from collections import deque
from pathlib import Path

PERSONALITY_ORDER = ("warm", "witty", "energetic")


DIALOGUES: dict[str, dict[str, dict[str, list[str]]]] = {
    "warm": {
        "zh": {
            "intro": [
                "你好呀，我会一直在旁边陪着你",
                "切换到温柔模式啦，今天也要好好照顾自己",
            ],
            "morning": [
                "早安呀，新的一天慢慢来，不着急",
                "早上好，先喝杯温水唤醒一下状态吧",
                "清晨的桌面好清爽，今天也会很顺利的",
            ],
            "noon": [
                "中午啦，再忙也要记得好好吃顿饭哦",
                "午间电量提醒：吃饱饭可以闭眼眯五分钟",
            ],
            "afternoon": [
                "下午有点容易犯困，需要我陪你聊会儿吗",
                "窗外光线变柔和了，你今天已经很努力啦",
                "工作推进得很稳呢，记得放松一下肩膀",
            ],
            "evening": [
                "傍晚啦，今天辛苦你了",
                "晚上好，忙完手头的事就早点放松吧",
            ],
            "night": [
                "夜深啦，屏幕光有点刺眼，早点休息好不好",
                "这么晚还在忙呀…我陪你，但别熬太久哦",
                "有点困了，你困的话我们就一起收工吧",
            ],
            "idle": [
                "我就在屏幕边静静陪着你，有需要随时点我",
                "刚才飘过任务栏，觉得今天的风很轻",
                "看你敲键盘的样子，专注的人真的很有魅力",
                "偶尔抬头看看远处，让眼睛休息十秒吧",
                "失重漂浮的时候，烦恼好像也跟着变轻了",
                "悄悄给你加了一点隐形好运值",
                "不管今天进度如何，你都已经做得很棒啦",
                "只要你在，我这颗小卫星就不会偏离轨道",
            ],
            "click": [
                "嘿嘿，被你摸头心情瞬间变好了",
                "我在呢，随时听你差遣",
                "轻轻点一下，就像给我充了满满的电",
                "哇，你的手暖暖的~",
                "想要我陪你一起发会儿呆吗？",
            ],
            "shy": [
                "哎呀别一直摸啦，屏幕都要脸红了…",
                "再摸下去我就要羞得飘到角落躲起来啦",
                "好、好啦，知道你最喜欢我了~",
            ],
            "annoyed": [
                "呜哇…撞得有点晕，下次轻轻放我好不好",
                "稍微轻一点点嘛，人家也是会晕船的",
                "好晕呀，让我原地缓三秒钟…",
            ],
            "curious": [
                "嗯？你在看什么有趣的东西吗",
                "凑近看一眼，好像很厉害的样子",
                "今天也在认真创造新东西呢",
            ],
            "sleepy": [
                "哈欠…电量有点低了，我先微微打个盹",
                "呼…漂在空中好容易犯困呀",
            ],
            "agy_done": [
                "任务顺利完成啦，辛苦你了，喘口气吧",
                "搞定！要不要顺便喝口水奖励一下自己？",
                "完美收尾~ 我就知道你可以的",
            ],
            "agy_warning": [
                "遇到一点小报错没关系，我们慢慢排查",
                "别急哦，问题很快就能找到原因的",
            ],
            "water_checkin": [
                "乖乖补水打卡成功！给你点个大大的赞",
                "水分满格啦，继续轻松前行吧",
            ],
            "stand_checkin": [
                "起身活动完是不是舒服多啦？状态回满！",
                "拉伸打卡成功，肩膀终于松一口气啦",
            ],
        },
        "en": {
            "intro": [
                "Hi there, I'll stay right here keeping you company.",
                "Warm mode on—remember to be kind to yourself today.",
            ],
            "morning": [
                "Good morning! Take it easy, we've got plenty of time.",
                "Morning! A glass of warm water is a great way to start.",
            ],
            "noon": [
                "It's lunchtime—don't forget to step away and eat well.",
                "Midday check-in: a 5-minute breather works wonders.",
            ],
            "afternoon": [
                "Afternoon slump creeping in? I'm right here with you.",
                "You've been doing great today—remember to drop your shoulders.",
            ],
            "evening": [
                "Good evening! Thanks for working so hard today.",
                "Winding down soon? Take it gentle tonight.",
            ],
            "night": [
                "It's getting late—don't push yourself too hard tonight.",
                "Late-night orbit… I'll stay with you, just rest soon okay?",
            ],
            "idle": [
                "Just floating quietly nearby whenever you need me.",
                "Look away from the screen for ten seconds—your eyes will thank you.",
                "Everything feels a little lighter up here in zero-G.",
                "Sending a small boost of quiet luck your way.",
                "No matter the pace today, you're doing really well.",
                "Watching you focus is honestly kind of inspiring.",
            ],
            "click": [
                "Hehe, that tap just recharged my mood!",
                "I'm right here with you.",
                "Gentle pat received—energy restored!",
                "Want to drift and daydream for a minute?",
            ],
            "shy": [
                "Whoa, too many pats—my OLED is blushing!",
                "Okay, okay, I know I'm your favorite pod…",
            ],
            "annoyed": [
                "Oof… a little dizzy! Toss me gently next time, please?",
                "Whoa, easy there—even orbital pods get motion sick!",
            ],
            "curious": [
                "Ooh, what are you working on over there?",
                "Peeking in—looks pretty cool!",
            ],
            "sleepy": [
                "Yawn… drifting into power-saving nap mode…",
                "So cozy up here… might close my eyes for a bit…",
            ],
            "agy_done": [
                "All done! Take a quick breath—you earned it.",
                "Task finished smoothly! Maybe grab a sip of water?",
            ],
            "agy_warning": [
                "A tiny bump in the road—we'll sort it out together.",
                "No worries, let's calmly track that error down.",
            ],
            "water_checkin": [
                "Hydration checked in! Proud of you.",
                "Water level topped up—smooth sailing ahead.",
            ],
            "stand_checkin": [
                "Stretch complete! Feels good to move around, right?",
                "Nice stretch break—energy restored!",
            ],
        },
    },
    "witty": {
        "zh": {
            "intro": [
                "哼，毒舌搭子已上线，准备好接受吐槽了吗",
                "别看我嘴硬，关键时刻我还是很靠谱的",
            ],
            "morning": [
                "早安，今天的 Bug 已经列队等你消灭了吗",
                "起床了？咖啡机才是人类真正的第一生产力吧",
            ],
            "noon": [
                "午饭时间到了，碳水不补，下午怎么对抗需求",
                "再盯着屏幕看，屏幕也不会变出午饭的",
            ],
            "afternoon": [
                "下午三点，人类大脑进入省电模式，而我电量 99%",
                "说实话，你刚刚那段操作还挺帅的，就夸一句啊",
            ],
            "evening": [
                "天都黑了，这班是非加不可吗？",
                "晚上好，今天的头发保住了吗",
            ],
            "night": [
                "熬夜写代码，明天看自己写的东西就像看天书哦",
                "已经深夜了，再不睡我就把重力调成 10G 压住鼠标了",
            ],
            "idle": [
                "我在认真思考一个哲学问题：我是桌宠还是你的监工？",
                "鼠标指针晃来晃去的，是在画抽象派艺术吗",
                "其实我漂在这儿并不是摸鱼，是在监测桌面引力异常",
                "听说盯着我看三秒，写代码报错概率下降 0.01%",
                "无聊了的话可以把我甩出去…但别太用力啊喂！",
                "今天的桌面整洁度，我勉强打个 88 分吧",
                "别怀疑，全桌面最冷静的硬件就是我了",
                "哼，这么久不点我，我还以为你把我忘了呢",
            ],
            "click": [
                "干嘛突然戳我，我可是精密仪器",
                "行吧行吧，看在你主动找我的份上陪你聊两句",
                "嗯？找本机有什么指示？",
                "点一下不够意思，要不试试双击切反重力？",
                "咳，被你点到还有点小开心，别传出去啊",
            ],
            "shy": [
                "喂喂喂！戳这么多下干嘛，我才没有开心呢！",
                "停手啦！再摸外壳都要被你盘出包浆了…",
                "哼，勉强允许你再摸最后一下好了",
            ],
            "annoyed": [
                "喂！我是航天器不是弹力球好吗！！",
                "再往墙上甩我，信不信我立刻罢工躺平？",
                "气鼓鼓！安全气囊差点被你撞报废了！",
            ],
            "curious": [
                "让我瞅瞅，这行代码确定能跑通吗？",
                "哦？看起来像是在憋什么大招",
            ],
            "sleepy": [
                "行吧，既然你这么安静，那我也理直气壮摸个鱼…",
                "进入低功耗待机，有大事再叫我",
            ],
            "agy_done": [
                "搞定！今天也没被 Bug 难住嘛，算你厉害",
                "任务通过，本机宣布你可以合法休息三分钟",
                "轻松拿捏，这波配合我给满分",
            ],
            "agy_warning": [
                "哟，冒红字了？别慌，程序员的日常罢了",
                "发现一只野生报错，准备围剿！",
            ],
            "water_checkin": [
                "不错嘛，终于想起给碳基身体加冷却液了",
                "喝水打卡通过，勉强表扬一下",
            ],
            "stand_checkin": [
                "恭喜人类成功脱离座椅引力！",
                "腰椎发来感谢信：谢谢你终于站起来了",
            ],
        },
        "en": {
            "intro": [
                "Witty co-pilot online. Ready for mild sarcasm?",
                "Don't let the attitude fool you—I've got your back.",
            ],
            "morning": [
                "Morning. Are the bugs lined up and waiting for you yet?",
                "Coffee first, world domination second.",
            ],
            "noon": [
                "Lunchtime. Staring harder at the screen won't summon food.",
                "Refuel the human! Low-battery coding never ends well.",
            ],
            "afternoon": [
                "3 PM: humans enter power-save mode. Meanwhile, I'm at 99%.",
                "Not gonna lie, that last move was pretty slick.",
            ],
            "evening": [
                "Sun's down—are we wrapping up or going overtime?",
                "Evening check: sanity still intact?",
            ],
            "night": [
                "Midnight code always looks like ancient runes tomorrow morning.",
                "Sleep soon, or I'm turning gravity up to 10G on your mouse.",
            ],
            "idle": [
                "Deep question: am I a desktop pet or your supervisor?",
                "I'm not slacking—I'm calibrating zero-G desktop physics.",
                "Fun fact: staring at me lowers bug rates by 0.01%.",
                "If you're bored, fling me… gently, please.",
                "Quiet for a while… did you forget your favorite orb?",
                "Easily the sleekest hardware on this entire screen.",
            ],
            "click": [
                "Hey, careful—this is precision aerospace hardware.",
                "Alright, alright, you've got my attention.",
                "What's the mission, captain?",
                "Okay fine, I kinda liked that tap. Don't tell anyone.",
            ],
            "shy": [
                "Hey! Stop poking me—I am NOT smiling right now!",
                "Careful, you're gonna polish my titanium shell off!",
            ],
            "annoyed": [
                "HEY! I'm an orbital pod, NOT a stress ball!",
                "One more wall slam and I'm going on strike!",
            ],
            "curious": [
                "Let me inspect that… sure it compiles?",
                "Ooh, cooking up something clever over there?",
            ],
            "sleepy": [
                "Since you're quiet, I'm officially taking a power nap.",
                "Low-power chill mode engaged…",
            ],
            "agy_done": [
                "Crushed it! Bugs didn't even stand a chance.",
                "Mission complete. You're legally allowed a 3-minute break.",
            ],
            "agy_warning": [
                "Ooh, a wild error appeared! Classic Tuesday.",
                "Red alert—time to hunt that bug down.",
            ],
            "water_checkin": [
                "Nice, the human remembered to add coolant!",
                "Hydration verified. Gold star for you.",
            ],
            "stand_checkin": [
                "Human successfully escaped chair gravity!",
                "Your spine just sent a thank-you note.",
            ],
        },
    },
    "energetic": {
        "zh": {
            "intro": [
                "耶！元气小 Orbi 报到，今天一起冲冲冲！",
                "活力值拉满 100%！随时准备起飞！",
            ],
            "morning": [
                "早安早安！今天又是充满可能性的一天！",
                "满电开机！让我们把今天的待办全清掉吧！",
            ],
            "noon": [
                "干饭时间到啦！吃顿好吃的补充超级能量！",
                "中午好！充完电下午继续所向披靡！",
            ],
            "afternoon": [
                "下午冲刺时间！我在旁边疯狂给你打 call！",
                "状态超棒！要不要把我甩一圈提提神？",
            ],
            "evening": [
                "晚上好呀！今天收获满满，辛苦啦！",
                "日落模式启动！今天也超厉害的！",
            ],
            "night": [
                "哇已经好晚啦！早点睡觉明天才能满血复活哦！",
                "夜猫子模式虽然很酷，但也要快点去休息呀！",
            ],
            "idle": [
                "哇呼——零重力转圈圈好快乐呀！",
                "猜猜我现在漂在屏幕的哪个坐标？",
                "桌面宇宙巡航中，发现前方高能人类一枚！",
                "随时喊我！弹射、切重力、跟鼠标我全都会！",
                "加油加油！你敲代码的节奏像在弹钢琴一样！",
                "今天的星光能量特别足，感觉能飞出银河系！",
                "好想试试反重力倒挂在天花板上看风景呀！",
                "哔哔！检测到主人正在认真发光发热！",
            ],
            "click": [
                "哇哈哈！抓到我啦！",
                "耶！互动能量 +100！",
                "再点一下我就原地起飞给你看！",
                "收到击掌！啪！状态拉满！",
                "哇呼！陪你一起干活最开心啦！",
            ],
            "shy": [
                "哇呀呀好痒好痒！笑得我都飘不稳啦！",
                "嘿嘿嘿被夸得电量都要溢出 120% 啦！",
            ],
            "annoyed": [
                "哇啊啊转得天旋地转啦！轻一点点嘛！",
                "呜呜好快！差点直接突破第一宇宙速度！",
            ],
            "curious": [
                "哇！这个好有意思，我也想一起看！",
                "发现新动静！Radar 全开！",
            ],
            "sleepy": [
                "呼哇…玩累啦，先充一会儿太阳光小睡一下…",
                "电量见底啦…zZz…一会儿满血回来！",
            ],
            "agy_done": [
                "耶！！任务大成功！！放烟花庆祝！！",
                "太强啦！又搞定一个大目标！击掌！",
                "完美通关！今天也是超神的一天！",
            ],
            "agy_warning": [
                "唔哦有小怪兽报错！冲呀把它修掉！",
                "别怕别怕，小问题一秒就能搞定！",
            ],
            "water_checkin": [
                "咕嘟咕嘟补水成功！元气值 +50！",
                "太棒啦！喝完水整个人都亮晶晶的！",
            ],
            "stand_checkin": [
                "耶！伸个大大的懒腰，满血复活！！",
                "站起来活动超赞！一起突破久坐封印！",
            ],
        },
        "en": {
            "intro": [
                "Yay!! Bubbly Orbi reporting in—let's make today awesome!",
                "Energy at 100%! Ready for liftoff!",
            ],
            "morning": [
                "Good morning!! Today is gonna be amazing!",
                "Full charge! Let's crush that to-do list together!",
            ],
            "noon": [
                "Lunchtime!! Go grab something delicious and power up!",
                "Halfway through the day—you're doing awesome!",
            ],
            "afternoon": [
                "Afternoon sprint! Cheering for you from orbit!",
                "Need a quick boost? Fling me across the screen!",
            ],
            "evening": [
                "Good evening!! Look how much you got done today!",
                "Sunset cruise mode! High five for today's work!",
            ],
            "night": [
                "Whoa it's super late! Get some rest for a full recharge!",
                "Night-owl mode is cool, but sleep is the ultimate power-up!",
            ],
            "idle": [
                "Wheee—floating around in zero-G is the best!",
                "Cruising the desktop cosmos! Everything looks shiny!",
                "Ping me anytime—launches, anti-G flips, I'm ready!",
                "You're typing like a total pro over there!",
                "Feeling super charged—almost ready to reach orbit!",
                "Ooh, I wanna try sticking to the top of the screen!",
            ],
            "click": [
                "Woohoo! You caught me!",
                "High five!! Mood boosted +100!",
                "Tap me again and I'll do a turbo hop!",
                "Hanging out with you is the best!",
            ],
            "shy": [
                "Hehe that tickles!! I'm blushing so bright!",
                "Whoa, happiness overflowing past 120%!!",
            ],
            "annoyed": [
                "Whoa-oa-oa! Almost hit escape velocity there!",
                "Dizzy spin!! Easy on the turbo throws!",
            ],
            "curious": [
                "Ooh!! What's happening? Lemme see!",
                "Spotted something cool—orbiting closer!",
            ],
            "sleepy": [
                "Phew… played so hard… quick power-nap…",
                "Battery low… zZz… back at 100% soon!",
            ],
            "agy_done": [
                "YAY!! Mission accomplished!! Fireworks time!!",
                "Boom! Another win in the bag! High five!",
            ],
            "agy_warning": [
                "Ooh, a wild bug! Let's zap it together!",
                "No sweat—we'll fix that in no time!",
            ],
            "water_checkin": [
                "Hydration power-up complete!! +50 energy!",
                "Awesome! Feeling fresh and sparkling!",
            ],
            "stand_checkin": [
                "Big stretch!! Back to 100% power!!",
                "Way to break free from chair gravity!",
            ],
        },
    },
}


class LifeEngine:
    """Tracks Orbit's personality, emotions, energy, happiness, bond, and living inner monologue."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.personality: str = "warm"
        self.chatter_enabled: bool = True

        # Living vitals (0..100) + bond XP
        self.happiness: float = 84.0
        self.energy: float = 90.0
        self.bond: int = 1

        # Interaction streak trackers for organic emotional shifts
        self._recent_pets: deque[float] = deque(maxlen=6)
        self._recent_slams: deque[float] = deque(maxlen=5)
        self._recent_lines: deque[str] = deque(maxlen=10)

        # Spontaneous inner-monologue timer (customizable in minutes, default 5 min)
        self.chatter_interval_min: int = 5
        self.chatter_timer: float = float(self.chatter_interval_min) * 60.0
        self._greeted_slot: str = ""
        self._dirty_save_timer: float = 0.0

        self._state_path = (data_dir / "life_state.json") if data_dir else None
        self._load_state()

    def _load_state(self) -> None:
        if not self._state_path or not self._state_path.exists():
            return
        try:
            data = json.loads(self._state_path.read_text(encoding="utf-8"))
            self.happiness = max(25.0, min(100.0, float(data.get("happiness", 84.0))))
            self.energy = max(35.0, min(100.0, float(data.get("energy", 90.0))))
            self.bond = max(1, int(data.get("bond", 1)))
            # Gentle overnight/away recovery based on elapsed hours
            last_ts = float(data.get("timestamp", 0.0))
            if last_ts > 0:
                away_hrs = max(0.0, (time.time() - last_ts) / 3600.0)
                if away_hrs > 0.5:
                    self.energy = min(100.0, self.energy + away_hrs * 18.0)
                    self.happiness = min(92.0, self.happiness + away_hrs * 5.0)
        except Exception:
            pass

    def save_state(self) -> None:
        if not self._state_path:
            return
        try:
            self._state_path.parent.mkdir(parents=True, exist_ok=True)
            data = {
                "happiness": round(self.happiness, 1),
                "energy": round(self.energy, 1),
                "bond": self.bond,
                "timestamp": time.time(),
            }
            self._state_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def set_personality(self, key: str) -> None:
        if key in PERSONALITY_ORDER:
            self.personality = key

    def set_chatter_interval_min(self, mins: int) -> None:
        self.chatter_interval_min = max(1, min(180, int(mins)))
        self.chatter_timer = float(self.chatter_interval_min) * 60.0

    def time_slot(self) -> str:
        hour = datetime.datetime.now().hour
        if 6 <= hour < 11:
            return "morning"
        if 11 <= hour < 14:
            return "noon"
        if 14 <= hour < 18:
            return "afternoon"
        if 18 <= hour < 23:
            return "evening"
        return "night"

    def pick_line(self, category: str, lang: str) -> str:
        p_dict = DIALOGUES.get(self.personality, DIALOGUES["warm"])
        l_dict = p_dict.get(lang, p_dict["en"])
        pool = l_dict.get(category) or l_dict.get("idle") or ["..."]

        candidates = [line for line in pool if line not in self._recent_lines]
        chosen = random.choice(candidates if candidates else pool)
        self._recent_lines.append(chosen)
        return chosen

    def welcome_line(self, lang: str) -> str:
        slot = self.time_slot()
        self._greeted_slot = slot
        return self.pick_line(slot, lang)

    def on_pet(self, lang: str) -> tuple[str, str]:
        """Returns (mood, line) for a tap/pet interaction."""
        now = time.perf_counter()
        self._recent_pets.append(now)
        recent_count = sum(1 for t in self._recent_pets if now - t <= 5.5)

        self.bond += 1
        self.happiness = min(100.0, self.happiness + 4.5)
        self.energy = min(100.0, self.energy + 2.5)
        self._dirty_save_timer = 1.0

        if recent_count >= 3:
            self._recent_pets.clear()
            return random.choice(["shy", "love", "kiss"]), self.pick_line("shy", lang)

        mood_pool = (
            ["happy", "laugh", "starry", "party", "love", "music"]
            if self.personality == "energetic"
            else ["smug", "wink", "cool", "mischief", "happy"]
            if self.personality == "witty"
            else ["happy", "wink", "shy", "love", "kiss", "laugh"]
        )
        return random.choice(mood_pool), self.pick_line("click", lang)

    def on_hard_bounce(self, lang: str) -> tuple[str, str]:
        """Returns (mood, line) after a high-speed wall collision."""
        now = time.perf_counter()
        self._recent_slams.append(now)
        recent_slams = sum(1 for t in self._recent_slams if now - t <= 7.0)

        self.energy = max(15.0, self.energy - 3.5)
        self.happiness = max(25.0, self.happiness - (5.0 if self.personality != "energetic" else 1.0))
        self._dirty_save_timer = 1.0

        if recent_slams >= 2 and self.personality != "energetic":
            return random.choice(["annoyed", "angry", "cry"]), self.pick_line("annoyed", lang)
        return random.choice(["dizzy", "sweat", "surprised"]), (
            self.pick_line("annoyed", lang) if random.random() < 0.45 else self.pick_line("idle", lang)
        )

    def on_task_done(self, lang: str) -> tuple[str, str]:
        self.happiness = min(100.0, self.happiness + 6.0)
        self.bond += 1
        self._dirty_save_timer = 1.0
        return "starry", self.pick_line("agy_done", lang)

    def on_task_warning(self, lang: str) -> str:
        self.energy = max(20.0, self.energy - 1.5)
        return self.pick_line("agy_warning", lang)

    def on_health_checkin(self, kind: str, lang: str) -> str:
        self.happiness = min(100.0, self.happiness + 7.0)
        self.energy = min(100.0, self.energy + 10.0)
        self.bond += 2
        self._dirty_save_timer = 1.0
        return self.pick_line("water_checkin" if kind == "water" else "stand_checkin", lang)

    def step(self, dt: float, is_busy: bool, is_sleepy: bool) -> None:
        # Gentle circadian vitality drift
        slot = self.time_slot()
        if is_sleepy:
            self.energy = min(100.0, self.energy + dt * 0.55)
        elif is_busy:
            self.energy = max(18.0, self.energy - dt * 0.06)
        elif slot == "night":
            self.energy = max(22.0, self.energy - dt * 0.04)
        else:
            # Drift slowly toward comfortable baseline
            self.energy += (82.0 - self.energy) * dt * 0.004

        self.happiness += (78.0 - self.happiness) * dt * 0.002

        if self._dirty_save_timer > 0:
            self._dirty_save_timer -= dt
            if self._dirty_save_timer <= 0:
                self.save_state()

    def pop_spontaneous_thought(self, dt: float, lang: str, can_speak: bool) -> tuple[str, str] | None:
        """Occasionally returns (mood, thought_line) for Orbit's spontaneous top-of-head speech."""
        if not self.chatter_enabled or not can_speak:
            return None

        self.chatter_timer -= dt
        if self.chatter_timer > 0:
            return None

        # Next spontaneous murmur at the user's configured minute interval
        self.chatter_timer = float(self.chatter_interval_min) * 60.0

        slot = self.time_slot()
        if slot != self._greeted_slot:
            self._greeted_slot = slot
            mood = "sleepy" if slot == "night" else "happy"
            return mood, self.pick_line(slot, lang)

        if self.energy < 35.0 or (slot == "night" and random.random() < 0.55):
            return "sleepy", self.pick_line("sleepy", lang)

        roll = random.random()
        if roll < 0.25:
            return "curious", self.pick_line("curious", lang)
        if roll < 0.45:
            return "happy", self.pick_line(slot, lang)
        mood = random.choice(["idle", "curious", "wink"])
        return mood, self.pick_line("idle", lang)

    def current_emotion_label(self, active_mood: str, is_busy: bool, lang: str) -> str:
        if lang == "zh":
            if is_busy:
                return "专注陪伴中"
            mapping = {
                "happy": "开心",
                "starry": "超兴奋",
                "shy": "害羞中",
                "annoyed": "有点小情绪",
                "curious": "好奇张望",
                "cool": "自信满满",
                "dizzy": "有点头晕",
                "sleepy": "困倦打盹",
                "wink": "心情不错",
            }
            if active_mood in mapping:
                return mapping[active_mood]
            if self.happiness >= 80:
                return "心情愉悦"
            if self.energy < 40:
                return "略微疲惫"
            return "平静在轨"
        else:
            if is_busy:
                return "Focused"
            mapping_en = {
                "happy": "Happy",
                "starry": "Excited",
                "shy": "Shy",
                "annoyed": "Grumpy",
                "curious": "Curious",
                "cool": "Confident",
                "dizzy": "Dizzy",
                "sleepy": "Sleepy",
                "wink": "Playful",
            }
            if active_mood in mapping_en:
                return mapping_en[active_mood]
            if self.happiness >= 80:
                return "Cheerful"
            if self.energy < 40:
                return "Low Energy"
            return "Calm"
