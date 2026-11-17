import base64
import hashlib
import http.client
import json
import struct
import tempfile
import threading
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

from canvas_custom import read_custom
from custom_themes import validate_theme
from server import Config, Server

TOKEN = 'a' * 40


def png():
    def chunk(name, data):
        return struct.pack('>I', len(data)) + name + data + struct.pack('>I', zlib.crc32(name + data) & 0xffffffff)
    raw = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 6, 0, 0, 0))
    return base64.b64encode(raw + chunk(b'IDAT', zlib.compress(b'\x00\xff\x00\x00\xff')) + chunk(b'IEND', b'')).decode()


def theme():
    return {'name': '我的主题', 'version': 1, 'author': 'Personal', 'bgColor': 123, 'delay': 300,
            'setup': [{'type': 'image', 'x': 0, 'y': 0, 'image': png()},
                      {'type': 'datetime', 'content': '88:88', 'font': 'square', 'fgColor': 123, 'bgColor': 123, 'x': 15, 'y': 16},
                      {'type': 'datetime', 'content': 'H:i', 'font': 'square', 'fgColor': 65535, 'bgColor': 123, 'x': 15, 'y': 16}],
            'sprites': [], 'loop': []}


class FakeClock:
    def __init__(self): self.calls = []
    def switch(self, name):
        self.calls.append(name)
        return {'requestedTheme': name, 'configurationConfirmed': True, 'restartRequested': True, 'displayConfirmed': False}


class CustomThemeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.custom = self.root / 'custom'
        self.custom.mkdir()
        (self.root / 'built-in.json').write_text('{}')
        cfg = Config({'CLOCK_TOKEN': TOKEN, 'CLOCK_THEME_IDS': 'built-in', 'CLOCK_THEME_DIR': str(self.root),
                      'CLOCK_CUSTOM_DIR': str(self.custom), 'CLOCK_CANVAS_ORIGIN': 'https://canvas.local:4443'})
        self.clock = FakeClock()
        self.server = Server(('127.0.0.1', 0), cfg, self.clock)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(); self.tmp.cleanup()

    def request(self, method, path, payload=None, token=TOKEN):
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
        headers = {'Content-Type': 'application/json'}
        if token is not None: headers['X-Clock-Token'] = token
        conn.request(method, path, json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None, headers)
        response = conn.getresponse()
        result = response.status, json.loads(response.read())
        conn.close()
        return result

    def test_authorization_create_and_load(self):
        self.assertEqual(self.request('POST', '/api/themes', {'theme': theme()}, None)[0], 401)
        self.assertEqual(list(self.custom.iterdir()), [])
        status, result = self.request('POST', '/api/themes', {'theme': theme()})
        self.assertEqual(status, 201)
        self.assertRegex(result['id'], r'^user-[0-9a-f]{24}$')
        self.assertEqual(result['name'], '我的主题')
        self.assertEqual(self.request('GET', '/api/themes/' + result['id'] + '/file')[1], theme())
        self.assertIn(result, self.request('GET', '/api/themes')[1]['themes'])
        self.assertEqual(read_custom('/' + result['id'] + '.json', self.custom), validate_theme(theme()))
        self.assertIsNone(read_custom('/../' + result['id'] + '.json', self.custom))
        self.assertEqual(self.clock.calls, [])

    def test_invalid_theme_is_rejected(self):
        for mutate in ('base64', 'crc', 'overflow', 'command', 'size'):
            value = theme()
            if mutate == 'base64': value['setup'][0]['image'] = '!!!!'
            if mutate == 'crc': value['setup'][0]['image'] = base64.b64encode(base64.b64decode(png())[:-1] + b'\0').decode()
            if mutate == 'overflow': value['setup'][0]['x'] = 64
            if mutate == 'command': value['loop'] = [{'type': 'unknown'}]
            if mutate == 'size': value['name'] = 'x' * 81
            self.assertEqual(self.request('POST', '/api/themes', {'theme': value})[0], 400, mutate)
        self.assertEqual(list(self.custom.iterdir()), [])

    def test_custom_switch_verifies_published_bytes_before_restart(self):
        _, result = self.request('POST', '/api/themes', {'theme': theme()})
        name = result['id']
        with patch.object(self.server, 'verify_canvas', side_effect=RuntimeError('not served')):
            self.assertEqual(self.request('POST', '/api/switch', {'theme': name})[0], 502)
        self.assertEqual(self.clock.calls, [])
        with patch.object(self.server, 'verify_canvas') as verify:
            status, body = self.request('POST', '/api/switch', {'theme': name})
        self.assertEqual(status, 200)
        self.assertFalse(body['displayConfirmed'])
        verify.assert_called_once()
        self.assertEqual(self.clock.calls, [name])

    def test_canvas_rejects_symlinks_and_overlong_file(self):
        name = 'user-' + '1' * 24
        target = self.custom / (name + '.json')
        target.symlink_to(self.root / 'built-in.json')
        self.assertIsNone(read_custom('/' + name + '.json', self.custom))
        target.unlink(); target.write_bytes(b'x' * 22001)
        self.assertIsNone(read_custom('/' + name + '.json', self.custom))


if __name__ == '__main__': unittest.main()
