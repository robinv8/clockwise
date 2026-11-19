"""Set up the pinned ESP-SR checkout and local device credentials for s3-cloud."""

import json
import os
from pathlib import Path
import re
import shutil
from urllib.parse import urlsplit

Import("env")


def required(name):
    value = os.environ.get(name, "")
    if not value:
        raise ValueError(f"Set {name} as documented in tools/clock-server/VOICE.md.")
    return value


root = Path(required("CLOCKWISE_ESP_SR_DIR")).resolve()
model = root / "model/wakenet_model/wn9_nihaoxiaozhi"
libraries = root / "lib/esp32s3"
archives = ("wakenet", "dl_lib", "c_speech_features", "hufzip",
            "esp_audio_front_end", "esp_audio_processor")
if not all((libraries / f"lib{name}.a").is_file() for name in archives):
    raise ValueError("CLOCKWISE_ESP_SR_DIR must point to esp-sr v1.2.0.")

uri = required("CLOCKWISE_VOICE_URI")
if urlsplit(uri).scheme != "wss" or not urlsplit(uri).hostname:
    raise ValueError("CLOCKWISE_VOICE_URI must be a wss:// URL.")
token = required("CLOCKWISE_DEVICE_TOKEN")
if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", token):
    raise ValueError("CLOCKWISE_DEVICE_TOKEN must have at least 32 URL-safe characters.")
certificate = Path(required("CLOCKWISE_VOICE_CA")).read_text(encoding="ascii")
if "-----BEGIN CERTIFICATE-----" not in certificate:
    raise ValueError("CLOCKWISE_VOICE_CA must point to a PEM certificate.")

build = Path(env.subst("$BUILD_DIR"))
build.mkdir(parents=True, exist_ok=True)
header = build / "CWVoiceCloudConfig.h"
contents = "#pragma once\n"
for name, value in {
    "cloudVoiceUri": uri,
    "cloudVoiceHeaders": f"Authorization: Bearer {token}\r\n",
    "cloudVoiceCertificate": certificate,
}.items():
    contents += f"static constexpr char {name}[] = {json.dumps(value)};\n"
if not header.exists() or header.read_text(encoding="ascii") != contents:
    header.write_text(contents, encoding="ascii")

assets = build / "voice-model"
target = assets / model.name
target.mkdir(parents=True, exist_ok=True)
for name in ("_MODEL_INFO_", "wn9_data", "wn9_index"):
    source = model / name
    destination = target / name
    if not destination.exists() or destination.stat().st_mtime < source.stat().st_mtime:
        shutil.copy2(source, destination)

env.Replace(PROJECT_DATA_DIR=str(assets))
env.Append(CPPPATH=[str(build), str(root / "include/esp32s3"), str(root / "src/include")],
           LIBPATH=[str(libraries)], LIBS=list(archives))
env.BuildSources("$BUILD_DIR/esp-sr", str(root / "src"), ["-<*>", "+<esp_process_sdkconfig.c>"])
