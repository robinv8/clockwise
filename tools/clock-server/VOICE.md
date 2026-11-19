# 迷你时光 AI 陪伴

在电脑上打开 http://127.0.0.1:8766/。首次需要 DeepSeek API Key 和百炼 API Key。已经保存的 Key 会自动读取，Windows 按当前用户加密保存。百炼默认使用北京共享域名。只有使用业务空间专属域名时，才需展开百炼配置填写 API Host。

电脑与时钟需要处于同一个局域网，时钟需刷入支持流式语音的 `s3-prototype` 固件。网页显示等待按键后，短按时钟 BOOT，说一句话。时钟边录边传，百炼 `qwen3-asr-flash-realtime` 检测到约 600 毫秒停顿后结束这一轮识别，最长录音约五秒。DeepSeek `deepseek-flash` 负责生成回复或提取闹钟参数，服务成功保存闹钟后才会生成确认话术。百炼 `qwen3-tts-flash-realtime` 使用 Cherry 音色合成回答，时钟收到首段音频就开始播放。目前每次音频回复最长八秒。网页里的「试一句」可单独验证 DeepSeek 文字对话。网页会显示上次失败的环节。

先在运行服务的 Python 环境安装 `requirements-voice.txt`。运行 `python tools\clock-server\voice.py`，需要时追加 `--clock-ip` 与时钟的局域网 IPv4。也可以通过 `DEEPSEEK_API_KEY`、`DASHSCOPE_API_KEY` 和可选的 `QWEN_REALTIME_HOST` 配置。两把 Key 由各自的模型服务验证，网页只在电脑本机运行。录音发给百炼，DeepSeek 接收文字。

## 时钟主动连接的版本

`s3-cloud` 固件支持微雪 ESP32-S3-RGB-Matrix。时钟本地识别普通话唤醒词「你好小智」。检测到唤醒词后，时钟才向服务发送这一轮录音。可以接着说「给我讲个故事」或「明早七点叫我」。当前预训练模型的唤醒词是固定的，换成「你好，迷你时光」需要替换模型。

用户说完后的停顿由百炼检测。该版本取消了应用的 5 秒录音、8 秒播报和 60 字符回复限制。长回复按段合成，时钟只保留待播音频。设备以本地日期和时间解释闹钟，写入成功后才向云服务确认。闹钟数据存储在时钟的 NVS 中。

### 本地验证

1. 安装 `requirements-voice.txt`。给服务配置 `DASHSCOPE_API_KEY`、`DEEPSEEK_API_KEY` 和随机生成的 `CLOCKWISE_DEVICE_TOKEN`，设备令牌至少 32 个 URL 安全字符。百炼专属域名依然通过 `QWEN_REALTIME_HOST` 配置。
2. 用匹配服务地址的 TLS 证书启动服务，固件构建时指定签发证书的 CA。用主机名连接时证书需要对应的 DNS SAN。本地测试如果用 IP，证书同时填入该地址的 DNS SAN 和 IP SAN，兼容当前固件的 TLS 库。

   ```text
   python tools/clock-server/cloud_voice.py --bind 0.0.0.0 --port 8767 --cert <证书.pem> --key <私钥.pem>
   ```

3. 获取 [Espressif ESP-SR v1.2.0](https://github.com/espressif/esp-sr/tree/v1.2.0)。构建进程使用以下变量。

   | 变量 | 内容 |
   | --- | --- |
   | `CLOCKWISE_ESP_SR_DIR` | ESP-SR 1.2.0 源码目录 |
   | `CLOCKWISE_VOICE_URI` | `wss://<证书中的主机名或 IP>:8767/device` |
   | `CLOCKWISE_VOICE_CA` | 固件信任的服务证书或 CA PEM 文件路径 |
   | `CLOCKWISE_DEVICE_TOKEN` | 与服务相同的设备令牌 |
   | `FW_NAME` | 例如 `CanvasCloud` |

4. 按项目惯例挂接 Canvas 时钟面 `cw-cf-0x07`，然后构建。

   ```sh
   pio run -d firmware -e s3-cloud
   pio run -d firmware -e s3-cloud -t buildfs
   ```

   第一次装机需要应用固件和 WakeNet 的 SPIFFS 模型镜像。用于开发板的 `uploadfs` 会覆盖对应的 SPIFFS 分区，已有内容需要先备份。应用 OTA 只更新应用分区。构建产物包含设备令牌，按配置文件保管。

部署到云端时使用云服务的域名和证书重新构建固件。服务可以自行提供 TLS，也可以只监听默认回环地址，由 HTTPS 反向代理把 `/device` 转发为 WebSocket。时钟主动向服务发起连接。
