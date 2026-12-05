"""Local Mandarin speech processing for the Clockwise bridge."""
import io
import os
import wave
from functools import lru_cache
from pathlib import Path

from device_voice import MAX_REPLY, RECORD_RATE


def model_root():
    root = os.environ.get("CLOCKWISE_VOICE_MODELS")
    if not root:
        raise ValueError("电脑还没有配置本地语音模型目录。")
    return Path(root)


@lru_cache(maxsize=1)
def recognizer():
    from faster_whisper import WhisperModel

    folder = model_root() / "whisper"
    if not (folder / "model.bin").is_file():
        raise ValueError("本机中文语音识别模型还没有准备好。")
    return WhisperModel(str(folder), device="cpu", compute_type="int8", local_files_only=True)


def transcribe(wav):
    import numpy as np

    with wave.open(io.BytesIO(wav), "rb") as recording:
        if (recording.getnchannels(), recording.getsampwidth(), recording.getframerate()) != (1, 2, RECORD_RATE):
            raise ValueError("录音格式必须是 16 kHz 单声道 PCM。")
        pcm = recording.readframes(recording.getnframes())
    waveform = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
    segments, _ = recognizer().transcribe(waveform, language="zh", beam_size=3,
                                          vad_filter=True, condition_on_previous_text=False)
    text = "".join(segment.text for segment in segments).strip()
    if not text or not any(character.isalnum() for character in text):
        raise ValueError("没听清，请再说一次。")
    return text[:180]


@lru_cache(maxsize=1)
def synthesizer():
    from piper import PiperVoice

    path = model_root() / "piper" / "zh_CN-huayan-medium.onnx"
    if not path.is_file():
        raise ValueError("本机中文播报语音还没有准备好。")
    return PiperVoice.load(path)


def speak(text):
    import av
    from piper import SynthesisConfig

    for pace in (1.0, 0.85, 0.72):
        pcm = bytearray()
        resampler = av.AudioResampler(format="s16", layout="mono", rate=24000)
        for chunk in synthesizer().synthesize(text, SynthesisConfig(length_scale=pace)):
            raw = chunk.audio_int16_bytes
            frame = av.AudioFrame(format="s16", layout="mono", samples=len(raw) // 2)
            frame.sample_rate = chunk.sample_rate
            frame.planes[0].update(raw)
            for converted in resampler.resample(frame):
                pcm.extend(bytes(converted.planes[0])[:converted.samples * 2])
        if pcm:
            for converted in resampler.resample(None):
                pcm.extend(bytes(converted.planes[0])[:converted.samples * 2])
        if 0 < len(pcm) <= MAX_REPLY:
            return bytes(pcm)
    raise ValueError("这段回复超过时钟当前能播放的长度，请试一条更短的问题。")
