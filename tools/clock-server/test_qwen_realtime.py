import base64
import json
import os
import unittest
from unittest.mock import patch

from device_voice import wav_recording
import qwen_realtime
import voice


class FakeSocket:
    def __init__(self, events):
        self.events = iter(events)
        self.sent = []

    def send(self, message):
        self.sent.append(json.loads(message))

    def recv(self, timeout):
        return json.dumps(next(self.events))


class QwenRealtimeTests(unittest.TestCase):
    def test_pcm_round_trip(self):
        data = b"\x01\x02" * 10000
        pcm = qwen_realtime.extract_pcm(wav_recording(data))
        result = b"\x03\x04" * 100
        socket = FakeSocket([
            {"type": "session.created"}, {"type": "session.updated"},
            {"type": "input_audio_buffer.committed"},
            {"type": "response.audio.delta", "delta": base64.b64encode(result).decode()},
            {"type": "response.audio_transcript.done", "transcript": "你好，小恐龙。"},
            {"type": "response.done", "response": {"status": "completed"}},
        ])
        self.assertEqual(qwen_realtime.exchange(socket, pcm), ("你好，小恐龙。", result))
        self.assertEqual(socket.sent[0]["session"]["audio"]["output"]["format"]["sample_rate"], 24000)
        self.assertIsNone(socket.sent[0]["session"]["turn_detection"])
        self.assertEqual(b"".join(base64.b64decode(e["audio"]) for e in socket.sent[1:-2]), data)
        self.assertEqual([e["type"] for e in socket.sent[-2:]],
                         ["input_audio_buffer.commit", "response.create"])

    def test_key_only_uses_shared_model_and_compatible_audio(self):
        self.assertEqual(qwen_realtime.endpoint(""),
                         "wss://dashscope.aliyuncs.com/api-ws/v1/realtime?model=qwen3.5-omni-plus-realtime")
        socket = FakeSocket([
            {"type": "session.created"}, {"type": "session.updated"},
            {"type": "input_audio_buffer.committed"},
            {"type": "response.audio.delta", "delta": "AQI="},
            {"type": "response.done"},
        ])
        self.assertEqual(qwen_realtime.exchange(socket, b"\x01\x02", shared=True), ("", b"\x01\x02"))
        self.assertEqual(socket.sent[0]["session"]["audio"]["input"]["format"],
                         {"type": "pcm", "sample_rate": 16000})

    def test_page_can_configure_with_only_a_key(self):
        job = voice.VoiceJob()
        with patch.dict(os.environ, {}, clear=True), patch.object(voice.voice_key, "save"), \
                patch.object(job, "start") as start:
            job.configure_qwen({"key": "fake-key-for-only-tests"})
            self.assertTrue(job.status()["bailianConfigured"])
            self.assertFalse(job.status()["configured"])
            self.assertEqual(voice.qwen_config(), ("", "fake-key-for-only-tests"))
            start.assert_not_called()
            job.configure({"key": "fake-deepseek-key-for-tests"})
            self.assertEqual(job.status()["provider"], "deepseek-bailian")
            start.assert_called_once()

    def test_rejects_non_bailian_host_and_server_error(self):
        self.assertIn("qwen3.8-omni-flash-realtime",
                      qwen_realtime.endpoint("workspace.cn-beijing.maas.aliyuncs.com"))
        with self.assertRaises(ValueError):
            qwen_realtime.endpoint("workspace.cn-beijing.maas.aliyuncs.com.evil.example")
        with self.assertRaisesRegex(ValueError, "invalid_api_key"):
            qwen_realtime.exchange(FakeSocket([
                {"type": "error", "error": {"code": "invalid_api_key"}},
            ]), b"\x01\x02")


if __name__ == "__main__":
    unittest.main()
