"""Validation and publication of locally generated, static Canvas themes."""
import base64
import binascii
import json
import os
import re
import secrets
import struct
import tempfile
import zlib
from pathlib import Path

CUSTOM_ID = re.compile(r'^user-[0-9a-f]{24}$')
MAX_THEME_BYTES = 22000
MAX_PNG_BYTES = 1023
MAX_CUSTOM_THEMES = 100


def valid_id(value):
    return isinstance(value, str) and bool(CUSTOM_ID.fullmatch(value))


def _integer(value, minimum, maximum):
    return type(value) is int and minimum <= value <= maximum


def _png_dimensions(encoded):
    if not isinstance(encoded, str) or len(encoded) > 1364:
        raise ValueError('invalid image')
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise ValueError('invalid image') from None
    if len(raw) > MAX_PNG_BYTES or raw[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError('invalid PNG')
    pos, header, ended, idat = 8, None, False, bytearray()
    while pos + 12 <= len(raw):
        size = struct.unpack_from('>I', raw, pos)[0]
        if size > len(raw) - pos - 12:
            raise ValueError('invalid PNG chunk')
        kind, data = raw[pos+4:pos+8], raw[pos+8:pos+8+size]
        crc = struct.unpack_from('>I', raw, pos+8+size)[0]
        if zlib.crc32(kind + data) & 0xffffffff != crc:
            raise ValueError('invalid PNG checksum')
        if header is None:
            if kind != b'IHDR' or size != 13:
                raise ValueError('invalid PNG header')
            width, height, depth, color, compression, filtering, interlace = struct.unpack('>IIBBBBB', data)
            if not (1 <= width <= 64 and 1 <= height <= 64 and depth == 8 and color in (2, 6) and compression == filtering == interlace == 0):
                raise ValueError('unsupported PNG format')
            header = (width, height, 3 if color == 2 else 4)
        elif kind == b'IHDR':
            raise ValueError('duplicate PNG header')
        elif kind == b'IDAT':
            idat.extend(data)
        elif kind == b'IEND':
            if size or pos + 12 != len(raw):
                raise ValueError('invalid PNG end')
            ended = True
            break
        elif kind[0] & 32 == 0:
            raise ValueError('unsupported PNG chunk')
        pos += size + 12
    if not ended or not idat:
        raise ValueError('incomplete PNG')
    width, height, channels = header
    expected = height * (1 + width * channels)
    try:
        decompressor = zlib.decompressobj()
        pixels = decompressor.decompress(idat, expected + 1)
        if len(pixels) != expected or not decompressor.eof or decompressor.unused_data or decompressor.unconsumed_tail:
            raise ValueError('invalid PNG data')
    except zlib.error:
        raise ValueError('invalid PNG data') from None
    row_size = 1 + width * channels
    if any(pixels[row * row_size] > 4 for row in range(height)):
        raise ValueError('invalid PNG filter')
    return width, height


def validate_theme(theme):
    if not isinstance(theme, dict) or set(theme) != {'name', 'version', 'author', 'bgColor', 'delay', 'setup', 'sprites', 'loop'}:
        raise ValueError('invalid theme structure')
    if not isinstance(theme['name'], str) or not 1 <= len(theme['name']) <= 80 or any(ord(c) < 32 for c in theme['name']):
        raise ValueError('invalid name')
    if theme['version'] != 1 or not isinstance(theme['author'], str) or len(theme['author']) > 80 or not _integer(theme['bgColor'], 0, 65535) or theme['delay'] != 300 or theme['sprites'] != [] or theme['loop'] != []:
        raise ValueError('unsupported theme')
    setup = theme['setup']
    if not isinstance(setup, list) or not 3 <= len(setup) <= 66:
        raise ValueError('invalid commands')
    for command in setup[:-2]:
        if not isinstance(command, dict) or set(command) != {'type', 'x', 'y', 'image'} or command['type'] != 'image' or not _integer(command['x'], 0, 63) or not _integer(command['y'], 0, 63):
            raise ValueError('unsupported image command')
        width, height = _png_dimensions(command['image'])
        if command['x'] + width > 64 or command['y'] + height > 64:
            raise ValueError('image outside screen')
    bg = theme['bgColor']
    for cmd, content, fg in zip(setup[-2:], ('88:88', 'H:i'), (bg, 65535)):
        expected = {'type': 'datetime', 'content': content, 'font': 'square', 'fgColor': fg, 'bgColor': bg, 'x': 15, 'y': 16}
        if cmd != expected:
            raise ValueError('unsupported clock command')
    data = json.dumps(theme, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    if len(data) > MAX_THEME_BYTES:
        raise ValueError('theme too large')
    return data


def save(directory, data):
    """Create an unguessable new immutable filename; no client-provided paths."""
    directory = Path(directory)
    if directory.is_symlink() or not directory.is_dir():
        raise OSError('custom directory unavailable')
    if sum(1 for item in directory.iterdir() if valid_id(item.stem) and item.suffix == '.json') >= MAX_CUSTOM_THEMES:
        raise OSError('custom theme limit reached')
    name = 'user-' + secrets.token_hex(12)
    fd, tmp = tempfile.mkstemp(prefix='.clock-', dir=directory)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        # Link provides atomic publication and never overwrites an existing file.
        os.link(tmp, directory / (name + '.json'), follow_symlinks=False)
    finally:
        os.unlink(tmp)
    return name
