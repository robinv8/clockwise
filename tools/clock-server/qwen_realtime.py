"""One push-to-talk turn using Alibaba Cloud's Qwen Omni Realtime API."""
import base64
import io
import json
import re
import time
import wave

from device_voice import MAX_CAPTURE, MAX_REPLY, RECORD_RATE

MODEL = "qwen3.8-omni-flash-realtime"
SHARED_MODEL = "qwen3.5-omni-plus-realtime"
SHARED_HOST = "dashscope.aliyuncs.com"
INSTRUCTIONS = (
    "你是迷你时光，一个家庭床头时钟的语音助手。"
    "用适龄、自然的简体中文聊天或讲微型故事，每次回答最多25个汉字。"
    "不要索取个人信息或要求保密。遇到危险或身体不舒服时建议找可信的大人。"
    "当前只能聊天，用户要求设置闹钟等设备操作时，说明没有执行。"
)


def endpoint(host):
    if not isinstance(host, str):
        raise ValueError("请输入百炼业务空间的 API Host。")
    host = host.strip().lower()
    if not host:
        return f"wss://{SHARED_HOST}/api-ws/v1/realtime?model={SHARED_MODEL}"
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,62})\.(?:cn-beijing|ap-southeast-1)\.maas\.aliyuncs\.com", host):
        raise ValueError("请填写百炼控制台的专属 API Host，只填域名。")
    return f"wss://{host}/api-ws/v1/realtime?model={MODEL}"


def extract_pcm(wav):
    with wave.open(io.BytesIO(wav), "rb") as recording:
        if (recording.getnchannels(), recording.getsampwidth(),
                recording.getframerate()) != (1, 2, RECORD_RATE):
            raise ValueError("千问录音格式必须是 16 kHz 单声道 PCM。")
        pcm = recording.readframes(recording.getnframes())
    if not pcm or len(pcm) % 2 or len(pcm) > MAX_CAPTURE:
        raise ValueError("录音为空或超过设备限制。")
    return pcm


def exchange(socket, pcm, *, shared=False):
    deadline = time.monotonic() + 45

    def send(event, **data):
        socket.send(json.dumps({"type": event, **data}, ensure_ascii=False))

    def receive():
        timeout = deadline - time.monotonic()
        if timeout <= 0:
            raise TimeoutError("等待千问响应超时。")
        event = json.loads(socket.recv(timeout=timeout))
        if event["type"] == "error":
            code = str(event.get("error", {}).get("code") or "unknown")
            code = re.sub(r"[^A-Za-z0-9._-]", "", code)[:64] or "unknown"
            raise ValueError(f"千问返回错误（{code}）。")
        return event

    def until(name):
        while receive()["type"] != name:
            pass

    until("session.created")
    input_format = {"type": "pcm", "sample_rate": RECORD_RATE}
    if not shared:
        input_format.update(sample_format="s16le", channels=1,
                            packing="interleaved", channel_layout="mono")
    send("session.update", session={
        "modalities": ["text", "audio"], "turn_detection": None,
        "instructions": INSTRUCTIONS,
        "audio": {
            "input": {"format": input_format},
            "output": {"voice": "Tina", "format": {"type": "pcm", "sample_rate": 24000}},
        },
    })
    until("session.updated")
    for offset in range(0, len(pcm), 3200):
        send("input_audio_buffer.append",
             audio=base64.b64encode(pcm[offset:offset + 3200]).decode("ascii"))
    send("input_audio_buffer.commit")
    until("input_audio_buffer.committed")
    send("response.create")

    audio = bytearray()
    transcript = []
    while True:
        event = receive()
        kind = event["type"]
        if kind == "response.audio.delta":
            audio.extend(base64.b64decode(event["delta"], validate=True))
            if len(audio) > MAX_REPLY:
                raise ValueError("千问回复超过时钟当前的 8 秒播报上限，请试一句更短的话。")
        elif kind == "response.audio_transcript.delta":
            transcript.append(event.get("delta", ""))
        elif kind == "response.audio_transcript.done" and event.get("transcript"):
            transcript = [event["transcript"]]
        elif kind == "response.done":
            if event.get("response", {}).get("status", "completed") != "completed":
                details = event["response"].get("status_details") or {}
                error = details.get("error") or {}
                code = re.sub(r"[^A-Za-z0-9._-]", "", str(error.get("code") or details.get("reason") or "unknown"))[:64]
                raise ValueError(f"千问未完成语音回复（{code or 'unknown'}）。")
            break
    if not audio or len(audio) % 2:
        raise ValueError("千问未返回可播报的音频。")
    return "".join(transcript).strip(), bytes(audio)


def respond(host, key, wav):
    from websockets.exceptions import WebSocketException
    from websockets.sync.client import connect

    pcm = extract_pcm(wav)
    try:
        with connect(endpoint(host), additional_headers={"Authorization": f"Bearer {key}"},
                     open_timeout=12, close_timeout=2, max_size=1024 * 1024) as socket:
            return exchange(socket, pcm, shared=not host.strip())
    except WebSocketException as error:
        response = getattr(error, "response", None)
        status = getattr(response, "status_code", None)
        if status in (401, 403):
            raise ValueError("千问鉴权失败，请核对 API Key、业务空间与模型开通状态。") from None
        if status:
            raise ValueError(f"千问 WebSocket 握手返回 HTTP {status}。") from None
        raise ValueError("千问 WebSocket 连接中断，请检查网络。") from None
