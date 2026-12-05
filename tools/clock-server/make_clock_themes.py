"""Build the original 64×64 artwork in the Clockwise Canvas format."""

import argparse
import base64
import hashlib
import json
import random
import struct
import zlib
from pathlib import Path


def rgb(color):
    return bytes.fromhex(color)


def rgb565(color):
    r, g, b = rgb(color)
    return (r >> 3) << 11 | (g >> 2) << 5 | (b >> 3)


def chunk(kind, content):
    return (struct.pack(">I", len(content)) + kind + content
            + struct.pack(">I", zlib.crc32(kind + content)))


class Pixels:
    def __init__(self, width=64, height=64, background="000000"):
        self.width, self.height = width, height
        self.rows = [bytearray(rgb(background) * width) for _ in range(height)]

    def rect(self, x, y, width, height, color):
        left, right = max(0, x), min(self.width, x + width)
        if right <= left:
            return
        row = rgb(color) * (right - left)
        for line in self.rows[max(0, y):min(self.height, y + height)]:
            line[3 * left:3 * right] = row

    def disk(self, x, y, radius, color):
        for dy in range(-radius, radius + 1):
            width = int((radius * radius - dy * dy) ** 0.5)
            self.rect(x - width, y + dy, width * 2 + 1, 1, color)

    def border(self, x, y, width, height, color):
        self.rect(x, y, width, 1, color)
        self.rect(x, y + height - 1, width, 1, color)
        self.rect(x, y, 1, height, color)
        self.rect(x + width - 1, y, 1, height, color)

    def png(self, top=0, height=None):
        rows = self.rows[top:top + height] if height is not None else self.rows
        filtered = []
        for row in rows:
            # Sub filtering compresses flat pixel-art fields and gradients well.
            filtered.append(b"\x01" + row[:3] + bytes((a - b) % 256 for a, b in zip(row[3:], row)))
        return (b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", struct.pack(">IIBBBBB", self.width, len(rows), 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(b"".join(filtered), 9))
                + chunk(b"IEND", b""))


class Theme:
    def __init__(self, name, background):
        self.art = Pixels(background=background)
        self.data = {"name": name, "version": 1, "author": "Mini Time",
                     "bgColor": rgb565(background), "delay": 300,
                     "setup": [], "sprites": [], "loop": []}

    def time(self, x, y, color, plate, *, font="big-fixed", value="H:i"):
        self.data["setup"].append(
            {"type": "datetime", "content": value, "font": font, "fgColor": rgb565(color),
             "bgColor": rgb565(plate), "x": x, "y": y})

    def animation(self, x, y, frames, step, period):
        assert all(frame.width == frames[0].width and frame.height == frames[0].height
                   for frame in frames)
        assert x + frames[0].width <= 64 and y + frames[0].height <= 64
        for row, source in enumerate(frames[0].rows, y):
            self.art.rows[row][3 * x:3 * (x + frames[0].width)] = source
        self.data["loop"].append({"type": "sprite", "sprite": len(self.data["sprites"]),
                                  "x": x, "y": y, "frameDelay": step, "loopDelay": period})
        self.data["sprites"].append([{"image": image(frame.png())} for frame in frames])

    def definition(self):
        self.data["setup"][:0] = [
            {"type": "image", "x": 0, "y": y, "image": image(self.art.png(y, 8))}
            for y in range(0, 64, 8)]
        return self.data


def image(png):
    assert len(png) <= 1023
    return base64.b64encode(png).decode("ascii")


def stars(art, count, seed, color, rows):
    rng = random.Random(seed)
    for _ in range(count):
        art.rect(rng.randrange(art.width), rng.choice(rows), 1, 1, color)


def neon():
    bg = "08091B"
    t = Theme("霓虹数字", bg)
    a = t.art
    for x, y, w, h, color in [(2, 7, 60, 50, "191036"), (4, 9, 56, 46, "33256C"),
                               (6, 11, 52, 42, "124B67"), (6, 18, 52, 28, "263458")]:
        a.border(x, y, w, h, color)
    for y in (14, 48):
        a.rect(11, y, 12, 1, "EC41D6")
        a.rect(40, y, 13, 1, "35DEEF")
    a.rect(29, 50, 6, 1, "F18AE2")
    t.time(8, 38, "75F9FA", bg)
    return t


def block_world():
    t = Theme("我的世界风格", "438DAC")
    a = t.art
    for y, color in [(0, "4A9EB9"), (9, "51ACC4"), (36, "70C4CB")]:
        a.rect(0, y, 64, 10, color)
    skies = []
    for tone in ("4A9EB9", "5A819C", "273855", "1E2C49"):
        sky = Pixels(64, 17, tone)
        daylight = tone in ("4A9EB9", "5A819C")
        sky.rect(49, 3, 8, 8, "FFDF91" if daylight else "DFE6BF")
        if not daylight:
            sky.rect(53, 3, 4, 4, tone)
            stars(sky, 14, 17, "CDD8CA", range(1, 14))
        for x, y in [(4, 7), (25, 3)]:
            cloud = "C7ECE1" if daylight else "596682"
            sky.rect(x, y, 12, 3, cloud)
            sky.rect(x + 3, y - 2, 6, 2, cloud)
        skies.append(sky)
    t.animation(0, 0, skies, 2000, 10000)
    a.rect(5, 19, 54, 19, "142B32")
    a.border(4, 18, 56, 21, "283D3B")
    for x, y, height in [(4, 44, 10), (17, 46, 8), (47, 43, 10), (57, 48, 6)]:
        a.rect(x + 3, y, 3, height, "79513E")
        a.rect(x, y - 3, 9, 5, "347951")
        a.rect(x + 1, y - 4, 6, 2, "65AC58")
    a.rect(0, 53, 64, 11, "684537")
    a.rect(0, 52, 64, 3, "63AF52")
    rng = random.Random(32)
    for x in range(0, 64, 4):
        a.rect(x, rng.randrange(56, 63), 3, 2, rng.choice(["795344", "9A714F", "533B31"]))
    t.time(8, 35, "EEF7CC", "142B32")
    return t


def retro_led():
    t = Theme("复古电子钟", "242831")
    a = t.art
    a.rect(5, 13, 54, 39, "121319")
    a.border(4, 12, 56, 41, "5A606A")
    a.rect(7, 20, 50, 24, "1B100F")
    a.border(7, 20, 50, 24, "47322A")
    for x in range(10, 36, 4):
        a.rect(x, 47, 2, 1, "55525B")
    a.rect(49, 46, 3, 3, "C24120")
    a.rect(49, 46, 1, 1, "FFAB54")
    a.rect(11, 16, 8, 1, "767782")
    t.time(8, 39, "FFB657", "1B100F")
    return t


def cat():
    bg = "251833"
    t = Theme("像素猫猫", bg)
    a = t.art
    stars(a, 24, 11, "784068", list(range(2, 15)) + list(range(37, 64)))
    a.rect(4, 16, 56, 21, "352341")
    a.border(4, 16, 56, 21, "7E486F")
    a.rect(8, 57, 48, 3, "695070")
    frames = []
    for blink in (False, False, False, True, False, False):
        face = Pixels(34, 21, bg)
        face.rect(4, 7, 23, 14, "DC966D")
        face.rect(5, 3, 6, 6, "DC966D")
        face.rect(20, 3, 6, 6, "DC966D")
        face.rect(7, 5, 2, 3, "B75C6B")
        face.rect(22, 5, 2, 3, "B75C6B")
        face.rect(8, 11, 15, 9, "FFCB9F")
        for x in (10, 20):
            face.rect(x, 12, 3 if blink else 2, 1 if blink else 3, "392635")
        face.rect(14, 15, 3, 1, "A65165")
        face.rect(6, 16, 3, 1, "F8A0A0")
        face.rect(22, 16, 3, 1, "F8A0A0")
        face.rect(27, 16, 4, 4, "DC966D")
        face.rect(30, 12 if blink else 13, 3, 6, "DC966D")
        frames.append(face)
    t.animation(15, 37, frames, 200, 4000)
    t.time(8, 32, "FFE6C1", "352341")
    return t


def space():
    t = Theme("太空舷窗", "111A2B")
    a = t.art
    a.disk(31, 32, 30, "395272")
    a.disk(31, 32, 28, "243958")
    a.disk(31, 32, 25, "080E27")
    for x, y in [(14, 16), (26, 12), (43, 16), (47, 24), (19, 44), (31, 51), (44, 46)]:
        a.rect(x, y, 1, 1, "B6D1E6")
    orbit = []
    for shift in (0, 2, 4, 2):
        frame = Pixels(24, 12, "080E27")
        frame.disk(10 + shift, 5, 5, "7256A1")
        frame.disk(9 + shift, 4, 3, "AE77BC")
        frame.rect(3 + shift, 6, 16, 1, "E0ACBA")
        orbit.append(frame)
    t.animation(24, 42, orbit, 700, 4000)
    a.rect(7, 22, 50, 18, "101A33")
    for x in (7, 54):
        a.rect(x, 22, 3, 1, "70BBD7")
        a.rect(x, 39, 3, 1, "70BBD7")
    t.time(8, 37, "CEEFFF", "101A33")
    return t


def sunrise():
    t = Theme("温柔日出", "232347")
    a = t.art
    for band, color in enumerate(("28234E", "3B2D62", "68406E", "925676", "C0737D",
                                   "E29380", "F5A889", "FCBD92")):
        a.rect(0, band * 6, 64, 6, color)
    a.disk(31, 30, 13, "FEDA9A")
    a.disk(31, 28, 10, "FFE5AD")
    a.rect(0, 48, 64, 16, "423052")
    for x, y, w in [(0, 45, 10), (8, 43, 8), (16, 46, 6), (43, 44, 9), (52, 41, 12)]:
        a.rect(x, y, w, 20, "423052")
    a.rect(6, 23, 52, 19, "392741")
    a.border(6, 23, 52, 19, "B77178")
    rays = []
    for shift in (0, 2, 4, 2):
        frame = Pixels(21, 9, "68406E")
        frame.rect(9, 2, 3, 4, "E7A185")
        frame.rect(4 - shift, 6, 2, 2, "BD7383")
        frame.rect(15 + shift, 6, 2, 2, "BD7383")
        rays.append(frame)
    t.animation(21, 13, rays, 620, 4000)
    t.time(8, 38, "FFE6B0", "392741")
    return t


def jellyfish():
    t = Theme("深海水母", "061D37")
    a = t.art
    for y, color in [(0, "123A56"), (11, "0E314D"), (46, "092741"), (57, "06192D")]:
        a.rect(0, y, 64, 9, color)
    stars(a, 26, 9, "326981", list(range(1, 15)) + list(range(44, 63)))
    a.rect(6, 16, 52, 21, "09243E")
    a.border(6, 16, 52, 21, "255E73")
    frames = []
    for lift in (0, 1, 2, 1, 0, 1):
        frame = Pixels(48, 27, "061D37")
        for x, y, color in [(3, 7 + lift, "3DD7D0"), (29, 3 + lift, "A587E5")]:
            frame.disk(x + 6, y + 5, 6, color)
            frame.rect(x, y + 5, 13, 2, color)
            frame.rect(x + 3, y + 2, 6, 1, "D0F8F4")
            frame.rect(x, y + 7, 13, 4, "061D37")
            for offset in (2, 6, 10):
                frame.rect(x + offset, y + 7, 1, 6 + (offset + lift) % 4, color)
                frame.rect(x + offset + 1, y + 12, 1, 2, color)
        frames.append(frame)
    t.animation(8, 37, frames, 500, 4000)
    t.time(8, 33, "9FEAF1", "09243E")
    return t


def cafe():
    t = Theme("雨天咖啡馆", "302637")
    a = t.art
    a.rect(7, 3, 50, 45, "253B50")
    a.border(7, 3, 50, 45, "876258")
    a.rect(31, 4, 2, 17, "876258")
    a.rect(0, 49, 64, 15, "583A3B")
    a.rect(0, 48, 64, 2, "A37357")
    a.rect(22, 58, 22, 2, "E3A77C")
    a.rect(25, 50, 14, 8, "E7B98E")
    a.border(38, 51, 4, 5, "E7B98E")
    a.rect(26, 50, 11, 1, "7C4B3D")
    a.rect(6, 22, 52, 19, "3C2A32")
    a.border(6, 22, 52, 19, "A36E58")
    frames = []
    for offset in (0, 2, 4, 6):
        frame = Pixels(20, 15, "253B50")
        for x, y in [(1, 0), (7, 7), (13, 1), (18, 9)]:
            frame.rect(x, (y + offset) % 12, 1, 3, "7A9BAC")
        frames.append(frame)
    t.animation(10, 5, frames, 300, 2000)
    t.time(8, 37, "FFE0A7", "3C2A32")
    return t


def flip():
    t = Theme("复古翻页钟", "19252C")
    a = t.art
    a.rect(4, 13, 56, 39, "2D3E43")
    a.border(4, 13, 56, 39, "59696A")
    for x in (8, 34):
        a.rect(x, 20, 22, 21, "E0C9A5")
        a.rect(x, 19, 22, 3, "BB9573")
        a.rect(x, 40, 22, 2, "BA9473")
    a.rect(31, 27, 2, 2, "DCB697")
    a.rect(31, 33, 2, 2, "DCB697")
    frames = []
    for offset in (0, 1, 3, 6, 10, 15):
        frame = Pixels(20, 3, "2D3E43")
        frame.rect(offset, 1, min(5, 20 - offset), 1, "A77F66")
        frames.append(frame)
    t.animation(22, 44, frames, 100, 60000)
    t.time(11, 31, "302C2D", "E0C9A5", font="square", value="H")
    t.time(37, 31, "302C2D", "E0C9A5", font="square", value="i")
    return t


def snow():
    t = Theme("雪夜木屋", "152744")
    a = t.art
    a.disk(49, 10, 5, "D3DCDB")
    a.disk(51, 9, 4, "152744")
    a.rect(0, 53, 64, 11, "8FAEC0")
    a.rect(0, 54, 64, 2, "B4C9D0")
    for x in (4, 51):
        for y, width in [(40, 3), (43, 7), (46, 11)]:
            a.rect(x + (11 - width) // 2, y, width, 4, "264757")
        a.rect(x + 5, 50, 2, 4, "49394C")
    a.rect(21, 45, 22, 12, "68434D")
    for y in range(39, 46):
        a.rect(31 - (y - 38) * 2, y, 2 + (y - 38) * 4, 1, "D2D5D3" if y < 43 else "543F55")
    for x in (24, 36):
        a.rect(x, 48, 4, 4, "FFCA7D")
    a.rect(30, 50, 4, 7, "3C3044")
    a.rect(6, 18, 52, 21, "182941")
    a.border(6, 18, 52, 21, "5A617D")
    frames = []
    for i in range(6):
        frame = Pixels(36, 13, "152744")
        for x, y in [(1, 0), (7, 8), (16, 3), (22, 8), (29, 0), (33, 6)]:
            frame.rect((x + i // 2) % 36, (y + i * 2) % 13, 1, 1, "BDCDDA")
        frames.append(frame)
    t.animation(2, 3, frames, 300, 3000)
    t.time(8, 35, "FFE4AB", "182941")
    return t


def famicom_controller():
    red, gold, ink = "7A1C30", "E4C287", "211E21"
    t = Theme("红白机", red)
    a = t.art
    a.rect(0, 1, 64, 2, "B83548")
    a.rect(2, 6, 60, 22, "F3DEB4")
    a.rect(4, 4, 56, 26, "F3DEB4")
    a.rect(7, 8, 50, 19, ink)
    a.rect(7, 27, 50, 1, "B48458")

    # Controller face with the hardware's gold plate and red button wells.
    a.rect(3, 36, 58, 24, "461726")
    a.rect(2, 34, 60, 24, "AA3041")
    a.rect(4, 35, 56, 21, gold)
    a.rect(4, 35, 56, 1, "F4DBA4")
    a.rect(5, 55, 54, 1, "AD754E")
    a.rect(11, 38, 5, 15, ink)
    a.rect(6, 43, 15, 5, ink)
    a.rect(12, 39, 3, 1, "595051")
    a.rect(7, 44, 3, 1, "595051")
    a.rect(12, 44, 3, 3, "382F31")
    for x in (25, 32):
        a.rect(x, 47, 5, 3, "553637")
        a.rect(x + 1, 47, 3, 1, "8D5E53")
    for x in (45, 54):
        a.disk(x, 44, 4, "75323A")
        a.disk(x, 43, 3, "C52F43")
        a.rect(x - 1, 42, 3, 1, "F16A69")
    # A and B use hand-drawn 3×5 legends.
    for x, letter in ((44, ("110", "101", "110", "101", "110")),
                      (53, ("010", "101", "111", "101", "101"))):
        for dy, row in enumerate(letter):
            for dx, pixel in enumerate(row):
                if pixel == "1":
                    a.rect(x + dx, 49 + dy, 1, 1, "643940")
    leds = [Pixels(4, 2, color) for color in ("FF7564", "EB4D4E", "B83548", "EB4D4E")]
    t.animation(30, 31, leds, 400, 2000)
    t.time(8, 25, "FFF0C8", ink)
    return t


def switch_dual_controller():
    red, white = "E60012", "FFF7ED"
    t = Theme("红白双手柄", red)
    a = t.art
    # Keep the inner edges square and round only the outside shoulders.
    for dx, inset in enumerate((4, 2, 1, 1)):
        a.rect(20 + dx, 3 + inset, 1, 22 - 2 * inset, white)
        a.rect(43 - dx, 3 + inset, 1, 22 - 2 * inset, white)
    a.rect(24, 3, 7, 22, white)
    a.rect(33, 3, 7, 22, white)
    a.rect(22, 8, 2, 12, red)
    a.rect(24, 5, 5, 18, red)
    a.disk(25, 10, 2, white)
    a.disk(38, 16, 2, red)

    small = {
        "N": ("101", "111", "111", "101", "101"),
        "I": ("111", "010", "010", "010", "111"),
        "T": ("111", "010", "010", "010", "010"),
        "E": ("111", "100", "110", "100", "111"),
        "D": ("110", "101", "101", "101", "110"),
        "O": ("010", "101", "101", "101", "010"),
    }
    large = {
        "S": ("01111", "11000", "11000", "01110", "00011", "00011", "11110"),
        "W": ("10001", "10001", "10001", "10101", "10101", "11011", "01010"),
        "I": ("111", "010", "010", "010", "010", "010", "111"),
        "T": ("11111", "00100", "00100", "00100", "00100", "00100", "00100"),
        "C": ("01111", "11000", "10000", "10000", "10000", "11000", "01111"),
        "H": ("10001", "10001", "10001", "11111", "10001", "10001", "10001"),
    }
    for word, alphabet, y, gap in (("NINTENDO", small, 28, 2), ("SWITCH", large, 35, 3)):
        width = sum(len(alphabet[letter][0]) for letter in word) + gap * (len(word) - 1)
        x = (64 - width) // 2
        for letter in word:
            glyph = alphabet[letter]
            for dy, row in enumerate(glyph):
                for dx, pixel in enumerate(row):
                    if pixel == "1":
                        a.rect(x + dx, y + dy, 1, 1, white)
            x += len(glyph[0]) + gap
    t.time(8, 60, white, red)
    return t


def handheld_lcd():
    shell, screen = "8A9271", "B6C36E"
    t = Theme("掌机绿屏", shell)
    a = t.art
    a.rect(2, 3, 60, 58, "D7DAC0")
    a.rect(5, 8, 54, 36, "56644A")
    a.rect(8, 12, 48, 27, screen)
    a.rect(43, 14, 10, 5, "59653F")
    a.rect(44, 15, 8, 3, screen)
    a.rect(53, 15, 1, 3, "59653F")
    a.rect(4, 18, 2, 2, "A66144")
    a.rect(13, 47, 4, 12, "3A473B")
    a.rect(9, 51, 12, 4, "3A473B")
    a.disk(45, 52, 3, "7A4C55")
    a.disk(54, 49, 3, "7A4C55")
    a.rect(27, 56, 5, 1, "747E63")
    a.rect(34, 54, 5, 1, "747E63")
    t.time(14, 29, "344332", screen, font="square")
    return t


def racer_gauge():
    panel = "130F17"
    t = Theme("像素赛车仪表", panel)
    a = t.art
    a.rect(0, 2, 64, 3, "8C2635")
    a.rect(4, 10, 56, 25, "211923")
    a.border(4, 10, 56, 25, "623342")
    a.rect(4, 42, 56, 10, "291A23")
    for x in range(4, 60, 4):
        a.rect(x, 39, 1, 2, "92576A")
        a.rect(x, 44, 3, 6, "4B3036")
    a.rect(4, 55, 56, 3, "882B3C")
    for col in range(7):
        a.rect(41 + col * 2, 54 + (col % 2), 2, 2, "E7C5A8")
    t.time(8, 28, "FFDDB2", "211923")
    return t


def arena_fighter():
    bg = "1C102D"
    t = Theme("街机格斗计时器", bg)
    a = t.art
    a.rect(0, 0, 64, 4, "723F79")
    for x in (3, 35):
        a.border(x, 9, 26, 8, "F2C56D")
        a.rect(x + 1, 10, 24, 6, "4B254D")
    a.disk(31, 13, 2, "FACD78")
    a.rect(5, 21, 54, 18, "2B1640")
    a.rect(0, 55, 64, 9, "4E2257")
    for x in range(0, 64, 8):
        a.rect(x + 1, 59, 6, 2, "A74778")
        a.rect(x + 4, 56, 4, 1, "CB6E8A")
    a.rect(6, 46, 5, 2, "B15E90")
    a.rect(53, 46, 5, 2, "B15E90")
    t.time(8, 35, "FFE8AF", "2B1640")
    return t


def stadium_led():
    t = Theme("红色点阵球场", "191318")
    a = t.art
    a.rect(1, 3, 62, 45, "382028")
    a.border(1, 3, 62, 45, "834340")
    a.rect(4, 10, 56, 31, "210E17")
    a.rect(4, 38, 56, 1, "602831")
    for x in (7, 53):
        a.rect(x, 6, 4, 1, "CA7264")
    a.rect(2, 52, 60, 12, "233437")
    a.rect(2, 53, 60, 1, "668D73")
    a.rect(31, 53, 1, 11, "688F77")
    a.border(25, 54, 13, 9, "668D73")
    t.time(8, 31, "FF6B58", "210E17")
    return t


def vinyl_player():
    t = Theme("黑胶唱机", "211A29")
    a = t.art
    a.rect(2, 8, 60, 36, "412A3C")
    a.border(2, 8, 60, 36, "986277")
    a.disk(15, 26, 12, "160F20")
    a.disk(15, 26, 8, "33253B")
    a.disk(15, 26, 3, "DD7B71")
    a.rect(28, 14, 34, 24, "291D2C")
    a.rect(6, 47, 52, 11, "2E2335")
    a.rect(8, 61, 5, 1, "D4848B")
    a.rect(51, 61, 5, 1, "D4848B")
    t.time(28, 27, "F3DBB0", "291D2C", font="square")
    return t


def cassette_player():
    t = Theme("磁带随身听", "18213A")
    a = t.art
    a.rect(3, 6, 58, 34, "866C73")
    a.rect(5, 5, 54, 35, "DDAC84")
    a.rect(8, 11, 48, 24, "574457")
    a.rect(23, 18, 18, 11, "312D44")
    a.rect(26, 22, 12, 4, "141B30")
    for x in (16, 47):
        a.disk(x, 23, 7, "261D35")
        a.disk(x, 23, 5, "A18189")
        a.disk(x, 23, 2, "2C2640")
    a.rect(5, 43, 54, 18, "26273C")
    a.border(5, 43, 54, 18, "7C5B67")
    t.time(8, 57, "FFC481", "26273C")
    return t


def mech_cockpit():
    t = Theme("机甲座舱", "131C29")
    a = t.art
    a.border(7, 6, 50, 13, "386373")
    a.rect(9, 8, 46, 9, "172D3A")
    a.rect(6, 23, 52, 20, "1E2936")
    a.border(6, 23, 52, 20, "4B7180")
    for y in range(18, 50, 7):
        a.rect(1, y, 3, 4, "9E4155")
        a.rect(60, y, 3, 4, "9E4155")
    for x in range(7, 56, 8):
        a.rect(x, 49, 5, 4, "304B5F")
        a.rect(x, 49, 4, 1, "729D9F")
    a.rect(14, 58, 36, 2, "754053")
    t.time(8, 38, "F3E1BC", "1E2936")
    return t


def sonar():
    bg = "071F2A"
    t = Theme("深海声呐", bg)
    a = t.art
    a.disk(31, 31, 27, "0D3642")
    a.disk(31, 31, 26, bg)
    a.disk(31, 31, 20, "103641")
    a.disk(31, 31, 19, bg)
    a.rect(31, 9, 1, 43, "174551")
    a.rect(9, 31, 45, 1, "174551")
    a.rect(7, 23, 50, 16, bg)
    a.rect(22, 53, 19, 1, "3C8290")
    a.rect(29, 56, 5, 1, "3C8290")
    t.time(8, 37, "91F3D9", bg)
    return t


def lava_flow():
    bg = "210F25"
    t = Theme("火山熔岩", bg)
    a = t.art
    a.rect(0, 3, 64, 2, "51324B")
    for x, y, w in ((1, 31, 8), (7, 35, 12), (52, 28, 12), (46, 37, 15)):
        a.rect(x, y, w, 8, "4C2943")
    a.rect(7, 10, 50, 18, "311828")
    a.border(7, 10, 50, 18, "6C384A")
    a.rect(0, 55, 64, 9, "8D2F3F")
    for x, w, y in ((0, 12, 56), (10, 16, 60), (25, 14, 57), (38, 13, 62), (48, 16, 56)):
        a.rect(x, y, w, 2, "F06642")
        a.rect(x + 2, y, w - 4, 1, "FFB34F")
    t.time(8, 25, "FFE1A4", "311828")
    return t


def metro_board():
    t = Theme("像素地铁站", "122233")
    a = t.art
    a.rect(0, 4, 64, 2, "65C8B4")
    a.rect(5, 12, 54, 20, "1D3346")
    a.border(5, 12, 54, 20, "6CAAAB")
    for x in (3, 15, 28, 41, 55):
        a.rect(x, 36, 3, 6, "4D6175")
        a.rect(x - 1, 35, 5, 1, "7298A2")
    a.rect(0, 42, 64, 13, "0D1B2B")
    a.rect(0, 54, 64, 1, "608294")
    a.rect(0, 58, 64, 6, "3D5062")
    for x in range(0, 64, 6):
        a.rect(x, 56, 3, 1, "FFC97B")
    t.time(8, 28, "DCF8CC", "1D3346")
    return t


ARTWORK = {
    "neon-digits": neon, "block-world": block_world, "retro-led": retro_led,
    "pixel-cat": cat, "space-porthole": space, "gentle-sunrise": sunrise,
    "deep-sea-jellyfish": jellyfish, "rainy-cafe": cafe, "retro-flip": flip,
    "snow-cabin": snow, "red-arcade": famicom_controller,
    "switch-dual-controller": switch_dual_controller,
    "handheld-lcd": handheld_lcd, "racer-gauge": racer_gauge, "arena-fighter": arena_fighter,
    "stadium-led": stadium_led, "vinyl-player": vinyl_player, "cassette-player": cassette_player,
    "mech-cockpit": mech_cockpit, "sonar": sonar, "lava-flow": lava_flow, "metro-board": metro_board,
}


def build(output):
    output.mkdir(parents=True, exist_ok=True)
    for slug, draw in ARTWORK.items():
        factory_id = "user-" + hashlib.sha256(("mini-time/" + slug).encode()).hexdigest()[:24]
        data = json.dumps(draw().definition(), ensure_ascii=False, separators=(",", ":"))
        assert len(data.encode("utf-8")) < 22000
        (output / (factory_id + ".json")).write_text(data + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
