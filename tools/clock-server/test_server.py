import http.client
import json
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from server import Clock, Config, Server

TOKEN = 'a' * 40

class FakeClock:
    def __init__(self): self.calls = []
    def status(self): return {'theme': 'original', 'firmware': '1.4.4', 'clockface': 'cw-cf-0x07'}
    def switch(self, theme):
        self.calls.append(theme)
        return {'requestedTheme': theme, 'configurationConfirmed': True, 'restartRequested': True, 'displayConfirmed': False}

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        Path(self.tmp.name, 'valid.json').write_text('{"setup":[]}', encoding='utf-8')
        source_web = Path(__file__).resolve().parent.parent / 'theme-maker'
        web = Path(self.tmp.name, 'web')
        shutil.copytree(source_web, web)
        assets = web / 'flash' / 'assets'
        assets.mkdir(parents=True, exist_ok=True)
        for name in ('clockwise-esp32-1.4.4-candidate.bin', 'waveshare-s3-candidate.bin'):
            (assets / name).write_bytes(b'test-only-firmware-fixture')
        self.cfg = Config({'CLOCK_TOKEN': TOKEN, 'CLOCK_THEME_IDS': 'valid', 'CLOCK_THEME_DIR': self.tmp.name, 'CLOCK_WEB_DIR': str(web)})
        self.clock = FakeClock()
        self.server = Server(('127.0.0.1', 0), self.cfg, self.clock)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True); self.thread.start()
    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(); self.tmp.cleanup()
    def request(self, method, path, body=None, token=TOKEN, content='application/json'):
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
        headers = {'Content-Type': content}
        if token is not None: headers['X-Clock-Token'] = token
        conn.request(method, path, body=body, headers=headers)
        res=conn.getresponse(); data=json.loads(res.read()); status=res.status; conn.close()
        return status,data
    def test_denies_unauthorized_access_and_mutation(self):
        self.assertEqual(self.request('GET','/api/themes',token=None)[0],401)
        self.assertEqual(self.request('POST','/api/switch','{"theme":"valid"}',token='bad')[0],401)
        self.assertEqual(self.clock.calls, [])
    def test_only_explicit_static_assets_are_public(self):
        for path in ('/', '/index.html', '/guide.html', '/app.js', '/style.css', '/font.js', '/big-font.js'):
            conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
            conn.request('GET', path)
            response = conn.getresponse()
            self.assertEqual(response.status, 200, path)
            self.assertIsNotNone(response.getheader('Content-Security-Policy'))
            response.read(); conn.close()
        for path in ('/README.md', '/server.py', '/../../etc/passwd', '/api/themes'):
            self.assertEqual(self.request('GET', path, token=None)[0], 401)
    def test_listing_and_authenticated_theme_file(self):
        self.assertEqual(self.request('GET','/api/themes')[1]['themes'][0]['id'],'valid')
        self.assertEqual(self.request('GET','/api/themes/valid/file'), (200, {'setup':[]}))
        self.assertEqual(self.request('GET','/api/themes/other/file')[0],404)
    def test_flash_resources_are_scoped_and_home_csp_is_unchanged(self):
        for path in ('/flash/', '/flash/app.js', '/flash/style.css', '/flash/candidate-manifest.json', '/flash/s3-candidate-manifest.json', '/flash/assets/clockwise-esp32-1.4.4-candidate.bin', '/flash/assets/waveshare-s3-candidate.bin'):
            conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
            conn.request('GET', path)
            response = conn.getresponse()
            self.assertEqual(response.status, 200, path)
            self.assertIn('https://unpkg.com', response.getheader('Content-Security-Policy'))
            response.read(); conn.close()
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
        conn.request('GET', '/')
        response = conn.getresponse()
        self.assertNotIn('unpkg.com', response.getheader('Content-Security-Policy'))
        response.read(); conn.close()
        for path in ('/flash/README.md', '/flash/../server.py', '/flash/assets/other.bin'):
            self.assertEqual(self.request('GET', path, token=None)[0], 401)
    def test_switch_rejects_unlisted_and_extra_destination(self):
        self.assertEqual(self.request('POST','/api/switch','{"theme":"../../private"}')[0],400)
        self.assertEqual(self.request('POST','/api/switch','{"theme":"valid","url":"http://example.com"}')[0],400)
        self.assertEqual(self.clock.calls, [])
    def test_switch_whitelisted_file_only(self):
        status, body=self.request('POST','/api/switch','{"theme":"valid"}')
        self.assertEqual(status,200); self.assertFalse(body['displayConfirmed']); self.assertEqual(self.clock.calls,['valid'])
    def test_missing_theme_not_listed_or_switched(self):
        Path(self.tmp.name, 'valid.json').unlink()
        self.assertEqual(self.request('GET','/api/themes')[1]['themes'],[])
        self.assertEqual(self.request('POST','/api/switch','{"theme":"valid"}')[0],400)
    def test_configuration_requires_token_and_whitelist(self):
        with self.assertRaises(ValueError): Config({'CLOCK_TOKEN':'short','CLOCK_THEME_IDS':'valid'})
        with self.assertRaises(ValueError): Config({'CLOCK_TOKEN':TOKEN,'CLOCK_THEME_IDS':'../bad'})
    def test_device_sequence_checks_setting_before_restart(self):
        clock = Clock(self.cfg)
        calls = []
        def request(path, post=False):
            calls.append((path, post))
            return 200, {'X-canvasFile':'valid'}
        clock._request = request
        result = clock.switch('valid')
        self.assertEqual(calls, [('/set?canvasFile=valid', True), ('/get', False), ('/restart', True)])
        self.assertFalse(result['displayConfirmed'])
    def test_failed_readback_does_not_restart(self):
        clock = Clock(self.cfg)
        calls = []
        def request(path, post=False):
            calls.append(path)
            return 200, {'X-canvasFile':'original'}
        clock._request = request
        with self.assertRaises(RuntimeError): clock.switch('valid')
        self.assertEqual(calls, ['/set?canvasFile=valid', '/get'])

if __name__ == '__main__': unittest.main()
