# 迷你时光网页与控制 API

服务提供迷你时光首页、[时光画集与原作者致谢](../../docs/mini-time-collection.md)、制作指南、USB 烧录和手机控制台。默认仅监听 127.0.0.1。首页和体验模式无需设备，操作实机需使用本服务的访问口令。

```sh
export CLOCK_TOKEN='替换为至少32位随机字符串'
export CLOCK_THEME_DIR='/path/to/clockwise-canvas'
export CLOCK_THEME_IDS='example-theme'
export CLOCK_DEVICE_URL='http://192.168.1.100'
# 可选：未设置时使用与本服务同级的 theme-maker 目录
# export CLOCK_WEB_DIR='/path/to/theme-maker'
python3 tools/clock-server/server.py
```

打开 `http://127.0.0.1:8787/` 预览首页。通过顶部导航进入画集 `/collection`、指南 `/guide.html`、烧录 `/flash/` 或控制台 `/control`。控制台默认使用示例数据，选择“连接时钟”后读入实机数据。断开或刷新后清除本页口令。旧地址 `/maker` 和 `/index.html` 统一进入 `/control#gallery`。

部署时同步更新 server.py、custom_themes.py 与整个 [theme-maker 目录](../theme-maker/README.md)，保留 site.js、mini.css、app.js、guide.html 和 flash/ 等资源的相对路径。USB 镜像需单独准备并校验。

控制台要求支持运行时主题、设置与闹钟接口的微雪 S3 固件。表盘时间使用浏览器时间模拟，预览只绘制静态图层。设置按字段保存，亮度和音量分开请求。闹钟每次保存必须提供上次读到的槽位版本，冲突返回 409，需刷新核对后再操作。设备写入后会重新读取并核对，确认失败时请先刷新，避免重复操作。

- `GET /api/mini-time` 读取当前表盘、下一次闹钟、时钟校时及语音状态。POST 仅允许一次提交 brightness、volume 或 night 其中一项。
- `GET /api/alarms` 读取四槽。POST 提交 slot、revision、enabled、minute、repeat、seconds、firstDate，成功后返回最新槽位。
- 自定义表盘使用 `CLOCK_CUSTOM_DIR` 指向 Canvas 共享目录，`CLOCK_CANVAS_ORIGIN` 指向其 HTTPS 源站。两个目录未共享时，本机临时发布的图片不会自动送到 NAS。
- 从仓库根目录执行 `python tools/theme-maker/test_control.py` 验证控制台，依赖 Playwright 和 Chromium，可用 MINI_TIME_BROWSER 指定 Chrome。

先确认主题 JSON 实际位于 `CLOCK_THEME_DIR`，且 ID 同时在原有 Canvas 服务允许列表中。白名单必须由管理员维护；禁止把不受信任的文件放进该目录。设备目标是固定的，API 不接受客户端指定地址。运行服务的用户必须能够访问主题文件和时钟。

所有 API 需要 `X-Clock-Token` 请求头。令牌须由管理员私下保存，使用足够长的随机值。不存在公开注册或重置流程；别把令牌提交进仓库。服务没有 TLS，部署时只绑定本地，并仅通过可靠的 HTTPS 反向代理 / Cloudflare Tunnel 暴露；应另外使用身份认证和限流。不要把设备的 HTTP 端点暴露到互联网。部署前需结合实际访问模式完成安全评估和真机测试。

- `GET /api/themes`：列出白名单中存在的主题，返回 `{ "themes": [{ "id": "...", "name": "..." }] }`。
- `GET /api/themes/<id>/file`：返回白名单主题 JSON，用于前端预览；需认证，响应不可缓存。真实 Canvas 不支持的元素不应被预览器宣称支持。
- `GET /api/status`：读取设备当前主题、固件和钟面名称。
- `POST /api/switch`：`Content-Type: application/json`，内容 `{ "theme": "example-theme" }`。服务先写入配置并回读确认，再发送重启请求；成功仅代表指令和重启前配置确认，不代表实体屏幕显示成功。失败不代表状态一定未改变，应先查状态再决定是否重试。

```sh
python3 -m unittest discover -s tools/clock-server -p 'test_*.py' -v
```

此实现不负责修改 Canvas 静态文件服务、云隧道和 DNS。正式上公网前应先用隔离测试设备验证 `/set`、`/restart` 和重启后主题读取，再配置独立身份认证和 HTTPS 入口。对于用户照片等私人主题，需考虑所有持令牌者都能读取主题内容。

## 自制主题（部署前需完成共享目录与 Canvas 联调）

`POST /api/themes` 接收 `{ "theme": { ... } }`，必须带原来的 `X-Clock-Token`，成功返回 HTTP 201 和 `{ "id": "user-...", "name": "..." }`。它只保存，不会切换或重启设备。之后使用原有 `POST /api/switch`。如果切换失败，文件仍然保存；应先检查设备状态再重试，不能把 502 当成操作一定未发生。获取列表和文件仍受令牌保护。

为避免保存成功而时钟无法读取，自制主题功能默认关闭。运营者必须建立独立共享目录并设置：

```sh
CLOCK_CUSTOM_DIR=/app/custom
CLOCK_CANVAS_ORIGIN=https://192.168.x.x:4443
```

`CLOCK_CANVAS_ORIGIN` 必须是运营者事先配置的固定 LAN Canvas HTTPS 地址，不接受浏览器传入。当前私人 Canvas 是自签名证书，manager 的发布检查使用不验证证书的 TLS 连接并对返回内容与本地文件计算 SHA-256 作比对；这不是公网可信传输方案，应保持在可信局域网并优先改为验证证书。只有请求对应 JSON 成功且内容一致，manager 才向时钟发送切换配置。检查成功也不保证时钟能访问或已经显示，仍需看实物/服务日志。

现有 NAS 上两个容器的主题目录是不同的只读挂载，不能只在 manager 的 `/app/themes` 写文件。需要先备份 Canvas 服务脚本与容器配置，新建专属共享目录（仅运行用户可写），将其挂载为 manager 的 `/app/custom` 可写，并挂载为 Canvas 容器 `/canvas/custom` 只读。当前 NAS 的 `/canvas` 已是指向 `/path/to/clockwise-canvas` 的只读绑定，所以如果新目录位于该宿主目录的 `custom/` 下，Canvas 可通过现有只读绑定读取；manager 仍需专门可写绑定。不要为此把整个 Canvas 目录或根文件系统改为可写。

`canvas_custom.py` 只读取 `/user-<24位小写十六进制>.json`，拒绝其他路径、符号链接和超限文件；`canvas-server-custom.patch` 是针对当前私人 Canvas `server.py` 的最小补丁，需先检查原文件并备份，拷贝 `canvas_custom.py` 至同一 `/canvas` 目录后应用；它保留原固定主题白名单。Canvas 服务仍无主题访问认证，任何可访问现有 4443 局域网服务的人可能读取已知文件路径；不要将此端口公开到互联网。

管理员令牌认证后，只接受当前网页生成的静态图片+时钟格式，限制每张 PNG 解码前文件小于 1024 字节、画面范围、指令类型、主题大小不超过 22000 字节并原子写入，自制主题最多 100 个。保存的文件名由服务器生成，不使用输入作为路径；保留原始图片的权利与内容仍由使用者负责。当前没有网页删除或自动备份机制，上线前先使用无私人数据的测试主题验证共享目录、服务校验和屏幕读取。
