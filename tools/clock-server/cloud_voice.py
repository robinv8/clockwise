"""Clockwise device-initiated voice service."""

import argparse
import hmac
import ipaddress
import json
import os
import re
import ssl
import threading
import time
from datetime import datetime
from http import HTTPStatus
from http.server import ThreadingHTTPServer

import alibaba_speech
from voice import PORT as DASHBOARD_PORT, VoiceHandler, companion_reply, qwen_config, save_alarm

DEVICE_PATH = "/device"
AUDIO_FRAME = 2048
PLAYBACK_WINDOW = 32768
DISCONNECTED = "等待时钟连接语音服务…"
LISTENING = "时钟已连接。直接说「你好小智」，然后说你的问题。"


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
                if kind == "credit":
                    return frame
            elif frame["type"] == kind:
                return frame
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

    def run_turn(self):
        self.pending_audio = 0
        self.update(message="已唤醒，正在识别语音…", busy=True)
        host, key = qwen_config()
        text = alibaba_speech.transcribe(host, key, self.capture(), lambda: self.send("stop"),
                                         transcript_limit=None, start_timeout=12)
        text = re.sub(r"^你好[，,\s]*小智[，,。！!\s]*", "", text)
        if not text:
            raise ValueError("唤醒后请接着说你的问题。")
        self.update(message="DeepSeek 正在组织回答…")
        if time.monotonic() - self.last_turn > 120:
            self.history.clear()
        reply, alarm = companion_reply(text, self.history, allow_alarm=True, long_reply=True)
        if alarm is not None:
            reply = self.schedule(alarm)
        self.history = (self.history + [
            {"role": "user", "content": text}, {"role": "assistant", "content": reply},
        ])[-4:]
        self.last_turn = time.monotonic()
        self.update(message="正在合成和播报语音…")
        for paragraph in speech_paragraphs(reply):
            alibaba_speech.speak(host, key, paragraph, self.play, max_reply=None)
        self.send("finish")
        self.wait_for("played")
        if self.pending_audio:
            raise ValueError("时钟没有确认完整播报。")
        self.update(message=LISTENING, busy=False, lastError="",
                    lastResult="你说：" + text + "\n迷你时光：" + reply)

    def run(self):
        self.send("ready")
        self.update(message=LISTENING, busy=False)
        while True:
            frame = self.receive()
            if isinstance(frame, dict) and frame["type"] == "start":
                try:
                    self.run_turn()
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
