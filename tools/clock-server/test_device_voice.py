import io
import unittest
import wave
from unittest.mock import Mock, patch

import device_voice
import alibaba_speech
import voice
from voice_network import connect_with_port_retry


class DeviceVoiceTests(unittest.TestCase):
    def test_port_exhaustion_retries_with_independent_port(self):
        exhausted = OSError("out of dynamic ports")
        exhausted.winerror = 10048
        connect = Mock(side_effect=[exhausted, "connected"])
        with patch("voice_network.randbelow", return_value=7):
            self.assertEqual(connect_with_port_retry(connect, "destination"), "connected")
        self.assertEqual(connect.call_args.kwargs, {"source_address": ("0.0.0.0", 35007)})

    def test_other_socket_errors_are_not_retried(self):
        connect = Mock(side_effect=TimeoutError)
        with self.assertRaises(TimeoutError):
            connect_with_port_retry(connect, "destination")
        connect.assert_called_once_with("destination")

    def test_recording_is_mono_16khz_wav(self):
        audio = device_voice.wav_recording(b"\x01\x00" * 16000)
        with wave.open(io.BytesIO(audio), "rb") as result:
            self.assertEqual((result.getnchannels(), result.getframerate()), (1, 16000))
            self.assertEqual(result.readframes(1), b"\x01\x00")
        with self.assertRaises(ValueError):
            device_voice.wav_recording(bytes(32000))

    def test_playback_upload_preserves_binary_and_bounds(self):
        with device_voice.ClockVoice("http://clockwise.local") as device:
            with patch.object(device, "request") as request:
                sample = b"\x00\x01" * 1000
                device.queue_audio(sample)
                device.queue_audio(b"\x02\x00")
                device.finish_reply()
                self.assertEqual([call.args[0] for call in request.call_args_list],
                                 ["reply", "play-stream", "reply", "reply", "finish"])
                self.assertEqual(b"".join(call.args[1] for call in request.call_args_list),
                                 sample + b"\x02\x00")
                request.reset_mock()
                with self.assertRaises(ValueError):
                    device.queue_audio(b"\x00")
                request.assert_not_called()

    def test_live_capture_keeps_same_offset_when_no_frame_is_ready(self):
        with device_voice.ClockVoice("http://clockwise.local") as device:
            with patch.object(device, "request", side_effect=[None, b"\x01\x00", b""]) as request, \
                    patch.object(device_voice.time, "sleep"):
                self.assertEqual(list(device.capture_chunks()), [None, b"\x01\x00"])
                self.assertEqual([call.args[0] for call in request.call_args_list],
                                 ["capture?offset=0", "capture?offset=0", "capture?offset=2"])

    def test_alarm_uses_the_voice_connection_with_alarm_headers(self):
        with device_voice.ClockVoice("http://clockwise.local") as device:
            with patch.object(device.connection, "request") as request, \
                    patch.object(device.connection, "getresponse") as getresponse:
                getresponse.return_value.length = 0
                getresponse.return_value.status = 204
                getresponse.return_value.read.return_value = b""
                device.request_alarm(b"{}")
                request.assert_called_once_with("POST", "/api/alarms", body=b"{}", headers={
                    "Connection": "keep-alive", "X-Clockwise-Alarm": "1", "Content-Type": "application/json",
                })

    def test_vad_ends_upload_before_recording_limit(self):
        events = []

        def chunks():
            events.append("first chunk")
            yield b"\x01\x00"
            self.fail("capture should stop after the VAD event")

        class Session:
            def send(self, kind, **fields):
                events.append(kind)
                if kind == "session.update":
                    self_settings = fields["session"]
                    assert self_settings["turn_detection"]["type"] == "server_vad"
                    assert self_settings["turn_detection"]["threshold"] == 0.35

            def receive(self, *, wait=True):
                assert not wait
                return {"type": "input_audio_buffer.speech_stopped"}

            def until(self, *kinds):
                if "conversation.item.input_audio_transcription.completed" in kinds:
                    return {"type": "conversation.item.input_audio_transcription.completed",
                            "transcript": "明早七点叫我"}
                return {"type": kinds[0]}

        self.assertEqual(alibaba_speech.recognize(Session(), chunks(), lambda: events.append("stop")),
                         "明早七点叫我")
        self.assertEqual(events, ["session.update", "first chunk", "input_audio_buffer.append",
                                  "session.finish", "stop"])

    def test_synthesis_delivers_audio_before_response_done(self):
        frames = []

        class Session:
            def send(self, kind, **fields):
                pass

            def until(self, *kinds):
                if "response.audio.delta" not in kinds:
                    return {"type": kinds[0]}
                if not frames:
                    return {"type": "response.audio.delta", "delta": "AQA="}
                return {"type": "response.done"}

        alibaba_speech.synthesize(Session(), "你好", frames.append)
        self.assertEqual(frames, [b"\x01\x00"])

    def test_device_pipeline_saves_before_playing(self):
        job = voice.VoiceJob()
        events = []
        class FakeClock:
            def __init__(self, origin):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *_):
                pass
            def request(self, endpoint, body, **kwargs):
                events.append(endpoint)
            def wait_for_recording(self, update):
                events.append("capture")
            def capture_chunks(self):
                yield b"\x01\x00"
            def stop_recording(self):
                events.append("stop")
            def request_alarm(self, data=None):
                pass
            def queue_audio(self, pcm):
                events.append("speak")
            def finish_reply(self):
                events.append("finish")
            def wait_for_playback(self):
                events.append("played")
        def save(*args):
            events.append("save")
            return "闹钟已保存"
        def transcribe(host, key, chunks, on_end):
            list(chunks)
            on_end()
            return "明早七点"
        with patch.object(voice, "ClockVoice", FakeClock), \
                patch.object(voice, "qwen_config", return_value=("", "test-key")), \
                patch.object(voice.alibaba_speech, "transcribe", side_effect=transcribe), \
                patch.object(voice, "companion_reply", return_value=("", {})), patch.object(voice, "save_alarm", save), \
                patch.object(voice.alibaba_speech, "speak",
                             side_effect=lambda host, key, text, on_audio: on_audio(b"\x00\x00")):
            job.run()
        self.assertEqual(events, ["arm", "capture", "stop", "save", "speak", "finish", "played"])
        self.assertIn("闹钟已保存", job.status()["lastResult"])


if __name__ == "__main__":
    unittest.main()
