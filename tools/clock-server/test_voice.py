import json
import unittest
from datetime import datetime
from unittest.mock import Mock, patch

import voice


def response(content=None, *, calls=None, finish="stop"):
    return voice.payload({"choices": [{"finish_reason": finish,
                                       "message": {"content": content, "tool_calls": calls}}]})


class CompanionTests(unittest.TestCase):
    def test_chat_returns_text_and_cannot_set_alarm(self):
        with patch.object(voice, "cloud", return_value=response("小恐龙今天交到了好朋友。")) as cloud:
            reply, alarm = voice.companion_reply("讲个故事", ())
        self.assertIn("小恐龙", reply)
        self.assertIsNone(alarm)
        route, data = cloud.call_args.args
        self.assertEqual(route, "/chat/completions")
        request = json.loads(data)
        self.assertEqual(request["model"], "deepseek-flash")
        self.assertNotIn("response_format", request)
        self.assertNotIn("tools", request)

    def test_blank_model_output_is_retried(self):
        with patch.object(voice, "cloud", side_effect=[response("   "), response("你好")]) as cloud:
            self.assertEqual(voice.companion_reply("你好", ()), ("你好", None))
        self.assertEqual(cloud.call_count, 2)

    def test_filtered_reply_is_reported_without_retry(self):
        with patch.object(voice, "cloud", return_value=response("", finish="content_filter")) as cloud:
            with self.assertRaisesRegex(ValueError, "换个说法"):
                voice.companion_reply("你好", (), allow_alarm=True)
        cloud.assert_called_once()

    def test_malformed_alarm_arguments_do_not_become_an_action(self):
        calls = [{"type": "function", "function": {"name": "set_alarm", "arguments": "{\"minute\":"}}]
        with patch.object(voice, "cloud", return_value=response(calls=calls, finish="tool_calls")):
            with self.assertRaisesRegex(ValueError, "闹钟参数"):
                voice.companion_reply("明早七点叫我", (), allow_alarm=True)

    def test_alarm_saved_to_first_free_slot(self):
        settings = {"minute": 420, "seconds": 60, "repeat": 0, "day": "tomorrow"}
        enabled = {"enabled": True, "firstDate": 0}
        free = {"enabled": False, "firstDate": 0}
        state = voice.payload({"available": True, "alarms": [enabled, free, free, free]})
        calls = [{"type": "function", "function": {"name": "set_alarm", "arguments": json.dumps(settings)}}]
        with patch.object(voice, "cloud", return_value=response(calls=calls, finish="tool_calls")) as cloud:
            _, alarm = voice.companion_reply("明早七点叫我，响一分钟", (), allow_alarm=True)
        request = json.loads(cloud.call_args.args[1])
        self.assertEqual(request["tools"][0]["function"]["name"], "set_alarm")
        clock = Mock(side_effect=[state, b""])
        result = voice.save_alarm(alarm, datetime(2026, 11, 18, 6), clock)
        self.assertEqual(json.loads(clock.call_args.args[0]),
                         {"slot": 1, "minute": 420, "seconds": 60, "repeat": 0,
                          "enabled": True, "firstDate": 20261119})
        self.assertIn("明天", result)

    def test_invalid_alarm_and_full_slots_do_not_overwrite(self):
        with self.assertRaises(ValueError):
            voice.validate_alarm({"minute": True, "seconds": 30, "repeat": 0, "day": "next"})
        clock = Mock(return_value=voice.payload({
                "available": True, "alarms": [{"enabled": True}] * 4,
        }))
        with self.assertRaises(ValueError):
            voice.save_alarm({"minute": 420, "day": "next"}, datetime(2026, 11, 18), clock)
        clock.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
