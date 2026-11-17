# 微雪 ESP32-S3-RGB-Matrix 适配原型

**只用于开发研究，尚未验证设备，不要刷入、发布或接入线上烧录平台。** 目标是用户照片中的微雪 ESP32-S3-RGB-Matrix；这不是通用 ESP32-S3-WROOM-2 开发板固件，也不是已有 ESP32 时钟的固件。

根据[微雪产品资料](https://docs.waveshare.net/ESP32-S3-RGB-Matrix/)和[官方示例配置](https://github.com/waveshareteam/ESP32-S3-RGB-Matrix/blob/main/example/idf_v5.5.2/sdkconfig.defaults)，目标板标称 32 MB Flash、16 MB PSRAM；HUB75 在电路板上固定为下表。GPIO3 为芯片的启动绑定位，但此板厂商确实将它用于 C，启动条件必须实测；不应将此图误用于其他板。

| HUB75 信号 | GPIO | HUB75 信号 | GPIO |
|---|---:|---|---:|
| R1 | 4 | G1 | 5 |
| B1 | 6 | R2 | 7 |
| G2 | 15 | B2 | 16 |
| A | 18 | B | 8 |
| C | 3 | D | 42 |
| E | 9 | LAT | 40 |
| OE | 2 | CLK | 41 |

`waveshare-s3-prototype.patch` 基于隔离基线 `feature/ota-updates` 的根提交 `02414b9acce2dd01f6c26d12007e5cda8de0d37c`、Canvas `d3d2bb51110a9b0dd3088fddd2e8d307d4633eb2`，并要求**先应用** `tools/s3-support/canvas-thin-fixed.patch`（其中包含现有防闪烁修改；具体检查基线是否已打补丁，避免重复）。不改动旧 ESP32 环境。

实验改动：使用板载映射、`opi_opi`、32 MB flash、USB CDC、通用 S3 编译配置；修正颜色交换沿用旧版 ESP32 GPIO 的问题；禁用会和 OE GPIO2 冲突的状态 LED；禁用 LDR GPIO35 相关初始化与读取（其 GPIO35 用于八线内存），在 S3 上返回 -1。**网页中的 E 和亮度传感器设置不会按原样生效**，这是待完善项。保留定制 OTA，但原有 OTA HTTPS 不验证服务器证书，不应用于不可信网络。此构建默认继承 Arduino-ESP32 2.0.16 与现有 HUB75 DMA 库 3.0.12，厂商示例为 Arduino 3.3.7 / ESP-IDF 5.5.2，编译通过不等于运行兼容。

隔离构建示例，`SOURCE_ROOT` 必须是按上述基线和补丁准备的**独立副本**，先 dry-run；需 PlatformIO `espressif32@6.7.0` 和 `PNGdec@1.0.1`：

```sh
cd "$SOURCE_ROOT"
patch -p1 --dry-run < /path/to/clockwise/tools/s3-support/waveshare-s3-prototype.patch
patch -p1 < /path/to/clockwise/tools/s3-support/waveshare-s3-prototype.patch
FW_NAME=Canvas pio run -d firmware -e s3-prototype
pio test -d firmware -e native
```

本次隔离构建成功，原生测试 45/45 通过（这些测试不覆盖硬件显示）。应用镜像位于 构建目录下的 `firmware.bin`，SHA-256 `adf1a78225905f8f497cff4379994b12de1e07399cf900fa0c3d11114e791218`。该文件只是应用片段，**不是完整 USB 首刷镜像，也不是原厂固件备份**；临时文件可能被清理。

实板验证之前需：先读取并核对实板芯片、Flash/PSRAM 与原版分区并安全备份可恢复镜像；验证板载 USB CDC、启动绑定位、内存识别、供电及实际屏幕扫描和驱动；测试完整配网、Canvas 加载、颜色交换、时间刷新和 OTA/失败回退。板载音频、RTC、传感器和 SD 并未实现。成功编译不代表上述任何一项通过。

## 研究用途的 USB 首刷候选

`assets/waveshare-s3-candidate.bin` 需由使用者自行构建；此前研究用途镜像是四段合并候选；`candidate-manifest.json` 的芯片族为 `ESP32-S3`，从地址 `0x0000` 写入。**尚未在板上验证，不是可交付的烧录版本，也没有接入线上烧录页。**这不是原厂固件备份。合并文件会覆盖分区间的区域，包括 NVS；即使不选择整片擦除，也不能保证保留 Wi-Fi 和设置。

| 输入 | 合并地址 | SHA-256 |
| --- | --- | --- |
| bootloader.bin | `0x0000` | `1a29b3d2ef7e94c9a6abece2cb31564351c5afc4d35ae1f363d828dda1bde0c2` |
| partitions.bin | `0x8000` | `1d9cca96de0fe07ad7fc0648b9878ddecd9ce565e38b589ad20fea698ed4c80c` |
| boot_app0.bin | `0xe000` | `f94c5d786a7a8fab06ac5d10e33bf37711a6697636dc037559ea19cc410a17f0` |
| firmware.bin | `0x10000` | `adf1a78225905f8f497cff4379994b12de1e07399cf900fa0c3d11114e791218` |

合并结果大小 1,235,296 字节，SHA-256 `8f557485bb4bb3cf4e902055715d724e48182bbe92c79f12421cca8eae9b9c50`。上述地址来自所用 Arduino-ESP32 PlatformIO 构建器；尤其 S3 引导程序从 `0x0000` 起，不是旧 ESP32 的 `0x1000`。镜像头为 DOUT、80 MHz、32 MB；`opi_opi` 选择 OPI 启动程序与 OPI Flash/PSRAM 库，ROM 头部显示 DOUT 不等于将模组 Flash 配置成 QIO。模块 N32R16V 的 32 MB Octal Flash、16 MB Octal PSRAM 规格见[乐鑫模组规格书](https://documentation.espressif.com/esp32-s3-wroom-2_datasheet_en.html)。

当前使用 Arduino `default_8MB.csv`，两块 OTA app 分区各 3264 KiB，应用约 1142 KiB，足以容纳当前镜像；分区表只覆盖前 8 MB，不代表已利用全部 32 MB。容量检查不代表 OTA 能成功或安全。

重新生成和校验（需要先按本文件开头准备好完全相同的独立构建）：

```sh
export BUILD_DIR=/path/to/firmware/.pio/build/s3-prototype
export FRAMEWORK_DIR=/path/to/framework-arduinoespressif32
export ESPTOOL=/path/to/esptool.py
export PYTHON=/path/to/python-with-esptool-dependencies
sh tools/s3-support/merge-candidate.sh /tmp/waveshare-s3-candidate.bin
cmp /tmp/waveshare-s3-candidate.bin tools/s3-support/assets/waveshare-s3-candidate.bin
python3 tools/s3-support/check-candidate.py
```

合并脚本和校验脚本不会打开串口或改写设备。当前已核对四段逐字节一致、镜像头与容量，以及重新合并结果一致。仍需对具体板卡确认 USB 接口及供电路径，备份原厂固件，完成独立 USB 首刷、内存识别、配网、64×64 屏扫描和 OTA/恢复的实测。
