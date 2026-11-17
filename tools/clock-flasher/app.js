const ids = ['test-device', 'erase-risk', 'recovery'];
const checks = ids.map(id => document.getElementById(id));
const enable = document.getElementById('enable-installer');
const installer = document.getElementById('installer');
const status = document.getElementById('flash-state');
const board = document.getElementById('board');
const boardInfo = document.getElementById('board-info');
const boards = Object.freeze({
  esp32: { asset: './assets/clockwise-esp32-1.4.4-candidate.bin', manifest: './candidate-manifest.json', info: 'ESP32-WROOM-32 · 4 MB Flash：原版开发板候选固件，尚未实机验证。' },
  'waveshare-s3': { asset: './assets/waveshare-s3-candidate.bin', manifest: './s3-candidate-manifest.json', info: '微雪 ESP32-S3-RGB-Matrix · N32R16V：32 MB Flash / 16 MB PSRAM 候选固件，尚未实机验证。请确认模块型号及板载 HUB75 接口。' }
});
let revision = 0;
const update = () => { enable.disabled = !Object.hasOwn(boards, board.value) || !checks.every(box => box.checked); if (enable.disabled) { revision++; installer.replaceChildren(); enable.hidden = false; status.textContent = '请选择开发板并勾选以上三项；页面不会自动连接设备。'; } };
checks.forEach(box => box.addEventListener('change', update));
board.addEventListener('change', () => {
  checks.forEach(box => { box.checked = false; });
  boardInfo.textContent = boards[board.value]?.info || '选择开发板后查看对应固件信息。不同型号不能混刷。';
  update();
});
enable.addEventListener('click', async () => {
  if (!Object.hasOwn(boards, board.value) || !checks.every(box => box.checked)) return;
  const selectedBoard = board.value, selectedRevision = revision;
  if (!window.isSecureContext || !('serial' in navigator)) {
    status.textContent = '请在电脑 Chrome 或 Edge 中通过 HTTPS（或本机 localhost）打开本页。';
    return;
  }
  enable.disabled = true;
  status.textContent = '正在加载安装工具，不会自动连接设备。';
  try {
    const asset = await fetch(boards[selectedBoard].asset, { cache: 'no-store' });
    if (!asset.ok) { status.textContent = '固件文件不存在，请先按项目说明自行构建并安装候选镜像。'; return; }
    await import('https://unpkg.com/esp-web-tools@10.5.2/dist/web/install-button.js?module');
    if (selectedRevision !== revision || board.value !== selectedBoard || !checks.every(box => box.checked)) { update(); return; }
    const host = document.createElement('esp-web-install-button');
    host.setAttribute('manifest', boards[selectedBoard].manifest);
    const button = document.createElement('button');
    button.slot = 'activate'; button.textContent = '连接 USB 并安装候选固件';
    host.append(button); installer.replaceChildren(host);
    status.textContent = '确认接线安全后，点击安装按钮并选择 USB 串口。';
    enable.hidden = true;
  } catch {
    status.textContent = '安装工具加载失败，请检查网络或网站的内容安全策略。';
  } finally { enable.disabled = !Object.hasOwn(boards, board.value) || !checks.every(box => box.checked); }
});
