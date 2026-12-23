# 迷你时光 2.0 构建、部署与回退

开发版使用微雪 ESP32-S3-RGB-Matrix、64×64 HUB75 面板、ESP-IDF 5.5.3、Arduino 3.3.7 和原厂 WakeNet。兼容性检查使用通用 ESP32 的 PlatformIO `esp32dev`。上线前按 [15 项验收报告](mini-time-2.0-acceptance.md) 完成实机门槛，再参考 [仓库发布流程](../RELEASE.md)。

## 构建和复测

1. 在仓库根目录准备根据 Git 指针检出的 Canvas 子模块。使用下面的命令将三份补丁应用到一个新建构建目录。设备运行时切换由这份源码实现。

   ```text
   python tools/s3-support/stage_canvas.py firmware/.pio/mini-time-canvas-stage
   ```

2. 设置三个绝对路径环境变量。依赖目录来自 PlatformIO 的 `s3-cloud-direct-capture` 资料，精确目录布局见 [S3 构建说明](../firmware/s3-cloud-idf/README.md)。

   | 变量 | 内容 |
   | --- | --- |
   | `CLOCKWISE_IDF_LIBRARIES` | `Matrix`、`BusIO`、`AdafruitGFX`、`Improv`、`ArduinoJson`、`ezTime`、`PNGdec`、`WiFiManager` |
   | `CLOCKWISE_CANVAS_DIR` | 第一步生成的目录 |
   | `CLOCKWISE_IDF_VOICE_INPUTS` | 私有目录中的 `CWVoiceCloudConfig.h` 和 `srmodels.bin` |

   私有配置需定义 `cloudVoiceUri`、`cloudVoiceCertificate` 和 `cloudVoiceHeaders`。填入试用 NAS 的 WSS 地址、签发 CA，以及以 CRLF 结尾的 `Authorization: Bearer …` 请求头。令牌与 NAS 私有配置一致。资料与生成的私有固件均应放在个人可访问的私有目录。本次测试产物使用 `clockwise-test.invalid` 和测试令牌，供构建核验。

   `firmware/.pio/mini-time-2.0-delivery` 包含测试应用镜像、构建时生成的分区文件、首次安装参数和 `SHA256SUMS.txt`。现有本机私有输入也已单独构建，产物保存在忽略目录 `firmware/.pio/mini-time-2.0-private`。试用前核对私有配置与设备、NAS 和分区表的匹配情况。

3. 从已启用 ESP-IDF 5.5.3 的终端编译。指定独立输出目录和 `SDKCONFIG`，使配置从仓库的默认值生成。常规装机只用匹配分区布局的应用 OTA 镜像。

   ```text
   idf.py -C firmware/s3-cloud-idf -B C:/path/to/mini-time-private -D IDF_TARGET=esp32s3 -D SDKCONFIG=C:/path/to/mini-time-private/sdkconfig build
   ```

   Windows 使用现有 PlatformIO ESP-IDF 工具链时，可运行 `cmake -S firmware/s3-cloud-idf -B firmware/.pio/mini-time-private -G Ninja -D IDF_TARGET=esp32s3` 加上指向独立文件的绝对 `SDKCONFIG` 和指向 ESP-IDF Python 的 `PYTHON` 参数，再运行 `cmake --build firmware/.pio/mini-time-private`。先在环境中准备 IDF 所需 Python 模块、Ninja 与 Xtensa 工具链。本次 Windows 构建使用 CMake/Ninja 和已有的 PlatformIO ESP-IDF Python 环境。

4. 运行自动化回归。服务完整测试请使用 Linux 文件系统，以覆盖原子发布主题所需的硬链接和拒绝符号链接的分支。可选的 `MINI_TIME_LEGACY_THEMES` 为两个旧主题副本所在目录。手机测试需要 Playwright 和 Chromium，可用 `MINI_TIME_BROWSER` 指定本机 Chrome。

   ```text
   pio test -d firmware -e native
   python -m unittest discover -s tools/clock-server
   python -m unittest discover -s tools -p test_clockwise_mcp_bridge.py
   python tools/theme-maker/test_mini_time_page.py -v
   git diff --check
   ```

## 分阶段切换

以下是获得授权后执行的步骤。优先使用备用设备、测试 NAS 端口和隔离 Wi-Fi。A1、D1–D3 应使用同一候选版本和同一套试用配置。

1. 记下当前设备固件标识、运行分区、NAS 镜像 ID 与 Compose 项目名。保留上版应用镜像、主题管理器源码和静态文件、Compose 配置、播放历史及 Canvas 目录。通过设备 `/api/alarms` 记录现有槽位配置，备份设备设置和 NVS。保管回退材料及访问口令。
2. 按 [NAS 配置模板](../tools/clock-server/nas/README.md) 准备语音容器。先对新镜像执行 `docker compose config --quiet` 和 `build voice`。把相同的主题目录配置给 Canvas 服务、主题管理器与语音服务。确认两个旧主题文件确实存在，并对照 22 个自定义主题及已发布的自制主题。音乐目录只读挂载，播放历史目录留给容器写入。小度适配器保留独立运行。
3. 先升级 NAS 语音服务和主题管理器。切换前核对 `CLOCK_DEVICE_URL` 与当前时钟身份，避免沿用失效的 DHCP 地址。优先使用已验证的固定租约或容器可解析的稳定主机名。只读核对 `/get` 的固件、表盘和 `X-CW_THEME_RUNTIME: 1` 以及 `/api/mini-time` 的当前主题。若不匹配，停止对该目标写入。核对管理器的 `CLOCK_CUSTOM_DIR` 指向已备份的可写自定义目录，确认主题列表包括 22 个自定义主题和两个旧主题。主题管理器配套使用本版 `tools/clock-server/server.py` 与 `tools/theme-maker`，保留现有访问口令和 Canvas 校验配置。旧固件会继续使用主题设置回读和重启路径，页面会显示旧固件的确认范围。语音服务根据设备 `start` 上报的能力选择闹钟编辑、音量和续听路径。
4. 为试用设备构建私有固件。确认待刷的是微雪 S3 且分区表与当前设备一致，选用现有 **应用 OTA** 途径。先检查校时、旧闹钟回读、昼夜亮度、扬声器、NAS 语音连接和主题切换。设备 `/themes` 可保存主题管理器地址，首页随后显示直达主题库的入口。MCP、OTA 和旧配置页用于高级维护。
5. 完成 [逐项实机验收](mini-time-2.0-acceptance.md)。核对漏响、重复响、错误取消、错误覆盖和虚假成功的次数，再决定扩大试用范围。

## 回退

| 部件 | 回退方法 |
| --- | --- |
| NAS 语音 | 用新项目的相同 Compose 配置停止新语音容器，启动旧镜像和原项目。回读健康状态并唤醒试用设备报时。需要时从备份回退最近歌曲记录。 |
| 主题管理器 | 恢复同一版本的 `server.py` 与 `tools/theme-maker` 静态文件，沿用原路径、端口和访问口令。已发布主题仍可供旧 Canvas 读取。 |
| S3 固件 | 用现有应用 OTA 刷回已保留的旧应用镜像，确认 `cw-alarms` 槽位、时间和 Canvas 配置。遇到不能 OTA 的情况，通过 USB 按匹配分区表只写所选的应用分区，再验证启动分区及设置。全片擦除、重建分区和还原 NVS 应按原设备备份另行操作。 |
| 本地既有数据 | 闹钟继续使用 `cw-alarms` 命名空间、原槽位键及记录布局，新增版本占用原有填充字节。日间亮度、音量和 Canvas 主题沿用原键。夜间计划和主题库地址使用新增键，旧固件可继续读取旧设置。贪睡只随本次供电运行，回退前记录需要重新安排的贪睡和闹钟。 |

## 维护接口和已知试用条件

- 2.0 设备用 `X-CW_THEME_RUNTIME` 声明即时切换，提交后轮询设备返回的编号。成功需要设备加载并保存，NAS 和语音都以设备结果为准。设备没校时时先显示时间占位，校时后再应用已保存的主题。若启动时读不到主题，显示内置时间表盘。
- 保留已发布的 Canvas JSON 和可重建的子模块源码。已从时钟配置的 Canvas 服务只读核对 24 个现网主题，两个旧主题与本地备份的差异仅为显示名称。屏幕显示仍以实机试用记录为准。
- 既有 NVS 写入失败会反馈失败。设备处于铃响、贪睡或失去连接时，以实测的恢复和响铃记录判定可靠性。换主题时，闹钟响铃优先。

Canvas 继续使用上游的 JSON 命令与 PNG 渲染。本项目把下载放在独立任务，验证候选数据后才提交到表盘。时间同步使用后台 SNTP，实机试用包含上游讨论中的异常 NTP 和 Wi-Fi 恢复场景。 [上游 Canvas 文档](https://github.com/jnthas/clockwise/wiki/Canvas-Clockface) · [PNG 解码问题](https://github.com/jnthas/clockwise/issues/105) · [NTP 异常问题](https://github.com/jnthas/clockwise/issues/94) · [启动与 Wi-Fi 讨论](https://github.com/jnthas/clockwise/issues/107) · [上游 PR 列表](https://github.com/jnthas/clockwise/pulls)


## 2026 年 12 月 22 日 NAS 实际部署与回退

本次沿用已安装的 Python、websockets 17.4 和 FFmpeg 7.1.5 运行环境，用只读挂载切换到工作树新版源码。镜像 ID 代表运行环境，确认版本时还需检查挂载目录和源码校验清单。未修改 Canvas 服务、固件或路由器。

- NAS 私有备份位于 `~/.local/share/mini-time-backup-20261222-01`。容器配置、原服务目录与证书、播放历史、索引、Canvas 目录和两个服务镜像均已备份，三项 SHA-256 校验通过。包含敏感数据，禁止分享或提交。时钟回读快照在本地忽略目录 `firmware/.pio/before-nas-20261222.json`。
- NAS 新版目录为 `~/.local/share/mini-time-release-20261222-01`。Compose 项目为 `mini-time-20261222`，配置文件为 `compose.json`。20 个源文件校验见 `source.sha256`，正式管理器 24 次请求的结果见 `quiet-results.json`。依次记录主题编号、回执秒数、显示回执、是否请求重启、编号是否匹配和语音连接。
- 管理器保留原认证与 `127.0.0.1:18787` 绑定。实际目标为局域网时钟 `192.168.31.135`。管理器容器内未解析到 clockwise.local，后续 DHCP 地址变化时先核对设备，再修改 compose.json 中的 CLOCK_DEVICE_URL 并重建 manager。未配置新的对外访问入口。语音沿用原 8767 加密连接和本机 8766 状态页。
- 两个服务共用 NAS 的 `~/clockwise-manager/themes` 和 `~/clockwise-canvas/custom`。语音只读，管理器只能写自定义主题目录。旧容器已停止并保留，避免同时启动争用端口。临时预检容器已停止。

在 NAS 用户终端执行以下只读检查。完整镜像校验可能需要一段时间。

```sh
(cd ~/.local/share/mini-time-backup-20261222-01 && sha256sum -c SHA256SUMS)
cd ~/.local/share/mini-time-release-20261222-01
sha256sum -c source.sha256
docker compose -p mini-time-20261222 -f compose.json ps
```

如需整体回退，先确认语音空闲并保留切换后新产生的历史和主题。执行 `~/.local/share/mini-time-release-20261222-01/rollback.sh`，该脚本停止两个新服务并启动两个旧容器。脚本已做语法检查，未实际触发回退。旧管理器仍指向旧地址且会请求重启，回退后先核实目标，切勿直接用旧管理器换表盘。回退不覆盖共享音乐历史或主题。完成后检查容器状态、时钟连接与设置。
