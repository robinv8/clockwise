#!/usr/bin/env python3
"""Minimal authenticated controller for an existing Clockwise Canvas service."""
import hmac
import hashlib
import json
import os
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from custom_themes import MAX_THEME_BYTES, save, valid_id, validate_theme

ID = re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$')
MAX_BODY = 1024
MAX_CREATE_BODY = 65536

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

STATIC = {'/': ('mini.html', 'text/html; charset=utf-8'),
          '/collection': ('gallery.html', 'text/html; charset=utf-8'),
          '/series.js': ('series.js', 'text/javascript; charset=utf-8'),
          '/gallery.js': ('gallery.js', 'text/javascript; charset=utf-8'),
          '/faces.js': ('faces.js', 'text/javascript; charset=utf-8'),
          '/site.js': ('site.js', 'text/javascript; charset=utf-8'),
          '/control': ('mini.html', 'text/html; charset=utf-8'),
          '/maker': ('mini.html', 'text/html; charset=utf-8'),
          '/mini.css': ('mini.css', 'text/css; charset=utf-8'),
          '/scenery.js': ('scenery.js', 'text/javascript; charset=utf-8'),
          '/mini.js': ('mini.js', 'text/javascript; charset=utf-8'),
          '/index.html': ('mini.html', 'text/html; charset=utf-8'),
          '/guide.html': ('guide.html', 'text/html; charset=utf-8'),
          '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
          '/style.css': ('style.css', 'text/css; charset=utf-8'),
          '/font.js': ('font.js', 'text/javascript; charset=utf-8'),
          '/big-font.js': ('big-font.js', 'text/javascript; charset=utf-8')}
FLASH_STATIC = {
    '/flash/': ('index.html', 'text/html; charset=utf-8', 1048576),
    '/flash/index.html': ('index.html', 'text/html; charset=utf-8', 1048576),
    '/flash/app.js': ('app.js', 'text/javascript; charset=utf-8', 1048576),
    '/flash/style.css': ('style.css', 'text/css; charset=utf-8', 1048576),
    '/flash/candidate-manifest.json': ('candidate-manifest.json', 'application/json; charset=utf-8', 1048576),
    '/flash/s3-candidate-manifest.json': ('s3-candidate-manifest.json', 'application/json; charset=utf-8', 1048576),
    '/flash/assets/clockwise-esp32-1.4.4-candidate.bin': ('assets/clockwise-esp32-1.4.4-candidate.bin', 'application/octet-stream', 2097152),
    '/flash/assets/waveshare-s3-candidate.bin': ('assets/waveshare-s3-candidate.bin', 'application/octet-stream', 2097152),
}

CONTROLS = ('/api/mini-time', '/api/alarms')


def valid_control(path, data):
    def integer(value, maximum, minimum=0):
        return type(value) is int and minimum <= value <= maximum

    if not isinstance(data, dict):
        return False
    if path == '/api/alarms':
        return (set(data) == {'slot', 'revision', 'minute', 'seconds', 'repeat', 'enabled', 'firstDate'}
                and integer(data['slot'], 3) and integer(data['revision'], 0xffffff)
                and integer(data['minute'], 1439) and integer(data['repeat'], 2)
                and type(data['seconds']) is int and data['seconds'] in (30, 60)
                and type(data['enabled']) is bool and integer(data['firstDate'], 20991231))
    if len(data) != 1:
        return False
    if 'night' not in data:
        return next(iter(data)) in ('brightness', 'volume') and integer(next(iter(data.values())), 100)
    n = data['night']
    return (isinstance(n, dict) and set(n) == {'enabled', 'brightness', 'start', 'end'}
            and type(n['enabled']) is bool and integer(n['brightness'], 100, 1)
            and integer(n['start'], 1439) and integer(n['end'], 1439) and n['start'] != n['end'])


class Config:
    def __init__(self, env):
        self.token = env.get('CLOCK_TOKEN', '')
        if len(self.token) < 32:
            raise ValueError('CLOCK_TOKEN must be at least 32 characters')
        self.clock_url = env.get('CLOCK_DEVICE_URL', 'http://127.0.0.1').rstrip('/')
        parsed = urllib.parse.urlsplit(self.clock_url)
        if parsed.scheme != 'http' or not parsed.hostname or parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password:
            raise ValueError('CLOCK_DEVICE_URL must be a fixed HTTP origin')
        self.theme_dir = Path(env.get('CLOCK_THEME_DIR', './themes')).resolve()
        # Shared directory must be explicitly configured; writes are disabled by default.
        self.custom_dir = Path(env['CLOCK_CUSTOM_DIR']) if env.get('CLOCK_CUSTOM_DIR') else None
        self.canvas_origin = env.get('CLOCK_CANVAS_ORIGIN', '').rstrip('/')
        if self.canvas_origin:
            canvas = urllib.parse.urlsplit(self.canvas_origin)
            if canvas.scheme != 'https' or not canvas.hostname or canvas.path or canvas.query or canvas.fragment or canvas.username or canvas.password:
                raise ValueError('CLOCK_CANVAS_ORIGIN must be a fixed HTTPS origin')
        self.web_dir = Path(env.get('CLOCK_WEB_DIR', str(Path(__file__).resolve().parent.parent / 'theme-maker'))).resolve()
        names = [item.strip() for item in env.get('CLOCK_THEME_IDS', '').split(',') if item.strip()]
        if not names or len(set(names)) != len(names) or any(not ID.fullmatch(n) for n in names):
            raise ValueError('CLOCK_THEME_IDS must be a comma-separated explicit list of valid theme IDs')
        self.themes = tuple(names)
        self.bind = env.get('CLOCK_BIND', '127.0.0.1')
        self.port = int(env.get('CLOCK_PORT', '8787'))

class Clock:
    def __init__(self, config): self.config = config
    def _request(self, path, post=False):
        req = urllib.request.Request(self.config.clock_url + path, data=b'' if post else None, method='POST' if post else 'GET')
        # Do not forward private device requests to an environment proxy.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPHandler())
        with opener.open(req, timeout=5) as res:
            return res.status, res.headers
    def status(self):
        _, headers = self._request('/get')
        runtime = headers.get('X-CW_THEME_RUNTIME') == '1'
        theme = headers.get('X-canvasFile')
        if runtime:
            theme = self._runtime_request('/api/mini-time').get('theme')
        return {'theme': theme, 'firmware': headers.get('X-CW_FW_VERSION'),
                'clockface': headers.get('X-CLOCKFACE_NAME'), 'runtimeTheme': runtime}

    def _runtime_request(self, path, payload=None):
        body = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(self.config.clock_url + path, data=body,
                                     headers={'Content-Type': 'application/json',
                                              'X-Clockwise-Alarm' if path == '/api/alarms' else 'X-Clockwise-Control': '1'})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        with opener.open(req, timeout=3) as response:
            return {} if response.status == 204 else json.loads(response.read(4096))

    def control(self, path, data=None):
        if path not in CONTROLS:
            raise ValueError('unknown control')
        if data is None:
            return self._runtime_request(path)
        self._runtime_request(path, data)
        state = self._runtime_request(path)
        if path == '/api/alarms':
            item = state['alarms'][data['slot']]
            expected = {k: v for k, v in data.items() if k != 'slot'}
            expected['revision'] = (data['revision'] + 1) & 0xffffff
        elif 'night' in data:
            item, expected = state['night'], data['night']
        else:
            item, expected = state, data
        if any(item.get(k) != value for k, value in expected.items()):
            raise RuntimeError('unconfirmed write')
        return state

    def switch(self, theme):
        # Device accepts a fixed theme identifier, never a URL from the client.
        _, headers = self._request('/get')
        if headers.get('X-CW_THEME_RUNTIME') == '1':
            number = self._runtime_request('/api/theme', {'theme': theme}).get('id')
            if type(number) is not int or not 0 < number <= 0xFFFFFFFF:
                raise RuntimeError('设备没有返回有效的切换编号。')
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                result = self._runtime_request(f'/api/theme?id={number}')
                if result.get('state') == 'applied' and result.get('theme') == theme:
                    return {'requestedTheme': theme, 'configurationConfirmed': True,
                            'restartRequested': False, 'displayConfirmed': True}
                if result.get('state') != 'loading':
                    raise RuntimeError('设备未确认加载主题。请重试或选择其他主题。')
                time.sleep(.15)
            raise RuntimeError('设备加载主题超时。请核对当前表盘后重试。')

        self._request('/set?' + urllib.parse.urlencode({'canvasFile': theme}), post=True)
        current = self.status()
        if current['theme'] != theme:
            raise RuntimeError('clock did not confirm theme setting; restart was not sent')
        self._request('/restart', post=True)
        return {'requestedTheme': theme, 'configurationConfirmed': True, 'restartRequested': True,
                'displayConfirmed': False, 'message': 'Configuration was confirmed before restart; display and theme fetch are not verified.'}

class Server(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, addr, config, clock=None):
        self.config = config
        self.clock = clock or Clock(config)
        self.switch_lock = threading.Lock()
        super().__init__(addr, Handler)

    def theme_path(self, name):
        if name in self.config.themes:
            return self.config.theme_dir / (name + '.json')
        root = self.config.custom_dir
        if root is not None and valid_id(name) and not root.is_symlink() and root.is_dir():
            return root / (name + '.json')
        return None

    def verify_canvas(self, name, path):
        if not self.config.canvas_origin:
            raise RuntimeError('canvas origin not configured')
        # Existing LAN Canvas uses a self-signed certificate. The origin is
        # configured by the operator, never accepted from the client. Match the
        # full response against the local validated file before switching.
        context = ssl._create_unverified_context()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(), urllib.request.HTTPSHandler(context=context))
        with opener.open(self.config.canvas_origin + '/' + name + '.json', timeout=5) as response:
            body = response.read(MAX_THEME_BYTES + 1)
        if len(body) > MAX_THEME_BYTES or not hmac.compare_digest(hashlib.sha256(body).digest(), hashlib.sha256(path.read_bytes()).digest()):
            raise RuntimeError('canvas theme verification failed')

class Handler(BaseHTTPRequestHandler):
    server_version = 'ClockManager/1'
    def log_message(self, fmt, *args):
        # Never log request headers or tokens.
        sys.stderr.write('%s - %s\n' % (self.address_string(), fmt % args))
    def send_json(self, status, data):
        body = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode()
        self.send_response(status); self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store'); self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
    def authorized(self):
        supplied = self.headers.get('X-Clock-Token', '')
        return hmac.compare_digest(supplied.encode(), self.server.config.token.encode())
    def check(self):
        if not self.authorized():
            self.send_json(401, {'error': 'unauthorized'}); return False
        return True
    def control(self, payload=None):
        try:
            with self.server.switch_lock:
                result = self.server.clock.control(self.path, payload)
        except urllib.error.HTTPError as exc:
            self.send_json(exc.code if exc.code in (400, 409, 503) else 502, {'error': 'device rejected'})
        except (OSError, ValueError, RuntimeError, AttributeError, TypeError, KeyError, IndexError):
            self.send_json(502, {'error': 'device not confirmed'})
        else:
            self.send_json(200, result)

    def do_GET(self):
        if self.path in FLASH_STATIC:
            name, content_type, max_size = FLASH_STATIC[self.path]
            root = self.server.config.web_dir / 'flash'
            path = root / name
            try:
                if root.is_symlink() or any(part.is_symlink() for part in (root / 'assets', path)) or not path.is_file() or path.stat().st_size > max_size:
                    raise ValueError('invalid file')
                data = path.read_bytes()
            except (OSError, ValueError):
                self.send_json(404, {'error': 'not found'}); return
            self.send_response(200)
            self.send_header('Content-Type', content_type)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self' https://unpkg.com; connect-src 'self' https://unpkg.com; style-src 'self' 'unsafe-inline'; img-src 'self' data:; worker-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
            self.send_header('Content-Length', str(len(data)))
            self.end_headers(); self.wfile.write(data); return
        if self.path in STATIC:
            name, content_type = STATIC[self.path]
            path = self.server.config.web_dir / name
            try:
                if path.is_symlink() or not path.is_file() or path.stat().st_size > 1048576:
                    raise ValueError('invalid file')
                data = path.read_bytes()
            except (OSError, ValueError):
                self.send_json(404, {'error': 'not found'}); return
            self.send_response(200)
            self.send_header('Content-Type', content_type)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Security-Policy', "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
            self.send_header('Content-Length', str(len(data)))
            self.end_headers(); self.wfile.write(data); return
        if not self.check(): return
        if self.path in CONTROLS:
            return self.control()
        if self.path == '/api/themes':
            paths = {name: self.server.config.theme_dir / (name + '.json')
                     for name in self.server.config.themes}
            root = self.server.config.custom_dir
            if root is not None and not root.is_symlink() and root.is_dir():
                for path in sorted(root.glob('*.json')):
                    if valid_id(path.stem):
                        paths.setdefault(path.stem, path)
            items = []
            for name, path in paths.items():
                try:
                    if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
                        continue
                    data = json.loads(path.read_text(encoding='utf-8'))
                    if isinstance(data, dict):
                        label = data.get('name')
                        items.append({'id': name, 'name': label if isinstance(label, str) and label else name})
                except (OSError, ValueError):
                    continue
            self.send_json(200, {'themes': items}); return
        if self.path == '/api/status':
            try: self.send_json(200, self.server.clock.status())
            except (OSError, RuntimeError): self.send_json(502, {'error': 'clock unavailable'})
            return
        match = re.fullmatch(r'/api/themes/([a-zA-Z0-9][a-zA-Z0-9_-]{0,63})/file', self.path)
        if match and self.server.theme_path(match.group(1)) is not None:
            path = self.server.theme_path(match.group(1))
            try:
                if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
                    raise ValueError('invalid file')
                data = json.loads(path.read_text(encoding='utf-8'))
                if not isinstance(data, dict): raise ValueError('invalid theme')
                self.send_json(200, data)
            except (OSError, ValueError): self.send_json(404, {'error': 'theme unavailable'})
            return
        self.send_json(404, {'error': 'not found'})
    def do_POST(self):
        if not self.check(): return
        if self.path not in ('/api/switch', '/api/themes') + CONTROLS: self.send_json(404, {'error': 'not found'}); return
        if self.headers.get_content_type() != 'application/json': self.send_json(415, {'error': 'JSON required'}); return
        try:
            size = int(self.headers.get('Content-Length', '-1'))
            if not 0 < size <= (MAX_CREATE_BODY if self.path == '/api/themes' else MAX_BODY): raise ValueError('invalid size')
            payload = json.loads(self.rfile.read(size))
            if self.path in CONTROLS:
                if not valid_control(self.path, payload):
                    raise ValueError('invalid control')
                return self.control(payload)
            if self.path == '/api/themes':
                if not isinstance(payload, dict) or set(payload) != {'theme'}:
                    raise ValueError('invalid payload')
                data = validate_theme(payload['theme'])
                if self.server.config.custom_dir is None:
                    self.send_json(503, {'error': 'custom theme storage unavailable'}); return
                with self.server.switch_lock:
                    name = save(self.server.config.custom_dir, data)
                self.send_json(201, {'id': name, 'name': payload['theme']['name']}); return
            if not isinstance(payload, dict) or set(payload) != {'theme'} or not isinstance(payload['theme'], str): raise ValueError('invalid payload')
            theme = payload['theme']
            path = self.server.theme_path(theme)
            if path is None or not path.is_file() or path.is_symlink():
                self.send_json(400, {'error': 'unknown theme'}); return
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError): self.send_json(400, {'error': 'invalid request'}); return
        except OSError: self.send_json(503, {'error': 'custom theme storage unavailable'}); return
        try:
            with self.server.switch_lock:
                if valid_id(theme): self.server.verify_canvas(theme, path)
                result = self.server.clock.switch(theme)
            self.send_json(200, result)
        except RuntimeError as error:
            self.send_json(502, {'error': str(error)})
        except (OSError, ValueError, AttributeError):
            self.send_json(502, {'error': '时钟或主题服务没有确认切换，请核对当前表盘后重试。'})

def main():
    try: config = Config(os.environ)
    except ValueError as exc: raise SystemExit(str(exc))
    with Server((config.bind, config.port), config) as server:
        print('Clock manager listening on %s:%s' % (config.bind, config.port), flush=True)
        server.serve_forever()

if __name__ == '__main__': main()
