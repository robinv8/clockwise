#!/bin/sh
set -eu
# Inputs must be from the same verified build. Does not compile, flash, or publish.
: "${BUILD_DIR:?set BUILD_DIR to the PlatformIO esp32dev build directory}"
: "${FRAMEWORK_DIR:?set FRAMEWORK_DIR to framework-arduinoespressif32}"
: "${ESPTOOL:?set ESPTOOL to an esptool executable}"
output="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)/assets/clockwise-esp32-1.4.4-candidate.bin"
"$ESPTOOL" --chip esp32 merge_bin -o "$output" --flash_mode dio --flash_freq 40m --flash_size 4MB \
  0x1000 "$BUILD_DIR/bootloader.bin" 0x8000 "$BUILD_DIR/partitions.bin" \
  0xe000 "$FRAMEWORK_DIR/tools/partitions/boot_app0.bin" 0x10000 "$BUILD_DIR/firmware.bin"
shasum -a 256 "$output"
