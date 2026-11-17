# Clockwise 网页安装原型

这是一套**本地候选原型，尚未实机验证**。仓库不分发固件二进制文件，必须自行构建并放入对应 assets 目录，否则页面无法开始安装。仅在可恢复的独立测试设备上使用：勾选风险确认、手动加载工具，再点击安装按钮才会请求选择 USB 串口。页面不会自动扫描或烧录。不要在当前正常使用的时钟上测试。

网页须先选择与设备一致的型号：原 ESP32-WROOM-32 4 MB 使用 `candidate-manifest.json`；微雪 ESP32-S3-RGB-Matrix N32R16V 使用 `s3-candidate-manifest.json`。切换型号会清除确认勾选。S3 镜像来自 `tools/s3-support/`，详细的来源、重建和硬件限制见该目录说明。两种镜像均为候选，均尚未完成实机首刷及恢复验证；合并镜像可能覆盖 NVS。

**当前仅供本地测试**：线上管理服务的静态资源白名单尚未包含 S3 清单和镜像，不能直接上线或通过线上页面烧录 S3。发布前需单独更新白名单并确认原有 CSP 和访问保护。

候选镜像来自隔离构建 独立构建目录：根仓库 `feature/ota-updates` 提交 `02414b9acce2dd01f6c26d12007e5cda8de0d37c`，Canvas `d3d2bb51110a9b0dd3088fddd2e8d307d4633eb2`，使用防闪烁与细等宽字体补丁，PNGdec 1.0.1；构建与 45 项原生测试通过。历史原始编译快照未找回，新固件 OTA 响应也未确认，不能视为设备已验证。

候选镜像 SHA-256：`5cee16cf5c590cf41291490d2fa863a8b03aa718ca753077396744c3e56ed24d`；app（仅 OTA 更新片段，不是首次 USB 烧录镜像）SHA-256：`f773fb2b31c2a0b71b11614d43a6e1b7cabbcc240a23798fe3aa1efb819f1db2`。目标板为 PlatformIO `esp32doit-devkit-v1`、ESP32、4 MB Flash、DIO 40 MHz，不保证其他芯片可用。候选文件不是用户设备的 flash 备份。

ESP Web Tools 的官方流程需以 esptool 合并并设置 Flash 参数，本候选镜像将四份输入映射到 0x1000（bootloader）、0x8000（分区表）、0xe000（boot_app0）、0x10000（app），并从地址 0 写入。**合并镜像中的填充会覆盖 0x9000 开始的区域（包括常见 NVS 分区），即使不执行整片擦除也不能保证保留 Wi-Fi 和设置。**切勿承诺不丢数据。

在隔离环境从同一次构建的四个输入重建（先安装/准备可信 esptool）：

```sh
BUILD_DIR=/path/to/firmware/.pio/build/esp32dev \
FRAMEWORK_DIR=/path/to/framework-arduinoespressif32 \
ESPTOOL=/path/to/esptool.py \
sh tools/clock-flasher/make_candidate.sh
```

重新构建必须同时记录源码版本、补丁、工具链和输入散列；不要把用户的 NVS 或已读出的 flash 放进候选镜像。

在本机预览：`python3 -m http.server 18768 --bind 127.0.0.1 --directory tools/clock-flasher`，用 Chrome 或 Edge 打开 `http://localhost:18768/`。局域网或公网访问需要 HTTPS。页面在风险确认后从 `https://unpkg.com/esp-web-tools@10.5.2/dist/web/install-button.js?module` 加载固定版本的 [ESP Web Tools](https://esphome.github.io/esp-web-tools/)，模块再动态加载同源依赖；失败时不会发起串口操作。第三方 CDN 可用性、供应链和隐私需要在发布前评估。

准备正式开放前：独立空白板完成 USB 安装、正确配网和屏幕配置；检验固件支持的 OTA、回滚与防闪烁，并测断电、权限与失败重试；审计镜像来源；验证完整的首次安装及设置清除提示。`new_install_prompt_erase: true` 只是让用户选择是否整片擦除，不保证合并镜像不会覆盖已有设置。现有 NAS 服务只允许固定静态资源且 CSP 仅允许同源脚本/连接，直接把本页面放进去无法使用：需先审慎配置静态路径与适当的 CSP（或完整托管并审计依赖），保留现有访问保护。尚未部署。
