"""Run the embedded Mini Time page in Chromium against a simulated device."""

from pathlib import Path
import json
import os
import struct
import sys
import unittest
import zlib

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "firmware/lib/cw-commons/CWMiniTimePage.h"
ORIGIN = "http://clockwise.test"
MAKER = ROOT / "tools/theme-maker"
sys.path.insert(0, str(ROOT / "tools/clock-server"))
from custom_themes import validate_theme


def picture():
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = bytearray()
    for y in range(80):
        rows.append(0)
        for x in range(120):
            rows.extend((16, 245, 248) if (x - 75) ** 2 + (y - 60) ** 2 < 144 else (12, 18, 24))
    header = struct.pack(">IIBBBBB", 120, 80, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


class PhoneTest(unittest.TestCase):
    def setUp(self):
        html = SOURCE.read_text(encoding="utf-8").split('R"html(', 1)[1].rsplit(')html"', 1)[0]
        self.api = self.enterContext(sync_playwright())
        browser = self.api.chromium.launch(executable_path=os.environ.get("MINI_TIME_BROWSER"))
        self.addCleanup(browser.close)
        self.page = browser.new_page(viewport={"width": 320, "height": 720}, is_mobile=True, has_touch=True)
        self.errors = []
        self.page.on("pageerror", self.errors.append)
        self.state = {
            "theme": "stars", "themeName": "星空", "previousTheme": "simple", "brightness": 55, "volume": 60,
            "voice": True, "themeManager": "http://nas.test:8787", "timeValid": True, "nextDate": 20261216,
            "nextMinute": 450, "night": {"enabled": False, "start": 1350, "end": 420, "brightness": 3, "active": False},
        }
        self.fail_next_save = False
        self.theme = None
        self.polls = 0

        def route(request_route):
            request = request_route.request
            path = request.url.removeprefix(ORIGIN)
            status = 200
            if path in ("/", "/themes"):
                request_route.fulfill(content_type="text/html; charset=utf-8", body=html)
                return
            if path == "/api/mini-time":
                if request.method == "POST":
                    self.assertEqual(request.headers["x-clockwise-control"], "1")
                    if self.fail_next_save:
                        self.fail_next_save = False
                        request_route.fulfill(status=500)
                        return
                    self.state.update(request.post_data_json)
                data = self.state
            elif path == "/api/theme" and request.method == "POST":
                self.theme = request.post_data_json["theme"]
                self.polls = 0
                status, data = 202, {"id": 17}
            elif path == "/api/theme?id=17":
                self.polls += 1
                result = "loading"
                if self.polls >= 2:
                    result = "failed" if self.theme == "broken" else "applied"
                    if result == "applied":
                        self.state.update(theme=self.theme, themeName=self.theme)
                data = {"state": result, "theme": self.state["theme"]}
            else:
                request_route.fulfill(status=404)
                return
            request_route.fulfill(status=status, content_type="application/json", body=json.dumps(data))

        self.page.route(ORIGIN + "/**", route)

    def test_home_controls_save_read_back_and_report_failure_at_mobile_width(self):
        self.page.goto(ORIGIN + "/")
        expect(self.page.locator("#next")).to_have_text("2026-12-16 07:30")
        expect(self.page.locator("#current")).to_have_text("星空")
        expect(self.page.locator("#connection")).to_contain_text("NAS 语音已连接")
        self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth === innerWidth"))
        expect(self.page.locator("#homeGallery")).to_have_attribute("href", "http://nas.test:8787")
        self.page.locator("#bright").fill("35")
        self.page.locator("#brightness button").click()
        expect(self.page.locator("#status")).to_have_text("已保存。")
        self.assertEqual(self.state["brightness"], 35)
        self.fail_next_save = True
        self.page.locator("#loud").fill("10")
        self.page.locator("#volume button").click()
        expect(self.page.locator("#status")).to_contain_text("设备保存失败")
        expect(self.page.locator("#loud")).to_have_value("60")
        self.page.locator("#nightOn").check()
        self.page.locator("#start").fill("23:05")
        self.page.locator("#end").fill("06:40")
        self.page.locator("#night button").click()
        expect(self.page.locator("#status")).to_have_text("已保存。")
        self.assertEqual((self.state["night"]["start"], self.state["night"]["end"]), (1385, 400))
        self.assertFalse(self.errors)

    def test_switch_failure_keeps_current_theme_and_retry_waits_for_device(self):
        self.page.goto(ORIGIN + "/")
        self.page.get_by_role("link", name="更换表盘").click()
        expect(self.page.locator("#themeCurrent")).to_have_text("星空")
        self.page.locator("#themeId").fill("broken")
        self.page.locator("#switcher button").click()
        expect(self.page.locator("#status")).to_contain_text("表盘加载失败")
        expect(self.page.locator("#themeCurrent")).to_have_text("星空")
        self.page.locator("#themeId").fill("evening")
        self.page.locator("#switcher button").click()
        expect(self.page.locator("#status")).to_have_text("表盘已切换。")
        expect(self.page.locator("#themeCurrent")).to_have_text("evening")
        self.assertGreaterEqual(self.polls, 2)
        self.assertFalse(self.errors)

    def test_create_image_with_uniform_scaling_keep_clock_visible_and_apply(self):
        maker = "http://maker.test"
        theme_id = "user-" + "ab" * 12
        published = None
        loaded = False

        def route(request_route):
            nonlocal published, loaded
            request = request_route.request
            path = request.url.removeprefix(maker)
            if path in ("/control", "/app.js", "/site.js", "/mini.js", "/mini.css", "/scenery.js", "/faces.js", "/series.js", "/font.js", "/big-font.js"):
                path = "mini.html" if path == "/control" else path[1:]
                content_type = {"html": "text/html", "js": "text/javascript", "css": "text/css"}[path.rsplit(".", 1)[1]]
                request_route.fulfill(content_type=content_type + "; charset=utf-8", path=MAKER / path)
            elif request.method == "POST" and path == "/api/themes":
                assert published is None
                assert request.headers["x-clock-token"] == "x" * 40
                published = request.post_data_json["theme"]
                validate_theme(published)
                request_route.fulfill(status=201, json={"id": theme_id, "name": published["name"]})
            elif request.method == "POST" and path == "/api/switch":
                assert published and request.post_data_json["theme"] == theme_id
                loaded = True
                request_route.fulfill(json={"requestedTheme": theme_id, "configurationConfirmed": True,
                                            "restartRequested": False, "displayConfirmed": True})
            elif path == "/api/mini-time":
                request_route.fulfill(json={**self.state, "theme": theme_id if loaded else "stars"})
            elif path == "/api/alarms":
                request_route.fulfill(json={"alarms": []})
            elif path == "/api/status":
                request_route.fulfill(json={"theme": theme_id if loaded else ""})
            elif path == "/api/themes":
                request_route.fulfill(json={"themes": [{"id": theme_id, "name": published["name"]}] if published else []})
            elif path == f"/api/themes/{theme_id}/file":
                request_route.fulfill(json=published)
            else:
                request_route.fulfill(status=404)

        self.page.route(maker + "/**", route)
        self.page.goto(maker + "/control#gallery")
        self.page.click("#photoOpen")
        self.page.locator("#file").set_input_files(
            {"name": "private-photo-fixture.png", "mimeType": "image/png", "buffer": picture()})
        expect(self.page.locator("#photoSave")).to_be_enabled()
        extent = self.page.evaluate("""() => {
          const data = document.querySelector('#pixel').getContext('2d').getImageData(0,0,64,64).data;
          const xs = [], ys = [];
          for (let y=25;y<64;y++) for (let x=0;x<64;x++) {
            const i=(y*64+x)*4;
            if (data[i]<80 && data[i+1]>180 && data[i+2]>180) {xs.push(x);ys.push(y);}
          }
          return [Math.max(...xs)-Math.min(...xs)+1, Math.max(...ys)-Math.min(...ys)+1];
        }""")
        self.assertGreater(extent[0], 10)
        self.assertLessEqual(abs(extent[0] - extent[1]), 2)
        self.page.click("#photoSave")
        self.page.fill("[name=key]", "x" * 40)
        self.page.click("#auth button.dark")
        expect(self.page.locator("#photo")).to_be_visible()
        self.assertIsNone(published)
        self.page.click("#photoSave")
        expect(self.page.locator("#notice")).to_contain_text("已保存到表盘库")
        self.assertFalse(loaded)
        self.page.click("#apply")
        expect(self.page.locator("#notice")).to_contain_text("已保存，时钟已确认")
        self.assertEqual(published["setup"][-1]["content"], "H:i")
        self.assertTrue(loaded)
        self.assertFalse(self.errors)


if __name__ == "__main__":
    unittest.main()
