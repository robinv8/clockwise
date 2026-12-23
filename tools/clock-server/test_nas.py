import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import cloud_voice
import dueros_brightness as dueros
import nas_service
from custom_themes import _png_dimensions


class NasTests(unittest.TestCase):
    def test_provider_file_cannot_override_bind_or_theme_settings(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            config = dict(DEEPSEEK_API_KEY="test", DASHSCOPE_API_KEY="test",
                          CLOCKWISE_DEVICE_TOKEN="x" * 32, CLOCK_THEME_IDS="invalid",
                          CLOCKWISE_BIND="0.0.0.0")
            path = Path(tmp) / "providers.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            nas_service.load_providers(path)
            self.assertEqual(os.environ["CLOCKWISE_DEVICE_TOKEN"], "x" * 32)
            self.assertNotIn("CLOCK_THEME_IDS", os.environ)
            self.assertNotIn("CLOCKWISE_BIND", os.environ)
            del config["DEEPSEEK_API_KEY"]
            path.write_text(json.dumps(config), encoding="utf-8")
            with self.assertRaises(ValueError):
                nas_service.load_providers(path)

    def test_catalog_preserves_builtins_and_discovers_all_custom_files(self):
        folder = Path(__file__).with_name("themes")
        files = {p.stem for p in folder.glob("user-*.json")}
        self.assertEqual(len(files), 22)
        with TemporaryDirectory() as tmp:
            builtin = Path(tmp)
            for name in ("children-hyrule", "children-hyrule-thin"):
                (builtin / (name + ".json")).write_text(json.dumps({"name": name}), encoding="utf-8")
            catalog = cloud_voice.voice_themes(dict(CLOCK_THEME_DIR=tmp,
                CLOCK_CUSTOM_DIR=str(folder), CLOCK_THEME_IDS="children-hyrule,children-hyrule-thin,missing"))
        self.assertEqual(set(catalog), files | {"children-hyrule", "children-hyrule-thin"})

    def test_deployment_artwork_has_valid_png_tiles_and_a_clock_layer(self):
        paths = list(Path(__file__).with_name("themes").glob("user-*.json"))
        if legacy := os.environ.get("MINI_TIME_LEGACY_THEMES"):
            paths.extend(Path(legacy) / (name + ".json") for name in ("children-hyrule", "children-hyrule-thin"))
        for path in paths:
            with self.subTest(theme=path.stem):
                setup = json.loads(path.read_text(encoding="utf-8"))["setup"]
                formats = "".join(item["content"] for item in setup if item["type"] == "datetime")
                self.assertIn("H", formats)
                self.assertIn("i", formats)
                for item in setup:
                    if item["type"] == "image":
                        width, height = _png_dimensions(item["image"])
                        self.assertLessEqual(item["x"] + width, 64)
                        self.assertLessEqual(item["y"] + height, 64)


class DuerosTests(unittest.TestCase):
    def setUp(self):
        self.apply = Mock(return_value={"ok": True, "applied": True, "percent": 42})
        self.request = {
            "header": {"namespace": dueros.CONTROL, "name": "SetBrightnessPercentageRequest",
                       "messageId": "1", "payloadVersion": "1"},
            "payload": {"accessToken": "test", "appliance": {"applianceId": dueros.DISPLAY},
                        "brightness": {"value": 41.6}}}

    def call(self):
        return dueros.handle_directive(self.request, "test", self.apply)

    def test_only_confirm_verified_brightness(self):
        self.assertEqual(self.call()["payload"]["attributes"][0]["value"], 42)
        self.apply.assert_called_once_with(42)
        self.apply.return_value = {"ok": True, "applied": False}
        self.assertEqual(self.call()["header"]["name"], "UnableToSetValueError")

    def test_invalid_requests_do_not_change_device(self):
        payload = self.request["payload"]
        payload["brightness"]["value"] = 101
        self.assertEqual(self.call()["header"]["name"], "ValueOutOfRangeError")
        payload["accessToken"] = "wrong"
        self.assertEqual(self.call()["header"]["name"], "InvalidAccessTokenError")
        self.apply.assert_not_called()
