# 迷你时光网页

按 [clock-server 启动说明](../clock-server/README.md) 运行同源服务。页面共用 site.js 的导航、像素山景和 mini.css 的配色与布局。手机通过菜单访问各页。新增静态文件需同步检查 server.py 的公开资源清单。

- 首页 `/` 可进入时光画集 `/collection`、从零制作指南 `/guide.html`、固件烧录 `/flash/` 和控制台 `/control`。
- 画集提供 [30 款示例表盘](../../docs/mini-time-collection.md) 的动画预览和 JSON 下载。控制台体验模式不会写入设备。连接后只列出当前服务已登记的表盘，断开或刷新后清除本页口令。
- 旧入口 `/maker` 与 `/index.html` 转到 `/control#gallery`。点击“＋ 照片表盘”在浏览器中裁切图片并调整时间背景色。保存时仅上传包含裁切图像的 Canvas JSON。服务端和时钟使用的 Canvas 文件服务需共享主题目录。点击“应用表盘”才会请求切换，请核对回读结果和实体屏幕。
- USB 烧录需使用支持 Web Serial 的桌面浏览器，通过 localhost 或 HTTPS 访问。按 [首刷镜像说明](../clock-flasher/README.md) 和 [S3 说明](../s3-support/README.md) 校验公开的 Canvas 1.4.4 候选镜像，放到 flash/assets/ 下对应清单指定的位置。二进制文件不随 Git 分发。缺失或摘要不符时页面会禁用烧录。仅供匹配的新设备验证，已有设备请走对应版本的升级流程，切勿发布含私人配置的固件。
