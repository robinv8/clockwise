"""Mobile manager against an isolated HTTP service and simulated clock."""
import os
import sys
import threading
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'clock-server'))
from server import Config, Server

TOKEN = 'test-only-' * 4


class Device:
    def __init__(self):
        self.settings = dict(theme='first', volume=80, brightness=36, voice=True, timeValid=True,
                             night=dict(enabled=False, brightness=3, start=1350, end=420))
        self.alarms = [dict(enabled=False, minute=420, repeat=0, firstDate=0, revision=1, seconds=30)
                       for _ in range(4)]
        self.writes = []

    def control(self, path, data=None):
        if data:
            self.writes.append(data)
        if path == '/api/alarms':
            if data:
                alarm = self.alarms[data['slot']]
                if data['revision'] != alarm['revision']:
                    from urllib.error import HTTPError
                    raise HTTPError(path, 409, 'conflict', {}, None)
                alarm.update(data, revision=data['revision'] + 1)
            return {'alarms': self.alarms}
        if data:
            self.settings.update(data)
        return self.settings


class ControlTest(unittest.TestCase):
    def setUp(self):
        self.device = Device()
        cfg = Config(dict(CLOCK_THEME_IDS='first', CLOCK_TOKEN=TOKEN))
        server = Server(('127.0.0.1', 0), cfg, self.device)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.origin = 'http://127.0.0.1:' + str(server.server_port)
        pw = self.enterContext(sync_playwright())
        browser = pw.chromium.launch(executable_path=os.environ.get('MINI_TIME_BROWSER'))
        self.addCleanup(browser.close)
        self.page = browser.new_page(viewport={'width': 320, 'height': 720}, is_mobile=True)
        self.page.set_default_timeout(4000)
        self.errors = []
        self.page.on('pageerror', self.errors.append)

    def test_demo_does_not_write_and_landing_has_a_live_preview(self):
        page = self.page
        page.goto(self.origin)
        page.click('#next')
        expect(page.locator('#faceName')).to_have_text('薄荷海岸')
        page.click('#open')
        page.click('#browse')
        page.locator('#cards button').nth(2).click()
        page.click('#apply')
        expect(page.locator('#current')).to_have_text('落日余晖')
        for tab in ['alarms', 'night', 'daily', 'gallery']:
            page.click('[data-tab=' + tab + ']')
            self.assertTrue(page.evaluate('document.body.scrollWidth <= innerWidth'))
        self.assertFalse(self.device.writes)
        self.assertFalse(self.errors)

    def test_collection_filter_motion_phase_and_preview(self):
        page = self.page
        page.goto(self.origin + '/collection')
        expect(page.locator('.tile')).to_have_count(30)
        page.get_by_role('button', name='像素山河', exact=True).click()
        expect(page.locator('.tile')).to_have_count(6)
        self.assertTrue(page.evaluate('document.body.scrollWidth <= innerWidth'))
        page.locator('.tile').first.click()
        page.wait_for_function("faceViews.has(document.querySelector('#large canvas'))")
        page.click('#forward')
        expect(page.locator('#title')).to_have_text('薄荷海岸')
        page.click('#close')
        page.select_option('#phase', '1')
        page.wait_for_function("faceViews.has(document.querySelector('.tile canvas'))")
        sample = "document.querySelector('.tile canvas').getContext('2d').getImageData(0,21,1,1).data.join()"
        day = page.evaluate(sample)
        page.select_option('#phase', '3')
        self.assertNotEqual(day, page.evaluate(sample))
        page.locator('.tile').first.click()
        with page.expect_download() as result:
            page.click('#download')
        self.assertTrue(result.value.suggested_filename.startswith('user-'))
        page.click('#try')
        expect(page.locator('#current')).to_have_text('暮色山湖')
        self.assertFalse(self.device.writes)
        self.assertFalse(self.errors)

    def test_original_creators_are_credited_on_each_surface(self):
        for path in ['/', '/control', '/collection', '/maker', '/guide.html', '/flash/']:
            self.page.goto(self.origin + path)
            credits = self.page.locator('.credits')
            expect(credits).to_be_visible()
            expect(credits.locator('a', has_text='若愚工作室')).to_have_attribute(
                'href', 'https://makerworld.com.cn/zh/models/849189-ma-li-ao-xiang-su-hua-zhong-biao#profileId-837163')
            expect(credits.locator('a', has_text='Clockwise')).to_have_attribute(
                'href', 'https://github.com/jnthas/clockwise')
            expect(credits).to_contain_text('Jonathas Amaral Barbosa')

    def test_shared_navigation_and_missing_firmware_are_safe(self):
        page = self.page
        page.goto(self.origin + '/maker')
        expect(page.locator('#gallery')).to_be_visible()
        self.assertEqual(page.url, self.origin + '/control#gallery')
        expect(page.locator('#pages a[href="/maker"]')).to_have_count(0)
        page.click('#menuButton')
        page.click('#pages a[href="/guide.html"]')
        expect(page.locator('h1')).to_have_text('从零制作指南')
        for anchor, board in [('wroom', 'ESP32'), ('matrix', '微雪')]:
            page.click('.board-routes a[href="#' + anchor + '"]')
            expect(page.locator('#' + anchor)).to_be_in_viewport()
            expect(page.locator('#' + anchor)).to_contain_text(board)
        expect(page.locator('#matrix + p')).to_contain_text('ESP32-S3-RGB-Matrix')
        expect(page.locator('#step3')).to_contain_text('仅方案 A')
        self.assertTrue(page.evaluate('document.body.scrollWidth <= innerWidth'))
        page.click('article a[href="/flash/"]')
        expect(page.locator('h1')).to_have_text('固件烧录')
        page.route('**/assets/*.bin', lambda r: r.fulfill(status=404))
        page.select_option('#board', 'esp32')
        expect(page.locator('#board-info')).to_contain_text('缺少')
        expect(page.locator('#enable-installer')).to_be_disabled()
        page.route('**/assets/*.bin', lambda r: r.fulfill(status=200, body=b'wrong'))
        page.select_option('#board', 'waveshare-s3')
        expect(page.locator('#board-info')).to_contain_text('校验不一致')
        expect(page.locator('#enable-installer')).to_be_disabled()
        self.assertTrue(page.evaluate('document.body.scrollWidth <= innerWidth'))
        self.assertFalse(self.errors)

    def test_controls_and_conflict(self):
        page = self.page
        page.goto(self.origin + '/control')
        page.click('#connect')
        page.fill('[name=key]', 'bad')
        page.click('#auth button.dark')
        expect(page.locator('#error')).to_contain_text('口令')
        page.fill('[name=key]', TOKEN)
        page.click('#auth button.dark')
        expect(page.locator('#mode')).to_contain_text('已连接')
        page.fill('#levels [name=brightness]', '47')
        page.fill('#levels [name=volume]', '52')
        page.click('#levels button')
        expect(page.locator('#notice')).to_contain_text('已保存')
        self.assertEqual(self.device.writes, [{'brightness': 47}, {'volume': 52}])
        page.click('[data-tab=night]')
        page.check('#plan [name=enabled]')
        page.fill('#plan [name=start]', '23:15')
        page.click('#plan button')
        expect(page.locator('#notice')).to_contain_text('已保存')
        self.assertEqual(self.device.settings['night']['start'], 1395)
        page.click('[data-tab=alarms]')
        page.locator('.slot').first.click()
        page.check('#alarm [name=enabled]')
        page.fill('[name=minute]', '07:30')
        page.click('#alarm button')
        expect(page.locator('#notice')).to_contain_text('已保存')
        self.assertEqual(self.device.alarms[0]['minute'], 450)
        page.locator('.slot').first.click()
        self.device.alarms[0].update(revision=3, minute=510)
        page.click('#alarm button')
        expect(page.locator('#notice')).to_contain_text('已变化')
        self.assertEqual(self.device.alarms[0]['minute'], 510)
        page.click('#connect')
        expect(page.locator('#mode')).to_contain_text('体验模式')
        self.assertFalse(self.errors)


if __name__ == '__main__':
    unittest.main()
