"""Find a NAS track and stream it as the clock's 24 kHz mono PCM."""

import json
import os
from pathlib import Path
import random
import re
import select
import subprocess
from tempfile import NamedTemporaryFile
import unicodedata


FORMATS = {
    ".aac": "aac", ".alac": "mov", ".ape": "ape", ".flac": "flac",
    ".m4a": "mov", ".mp3": "mp3", ".ogg": "ogg", ".opus": "ogg",
    ".wav": "wav", ".wma": "asf",
}

# Leave headroom for the clock's amplifier and filter the bass its small speaker
# struggles with. The low-pass also reduces aliasing in the clock's 16 kHz output.
MUSIC_OUTPUT_FILTER = (
    "aformat=sample_fmts=fltp:channel_layouts=mono,aresample=24000,"
    "highpass=f=100,lowpass=f=6800,lowpass=f=6800,"
    "alimiter=limit=0.56:attack=5:release=70:level=false:latency=true"
)


def music_query(text):
    text = text.strip().rstrip("。！？!?")
    match = re.fullmatch(
        r"(?:请你?|麻烦你?|能不能|可以|我想让你|我想|帮我|给我|小智|现在|[\s，,])*"
        r"(播放|播|放|来(?:一首|首|点)|想听|听)(?:一下|一首|首|点|些)?\s*(.+)", text)
    if not match:
        return None
    raw = match[2].rstrip("吧").strip()
    query = raw.removesuffix("吗").strip(" 《》「」")
    if re.sub(r"\s+", "", query).casefold() in {"音乐", "歌曲", "歌", "一首音乐", "一首歌",
                                               "nas里的音乐", "nas中的音乐", "nas音乐", "本地音乐"}:
        return ""
    if (re.search(r"故事|笑话|新闻", query) and not raw.startswith("《") or
            re.fullmatch(r"(?:下(?:一)?首|换(?:一)?首)(?:歌|音乐)?", query) or
            re.match(r"(?:大|低|小|高|轻|响)(?:一点|一些|点)", query)):
        return None
    if match[1] in ("听", "想听") and not (query.endswith(("的歌", "音乐", "歌曲")) or raw.startswith("《")):
        return None
    return re.sub(r"的(?:音乐|歌曲|歌)$", "", query)


def _key(text):
    return re.sub(r"[^\w]+", "", unicodedata.normalize("NFKC", text).casefold())


def asks_last_track(text):
    phrase = _key(text)
    question = any(term in phrase for term in ("哪首", "哪一首", "哪个音乐", "什么歌",
                                               "什么音乐", "歌名", "叫什么", "叫啥"))
    reference = any(term in phrase for term in ("刚才", "刚刚", "刚播", "刚放", "刚听",
                                                "这首", "那首", "上一首", "上首", "你找的",
                                                "你播的", "你播放的", "你放的"))
    music = any(term in phrase for term in ("歌", "音乐", "曲", "播", "放", "听", "首", "你找的"))
    return question and reference and music


def last_track_title():
    filename = os.environ.get("CLOCKWISE_MUSIC_HISTORY")
    if filename:
        try:
            title = json.loads(Path(filename).read_text(encoding="utf-8")).get("title")
            if isinstance(title, str) and title.strip():
                return " ".join(title.split())[:100]
        except (OSError, ValueError, AttributeError):
            pass
    return None


def remember_track(title):
    filename = os.environ.get("CLOCKWISE_MUSIC_HISTORY")
    if not filename:
        return
    target = Path(filename)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent, delete=False) as handle:
            temporary = Path(handle.name)
            json.dump({"title": title}, handle, ensure_ascii=False)
        temporary.replace(target)
        return
    except OSError:
        pass  # The live session still has the title if storage is unavailable.
    if temporary is not None:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def find_track(query, *, exclude=None, broaden=False):
    directory = os.environ.get("CLOCKWISE_MUSIC_DIR")
    if not directory:
        return None
    root = Path(directory).resolve()
    needle = _key(query)
    index_path = os.environ.get("CLOCKWISE_MUSIC_INDEX")
    index = {}
    if needle and index_path:
        try:
            with Path(index_path).open(encoding="utf-8") as handle:
                index = {name: artists for name, _, artists in json.load(handle)}
        except (OSError, ValueError, TypeError):
            pass
    matches = []
    library = []
    for folder, _, files in os.walk(root):
        for name in files:
            path = Path(folder, name)
            if (name.startswith(".") or path.suffix.lower() not in FORMATS or path == exclude
                    or path.is_symlink() or not path.is_file()):
                continue
            relative = path.relative_to(root).as_posix()
            artists = index.get(relative, [])
            if not needle or needle in _key(relative) or any(needle == _key(artist) for artist in artists):
                matches.append(path)
            elif broaden:
                library.append(path)
    choices = matches or library
    return random.choice(choices) if choices else None


def _verified_track(track):
    root = Path(os.environ["CLOCKWISE_MUSIC_DIR"]).resolve()
    path = track.resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("选中的音乐文件已无法访问。")
    return path


def _track_input(path):
    return ("ffmpeg", "-nostdin", "-loglevel", "error", "-protocol_whitelist", "file,pipe",
            "-f", FORMATS[path.suffix.lower()], "-i", str(path))


def track_title(track):
    if os.environ.get("CLOCKWISE_MUSIC_DIR"):
        try:
            path = _verified_track(track)
            metadata = subprocess.run(
                (*_track_input(path), "-t", "0", "-map_metadata", "0", "-f", "ffmetadata", "pipe:1"),
                capture_output=True, timeout=2, check=True, encoding="utf-8", errors="replace",
            )
            for line in metadata.stdout.splitlines():
                tag, _, value = line.partition("=")
                if tag.casefold() == "title" and value.strip():
                    return " ".join(re.sub(r"\\(.)", r"\1", value).split())[:100]
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    # The NAS also contains untagged files named as title-artist or artist - title.
    stem = track.stem
    if " - " in stem:
        stem = stem.split(" - ", 1)[1]
    elif "-" in stem:
        stem = stem.rsplit("-", 1)[0]
    return " ".join(stem.split())[:100] or track.stem[:100]


def track_audio(track):
    path = _verified_track(track)
    decoder = subprocess.Popen(
        (*_track_input(path), "-map", "0:a:0",
         "-vn", "-af", MUSIC_OUTPUT_FILTER, "-ac", "1", "-ar", "24000", "-f", "s16le", "pipe:1"),
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    try:
        remainder = b""
        sent_audio = False
        while True:
            if not select.select([decoder.stdout], [], [], 15)[0]:
                raise TimeoutError("本地音乐解码超时。")
            chunk = decoder.stdout.read1(8192)
            if not chunk:
                break
            pcm = remainder + chunk
            size = len(pcm) & ~1
            remainder = pcm[size:]
            if size:
                sent_audio = True
                yield pcm[:size]
        if decoder.wait(timeout=3) != 0 or remainder or not sent_audio:
            raise ValueError("这首音乐无法完整解码。")
    finally:
        decoder.stdout.close()
        if decoder.poll() is None:
            decoder.kill()
            decoder.wait()
