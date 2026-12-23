# NAS 语音服务

此模板仅部署语音容器。保留原有主题管理器、Canvas 服务和时钟固件。镜像从上级目录的源码构建，修改后需要重建。历史语音压缩包不参与构建。

## 准备

1. 记录原容器的镜像 ID、项目名和挂载路径，保留旧镜像与部署目录，备份播放历史。
2. 在仓库外准备只读私有目录。沿用与时钟匹配的 `server.pem`、`server-key.pem` 和 `providers.json`。JSON 对象需要字符串字段 `DASHSCOPE_API_KEY`、`DEEPSEEK_API_KEY`、`CLOCKWISE_DEVICE_TOKEN`。可选的 `QWEN_REALTIME_HOST` 留空时使用共享域名。
3. 沿用 NAS 主题目录。服务自动发现符合命名规则的 `user-*.json`。两个旧主题需另有 `children-hyrule.json` 和 `children-hyrule-thin.json`。只用仓库的自定义主题时，删除下面的两个主题变量，默认读取 `tools/clock-server/themes`。
4. 确认容器用户可读私有目录、主题、音乐和歌手索引，可写播放历史目录。索引应为已有文件。

在 `tools/clock-server/nas/.env` 设置以下变量。将示例编号、路径和地址替换为 NAS 实际值。模板使用 Linux 主机网络，绑定地址应为时钟能访问且与证书匹配的局域网 IPv4 地址。

```dotenv
CLOCKWISE_UID=1000
CLOCKWISE_GID=1000
CLOCKWISE_BIND=192.0.2.10
CLOCKWISE_PRIVATE_DIR=/srv/clockwise/private
CLOCKWISE_THEME_DIR=/srv/clockwise/themes
CLOCK_THEME_IDS=children-hyrule-thin,children-hyrule
CLOCKWISE_MUSIC_DIR=/srv/music
CLOCKWISE_MUSIC_INDEX=/srv/clockwise/artist-index.json
CLOCKWISE_STATE_DIR=/srv/clockwise/music-state
```

## 验证与切换

从仓库根目录检查配置和构建镜像。这两步不会启动容器。

```sh
docker compose -p clockwise-voice-next -f tools/clock-server/nas/compose.yaml config --quiet
docker compose -p clockwise-voice-next -f tools/clock-server/nas/compose.yaml build voice
```

安排切换时先停止原语音容器，释放 8766 和 8767 端口，再启动新服务。

```sh
docker compose -p clockwise-voice-next -f tools/clock-server/nas/compose.yaml up -d --wait
curl -fsS http://127.0.0.1:8766/status
```

健康检查只确认状态页面可访问。检查时钟重连，实际唤醒后询问时间、切换主题、点歌并停止播放。回退时用相同项目名和配置执行 `stop voice`，再启动原容器。

## 其他组件

主题管理器沿用原部署的 `CLOCK_DEVICE_URL` 和 `CLOCK_THEME_DIR`。小度适配器 `dueros_brightness.py` 提供独立的指令转换函数，需由调用方传入令牌和设备亮度回调。语音容器未开放小度接口。
