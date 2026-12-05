import json
import unittest
from collections import deque
from pathlib import Path
from tempfile import TemporaryDirectory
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
    def test_background_without_clear_speech_returns_to_ready_silently(self):
        link = DeviceLink(['{"type":"start"}'])
        session = cloud_voice.DeviceSession(link)
        session.dashboard = cloud_voice.Dashboard()
        with patch.object(cloud_voice, "qwen_config", return_value=("", "test")), \
                patch.object(cloud_voice.alibaba_speech, "transcribe",
                             side_effect=cloud_voice.alibaba_speech.NoSpeechDetected("没有听到说话。")) as asr, \
                patch.object(cloud_voice.alibaba_speech, "speak") as speak, \
                patch.object(cloud_voice, "companion_reply") as reply:
            with self.assertRaises(IndexError):
                session.run()
        self.assertEqual(link.sent, [{"type": "ready"}, {"type": "ready"}])
        self.assertEqual(asr.call_args.kwargs["start_timeout"], 8)
        self.assertFalse(session.dashboard.state["busy"])
        self.assertEqual(session.dashboard.state["lastError"], "")
        speak.assert_not_called()
        reply.assert_not_called()

    def test_artist_not_found_names_the_query_and_records_the_reply(self):
        link = DeviceLink(['{"type":"played"}'])
        session = cloud_voice.DeviceSession(link)
        session.dashboard = cloud_voice.Dashboard()
        text = "播放周杰伦的歌曲。"
        reply = "NAS 曲库里没有找到与「周杰伦」匹配的歌曲。"
        with patch.object(cloud_voice, "qwen_config", return_value=("", "test")), \
                patch.object(cloud_voice.alibaba_speech, "transcribe", return_value=text), \
                patch.object(cloud_voice.alibaba_speech, "speak") as speak, \
                patch.object(cloud_voice, "find_track", return_value=None) as find, \
                patch.object(cloud_voice, "companion_reply") as model:
            session.run_turn(allow_music=True, follow_up=True)
        find.assert_called_once_with("周杰伦")
        model.assert_not_called()
        self.assertEqual(speak.call_args.args[2], reply)
        self.assertEqual(session.dashboard.status()["lastResult"], f"你说：{text}\n迷你时光：{reply}")
        self.assertEqual(link.sent[-1], {"type": "follow_up"})

    def test_reports_last_acknowledged_song_across_sessions(self):
        with TemporaryDirectory() as directory, patch.dict(
                cloud_voice.os.environ, {"CLOCKWISE_MUSIC_HISTORY": str(Path(directory, "last-track.json"))}):
            first = DeviceLink(['{"type":"credit","bytes":2}', '{"type":"played"}'])
            second = DeviceLink(['{"type":"played"}'])

            def transcribe(host, key, frames, on_end, **options):
                on_end()
                return next(transcripts)

            transcripts = iter(("播放音乐。", "你找的是哪个音乐？"))
            track = Path("淘汰-陈奕迅.mp3")
            with patch.object(cloud_voice, "qwen_config", return_value=("", "test")), \
                    patch.object(cloud_voice.alibaba_speech, "transcribe", side_effect=transcribe), \
                    patch.object(cloud_voice.alibaba_speech, "speak") as speak, \
                    patch.object(cloud_voice, "find_track", return_value=track) as find, \
                    patch.object(cloud_voice, "track_audio", return_value=(chunk for chunk in (bytes(2),))), \
                    patch.object(cloud_voice, "companion_reply") as model:
                cloud_voice.DeviceSession(first).run_turn(allow_music=True)
                cloud_voice.DeviceSession(second).run_turn(allow_music=True, follow_up=True)

            find.assert_called_once_with("")
            model.assert_not_called()
            self.assertEqual(speak.call_args.args[2], "刚才播放的是《淘汰》。")
            self.assertEqual(second.sent[-1], {"type": "follow_up"})

    def test_follow_up_can_switch_theme_and_close_the_turn(self):
        link = DeviceLink(map(json.dumps, [
            {"type": "clock_time_result", "minute": 1093}, {"type": "played"},
            {"type": "display_result", "ok": True, "theme": "simple"},
            {"type": "display_result", "ok": True}, {"type": "played"},
            {"type": "session_ended"},
        ]))
        session = cloud_voice.DeviceSession(link)
        transcripts = iter(("你好小智，现在几点？", "帮我随机切换一个主体。", "小智，退下吧。"))

        def transcribe(host, key, chunks, on_end, **kwargs):
            on_end()
            return next(transcripts)

        with patch.object(cloud_voice, "qwen_config", return_value=("", "test")), \
                patch.object(cloud_voice.alibaba_speech, "transcribe", side_effect=transcribe), \
                patch.object(cloud_voice.alibaba_speech, "speak") as speak, \
                patch.object(cloud_voice, "voice_themes", return_value={"simple": "简约", "stars": "星空"}), \
                patch.object(cloud_voice, "companion_reply") as model:
            for _ in range(3):
                session.run_turn(allow_themes=True, follow_up=True, clock_actions=True)

        model.assert_not_called()
        self.assertEqual([call.args[2] for call in speak.call_args_list],
                         ["现在是18点13分。", "已切换到「星空」主题。"])
        self.assertEqual(link.sent, [
            {"type": "stop"}, {"type": "clock_time_get"}, {"type": "finish"}, {"type": "follow_up"},
            {"type": "stop"}, {"type": "display", "action": "theme_get"},
            {"type": "display", "action": "theme_set", "theme": "stars"},
            {"type": "finish"}, {"type": "stop"}, {"type": "session_end"},
        ])
        self.assertEqual(session.history, [])

    def test_music_request_does_not_capture_story_requests(self):
        self.assertIsNone(cloud_voice.music_query("我想听一个故事"))
        self.assertEqual(cloud_voice.music_query("帮我播放 NAS 中的音乐吧。"), "")
        self.assertEqual(cloud_voice.music_query("播放周杰伦的歌"), "周杰伦")
        self.assertEqual(cloud_voice.music_query("可以给我来首歌吗？"), "")

    def test_music_request_streams_pcm_with_playback_credits(self):
        audio = bytes(cloud_voice.AUDIO_FRAME * 20)
        credits = ['{"type":"credit","bytes":4096}'] * 10
        link = DeviceLink([*credits, '{"type":"played"}'])
        session = cloud_voice.DeviceSession(link)

        def transcribe(host, key, frames, on_end, **options):
            on_end()
            return "播放音乐。"

        with patch.object(cloud_voice, "qwen_config", return_value=("", "test")), \
                patch.object(cloud_voice.alibaba_speech, "transcribe", side_effect=transcribe), \
                patch.object(cloud_voice, "find_track", return_value=Path("song.wav")) as find, \
                patch.object(cloud_voice, "track_audio", return_value=(chunk for chunk in (audio,))), \
                patch.object(cloud_voice, "companion_reply") as model:
            session.run_turn(allow_music=True)

        find.assert_called_once_with("")
        model.assert_not_called()
        self.assertEqual(link.sent[:2], [{"type": "stop"}, {"type": "music_start"}])
        self.assertEqual(b"".join(link.sent[2:-1]), audio)
        self.assertEqual(link.sent[-1], {"type": "finish"})
        self.assertEqual(session.pending_audio, 0)

    def test_music_cancel_releases_decoder_and_returns_to_listening(self):
        link = DeviceLink(['{"type":"start","music":true}', '{"type":"cancel"}'])
        session = cloud_voice.DeviceSession(link)
        decoder_closed = []

        def audio():
            try:
                yield bytes(cloud_voice.PLAYBACK_WINDOW + cloud_voice.AUDIO_FRAME)
            finally:
                decoder_closed.append(True)

        with patch.object(cloud_voice, "qwen_config", return_value=("", "test")), \
                patch.object(cloud_voice.alibaba_speech, "transcribe", return_value="来首歌"), \
                patch.object(cloud_voice, "find_track", return_value=Path("song.wav")), \
                patch.object(cloud_voice, "track_audio", return_value=audio()):
            with self.assertRaises(IndexError):  # The fake link has no more turns.
                session.run()
        self.assertEqual(decoder_closed, [True])
        self.assertEqual(link.sent[-1], {"type": "ready"})
        self.assertNotIn("error", [frame["type"] for frame in link.sent if isinstance(frame, dict)])

    def test_wake_words_and_fillers_return_silently_to_the_clock_face(self):
        for text in ("你好小智", "你好，小志。", "你好小致！你好小智，嗯。", "啊。"):
            with self.subTest(text=text):
                link = DeviceLink(['{"type":"start","follow_up":true}'])
                session = cloud_voice.DeviceSession(link)
                session.dashboard = cloud_voice.Dashboard()
                session.dashboard.update(lastResult="上一轮")

                def recognize(host, key, chunks, on_end, **kwargs):
                    on_end()
                    return text

                with patch.object(cloud_voice, "qwen_config", return_value=("", "test")), \
                        patch.object(cloud_voice.alibaba_speech, "transcribe", side_effect=recognize), \
                        patch.object(cloud_voice.alibaba_speech, "speak") as speak, \
                        patch.object(cloud_voice, "companion_reply") as model:
                    with self.assertRaises(IndexError):
                        session.run()

                self.assertEqual(link.sent, [{"type": "ready"}, {"type": "stop"}, {"type": "ready"}])
                self.assertEqual(session.dashboard.state["lastResult"], "")
                speak.assert_not_called()
                model.assert_not_called()

    def test_homophone_wake_prefix_keeps_the_command_after_it(self):
        link = DeviceLink(['{"type":"clock_time_result","minute":600}', '{"type":"played"}'])
        session = cloud_voice.DeviceSession(link)
        with patch.object(cloud_voice, "qwen_config", return_value=("", "test")), \
                patch.object(cloud_voice.alibaba_speech, "transcribe", return_value="你好，小志，现在几点？"), \
                patch.object(cloud_voice.alibaba_speech, "speak") as speak, \
                patch.object(cloud_voice, "companion_reply") as model:
            session.run_turn(clock_actions=True)
        model.assert_not_called()
        self.assertEqual(link.sent, [{"type": "clock_time_get"}, {"type": "finish"}])
        self.assertEqual(speak.call_args.args[2], "现在是10点整。")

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
            session.run_turn(follow_up=True)

        model.assert_called_once_with(transcript, [], allow_alarm=True, long_reply=True)
        self.assertEqual("".join(paragraphs), reply)
        self.assertEqual(link.sent[0], {"type": "stop"})
        self.assertEqual(b"".join(link.sent[1:-2]), audio)
        self.assertEqual(link.sent[-2:], [{"type": "finish"}, {"type": "follow_up"}])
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

    def test_brightness_confirms_the_level_the_device_applied(self):
        link = DeviceLink(['{"type":"display_result","ok":true,"percent":100}'])
        session = cloud_voice.DeviceSession(link)
        action = {"action": "brightness", "mode": "adjust", "percent": 15}
        self.assertEqual(session.change_display(action, None), ("亮度已调到百分之100。", True))
        self.assertEqual(link.sent, [{"type": "display", **action}])

    def test_next_theme_wraps_from_the_current_device_theme(self):
        link = DeviceLink(['{"type":"display_result","ok":true,"theme":"stars"}',
                           '{"type":"display_result","ok":true}'])
        session = cloud_voice.DeviceSession(link)
        self.assertEqual(session.change_display({"action": "theme", "mode": "next"},
                                                {"simple": "简约", "stars": "星空"}),
                         ("已切换到「简约」主题。", True))
        self.assertEqual(link.sent, [{"type": "display", "action": "theme_get"},
                                     {"type": "display", "action": "theme_set", "theme": "simple"}])

    def test_random_theme_does_not_reapply_the_only_loaded_theme(self):
        link = DeviceLink(['{"type":"display_result","ok":true,"theme":"stars"}'])
        session = cloud_voice.DeviceSession(link)
        reply, completed = session.change_display({"action": "theme", "mode": "random"}, {"stars": "星空"})
        self.assertIn("已经在用", reply)
        self.assertTrue(completed)
        self.assertEqual(link.sent, [{"type": "display", "action": "theme_get"}])

    def test_theme_load_failure_is_spoken_without_claiming_success(self):
        link = DeviceLink(['{"type":"display_result","ok":false}'])
        session = cloud_voice.DeviceSession(link)
        self.assertEqual(session.change_display({"action": "theme", "mode": "select", "theme": "stars"},
                                                {"stars": "星空"}),
                         ("「星空」主题暂时加载失败，当前表盘继续显示。", False))

    def test_failed_theme_keeps_follow_up_open_for_retry(self):
        link = DeviceLink(['{"type":"display_result","ok":false}', '{"type":"played"}'])
        session = cloud_voice.DeviceSession(link)
        with patch.object(cloud_voice, "qwen_config", return_value=("", "test")), \
                patch.object(cloud_voice.alibaba_speech, "transcribe", return_value="换成霓虹数字"), \
                patch.object(cloud_voice.alibaba_speech, "speak"), \
                patch.object(cloud_voice, "voice_themes", return_value={"neon": "霓虹数字"}):
            session.run_turn(allow_themes=True, follow_up=True, clock_actions=True)
        self.assertEqual(link.sent[-2:], [{"type": "finish"}, {"type": "follow_up"}])

    def test_configured_theme_catalog_uses_labels_and_excludes_invalid_ids(self):
        with TemporaryDirectory() as directory:
            Path(directory, "stars.json").write_text('{"name":"星空"}', encoding="utf-8")
            self.assertEqual(cloud_voice.voice_themes({"CLOCK_THEME_DIR": directory,
                                                     "CLOCK_THEME_IDS": "stars, simple, ../outside"}),
                             {"stars": "星空", "simple": "simple"})

    def test_theme_commands_use_catalog_names_without_the_model(self):
        themes = {"neon": "霓虹数字", "blocks": "我的世界风格",
                  "hyrule": "海拉鲁经典", "thin": "海拉鲁细字"}
        examples = [
            ("小智，换成霓虹数字时钟", {"mode": "select", "theme": "neon"}),
            ("把表盘换成我的世界主题时钟", {"mode": "select", "theme": "blocks"}),
            ("请切换到海拉鲁经典", {"mode": "select", "theme": "hyrule"}),
            ("现在有几个主体？", {"mode": "list"}),
            ("切换主题", {"mode": "next"}),
            ("帮我随机切换一个主题", {"mode": "random"}),
        ]
        for phrase, action in examples:
            with self.subTest(phrase=phrase):
                self.assertEqual(cloud_voice.basic_clock_action(phrase, True, themes),
                                 {"action": "theme", **action})
        self.assertIsNone(cloud_voice.basic_clock_action("换成未知主题", True, themes))
        self.assertIsNone(cloud_voice.basic_clock_action("换成霓虹数字", False, themes))

    def test_display_tool_arguments_are_validated_before_device_calls(self):
        def response(name, **arguments):
            return voice.payload({"choices": [{"finish_reason": "tool_calls", "message": {"tool_calls": [{
                "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)},
            }]}}]})

        with patch.object(voice, "cloud", return_value=response("change_theme", mode="select", theme="stars")) as model:
            self.assertEqual(voice.companion_reply("切成星空", (), allow_display=True, display_themes={"stars": "星空"}),
                             ("", {"action": "theme", "mode": "select", "theme": "stars"}))
            self.assertIn("星空", json.loads(model.call_args.args[1])["messages"][0]["content"])
        with patch.object(voice, "cloud", return_value=response("change_theme", mode="select", theme="invented")):
            with self.assertRaises(ValueError):
                voice.companion_reply("换主题", (), display_themes={"stars": "星空"})
        with patch.object(voice, "cloud", return_value=response("set_brightness", mode="set", percent=True)):
            with self.assertRaises(ValueError):
                voice.companion_reply("调亮点", (), allow_display=True)
        with patch.object(voice, "cloud", return_value=response("change_theme", mode="random")):
            self.assertEqual(voice.companion_reply("随便挑一张表盘换上", (), display_themes={"stars": "星空"}),
                             ("", {"action": "theme", "mode": "random"}))
        with patch.object(voice, "cloud", return_value=response("get_clock_time")):
            self.assertEqual(voice.companion_reply("离今晚还早吗？先报下现在的时间", (), clock_actions=True),
                             ("", {"action": "clock_time"}))
        with patch.object(voice, "cloud", return_value=response("end_conversation", reason="bye")):
            with self.assertRaises(ValueError):
                voice.companion_reply("不用陪我聊了", (), clock_actions=True)


if __name__ == "__main__":
    unittest.main()
