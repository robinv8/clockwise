#!/usr/bin/env python3
"""Compare the candidate image to the four trusted build outputs; does not flash."""
import hashlib
import json
import os
from pathlib import Path

root = Path(__file__).resolve().parent
build = Path(os.environ['BUILD_DIR'])
framework = Path(os.environ['FRAMEWORK_DIR'])
image = (root / 'assets/waveshare-s3-candidate.bin').read_bytes()
manifest = json.loads((root / 'candidate-manifest.json').read_text())
assert manifest['builds'][0]['chipFamily'] == 'ESP32-S3'
assert manifest['builds'][0]['parts'] == [{'path': 'assets/waveshare-s3-candidate.bin', 'offset': 0}]
assert manifest['new_install_prompt_erase'] is True
parts = [(0x0000, build / 'bootloader.bin'),
         (0x8000, build / 'partitions.bin'),
         (0xe000, framework / 'tools/partitions/boot_app0.bin'),
         (0x10000, build / 'firmware.bin')]
for offset, path in parts:
    data = path.read_bytes()
    assert image[offset:offset + len(data)] == data, f'mismatch: {path}'
    print(f'{path.name}: offset 0x{offset:x}, {len(data)} bytes, identical')
app_size = (build / 'firmware.bin').stat().st_size
assert app_size <= 3264 * 1024, 'OTA application exceeds app0/app1 partition'
assert image[0] == 0xe9, 'invalid ESP image magic'
assert image[2] == 3 and image[3] == 0x5f, 'unexpected bootloader flash mode/frequency/size header'
print(f'image SHA-256: {hashlib.sha256(image).hexdigest()}')
