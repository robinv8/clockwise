#!/bin/sh
set -eu
: "${BUILD_DIR:?Set BUILD_DIR to the s3-prototype build directory}"
: "${FRAMEWORK_DIR:?Set FRAMEWORK_DIR to framework-arduinoespressif32}"
: "${ESPTOOL:?Set ESPTOOL to a trusted esptool.py}"
: "${PYTHON:=python3}"
OUT="${1:-waveshare-s3-candidate.bin}"
"$PYTHON" "$ESPTOOL" --chip esp32s3 merge_bin -o "$OUT" \
  --flash_mode dout --flash_freq 80m --flash_size 32MB \
  0x0000 "$BUILD_DIR/bootloader.bin" \
  0x8000 "$BUILD_DIR/partitions.bin" \
  0xe000 "$FRAMEWORK_DIR/tools/partitions/boot_app0.bin" \
  0x10000 "$BUILD_DIR/firmware.bin"
