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
from datetime import datetime
from http import HTTPStatus
from http.server import ThreadingHTTPServer
from pathlib import Path

import alibaba_speech
from clock_music import asks_last_track, find_track, last_track_title, music_query, remember_track, track_audio, track_title
from custom_themes import valid_id
from server import ID as THEME_ID
from voice import PORT as DASHBOARD_PORT, VoiceHandler, companion_reply, qwen_config, save_alarm

DEVICE_PATH = "/device"
AUDIO_FRAME = 2048
PLAYBACK_WINDOW = 32768
COMMAND_START_TIMEOUT = 8
DISCONNECTED = "等待时钟连接语音服务…"
LISTENING = "时钟已连接。说「你好小智」，听到提示音后再说指令。"
WAKE_PREFIX = re.compile(r"^(?:\s*你[\s，,、]*好[\s，,、]*小[\s，,、]*[智志致治至知]"
                         r"[\s，,、。！？!?：:；;…]*)+")


def basic_clock_action(text, allow_themes, themes=None):
    phrase = re.sub(r"[\s，,。！？!?]", "", text)
    phrase = re.sub(r"^(?:小智|请|帮我|麻烦你)+", "", phrase)
    if re.fullmatch(r"(?:退下|结束(?:这次)?对话|先这样|不用聊了)(?:吧|了)?", phrase):
        return {"action": "session_end"}
    if re.fullmatch(r"(?:(?:问一下|告诉我|看看))?(?:现在|当前|此刻)?(?:是)?(?:几点(?:钟)?(?:了)?|什么时间)(?:呀|啊|吗)?", phrase):
        return {"action": "clock_time"}
    if not allow_themes:
        return None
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
            if not path.is_symlink() and path.is_file():
                data = json.loads(path.read_text(encoding="utf-8"))
                name = data.get("name") if isinstance(data, dict) else None
                if isinstance(name, str) and name.strip():
                    label = name.strip()[:80]
        except (OSError, ValueError):
            pass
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

    def wait_for(self, kind):
        while True:
            frame = self.receive(timeout=40)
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
                    remember_track(self.last_music_title)
                if kind == "credit":
                    return frame
            elif frame["type"] == kind:
                return frame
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

    def schedule(self, alarm):
        self.send("alarm_get")
        state = self.wait_for("alarm_state")
        date, minute = state.get("date"), state.get("minute")
        if type(date) is not int or type(minute) is not int or not 0 <= minute < 1440:
            raise ValueError("时钟尚未同步本地时间。")
        try:
            now = datetime.strptime(str(date), "%Y%m%d").replace(hour=minute // 60, minute=minute % 60)
        except ValueError as error:
            raise ValueError("时钟尚未同步本地时间。") from error

        def alarm_request(body=None):
            if body is None:
                return json.dumps(state).encode()
            self.send("alarm_save", settings=json.loads(body))
            if self.wait_for("alarm_saved").get("ok") is not True:
                raise ValueError("时钟没有保存闹钟，请检查槽位。")
            return b""

        return save_alarm(alarm, now, alarm_request)

    def change_display(self, action, themes):
        if action["action"] == "brightness":
            self.send("display", **action)
            result = self.wait_for("display_result")
            percent = result.get("percent")
            if result.get("ok") is True and type(percent) is int and 0 <= percent <= 100:
                return f"亮度已调到百分之{percent}。", True
            return "这次没能保存亮度，请再试一次。", False

        if not themes:
            return "还没有配置可切换的主题。", False
        mode = action["mode"]
        if mode == "list":
            return "可用主题有：" + "、".join(themes.values()) + "。", False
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
        if self.wait_for("display_result").get("ok") is True:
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
                 follow_up=False, clock_actions=False):
        self.pending_audio = 0
        self.update(message="已唤醒，正在识别语音…", busy=True)
        host, key = qwen_config()
        text = alibaba_speech.transcribe(host, key, self.capture(), lambda: self.send("stop"),
                                         transcript_limit=None, start_timeout=COMMAND_START_TIMEOUT)
        text = WAKE_PREFIX.sub("", text, count=1)
        if re.fullmatch(r"[嗯啊哦呃额诶哈唔欸哎呀\s，,。！!？?…]*", text):
            raise alibaba_speech.NoSpeechDetected("唤醒后没有听到指令。")
        last_music_question = allow_music and asks_last_track(text)
        query = music_query(text) if allow_music and not last_music_question else None
        if query is not None:
            track = find_track(query)
            if track is None:
                reply = (f"NAS 曲库里没有找到与「{query}」匹配的歌曲。" if query
                         else "NAS 曲库里没有可播放的音乐。")
                alibaba_speech.speak(host, key, reply, self.play)
            else:
                self.update(message="正在播放 NAS 音乐…")
                self.send("music_start")
                title = track_title(track)
                self.pending_music_title = title
                reply = f"已播放《{title}》。"
            try:
                if track is not None:
                    with closing(track_audio(track)) as chunks:
                        for pcm in chunks:
                            self.play(pcm)
                self.finish_playback(follow_up and track is None)
            finally:
                self.pending_music_title = None
            self.update(message=LISTENING, busy=False, lastError="",
                        lastResult="你说：" + text + "\n迷你时光：" + reply)
            return
        if time.monotonic() - self.last_turn > 120:
            self.history.clear()
        themes = voice_themes(os.environ) if allow_themes else None
        command = basic_clock_action(text, allow_themes, themes) if clock_actions else None
        if last_music_question:
            command = {"action": "last_music"}
        reply = ""
        display_completed = False
        if command is None:
            options = {"allow_alarm": True, "long_reply": True}
            if allow_display or allow_themes:
                options.update(allow_display=allow_display, display_themes=themes)
            if clock_actions:
                options["clock_actions"] = True
            if allow_music:
                options["allow_music"] = True
            self.update(message="DeepSeek 正在组织回答…")
            reply, command = companion_reply(text, self.history, **options)
        if command is not None:
            action = command.get("action")
            if action == "session_end":
                self.send("session_end")
                self.wait_for("session_ended")
                self.history.clear()
                self.last_turn = 0.0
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
            elif action in ("brightness", "theme"):
                reply, display_completed = self.change_display(command, themes)
            else:
                reply = self.schedule(command)
        if display_completed:
            self.history.clear()
            self.last_turn = 0.0
        else:
            self.history = (self.history + [
                {"role": "user", "content": text}, {"role": "assistant", "content": reply},
            ])[-4:]
            self.last_turn = time.monotonic()
        self.update(message="正在合成和播报语音…")
        for paragraph in speech_paragraphs(reply):
            alibaba_speech.speak(host, key, paragraph, self.play, max_reply=None)
        self.finish_playback(follow_up and not display_completed)
        self.update(message=LISTENING, busy=False, lastError="",
                    lastResult="你说：" + text + "\n迷你时光：" + reply)

    def run(self):
        self.send("ready")
        self.update(message=LISTENING, busy=False)
        while True:
            frame = self.receive()
            if isinstance(frame, dict) and frame["type"] == "start":
                try:
                    self.run_turn(allow_display=frame.get("display") is True,
                                  allow_themes=frame.get("themes") is True,
                                  allow_music=frame.get("music") is True,
                                  follow_up=frame.get("follow_up") is True,
                                  clock_actions=frame.get("clock_actions") is True)
                except alibaba_speech.NoSpeechDetected:
                    self.send("ready")
                    self.update(message=LISTENING, busy=False, lastError="", lastResult="")
                except PlaybackCancelled:
                    self.send("ready")
                    self.update(message=LISTENING, busy=False, lastError="")
                except (ValueError, TimeoutError) as error:
                    self.send("error", message=str(error)[:100])
                    self.send("ready")
                    self.update(message=LISTENING, busy=False, lastError=str(error))
                except OSError:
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
