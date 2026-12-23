"""Clockwise device-initiated voice service."""

import argparse
import hmac
import ipaddress
import json
import os
import random
import re
import ssl
import threading
import time
from contextlib import closing
from datetime import datetime, timedelta
from http import HTTPStatus
from http.server import ThreadingHTTPServer
from pathlib import Path

import alibaba_speech
from clock_music import asks_last_track, find_track, last_track_title, music_query, remember_track, track_audio, track_title
from custom_themes import valid_id
from server import ID as THEME_ID
from voice import PORT as DASHBOARD_PORT, VoiceHandler, companion_reply, qwen_config, save_alarm, start_date
from voice_intent import alarm_intent, level_intent, number, phrase

DEVICE_PATH = "/device"
AUDIO_FRAME = 2048
PLAYBACK_WINDOW = 32768
COMMAND_START_TIMEOUT = 8
DISCONNECTED = "等待时钟连接语音服务…"
LISTENING = "时钟已连接。说「你好小智」，听到提示音后再说指令。"
WAKE_PREFIX = re.compile(r"^(?:\s*你[\s，,、]*好[\s，,、]*小[\s，,、]*[智志致治至知]"
                         r"[\s，,、。！？!?：:；;…]*)+")


def basic_clock_action(text, allow_themes, themes=None, last_action=None):
    phrase = re.sub(r"[\s，,。！？!?]", "", text)
    phrase = re.sub(r"^(?:小智|请|帮我|麻烦你)+", "", phrase)
    if re.fullmatch(r"(?:退下|结束(?:这次)?对话|先这样|不用聊了)(?:吧|了)?", phrase):
        return {"action": "session_end"}
    if re.fullmatch(r"(?:(?:问一下|告诉我|看看))?(?:现在|当前|此刻)?(?:是)?(?:几点(?:钟)?(?:了)?|什么时间)(?:呀|啊|吗)?", phrase):
        return {"action": "clock_time"}
    if not allow_themes:
        return None
    if last_action == "theme" and re.fullmatch(r"(?:再|接着)(?:切换|换|选|挑)(?:另)?(?:一个|个|一下)(?:吧|啊)?", phrase):
        return {"action": "theme", "mode": "next"}
    if re.fullmatch(r"随机(?:切换|换|选|挑)(?:成|到|一个|个|一下)?(?:表盘)?(?:主题|主体)(?:吧|啊)?", phrase):
        return {"action": "theme", "mode": "random"}
    if re.fullmatch(r"(?:切换|更换|换|切)(?:一下|一个|个)?(?:时钟)?(?:主题|主体|表盘)(?:吧|啊)?", phrase):
        return {"action": "theme", "mode": "next"}
    if re.fullmatch(r"(?:现在|目前)?(?:有)?(?:哪几?个|哪些|多少|几个)(?:时钟)?(?:主题|主体|表盘)(?:吗|啊|呢)?", phrase):
        return {"action": "theme", "mode": "list"}
    selection = re.fullmatch(r"(?:把(?:时钟|表盘))?(?:切换|更换|换|切|用|设置)(?:成|为|到|个|一个)?(.+?)(?:吧|啊|吗)?", phrase)
    if selection and themes:
        def name_key(name):
            return re.sub(r"(?:风格|主题|主体|时钟|表盘)+$", "", re.sub(r"\s", "", name)).casefold()

        requested = name_key(selection[1].strip("《》「」“”"))
        matches = [theme_id for theme_id, label in themes.items()
                   if requested and requested in (theme_id, name_key(label))]
        if len(matches) == 1:
            return {"action": "theme", "mode": "select", "theme": matches[0]}
    return None


class PlaybackCancelled(ValueError):
    pass


def voice_themes(env):
    directory = Path(env.get("CLOCK_THEME_DIR", "./themes"))
    paths = {
        theme: directory / (theme + ".json")
        for item in env.get("CLOCK_THEME_IDS", "").split(",")
        if THEME_ID.fullmatch(theme := item.strip())
    }
    if env.get("CLOCK_CUSTOM_DIR"):
        root = Path(env["CLOCK_CUSTOM_DIR"])
        if not root.is_symlink() and root.is_dir():
            try:
                for path in sorted(root.glob("*.json")):
                    if valid_id(path.stem) and not path.is_symlink() and path.is_file():
                        paths.setdefault(path.stem, path)
            except OSError:
                pass
    themes = {}
    for theme, path in paths.items():
        label = theme
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                continue
            name = data.get("name")
            if isinstance(name, str) and name.strip():
                label = name.strip()[:80]
        except (OSError, ValueError):
            continue
        themes[theme] = label
    return themes


class Dashboard:
    def __init__(self):
        self.lock = threading.Lock()
        self.state = {"message": DISCONNECTED, "lastResult": "", "lastError": "", "busy": False}

    def update(self, **fields):
        with self.lock:
            self.state.update(fields)

    def status(self):
        with self.lock:
            return {**self.state, "mode": "wake",
                    "version": "2.0.0-dev",
                    "deepseekConfigured": bool(os.environ.get("DEEPSEEK_API_KEY"))}

    def server(self):
        class Handler(VoiceHandler):
            allow_configuration = False

            def current_status(handler):
                return self.status()

        return ThreadingHTTPServer(("127.0.0.1", DASHBOARD_PORT), Handler)


def speech_paragraphs(text):
    while len(text) > 160:
        split = max(text.rfind(mark, 0, 160) for mark in "。！？；.!?\n")
        end = split + 1 if split >= 60 else 160
        yield text[:end].strip()
        text = text[end:].lstrip()
    if text:
        yield text


class DeviceSession:
    def __init__(self, link):
        self.link = link
        self.pending_audio = 0
        self.history = []
        self.last_turn = 0.0
        self.dashboard = None
        self.last_music_title = last_track_title()
        self.pending_music_title = None
        self.last_music_query = None
        self.last_music_track = None
        self.pending_music_track = None
        self.last_action = None
        self.last_alarm = None
        self.pending_alarm = None
        self.request_id = 0

    def clear_dialogue(self):
        self.history.clear()
        self.last_turn = 0.0
        self.last_action = None
        self.last_alarm = None
        self.pending_alarm = None

    def update(self, **fields):
        if self.dashboard is not None:
            self.dashboard.update(**fields)

    def send(self, kind, **fields):
        self.link.send(json.dumps({"type": kind, **fields}, ensure_ascii=False, separators=(",", ":")))

    def receive(self, timeout=None):
        frame = self.link.recv(timeout=timeout)
        if isinstance(frame, bytes):
            if not frame or len(frame) % 2:
                raise ValueError("录音音频格式无效。")
            return frame
        data = json.loads(frame)
        if not isinstance(data, dict) or not isinstance(data.get("type"), str):
            raise ValueError("时钟发来了无效消息。")
        return data

    def capture(self):
        while True:
            frame = self.receive(timeout=15)
            if isinstance(frame, bytes):
                yield frame
            elif frame["type"] == "cancel":
                raise ValueError("时钟取消了语音。")
            else:
                raise ValueError("录音期间收到无效消息。")

    def wait_for(self, kind, timeout=40, request_id=None):
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError()
            frame = self.receive(timeout=remaining)
            if isinstance(frame, bytes):
                continue  # A final microphone packet may already be in flight.
            if frame["type"] == "credit":
                count = frame.get("bytes")
                if type(count) is not int or not 0 < count <= self.pending_audio:
                    raise ValueError("时钟发来了无效的播放进度。")
                self.pending_audio -= count
                if self.pending_music_title:
                    self.last_music_title = self.pending_music_title
                    self.pending_music_title = None
                    if self.pending_music_track:
                        self.last_music_query, self.last_music_track = self.pending_music_track
                    remember_track(self.last_music_title)
                if kind == "credit":
                    return frame
            elif frame["type"] == kind and (request_id is None or frame.get("requestId") == request_id):
                return frame
            elif ((request_id is not None and frame["type"] == kind) or
                  (kind == "alarm_state" and frame["type"] == "alarm_saved")):
                continue  # An earlier acknowledgement may arrive after its deadline.
            elif frame["type"] == "cancel":
                raise PlaybackCancelled()
            else:
                raise ValueError("时钟取消了语音或返回了无效状态。")

    def play(self, pcm):
        for offset in range(0, len(pcm), AUDIO_FRAME):
            frame = pcm[offset:offset + AUDIO_FRAME]
            while self.pending_audio + len(frame) > PLAYBACK_WINDOW:
                self.wait_for("credit")
            self.link.send(frame)
            self.pending_audio += len(frame)

    def alarm_state(self):
        self.send("alarm_get")
        state = self.wait_for("alarm_state", timeout=5)
        date, minute = state.get("date"), state.get("minute")
        if type(date) is not int or type(minute) is not int or not 0 <= minute < 1440:
            raise ValueError("时钟尚未同步本地时间。")
        try:
            now = datetime.strptime(str(date), "%Y%m%d").replace(hour=minute // 60, minute=minute % 60)
        except ValueError as error:
            raise ValueError("时钟尚未同步本地时间。") from error
        return now, state

    def schedule(self, alarm):
        now, state = self.alarm_state()
        def alarm_request(body=None):
            if body is None:
                return json.dumps(state).encode()
            self.send("alarm_save", settings=json.loads(body))
            if self.wait_for("alarm_saved").get("ok") is not True:
                raise ValueError("时钟没有保存闹钟，请检查槽位。")
            return b""

        return save_alarm(alarm, now, alarm_request)

    @staticmethod
    def describe_alarm(date, minute):
        hour, minute = divmod(minute, 60)
        day = f"{date // 100 % 100}月{date % 100}日" if date else ""
        return f"{day}{hour}点{minute:02d}分"

    def write_alarm(self, slot, original, settings):
        self.request_id += 1
        revision = original["revision"]
        self.send("alarm_save", requestId=self.request_id,
                  settings=dict(settings, slot=slot, revision=revision))
        try:
            ack = self.wait_for("alarm_saved", timeout=2.5, request_id=self.request_id)
        except TimeoutError:
            ack = None
        if ack is not None and ack.get("ok") is not True:
            return None
        try:
            _, state = self.alarm_state()
        except TimeoutError:
            return None
        actual = state["alarms"][slot]
        if (actual["revision"] == ((revision + 1) & 0xFFFFFF) and
                all(actual.get(key) == value for key, value in settings.items())):
            return actual
        return None

    def manage_alarm(self, command):
        now, state = self.alarm_state()
        if state.get("available") is not True:
            return "时钟的闹钟暂不可用。"
        alarms = state["alarms"]
        active = [(slot, item) for slot, item in enumerate(alarms) if item["enabled"]]
        action = command["action"]
        day = command.get("day")
        part = command.get("part")
        if action == "alarm_create":
            try:
                date = start_date(command, now)
            except ValueError as error:
                return str(error)
            settings = {key: command[key] for key in ("minute", "seconds", "repeat")}
            settings.update(enabled=True, firstDate=date)
            existing = next(((slot, item) for slot, item in active
                             if all(item.get(key) == value for key, value in settings.items())), None)
            if existing:
                slot, item = existing
                self.last_alarm = slot, item["revision"]
                return f"已经有{self.describe_alarm(item['nextDate'], item['minute'])}的同一条闹钟。"
            slot = next((slot for slot, item in enumerate(alarms) if not item["enabled"]), None)
            if slot is None:
                return "四个闹钟都已启用，请先取消一个。"
            item = self.write_alarm(slot, alarms[slot], settings)
            if item is None:
                return "我没能确认闹钟已保存，请先查看闹钟列表。"
            self.last_alarm = slot, item["revision"]
            return f"已设置{self.describe_alarm(item['nextDate'], item['minute'])}的闹钟，响铃{item['seconds']}秒。"

        requested_day = (now + timedelta(days=day == "tomorrow")).date() if day else None

        def matches_date(item):
            if requested_day is None:
                return True
            requested = int(requested_day.strftime("%Y%m%d"))
            next_date = item.get("nextDate", 0)
            return next_date == requested or (0 < next_date < requested and
                (item["repeat"] == 2 or item["repeat"] == 1 and requested_day.weekday() < 5))

        candidates = [(slot, item) for slot, item in active if matches_date(item)
                      and (command.get("slot") is None or command["slot"] == slot)
                      and (part is None or (item["minute"] < 720) == (part == "morning"))
                      and (command.get("minute") is None or command["minute"] == item["minute"])]
        if action == "alarm_query":
            if not candidates:
                self.last_alarm = None
                return "这个时间没有已启用的闹钟。" if day else "现在没有符合条件的闹钟。"
            if len(candidates) == 1:
                slot, item = candidates[0]
                self.last_alarm = slot, item["revision"]
            else:
                self.last_alarm = None
            if day:
                date = int(requested_day.strftime("%Y%m%d"))
                times = [self.describe_alarm(date, item["minute"]) for _, item in candidates]
            else:
                times = [self.describe_alarm(item["nextDate"], item["minute"]) for _, item in
                         sorted(candidates, key=lambda pair: (pair[1]["nextDate"] or 99999999, pair[1]["minute"]))]
            return "闹钟时间是" + "、".join(times[:1] if command.get("next_only") else times) + "。"

        if day is None and command.get("slot") is None and command.get("minute") is None:
            if self.last_alarm is not None:
                candidates = [(slot, item) for slot, item in candidates if (slot, item["revision"]) == self.last_alarm]
            elif command.get("recent"):
                return "还没有可以指代的闹钟，请说它的时间或编号。"
        if not candidates:
            return "找不到这条闹钟，请先查询后重试。"
        if len(candidates) > 1:
            self.pending_alarm = command, {slot: item["revision"] for slot, item in candidates}
            choices = [f"{slot + 1}号是{self.describe_alarm(item['nextDate'], item['minute'])}"
                       for slot, item in candidates]
            return "有多条符合条件的闹钟。" + "，".join(choices) + "。请说闹钟编号。"
        slot, original = candidates[0]
        if ("candidate_revisions" in command and
                command["candidate_revisions"].get(slot) != original["revision"]):
            return "这条闹钟刚刚发生了变化，请先查询。"
        settings = {key: original[key] for key in ("enabled", "minute", "seconds", "repeat", "firstDate")}
        if action == "alarm_cancel":
            settings["enabled"] = False
        else:
            minute = command.get("new_minute")
            if minute is None:
                return "想改到几点？请说出新的时间。"
            settings["minute"] = minute
            if command.get("new_day"):
                if settings["repeat"]:
                    return "这是重复闹钟，只需告诉我新的响铃时刻。"
                try:
                    settings["firstDate"] = start_date(dict(minute=minute, day=command["new_day"]), now)
                except ValueError as error:
                    return str(error)
        item = self.write_alarm(slot, original, settings)
        if item is None:
            return "我没能确认闹钟已更新，请先查看闹钟列表。"
        if action == "alarm_cancel":
            self.last_alarm = None
            return f"已取消{self.describe_alarm(original['nextDate'], item['minute'])}的闹钟。"
        self.last_alarm = slot, item["revision"]
        return f"这条闹钟已改为{self.describe_alarm(item['nextDate'], item['minute'])}。"

    def change_display(self, action, themes, *, require_theme_confirmation=False):
        if action["action"] in ("brightness", "volume"):
            self.send("display", **action)
            result = self.wait_for("display_result")
            percent = result.get("percent")
            label = "亮度" if action["action"] == "brightness" else "音量"
            if result.get("ok") is True and type(percent) is int and 0 <= percent <= 100:
                return f"{label}已调到百分之{percent}。", True
            return f"这次没能保存{label}，请再试一次。", False

        if not themes:
            return "还没有配置可切换的主题。", False
        mode = action["mode"]
        if mode == "list":
            choices = list(themes.values())[:3]
            return "可以试试" + "、".join(choices) + "。", False
        if mode in ("next", "random"):
            self.send("display", action="theme_get")
            result = self.wait_for("display_result")
            if result.get("ok") is not True:
                return "暂时读不到当前主题，请说出要换的主题名称。", False
            current = result.get("theme")
            ids = list(themes)
            if len(ids) == 1 and current == ids[0]:
                return f"目前只有「{themes[current]}」一个主题，已经在用了。", True
            if mode == "random":
                theme = random.choice([name for name in ids if name != current])
            else:
                theme = ids[(ids.index(current) + 1) % len(ids)] if current in ids else ids[0]
        else:
            theme = action["theme"]
        self.send("display", action="theme_set", theme=theme)
        result = self.wait_for("display_result", timeout=9)
        if result.get("ok") is True and (not require_theme_confirmation or result.get("theme") == theme):
            return f"已切换到「{themes[theme]}」主题。", True
        return f"「{themes[theme]}」主题暂时加载失败，当前表盘继续显示。", False

    def finish_playback(self, follow_up=False):
        self.send("finish")
        self.wait_for("played")
        if self.pending_audio:
            raise ValueError("时钟没有确认完整播报。")
        if follow_up:
            self.send("follow_up")

    def run_turn(self, *, allow_display=False, allow_themes=False, allow_music=False,
                 follow_up=False, clock_actions=False, alarm_edit=False, volume=False,
                 continued=None):
        self.pending_audio = 0
        if continued is False or time.monotonic() - self.last_turn > 120:
            self.clear_dialogue()
        self.update(message="已唤醒，正在识别语音…", busy=True)
        host, key = qwen_config()
        text = alibaba_speech.transcribe(host, key, self.capture(), lambda: self.send("stop"),
                                         transcript_limit=None, start_timeout=COMMAND_START_TIMEOUT)
        text = WAKE_PREFIX.sub("", text, count=1)
        if re.fullmatch(r"[嗯啊哦呃额诶哈唔欸哎呀\s，,。！!？?…]*", text):
            raise alibaba_speech.NoSpeechDetected("唤醒后没有听到指令。")
        themes = voice_themes(os.environ) if allow_themes else None
        command = basic_clock_action(text, allow_themes, themes, self.last_action) if clock_actions else None
        if command is None and (allow_display or volume):
            command = level_intent(text)
            if command and ((command["action"] == "volume" and not volume) or
                            (command["action"] == "brightness" and not allow_display)):
                command = {"action": "clarify", "reply": "当前固件不支持这项语音调节。"}
        if self.pending_alarm:
            pending, revisions = self.pending_alarm
            self.pending_alarm = None
            choice = re.fullmatch(r"(?:第)?([一二三四1-4])(?:号|个)(?:闹钟)?(?:吧)?", phrase(text))
            if command is None and choice:
                command = dict(pending, slot=number(choice[1]) - 1, candidate_revisions=revisions)
        if command is None and alarm_edit:
            command = alarm_intent(text)
            if command is None and re.search("闹钟|叫醒|起床提醒", text):
                command = {"action": "clarify", "reply": "你想查询、新建、修改还是取消闹钟？请说清时间。"}
        story = command is None and re.search(r"(?:讲|说|放|听|来).{0,8}故事", phrase(text))
        last_music_question = allow_music and command is None and asks_last_track(text)
        next_music = allow_music and command is None and re.fullmatch(
            r"(?:请|帮我|给我|小智)*(?:播放|播|放|切到|切换到|来)?(?:下(?:一)?[首曲]|换(?:一)?首|切歌)(?:歌|音乐)?(?:吧|啊)?", phrase(text))
        if next_music and self.last_music_track is None:
            command = {"action": "clarify", "reply": "你想听哪位歌手或哪首歌？"}
        if last_music_question:
            command = {"action": "last_music"}
        query = ((self.last_music_query if next_music else music_query(text))
                 if allow_music and command is None and not story else None)
        if query is not None:
            track = find_track(query, exclude=self.last_music_track, broaden=True) if next_music else find_track(query)
            if track is None:
                reply = ("曲库里没有可播放的下一首。" if next_music else
                         f"NAS 曲库里没有找到与「{query}」匹配的歌曲。" if query else
                         "NAS 曲库里没有可播放的音乐。")
                alibaba_speech.speak(host, key, reply, self.play)
            else:
                self.clear_dialogue()
                self.update(message="正在播放 NAS 音乐…")
                self.send("music_start")
                title = track_title(track)
                self.pending_music_title = title
                self.pending_music_track = query, track
                reply = ""
            try:
                if track is not None:
                    with closing(track_audio(track)) as chunks:
                        for pcm in chunks:
                            self.play(pcm)
                self.finish_playback(follow_up and track is None)
                if track is not None:
                    reply = f"已播放《{title}》。" if self.pending_music_title is None else "设备没有确认播放。"
            finally:
                self.pending_music_title = None
                self.pending_music_track = None
            self.update(message=LISTENING, busy=False, lastError="",
                        lastResult="你说：" + text + "\n迷你时光：" + reply)
            return
        reply = ""
        display_completed = False
        if story:
            reply, _ = companion_reply(text, self.history, long_reply=True)
        elif command is None:
            options = {"allow_alarm": not alarm_edit, "long_reply": True}
            if allow_display or allow_themes:
                options.update(allow_display=allow_display, display_themes=themes)
            if clock_actions:
                options["clock_actions"] = True
            if allow_music:
                options["allow_music"] = True
            self.update(message="DeepSeek 正在组织回答…")
            reply, command = companion_reply(text, self.history, **options)
            if (alarm_edit and command is None and re.search("闹钟|主题|表盘|亮度|音量|歌曲|音乐", reply)
                    and re.search(r"(?:已经|刚刚|成功|已)(?:为你|帮你|给你|把)?(?:设|调|换|切|播|取消|保存)", reply)):
                reply = "设备没有确认这项操作，请再明确说一次。"
        if command is not None:
            action = command.get("action")
            if action == "session_end":
                self.send("session_end")
                self.wait_for("session_ended")
                self.clear_dialogue()
                self.update(message=LISTENING, busy=False, lastError="", lastResult="")
                return
            if action == "clock_time":
                self.send("clock_time_get")
                minute = self.wait_for("clock_time_result").get("minute")
                if type(minute) is int and 0 <= minute < 1440:
                    hour, minute = divmod(minute, 60)
                    reply = f"现在是{hour}点{minute}分。" if minute else f"现在是{hour}点整。"
                else:
                    reply = "时钟还没有同步时间。"
            elif action == "last_music":
                reply = (f"刚才播放的是《{self.last_music_title}》。" if self.last_music_title
                         else "我还没有找到时钟最近播放的歌曲记录。")
            elif action == "clarify":
                reply = command["reply"]
            elif action in ("brightness", "theme", "volume"):
                reply, display_completed = self.change_display(
                    command, themes, require_theme_confirmation=continued is not None)
                if display_completed:
                    self.last_action = action
            elif alarm_edit and (action is None or action.startswith("alarm_")):
                command = command if action is not None else dict(command, action="alarm_create")
                try:
                    reply = self.manage_alarm(command)
                except ValueError as error:
                    reply = str(error)
            else:
                reply = self.schedule(command)
        self.history = (self.history + [
            {"role": "user", "content": text}, {"role": "assistant", "content": reply},
        ])[-4:]
        self.last_turn = time.monotonic()
        self.update(message="正在合成和播报语音…")
        if not (display_completed and continued is not None):
            for paragraph in speech_paragraphs(reply):
                alibaba_speech.speak(host, key, paragraph, self.play, max_reply=None)
        self.finish_playback(follow_up)
        self.update(message=LISTENING, busy=False, lastError="",
                    lastResult="你说：" + text + "\n迷你时光：" + reply)

    def run(self):
        self.send("ready")
        self.update(message=LISTENING, busy=False)
        while True:
            frame = self.receive()
            if isinstance(frame, dict) and frame["type"] == "session_idle":
                self.clear_dialogue()
                continue
            if isinstance(frame, dict) and frame["type"] == "start":
                try:
                    self.run_turn(allow_display=frame.get("display") is True,
                                  allow_themes=frame.get("themes") is True,
                                  allow_music=frame.get("music") is True,
                                  follow_up=frame.get("follow_up") is True,
                                  clock_actions=frame.get("clock_actions") is True,
                                  alarm_edit=frame.get("alarm_edit") is True,
                                  volume=frame.get("volume") is True,
                                  continued=frame.get("continued"))
                except alibaba_speech.NoSpeechDetected:
                    self.clear_dialogue()
                    self.send("ready")
                    self.update(message=LISTENING, busy=False, lastError="", lastResult="")
                except PlaybackCancelled:
                    self.clear_dialogue()
                    self.send("ready")
                    self.update(message=LISTENING, busy=False, lastError="")
                except (ValueError, TimeoutError) as error:
                    self.clear_dialogue()
                    self.send("error", message=str(error)[:100])
                    self.send("ready")
                    self.update(message=LISTENING, busy=False, lastError=str(error))
                except OSError:
                    self.clear_dialogue()
                    message = "模型或语音连接暂时不可用。"
                    self.send("error", message=message)
                    self.send("ready")
                    self.update(message=LISTENING, busy=False, lastError=message)


def device_server(bind, port, token, context, dashboard=None):
    from websockets.exceptions import ConnectionClosed
    from websockets.sync.server import serve

    active_clock = threading.Lock()

    def authenticate(link, request):
        auth = request.headers.get_all("Authorization")
        if request.path != DEVICE_PATH:
            return link.respond(HTTPStatus.NOT_FOUND, "Not found\n")
        if len(auth) != 1 or not hmac.compare_digest(auth[0].encode(), ("Bearer " + token).encode()):
            return link.respond(HTTPStatus.UNAUTHORIZED, "Unauthorized\n")
        # After a clock reboot, its prior TCP connection can outlive the device.
        # A failed upgrade lets the firmware retry while the previous session expires.
        if active_clock.locked():
            return link.respond(HTTPStatus.SERVICE_UNAVAILABLE, "Clock already connected\n")
        return None

    def session(link):
        if not active_clock.acquire(blocking=False):
            link.close(1013, "Clock already connected")
            return
        try:
            device = DeviceSession(link)
            device.dashboard = dashboard
            device.run()
        except ConnectionClosed:
            pass
        except ValueError:
            link.close(1003, "Invalid device message")
        finally:
            if dashboard is not None:
                dashboard.update(message=DISCONNECTED, busy=False)
            active_clock.release()

    return serve(session, bind, port, ssl=context, process_request=authenticate,
                 compression=None, max_size=AUDIO_FRAME, max_queue=16)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", type=ipaddress.IPv4Address, default=ipaddress.IPv4Address("127.0.0.1"))
    parser.add_argument("--port", type=int, default=8767)
    parser.add_argument("--cert")
    parser.add_argument("--key")
    parser.add_argument("--dashboard", action="store_true", help="Serve the local dashboard on port 8766.")
    args = parser.parse_args()
    token = os.environ.get("CLOCKWISE_DEVICE_TOKEN", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", token):
        parser.error("Set CLOCKWISE_DEVICE_TOKEN to a random token of at least 32 characters.")
    if not qwen_config() or not os.environ.get("DEEPSEEK_API_KEY"):
        parser.error("Set DASHSCOPE_API_KEY and DEEPSEEK_API_KEY.")
    if bool(args.cert) != bool(args.key) or (not args.bind.is_loopback and not args.cert):
        parser.error("A certificate and private key are required for a non-loopback listener.")
    context = None
    if args.cert:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(args.cert, args.key)
    dashboard = Dashboard() if args.dashboard else None
    with device_server(str(args.bind), args.port, token, context, dashboard) as server:
        page = dashboard.server() if dashboard is not None else None
        if page is not None:
            threading.Thread(target=page.serve_forever, daemon=True).start()
            print(f"Clockwise dashboard listening on http://127.0.0.1:{DASHBOARD_PORT}/", flush=True)
        try:
            print(f"Clockwise device service listening on {args.bind}:{args.port}{DEVICE_PATH}", flush=True)
            server.serve_forever()
        finally:
            if page is not None:
                page.shutdown()
                page.server_close()


if __name__ == "__main__":
    main()
