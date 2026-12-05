"""Bailian realtime speech recognition and synthesis for Clockwise."""
import base64
import json
import re
import time
from urllib.parse import urlsplit
from uuid import uuid4

from device_voice import MAX_REPLY, RECORD_RATE
from qwen_realtime import endpoint
from voice_network import connect_with_port_retry

ASR_MODEL = "qwen3-asr-flash-realtime"
TTS_MODEL = "qwen3-tts-flash-realtime"
ASR_VAD_THRESHOLD = 0.35


class NoSpeechDetected(ValueError):
    pass


class SpeechSession:
    def __init__(self, socket, label):
        self.socket = socket
        self.label = label

    def send(self, kind, **fields):
        self.socket.send(json.dumps({"event_id": uuid4().hex, "type": kind, **fields}, ensure_ascii=False))

    def receive(self, *, wait=True):
        try:
            event = json.loads(self.socket.recv(timeout=35 if wait else 0))
        except TimeoutError:
            if not wait:
                return None
            raise ValueError(f"百炼{self.label}超时。") from None
        except (ValueError, UnicodeError) as error:
            raise ValueError(f"百炼{self.label}返回了无效数据，请再试一次。") from error
        if not isinstance(event, dict) or not isinstance(event.get("type"), str):
            raise ValueError(f"百炼{self.label}返回了无效数据，请再试一次。")
        if event["type"] == "error":
            error = event.get("error", {})
            code = re.sub(r"[^A-Za-z0-9._-]", "", str(error.get("code") or "unknown"))[:64]
            raise ValueError(f"百炼{self.label}失败（{code or 'unknown'}）。")
        return event

    def until(self, *kinds):
        while True:
            event = self.receive()
            if event["type"] in kinds:
                return event


def run_speech(host, key, model, label, exchange, *args):
    from websockets.exceptions import WebSocketException
    from websockets.sync.client import connect

    domain = urlsplit(endpoint(host)).netloc
    url = f"wss://{domain}/api-ws/v1/realtime?model={model}"
    try:
        with connect_with_port_retry(connect, url, additional_headers={"Authorization": f"Bearer {key}"},
                                     open_timeout=12, close_timeout=2, max_size=1024 * 1024) as socket:
            return exchange(SpeechSession(socket, label), *args)
    except (WebSocketException, OSError) as error:
        status = getattr(getattr(error, "response", None), "status_code", None)
        suffix = f"（HTTP {status}）" if status else ""
        raise ValueError(f"百炼{label}连接失败{suffix}，请检查 Key、地域或网络。") from None


def recognize(session, chunks, on_end, transcript_limit=180, start_timeout=None):
    session.until("session.created")
    session.send("session.update", session={
        "input_audio_format": "pcm", "sample_rate": RECORD_RATE,
        "input_audio_transcription": {"language": "zh"},
        "turn_detection": {"type": "server_vad", "silence_duration_ms": 850, "threshold": ASR_VAD_THRESHOLD},
    })
    session.until("session.updated")
    waiting_since = time.monotonic()
    heard_speech = False
    for chunk in chunks:
        if chunk:
            session.send("input_audio_buffer.append", audio=base64.b64encode(chunk).decode("ascii"))
        event = session.receive(wait=False)
        while event is not None and event["type"] != "input_audio_buffer.speech_stopped":
            if event["type"] == "input_audio_buffer.speech_started":
                heard_speech = True
            event = session.receive(wait=False)
        if event is not None:
            break
        if not heard_speech and start_timeout is not None and time.monotonic() - waiting_since >= start_timeout:
            raise NoSpeechDetected("唤醒后没有听到说话。")
    session.send("session.finish")
    on_end()
    event = session.until("conversation.item.input_audio_transcription.completed",
                          "conversation.item.input_audio_transcription.failed", "session.finished")
    if event["type"].endswith(".failed"):
        raise ValueError("百炼未能识别这段录音，请再说一次。")
    if event["type"] != "session.finished":
        session.until("session.finished")
    text = event.get("transcript", "").strip()
    if not any(character.isalnum() for character in text):
        raise NoSpeechDetected("没听清，请再说一次。")
    return text[:transcript_limit]


def synthesize(session, text, on_audio, max_reply=MAX_REPLY):
    session.until("session.created")
    session.send("session.update", session={
        "mode": "commit", "voice": "Cherry", "language_type": "Chinese",
        "response_format": "pcm", "sample_rate": 24000,
    })
    session.until("session.updated")
    session.send("input_text_buffer.append", text=text)
    session.send("input_text_buffer.commit")
    size = 0
    partial_sample = b""
    while True:
        event = session.until("response.audio.delta", "response.done")
        if event["type"] == "response.done":
            status = event.get("response", {}).get("status", "completed")
            if status != "completed":
                raise ValueError("百炼未完成语音合成。")
            break
        audio = base64.b64decode(event["delta"], validate=True)
        size += len(audio)
        if max_reply is not None and size > max_reply:
            raise ValueError("回复超过时钟目前的 8 秒播报上限。")
        audio = partial_sample + audio
        complete = len(audio) - len(audio) % 2
        partial_sample = audio[complete:]
        if complete:
            on_audio(audio[:complete])
    session.send("session.finish")
    session.until("session.finished")
    if not size or partial_sample:
        raise ValueError("百炼没有返回有效的播报音频。")


def transcribe(host, key, chunks, on_end, *, transcript_limit=180, start_timeout=None):
    return run_speech(host, key, ASR_MODEL, "语音识别", recognize, chunks, on_end,
                      transcript_limit, start_timeout)


def speak(host, key, text, on_audio, *, max_reply=MAX_REPLY):
    run_speech(host, key, TTS_MODEL, "语音合成", synthesize, text, on_audio, max_reply)
