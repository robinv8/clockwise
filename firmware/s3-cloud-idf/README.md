# Waveshare S3 Clockwise with factory WakeNet

This build uses ESP-IDF 5.5.3 with Arduino 3.3.7. The model runs on the clock. The existing Clockwise WebSocket client handles the conversation with the NAS after wake detection.

The HUB75 framebuffer and DMA descriptors use internal RAM. The voice buffers and ordinary large allocations use octal PSRAM.

Set these environment variables to absolute paths before building.

| Variable | Directory contents |
| --- | --- |
| `CLOCKWISE_IDF_LIBRARIES` | Dependencies from the PlatformIO `s3-cloud-direct-capture` environment. Stage the HUB75, Adafruit BusIO, Adafruit GFX and Improv libraries as `Matrix`, `BusIO`, `AdafruitGFX` and `Improv`, respectively. Keep the `ArduinoJson`, `ezTime`, `PNGdec` and `WiFiManager` directory names. |
| `CLOCKWISE_CANVAS_DIR` | Fresh Canvas stage produced by `tools/s3-support/stage_canvas.py` from the pinned submodule. |
| `CLOCKWISE_IDF_VOICE_INPUTS` | The generated `CWVoiceCloudConfig.h` for the clock's NAS endpoint and the packed factory WakeNet model named `srmodels.bin`. |

The [Waveshare ESP32-S3-RGB-Matrix firmware](https://www.waveshare.com/wiki/ESP32-S3-RGB-Matrix) contains the `wn9_nihaoxiaozhi_tts` model. In the v2.1.0 factory image used for this build, the packed model starts at byte `0x600402` of the combined image and is 291042 bytes long. Keep the model and the generated NAS configuration out of version control.

Run from the workspace root with ESP-IDF activated.

```sh
python tools/s3-support/stage_canvas.py firmware/.pio/mini-time-canvas
# Set CLOCKWISE_CANVAS_DIR to the absolute path of the staged directory.
idf.py -C firmware/s3-cloud-idf -D IDF_TARGET=esp32s3 build
```

The application image is `clockwise-s3-cloud.bin`. For a clock already running Clockwise with the matching partition layout, install the application through OTA. Preserve the existing bootloader, partition table, and NVS when testing through USB.

See the [Mini Time deployment and rollback guide](../../docs/mini-time-2.0-deployment.md) for the private build inputs and the NAS upgrade order.
