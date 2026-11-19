import json
import unittest
from collections import deque
from unittest.mock import patch

import cloud_voice
import voice


class DeviceLink:
    def __init__(self, frames=()):
        self.incoming = deque(frames)
        self.sent = []

    def send(self, frame):
        self.sent.append(frame if isinstance(frame, bytes) else json.loads(frame))

    def recv(self, *, timeout=None):
        return self.incoming.popleft()


class CloudVoiceTests(unittest.TestCase):
    def test_cloud_turn_streams_past_old_limits_with_playback_credits(self):
        recording_frames = [bytes(2048)] * 100
        audio = b"\x01\x00" * 240000
        credits = [json.dumps({"type": "credit", "bytes": 4096})] * (len(audio) // 4096)
        if len(audio) % 4096:
            credits.append(json.dumps({"type": "credit", "bytes": len(audio) % 4096}))
        link = DeviceLink([*recording_frames, *credits, '{"type":"played"}'])
        session = cloud_voice.DeviceSession(link)
        transcript = "连续说完一段长话。" * 30
        reply = "这是一个完整的长故事。" * 30
        paragraphs = []

        def transcribe(host, key, frames, on_end, *, transcript_limit, start_timeout):
            self.assertIsNone(transcript_limit)
            self.assertEqual([next(frames) for _ in recording_frames], recording_frames)
            on_end()
            return transcript

        def synthesize(host, key, text, send_audio, *, max_reply):
            self.assertIsNone(max_reply)
            paragraphs.append(text)
            if len(paragraphs) == 1:
                send_audio(audio)

        with patch.object(cloud_voice, "qwen_config", return_value=("", "test")), \
                patch.object(cloud_voice.alibaba_speech, "transcribe", side_effect=transcribe), \
                patch.object(cloud_voice.alibaba_speech, "speak", side_effect=synthesize), \
                patch.object(cloud_voice, "companion_reply", return_value=(reply, None)) as model:
            session.run_turn()

        model.assert_called_once_with(transcript, [], allow_alarm=True, long_reply=True)
        self.assertEqual("".join(paragraphs), reply)
        self.assertEqual(link.sent[0], {"type": "stop"})
        self.assertEqual(b"".join(link.sent[1:-1]), audio)
        self.assertEqual(link.sent[-1], {"type": "finish"})
        self.assertEqual(session.pending_audio, 0)

    def test_alarm_uses_clock_date_and_waits_for_storage_ack(self):
        state = {"type": "alarm_state", "date": 20261119, "minute": 780, "available": True,
                 "alarms": [{"enabled": True}, {"enabled": False, "firstDate": 0}]}
        link = DeviceLink(map(json.dumps, [state, {"type": "alarm_saved", "ok": True}]))
        session = cloud_voice.DeviceSession(link)
        alarm = {"minute": 420, "seconds": 30, "repeat": 0, "day": "tomorrow"}
        self.assertIn("明天7点00分", session.schedule(alarm))
        self.assertEqual(link.sent, [{"type": "alarm_get"}, {"type": "alarm_save", "settings": {
            "slot": 1, "enabled": True, "minute": 420, "seconds": 30, "repeat": 0, "firstDate": 20261120,
        }}])

    def test_long_reply_has_no_application_character_or_token_cap(self):
        reply = "这是一个完整的长故事。" * 34
        result = voice.payload({"choices": [{"finish_reason": "stop", "message": {"content": reply}}]})
        with patch.object(voice, "cloud", return_value=result) as cloud:
            self.assertEqual(voice.companion_reply("讲个长故事", (), long_reply=True), (reply, None))
        self.assertNotIn("max_tokens", json.loads(cloud.call_args.args[1]))


if __name__ == "__main__":
    unittest.main()
