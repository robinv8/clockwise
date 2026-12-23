"""Local Clockwise companion powered by DeepSeek."""
import argparse
import ipaddress
import json
import os
import threading
import time
import http.client
import re
import urllib.request
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError

from device_voice import ClockVoice, ButtonTimeout
import alibaba_speech
import voice_key
import qwen_realtime
from voice_network import connect_tcp

MAX_RECORDING = 1024 * 1024
PORT = 8766
PAGE = Path(__file__).with_name("voice.html")
CLOCK = "http://clockwise.local"
DEEPSEEK = "https://api.deepseek.com"
ALARM_TOOL = {
    "type": "function",
    "function": {
        "name": "set_alarm",
        "description": "只有用户明确要求设置闹钟且时间清楚时才调用；时间含糊时先问清楚。",
        "parameters": {
            "type": "object",
            "properties": {
                "minute": {"type": "integer", "minimum": 0, "maximum": 1439,
                           "description": "24 小时制自午夜起的分钟数，例如早上七点是 420"},
                "seconds": {"type": "integer", "enum": [30, 60],
                            "description": "响铃时长，未指定时用 30"},
                "repeat": {"type": "integer", "enum": [0, 1, 2],
                           "description": "0 一次，1 工作日，2 每天，未指定时用 0"},
                "day": {"type": "string", "enum": ["next", "today", "tomorrow"],
                        "description": "next 表示下一次匹配时间；重复闹钟用 next"},
            },
            "required": ["minute", "seconds", "repeat", "day"],
            "additionalProperties": False,
        },
    },
}
BRIGHTNESS_TOOL = {
    "type": "function",
    "function": {
        "name": "set_brightness",
        "description": "明确要求调整时钟屏幕亮度时使用。'亮一点'是 adjust +15，'暗一点'是 adjust -15。",
        "parameters": {
            "type": "object",
            "properties": {
                "mode": {"type": "string", "enum": ["set", "adjust"]},
                "percent": {"type": "integer", "minimum": -100, "maximum": 100,
                            "description": "set 为 0 到 100 的亮度；adjust 为有正负号的百分点变化"},
            },
            "required": ["mode", "percent"],
            "additionalProperties": False,
        },
    },
}


class VoiceHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host, **kwargs):
        super().__init__(host, **kwargs)
        self._create_connection = connect_tcp


class VoiceHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, request):
        return self.do_open(VoiceHTTPSConnection, request, context=self._context)


CLOUD_OPENER = urllib.request.build_opener(VoiceHTTPSHandler())


def cloud(path, body):
    request = urllib.request.Request(DEEPSEEK + path, data=body, headers={
        "Authorization": "Bearer " + os.environ["DEEPSEEK_API_KEY"],
        "Content-Type": "application/json",
    })
    with CLOUD_OPENER.open(request, timeout=35) as response:
        return response.read(2 * MAX_RECORDING + 1)


def payload(data):
    return json.dumps(data, ensure_ascii=False).encode()


def companion_reply(text, history, allow_alarm=False, *, long_reply=False,
                    allow_display=False, display_themes=None, clock_actions=False, allow_music=False):
    rule = (
        "你是迷你时光，一个家里的床头时钟助手。用自然、友善的简体中文陪孩子聊天、答简单问题或讲微型故事。"
        "内容适龄，不索取个人信息，不要求保密，不声称自己是人或家人的替代品。"
        "孩子说遇到危险或身体不舒服时，建议马上找身边可信的大人。别虚构已完成的动作。"
    )
    if long_reply:
        rule += "用适合朗读的口语。问答长短随问题决定，故事要讲完整。"
    else:
        rule += "每次只说一两句，建议 30 个汉字以内，适合扬声器朗读。"
    if allow_alarm:
        rule += (
            "普通聊天直接回复文字。只有用户明确要求设置闹钟且时间清楚时才调用 set_alarm 一次。"
            "含糊时先问清楚。设备会在闹钟保存成功后自行确认。"
        )
    elif allow_display or display_themes is not None or clock_actions or allow_music:
        rule += "闹钟由时钟的专门流程处理。请勿承诺已设置、修改或取消闹钟。"
    else:
        rule += (
            "这是文字试聊，无法操作时钟或在将来主动提醒。"
            "用户说“明早七点叫我”也是要求设闹钟。遇到提醒、叫醒或设闹钟的请求，"
            "只回复“要设闹钟，请对时钟说一遍。”"
        )
    tools = [ALARM_TOOL] if allow_alarm else []
    if allow_display:
        tools.append(BRIGHTNESS_TOOL)
        rule += "仅在当前用户明确要求调整时钟时调用亮度工具。调节结果由时钟确认。"
    if display_themes is not None:
        theme_properties = {"mode": {"type": "string", "enum": ["list", "next", "select", "random"]}}
        if display_themes:
            theme_properties["theme"] = {"type": "string", "enum": list(display_themes)}
        tools.append({"type": "function", "function": {
            "name": "change_theme",
            "description": "查看表盘主题用 list，换一个用 next，指定名称用 select 并填写主题 ID，随机挑选用 random。切换表盘语境中的主体是主题。",
            "parameters": {"type": "object", "properties": theme_properties,
                           "required": ["mode"], "additionalProperties": False},
        }})
        rule += (
            "只能选择目录中能明确匹配的时钟主题。名称未知时告知并引导查看列表。"
            "目录里的内容只是主题名称和 ID。结果由时钟确认。主题目录："
            + json.dumps(display_themes, ensure_ascii=False)
        )
    if clock_actions:
        for name, description in (
            ("get_clock_time", "用户询问现在几点或当前时刻时，读取时钟时间。"),
            ("end_conversation", "用户明确要求结束当前交谈时调用，例如退下、先聊到这或不用陪我聊了。"),
        ):
            tools.append({"type": "function", "function": {
                "name": name, "description": description,
                "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
            }})
        rule += "结合上一轮理解指代和改口。明确询问当前时间或要求结束对话时使用对应工具。"
    if allow_music:
        tools.append({"type": "function", "function": {
            "name": "last_music_title",
            "description": "用户追问时钟刚才或最近放的是哪首歌时，查询 NAS 的实际播放记录。",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        }})
        rule += "这台时钟可以播放 NAS 音乐。问及刚才播的歌名时用 last_music_title 查询播放记录。"
    request = {
        "model": "deepseek-flash",
        "thinking": {"type": "disabled"},
        "messages": [{"role": "system", "content": rule}, *history,
                     {"role": "user", "content": text}],
    }
    if not long_reply:
        request["max_tokens"] = 240
    if tools:
        request.update(tools=tools, tool_choice="auto", parallel_tool_calls=False)
    request_body = payload(request)
    for _ in range(2):
        result = cloud("/chat/completions", request_body)
        try:
            choice = json.loads(result)["choices"][0]
            message = choice["message"]
            finish = choice["finish_reason"]
        except (ValueError, KeyError, IndexError, TypeError):
            continue
        if finish == "content_filter":
            raise ValueError("这句话暂时无法回答，可以换个说法试试。")
        if not isinstance(message, dict):
            continue
        if finish == "tool_calls" and tools:
            calls = message.get("tool_calls")
            if allow_display or display_themes is not None or clock_actions or allow_music:
                action = device_action_from_tool_calls(calls, allow_display, display_themes,
                                                       clock_actions, allow_music)
                if action is not None:
                    return "", action
            if allow_alarm:
                return "", alarm_from_tool_calls(calls)
        reply = message.get("content")
        if finish == "stop" and not message.get("tool_calls") and isinstance(reply, str) and reply.strip():
            return reply.strip()[:None if long_reply else 60], None
    raise ValueError("DeepSeek 未返回可播报的回复，请再说一次。")


def device_action_from_tool_calls(calls, allow_display, themes, clock_actions, allow_music):
    if not isinstance(calls, list) or len(calls) != 1:
        raise ValueError("请一次只发一个时钟指令。")
    try:
        call = calls[0]
        function = call["function"]
        if call["type"] != "function":
            raise TypeError
        name = function["name"]
        settings = json.loads(function["arguments"])
        if not isinstance(settings, dict):
            raise TypeError
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("时钟指令的参数不完整，请再说一次。") from error

    mode = settings.get("mode")
    if allow_music and name == "last_music_title":
        if settings:
            raise ValueError("查询上一首歌不需要额外参数。")
        return {"action": "last_music"}
    if clock_actions and name in ("get_clock_time", "end_conversation"):
        if settings:
            raise ValueError("这个指令不需要额外参数。")
        return {"action": "clock_time" if name == "get_clock_time" else "session_end"}
    if name == "set_brightness" and allow_display:
        percent = settings.get("percent")
        if set(settings) == {"mode", "percent"} and type(percent) is int and (
            (mode == "set" and 0 <= percent <= 100)
            or (mode == "adjust" and -100 <= percent <= 100 and percent != 0)
        ):
            return {"action": "brightness", "mode": mode, "percent": percent}
        raise ValueError("请说一个 0 到 100 的亮度百分比，或说亮一点、暗一点。")
    if name == "change_theme" and themes is not None:
        if set(settings) == {"mode"} and mode in ("list", "next", "random"):
            return {"action": "theme", "mode": mode}
        theme = settings.get("theme")
        if set(settings) == {"mode", "theme"} and mode == "select" and isinstance(theme, str) and theme in themes:
            return {"action": "theme", "mode": mode, "theme": theme}
        raise ValueError("请说出目录里的主题名称，或说换下一个主题。")
    return None


def alarm_from_tool_calls(calls):
    if not isinstance(calls, list) or len(calls) != 1:
        raise ValueError("请一次只设置一个闹钟。")
    try:
        call = calls[0]
        function = call["function"]
        if call["type"] != "function" or function["name"] != ALARM_TOOL["function"]["name"]:
            raise ValueError("Unexpected alarm tool")
        settings = json.loads(function["arguments"])
    except (ValueError, KeyError, TypeError) as error:
        raise ValueError("DeepSeek 返回的闹钟参数不完整，请再说一次时间。") from error
    return validate_alarm(settings)


def validate_alarm(result):
    if not isinstance(result, dict):
        raise ValueError("无效的闹钟设置。")
    minute, seconds, repeat, day = (
        result.get("minute"), result.get("seconds"), result.get("repeat"), result.get("day")
    )
    if (type(minute) is not int or not 0 <= minute < 1440
            or type(seconds) is not int or seconds not in (30, 60)
            or type(repeat) is not int or repeat not in (0, 1, 2)
            or day not in ("next", "today", "tomorrow")
            or (repeat != 0 and day != "next")):
        raise ValueError("请指定时间，以及 30 秒或 1 分钟的响铃时长。")
    return {"minute": minute, "seconds": seconds, "repeat": repeat, "day": day}


def start_date(alarm, now):
    if alarm["day"] == "next":
        return 0
    requested = now + timedelta(days=alarm["day"] == "tomorrow")
    if alarm["day"] == "today" and alarm["minute"] <= now.hour * 60 + now.minute:
        raise ValueError("今天的这个时间已过，请重新选时间。")
    return int(requested.strftime("%Y%m%d"))


def save_alarm(alarm, now, request_alarm):
    date = start_date(alarm, now)
    state = json.loads(request_alarm())
    if not state.get("available"):
        raise ValueError("时钟固件报告扬声器不可用。")
    slot = next((n for n, item in enumerate(state["alarms"]) if not item["enabled"]), None)
    if slot is None:
        raise ValueError("四个闹钟都已启用，请先在设备设置页停用一个。")
    if date and "firstDate" not in state["alarms"][slot]:
        raise ValueError("请先更新时钟固件，旧版不能保存闹钟日期。")
    settings = {key: alarm[key] for key in ("minute", "seconds", "repeat")}
    request_alarm(payload(dict(settings, slot=slot, enabled=True, firstDate=date)))
    hour, minute = divmod(alarm["minute"], 60)
    day = {"today": "今天", "tomorrow": "明天", "next": ""}[alarm["day"]]
    return f"已设置{day}{hour}点{minute:02d}分的闹钟，响铃{alarm['seconds']}秒。"


def qwen_config():
    host = os.environ.get("QWEN_REALTIME_HOST", "")
    key = os.environ.get("DASHSCOPE_API_KEY", "")
    return (host, key) if key else None


def provider_ready():
    return bool(qwen_config() and os.environ.get("DEEPSEEK_API_KEY"))


def setup_message():
    if qwen_config():
        return "百炼语音已配置。请填写 DeepSeek API Key。"
    if os.environ.get("DEEPSEEK_API_KEY"):
        return "DeepSeek 已配置。请填写百炼 API Key。"
    return "请填写百炼和 DeepSeek 的 API Key。"


class VoiceJob:
    def __init__(self):
        self.lock = threading.Lock()
        self.busy = False
        self.message = setup_message()
        self.last_result = ""
        self.last_error = ""
        self.history = []
        self.last_turn = 0

    def update(self, message):
        with self.lock:
            self.message = message

    def report_error(self, message):
        with self.lock:
            self.message = self.last_error = message

    def status(self):
        with self.lock:
            return {"configured": provider_ready(),
                    "provider": "deepseek-bailian" if provider_ready() else "",
                    "bailianConfigured": bool(qwen_config()),
                    "deepseekConfigured": bool(os.environ.get("DEEPSEEK_API_KEY")),
                    "qwenHost": os.environ.get("QWEN_REALTIME_HOST", ""),
                    "busy": self.busy, "message": self.message, "lastResult": self.last_result,
                    "lastError": self.last_error}

    def configure(self, data):
        key = data.get("key")
        if not isinstance(key, str) or not re.fullmatch(r"[!-~]{12,512}", key):
            raise ValueError("请输入有效的 API Key。")
        with self.lock:
            try:
                voice_key.save(key)
            except OSError:
                raise ValueError("无法加密保存 DeepSeek Key，请检查本机用户目录。") from None
            os.environ["DEEPSEEK_API_KEY"] = key
            running = self.busy
        if not running:
            if provider_ready():
                self.start()
            else:
                self.update(setup_message())

    def configure_qwen(self, data):
        host = data.get("host", "")
        qwen_realtime.endpoint(host)
        host = host.strip().lower()
        key = data.get("key")
        if not isinstance(key, str) or not re.fullmatch(r"[!-~]{12,512}", key):
            raise ValueError("请输入有效的百炼 API Key。")
        with self.lock:
            try:
                voice_key.save(json.dumps({"host": host, "key": key}), filename="qwen-realtime.dpapi")
            except OSError:
                raise ValueError("无法在本机加密保存百炼配置。") from None
            os.environ.update({"QWEN_REALTIME_HOST": host, "DASHSCOPE_API_KEY": key})
            running = self.busy
        if not running:
            if provider_ready():
                self.start()
            else:
                self.update(setup_message())

    def start(self):
        with self.lock:
            if self.busy:
                raise ValueError("已有一个语音任务。")
            if not provider_ready():
                raise ValueError("请先填写百炼和 DeepSeek 的 API Key。")
            self.busy = True
            self.message = "正在连接时钟…"
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        try:
            while provider_ready():
                delay = self.run()
                time.sleep(delay)
        finally:
            with self.lock:
                self.busy = False

    def run(self):
        saved = None
        try:
            with ClockVoice(CLOCK) as device:
                device.request("arm", b"")
                try:
                    device.wait_for_recording(self.update)
                    self.update("正在录音并识别，说完后会自动结束。")
                    host, key = qwen_config()
                    text = alibaba_speech.transcribe(host, key, device.capture_chunks(),
                                                    device.stop_recording)
                    self.update("DeepSeek 正在组织回答…")
                    if time.monotonic() - self.last_turn > 120:
                        self.history.clear()
                    try:
                        answer, alarm = companion_reply(text, self.history, allow_alarm=True)
                    except (HTTPError, URLError, OSError, KeyError, IndexError, TypeError) as error:
                        code = f"（HTTP {error.code}）" if isinstance(error, HTTPError) else ""
                        raise ValueError(f"DeepSeek 对话失败{code}，请检查 Key、额度和网络。") from None
                    if alarm is not None:
                        try:
                            saved = save_alarm(alarm, datetime.now(), device.request_alarm)
                        except (OSError, http.client.HTTPException) as error:
                            raise ValueError("连接时钟的闹钟接口失败，请稍后再试。") from error
                        answer = saved
                    self.history = (self.history + [
                        {"role": "user", "content": text}, {"role": "assistant", "content": answer}
                    ])[-4:]
                    self.last_turn = time.monotonic()
                    self.update("正在合成和播报语音…")
                    alibaba_speech.speak(host, key, answer, device.queue_audio)
                    device.finish_reply()
                    device.wait_for_playback()
                except Exception:
                    device.cancel()
                    raise
            with self.lock:
                self.last_result = "你说：" + text + "\n迷你时光：" + answer
                self.message = "时钟已播报回答。"
                self.last_error = ""
            return 0
        except ButtonTimeout:
            return 0.5
        except (HTTPError, URLError, OSError, KeyError, IndexError, TypeError, http.client.HTTPException):
            self.report_error(saved + " 播报失败。" if saved else
                              "连接时钟或模型失败，请检查时钟、局域网和 API Key。")
        except ValueError as error:
            self.report_error(saved + " 播报失败。 " + str(error) if saved else str(error))
        return 4


JOB = VoiceJob()


class VoiceHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 15
    allow_configuration = True

    def current_status(self):
        return JOB.status()

    def local_host(self):
        return self.headers.get("Host") == f"127.0.0.1:{PORT}"

    def reply(self, status, data, kind="application/json; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self.local_host():
            self.reply(403, b"{}")
        elif self.path == "/":
            self.reply(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/status":
            self.reply(200, payload(self.current_status()))
        else:
            self.reply(404, b"{}")

    def do_POST(self):
        if (not self.local_host() or self.headers.get("Origin") != f"http://127.0.0.1:{PORT}"
                or self.headers.get("X-Clockwise-Voice") != "1"):
            self.close_connection = True
            return self.reply(403, b"{}")
        if not self.allow_configuration and self.path != "/chat":
            self.close_connection = True
            return self.reply(404, b"{}")
        try:
            was_closed = self.close_connection
            self.close_connection = True
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 1024:
                raise ValueError("请求为空或太长。")
            body = self.rfile.read(size)
            if len(body) != size:
                raise ValueError("请求未发送完整。")
            self.close_connection = was_closed
            data = json.loads(body)
            if not isinstance(data, dict):
                raise ValueError("无效的请求。")
            if self.path == "/qwen-key":
                JOB.configure_qwen(data)
            elif self.path == "/key":
                JOB.configure(data)
            elif self.path == "/listen":
                JOB.start()
            elif self.path == "/chat":
                if not os.environ.get("DEEPSEEK_API_KEY"):
                    raise ValueError("请先配置 DeepSeek API Key。")
                message = data.get("message")
                if not isinstance(message, str) or not 1 <= len(message.strip()) <= 180:
                    raise ValueError("请输入 1 到 180 个字符。")
                answer, _ = companion_reply(message.strip(), ())
                return self.reply(200, payload({"reply": answer}))
            else:
                return self.reply(404, b"{}")
            self.reply(200, b"{}")
        except ValueError as error:
            self.reply(400, payload({"error": str(error)}))
        except (OSError, URLError, HTTPError, KeyError, IndexError, TypeError):
            self.reply(502, payload({"error": "DeepSeek 请求失败，请检查账号额度、Key 和网络。"}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clock-ip", type=ipaddress.IPv4Address, help="替代 clockwise.local")
    args = parser.parse_args()
    if args.clock_ip is not None:
        if not args.clock_ip.is_private or args.clock_ip.is_loopback:
            parser.error("只支持局域网设备 IPv4")
        CLOCK = f"http://{args.clock_ip}"
    if not os.environ.get("DEEPSEEK_API_KEY"):
        try:
            saved_key = voice_key.load()
        except (OSError, UnicodeError):
            saved_key = ""
            JOB.update("无法读取已保存的 Key，请重新填写。")
        if saved_key:
            os.environ["DEEPSEEK_API_KEY"] = saved_key
    if not qwen_config():
        try:
            stored_qwen = voice_key.load(filename="qwen-realtime.dpapi")
            if stored_qwen:
                config = json.loads(stored_qwen)
                qwen_realtime.endpoint(config["host"])
                os.environ.update({"QWEN_REALTIME_HOST": config["host"], "DASHSCOPE_API_KEY": config["key"]})
        except (OSError, ValueError, KeyError, TypeError):
            JOB.update("无法读取保存的百炼配置，请重新填写。")
    if provider_ready():
        JOB.start()
    else:
        JOB.update(setup_message())
    print(f"http://127.0.0.1:{PORT}/", flush=True)
    with ThreadingHTTPServer(("127.0.0.1", PORT), VoiceHandler) as server:
        server.serve_forever()
