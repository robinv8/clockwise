import json
import threading
import unittest
from collections import deque
from pathlib import Path
from unittest.mock import patch
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

import cloud_voice
from voice_intent import alarm_intent, level_intent


def slot(minute=420, enabled=False, revision=0, day=20261216):
    return dict(minute=minute, enabled=enabled, revision=revision, repeat=0, seconds=30,
                firstDate=day if enabled else 0, nextDate=day if enabled else 0)


class Device:
    """A transcript link with independently mutable persisted alarm slots."""

    def __init__(self):
        self.frames = deque()
        self.sent = []
        self.alarms = [slot() for _ in range(4)]
        self.theme = "first"
        self.theme_updates = []
        self.volume = 45
        self.brightness = 50
        self.date = 20261215
        self.mode = "normal"

    def send(self, raw):
        if isinstance(raw, bytes):
            self.frames.append({"type": "credit", "bytes": len(raw)})
            return
        request = json.loads(raw)
        self.sent.append(request)
        kind = request["type"]
        if kind == "alarm_get":
            self.frames.append({"type": "alarm_state", "date": self.date, "minute": 1320,
                                "available": True, "alarms": [item.copy() for item in self.alarms]})
        if kind == "alarm_save":
            settings = request["settings"].copy()
            index = settings.pop("slot")
            revision = settings.pop("revision")
            accepted = self.mode not in ("fail", "timeout") and self.alarms[index]["revision"] == revision
            if accepted:
                settings["revision"] = (revision + 1) & 0xFFFFFF
                settings["nextDate"] = settings["firstDate"] if settings["enabled"] else 0
                self.alarms[index] = settings
            if self.mode not in ("lost_ack", "timeout"):
                self.frames.append({"type": "alarm_saved", "ok": accepted, "requestId": request["requestId"]})
        if kind == "clock_time_get":
            self.frames.append({"type": "clock_time_result", "minute": 1320})
        if kind == "display":
            action = request["action"]
            result = {"type": "display_result", "ok": True}
            if action == "theme_get":
                result["theme"] = self.theme
            elif action == "theme_set":
                self.theme = request["theme"]
                self.theme_updates.append(self.theme)
                result["theme"] = self.theme
            else:
                amount = request["percent"]
                value = amount if request["mode"] == "set" else getattr(self, action) + amount
                setattr(self, action, value)
                result["percent"] = value
            self.frames.append(result)
        if kind == "finish":
            self.frames.append({"type": "played"})
        if kind == "session_end":
            self.frames.append({"type": "session_ended"})

    def recv(self, timeout=None):
        if not self.frames:
            raise TimeoutError()
        return json.dumps(self.frames.popleft())


class MiniTimeDialogueTests(unittest.TestCase):
    def setUp(self):
        self.device = Device()
        self.session = cloud_voice.DeviceSession(self.device)
        self.session.dashboard = cloud_voice.Dashboard()
        self.enterContext(patch.object(cloud_voice, "qwen_config", return_value=("", "test")))
        self.asr = self.enterContext(patch.object(cloud_voice.alibaba_speech, "transcribe"))
        self.tts = self.enterContext(patch.object(cloud_voice.alibaba_speech, "speak"))
        self.find = self.enterContext(patch.object(cloud_voice, "find_track", return_value=None))
        self.model = self.enterContext(patch.object(cloud_voice, "companion_reply", return_value=("故事", None)))
        self.enterContext(patch.object(cloud_voice, "voice_themes",
                                      return_value={"first": "第一张", "next": "第二张", "final": "第三张"}))

    def turn(self, text, continued=True):
        self.asr.return_value = text
        self.session.run_turn(allow_display=True, allow_themes=True, allow_music=True, follow_up=True,
                              clock_actions=True, alarm_edit=True, volume=True, continued=continued)
        return self.session.dashboard.state["lastResult"]

    def test_one_wake_clock_random_next_brightness_exit(self):
        self.assertIn("22点整", self.turn("你好小志，现在几点", False))
        self.assertIn("已切换", self.turn("随机换个主题"))
        self.assertIn("已切换", self.turn("再换一个"))
        first, second = self.device.theme_updates
        self.assertNotEqual(first, "first")
        self.assertNotEqual(first, second)
        self.assertIn("40", self.turn("这个好，暗一点"))
        self.assertEqual(self.device.brightness, 40)
        self.turn("退下")
        self.assertEqual(self.device.sent[-1], {"type": "session_end"})
        self.assertEqual(sum(frame["type"] == "follow_up" for frame in self.device.sent), 4)
        self.assertEqual(self.tts.call_count, 1)  # Only the time needs speech.
        self.assertIsNone(self.session.last_action)
        self.turn("再换一个", False)
        self.assertEqual(len(self.device.theme_updates), 2)

    def test_create_edit_query_and_cancel_same_slot(self):
        self.device.alarms[2] = unrelated = slot(600, True, 10, 20261217)
        self.assertIn("12月16日7点00", self.turn("明早七点叫我", False))
        self.assertIn("7点30", self.turn("改成七点半"))
        self.assertIn("7点30", self.turn("明天几点叫我"))
        self.assertIn("已取消", self.turn("取消刚才那个"))
        self.assertEqual([item for item in self.device.alarms if item["enabled"]], [unrelated])
        writes = [entry for entry in self.device.sent if entry["type"] == "alarm_save"]
        self.assertEqual([item["settings"]["slot"] for item in writes], [0, 0, 0])
        self.assertEqual([item["settings"]["revision"] for item in writes], [0, 1, 2])

    def test_classifies_level_story_and_music_before_title_matching(self):
        self.assertIn("55", self.turn("放大一点声音", False))
        self.assertIn("40", self.turn("放低一点亮度"))
        self.assertIn("故事", self.turn("放个故事给我听"))
        for speech in ("播放下一首", "换一首"):
            self.assertIn("你想听", self.turn(speech))
        self.find.assert_not_called()
        self.assertEqual(self.model.call_count, 1)
        self.assertEqual(level_intent("音量调到百分之三十")["percent"], 30)
        self.assertEqual(alarm_intent("工作日早上六点四十五叫醒我")["minute"], 405)

    def test_song_selection_next_and_recent_use_acknowledged_tracks(self):
        self.find.side_effect = [Path("歌手 - 第一次.mp3"), Path("歌手 - 第二次.mp3"), None]
        with patch.object(cloud_voice, "track_audio", side_effect=lambda _: (chunk for chunk in (bytes(32),))):
            self.assertIn("已播放《第一次》", self.turn("播放歌手的歌", False))
            self.assertIn("已播放《第二次》", self.turn("换一首", False))
            self.assertEqual(self.find.call_args.kwargs["exclude"], Path("歌手 - 第一次.mp3"))
            self.assertIn("第二次", self.turn("刚才播放的是哪首歌", False))
            self.assertIn("没有可播放的下一首", self.turn("播放下一首"))

    def test_ambiguous_cancel_and_full_list_never_write(self):
        self.device.alarms = [slot(420 + i * 15, True, i) for i in range(4)]
        self.assertIn("请说闹钟编号", self.turn("取消明早那个", False))
        self.assertIn("四个闹钟都已启用", self.turn("明早八点叫我"))
        self.assertFalse(any(frame["type"] == "alarm_save" for frame in self.device.sent))
        self.assertIn("请说闹钟编号", self.turn("取消明早那个"))
        self.assertIn("已取消", self.turn("第2个"))
        self.assertEqual([index for index, item in enumerate(self.device.alarms) if item["enabled"]], [0, 2, 3])

    def test_clarification_cannot_cancel_a_replaced_alarm(self):
        self.device.alarms[:2] = [slot(420, True, 1), slot(450, True, 2)]
        self.assertIn("编号", self.turn("取消明早的闹钟", False))
        self.device.alarms[1] = slot(480, True, 3)
        self.assertIn("发生了变化", self.turn("2号"))
        self.assertTrue(self.device.alarms[1]["enabled"])

    def test_lost_ack_checks_persisted_state_without_retry(self):
        self.device.mode = "lost_ack"
        self.assertIn("已设置", self.turn("明早七点叫我", False))
        self.assertIn("同一条闹钟", self.turn("明早七点叫我"))
        self.assertEqual(sum(frame["type"] == "alarm_save" for frame in self.device.sent), 1)
        self.assertEqual(sum(item["enabled"] for item in self.device.alarms), 1)

    def test_storage_failure_timeout_and_unsynced_clock_are_not_success(self):
        for mode in ("fail", "timeout"):
            with self.subTest(mode=mode):
                self.device.mode = mode
                self.assertIn("没能确认", self.turn("明早七点叫我", False))
                self.assertFalse(any(item["enabled"] for item in self.device.alarms))
        self.device.date = 0
        before = len([frame for frame in self.device.sent if frame["type"] == "alarm_save"])
        self.assertIn("尚未同步", self.turn("明早七点叫我", False))
        self.assertEqual(sum(frame["type"] == "alarm_save" for frame in self.device.sent), before)

    def test_unclassified_alarm_and_model_chat_cannot_claim_a_device_write(self):
        self.assertIn("请说清时间", self.turn("下周末的闹钟怎么办", False))
        self.model.assert_not_called()
        self.model.return_value = ("我已经给你设置了闹钟。", None)
        self.assertIn("设备没有确认", self.turn("帮我个忙", False))
        self.assertFalse(self.model.call_args.kwargs["allow_alarm"])
        self.assertFalse(any(frame["type"] == "alarm_save" for frame in self.device.sent))


class MiniTimeTransportTests(unittest.TestCase):
    def test_device_reconnects_and_old_and_new_start_frames_reach_clock(self):
        token = "mini-time-transport-fixture-" + "a" * 16
        server = cloud_voice.device_server("127.0.0.1", 0, token, None)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(worker.join, 5)
        self.addCleanup(server.shutdown)
        uri = f"ws://127.0.0.1:{server.socket.getsockname()[1]}/device"

        def transcribe(host, key, audio, on_end, **kwargs):
            self.assertEqual(next(audio), b"\x01\x00")
            on_end()
            return "你好小志，现在几点"

        def receive(link):
            return json.loads(link.recv(timeout=3))

        def send(link, **body):
            link.send(json.dumps(body))

        with self.assertRaises(InvalidStatus) as failure:
            connect(uri, additional_headers={"Authorization": "Bearer bad"}, open_timeout=3)
        self.assertEqual(failure.exception.response.status_code, 401)
        with patch.object(cloud_voice, "qwen_config", return_value=("", "test")), \
                patch.object(cloud_voice.alibaba_speech, "transcribe", side_effect=transcribe), \
                patch.object(cloud_voice.alibaba_speech, "speak") as speak:
            for capabilities in ({}, {"alarm_edit": True, "continued": False, "volume": True}):
                for attempt in range(10):
                    try:
                        link = connect(uri, additional_headers={"Authorization": "Bearer " + token}, open_timeout=3)
                        break
                    except InvalidStatus as error:
                        if error.response.status_code != 503 or attempt == 9:
                            raise
                        threading.Event().wait(.05)
                with link:
                    self.assertEqual(receive(link), {"type": "ready"})
                    send(link, type="start", clock_actions=True, follow_up=True, **capabilities)
                    link.send(b"\x01\x00")
                    self.assertEqual(receive(link), {"type": "stop"})
                    self.assertEqual(receive(link), {"type": "clock_time_get"})
                    send(link, type="clock_time_result", minute=525)
                    self.assertEqual(receive(link), {"type": "finish"})
                    send(link, type="played")
                    self.assertEqual(receive(link), {"type": "follow_up"})
            self.assertEqual([entry.args[2] for entry in speak.call_args_list], ["现在是8点45分。"] * 2)
