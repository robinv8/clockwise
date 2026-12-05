"""Transport for Clockwise board audio. This module has no cloud dependencies."""
import http.client
import io
import secrets
import time
import wave
from urllib.parse import urlsplit
from voice_network import connect_tcp

RECORD_RATE = 16000
MAX_CAPTURE = RECORD_RATE * 2 * 5
MAX_REPLY = 24000 * 2 * 8


class ButtonTimeout(Exception):
    """No physical button press arrived before the current arm window ended."""


def wav_recording(pcm):
    if len(pcm) < RECORD_RATE or len(pcm) > MAX_CAPTURE or len(pcm) % 2 or not any(pcm):
        raise ValueError("时钟没有录到足够的声音。")
    stream = io.BytesIO()
    with wave.open(stream, "wb") as recording:
        recording.setnchannels(1)
        recording.setsampwidth(2)
        recording.setframerate(RECORD_RATE)
        recording.writeframes(pcm)
    return stream.getvalue()


class ClockVoice:
    def __init__(self, origin):
        address = urlsplit(origin)
        self.connection = http.client.HTTPConnection(address.hostname, address.port or 80, timeout=5)
        self.connection._create_connection = connect_tcp
        self.token = secrets.token_hex(16)
        self.reply_bytes = 0
        self.last_response = 0.0

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.connection.close()

    def request(self, path, body=None, expected=204, *, keep_alive=True):
        method = "GET" if body is None else "POST"
        headers = {"Connection": "keep-alive" if keep_alive else "close"}
        if path == "alarms":
            url = "/api/alarms"
            headers.update({"X-Clockwise-Alarm": "1", "Content-Type": "application/json"})
        else:
            url = "/api/voice/" + path
            headers.update({"X-Clockwise-Voice": self.token, "Content-Type": "application/octet-stream"})
        # The firmware expires an idle keep-alive socket after 15 seconds.
        if self.connection.sock is not None and time.monotonic() - self.last_response >= 14:
            self.connection.close()
        try:
            self.connection.request(method, url, body=body, headers=headers)
            response = self.connection.getresponse()
            if response.length is None or response.length > 4096:
                self.connection.close()
                raise ValueError("时钟返回了无效的语音数据。")
            data = response.read()
        except (OSError, http.client.HTTPException) as error:
            self.connection.close()
            route = path.split("?", 1)[0]
            raise ValueError(f"连接时钟失败（{route}），请确认时钟仍在局域网。") from error
        self.last_response = time.monotonic()
        if response.status == 503:
            raise ValueError("时钟报告板载麦克风不可用，请检查固件和 PSRAM。")
        if response.status == 204 and path.startswith("capture?"):
            return None
        if response.status == 409 and path.startswith("capture?"):
            raise ValueError("时钟录音不可用，请确认已更新支持流式语音的固件。")
        if response.status != expected:
            raise ValueError(f"时钟语音接口 {path.split('?', 1)[0]} 返回 HTTP {response.status}。")
        return data

    def wait_for_recording(self, update):
        update("按一下时钟上的 BOOT 键，然后对着时钟说话。")
        deadline = time.monotonic() + 65
        while time.monotonic() < deadline:
            state = self.request("state", expected=200)
            if state in (b"recording", b"ready"):
                return
            time.sleep(0.1)
        raise ButtonTimeout()

    def capture_chunks(self):
        offset = 0
        while offset <= MAX_CAPTURE:
            chunk = self.request(f"capture?offset={offset}", expected=200)
            if chunk == b"":
                return
            if chunk is not None:
                if len(chunk) % 2:
                    raise ValueError("时钟录音格式无效。")
                offset += len(chunk)
                if offset > MAX_CAPTURE:
                    break
            yield chunk
            if chunk is None or len(chunk) < 4096:
                time.sleep(0.04)
        raise ValueError("时钟录音超出长度限制。")

    def stop_recording(self):
        self.request("stop", b"")

    def request_alarm(self, data=None):
        return self.request("alarms", data, expected=200 if data is None else 204)

    def queue_audio(self, pcm):
        if not pcm or len(pcm) % 2 or self.reply_bytes + len(pcm) > MAX_REPLY:
            raise ValueError("模型语音回复长度无效。")
        for offset in range(0, len(pcm), 1536):
            chunk = pcm[offset:offset + 1536]
            self.request("reply", chunk)
            if not self.reply_bytes:
                self.request("play-stream", b"")
            self.reply_bytes += len(chunk)

    def finish_reply(self):
        self.request("finish", b"")

    def wait_for_playback(self):
        deadline = time.monotonic() + self.reply_bytes / (24000 * 2) + 1
        while time.monotonic() < deadline:
            if self.request("state", expected=200) == b"idle":
                return
            time.sleep(0.15)
        raise ValueError("等待时钟播报完成超时。")

    def cancel(self):
        try:
            self.request("cancel", b"", keep_alive=False)
        except (OSError, ValueError, http.client.HTTPException):
            pass
