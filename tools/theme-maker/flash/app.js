const ids = ['test-device', 'erase-risk', 'recovery'];
const checks = ids.map(id => document.getElementById(id));
const enable = document.getElementById('enable-installer');
const installer = document.getElementById('installer');
const status = document.getElementById('flash-state');
const board = document.getElementById('board');
const boardInfo = document.getElementById('board-info');
const boards = Object.freeze({
  esp32: { chip:'ESP32', digest:'5cee16cf5c590cf41291490d2fa863a8b03aa718ca753077396744c3e56ed24d', asset: './assets/clockwise-esp32-1.4.4-candidate.bin', manifest: './candidate-manifest.json', info: 'ESP32-WROOM-32 · 4 MB Flash：原版开发板候选固件，尚未实机验证。' },
  'waveshare-s3': { chip:'ESP32-S3', digest:'8f557485bb4bb3cf4e902055715d724e48182bbe92c79f12421cca8eae9b9c50', asset: './assets/waveshare-s3-candidate.bin', manifest: './s3-candidate-manifest.json', info: '微雪 ESP32-S3-RGB-Matrix · N32R16V：32 MB Flash / 16 MB PSRAM 候选固件，尚未实机验证。请确认模块型号及板载 HUB75 接口。' }
});
let revision=0,verified=false;
const confirmed=()=>verified&&checks.every(box=>box.checked);
function update(){
  enable.disabled=!confirmed();
  installer.replaceChildren();
  enable.hidden=false;
  status.textContent=confirmed()?'准备就绪。手动加载工具后，仍需选择串口才能安装。':'请先核对开发板与镜像，再勾选以上三项。不会自动连接设备。';
}
for(const box of checks)box.onchange=()=>{revision++;update();};
board.onchange=async()=>{
  const version=++revision;
  verified=false;
  for(const box of checks){box.checked=false;box.disabled=true;}
  update();
  const target=boards[board.value];
  if(!target){boardInfo.textContent='选择开发板后查看对应固件信息。不同型号不能混刷。';return;}
  if(!window.isSecureContext||!crypto.subtle){
    boardInfo.textContent='请使用电脑 Chrome 或 Edge，在 HTTPS 或本机 localhost 下校验固件。';
    return;
  }
  boardInfo.textContent='正在核验开发板清单和候选镜像…';
  try{
    const manifest=await fetch(target.manifest,{cache:'no-store',redirect:'error'});
    if(!manifest.ok)throw Error('未找到固件清单。');
    const {builds}=await manifest.json();
    const part=builds?.[0]?.parts?.[0];
    if(builds?.length!==1||builds[0].chipFamily!==target.chip||builds[0].parts?.length!==1||
       part?.offset!==0||'./'+part?.path!==target.asset)throw Error('清单与开发板不匹配。');
    const res=await fetch(target.asset,{cache:'no-store',redirect:'error'});
    if(!res.ok)throw Error('缺少对应的 USB 首刷镜像。请先安装与清单一致的候选文件。');
    const hash=await crypto.subtle.digest('SHA-256',await res.arrayBuffer());
    const hex=Array.from(new Uint8Array(hash),x=>x.toString(16).padStart(2,'0')).join('');
    if(hex!==target.digest)throw Error('镜像校验不一致，已禁止安装。');
    if(version!==revision)return;
    boardInfo.textContent=target.info+' 清单与 SHA-256 校验通过。';
    if(!('serial' in navigator)){
      status.textContent='此浏览器不支持 Web Serial。请换用电脑 Chrome 或 Edge。';
      return;
    }
    verified=true;
    for(const box of checks)box.disabled=false;
    update();
  }catch(error){
    if(version===revision)boardInfo.textContent=error.message;
  }
};
board.onchange();
enable.onclick=async()=>{
  if(!confirmed()||enable.disabled)return;
  const target=boards[board.value], version=revision;
  enable.disabled=true;
  status.textContent='正在加载安装工具，不会自动连接设备。';
  try{
    await import('https://unpkg.com/esp-web-tools@10.5.2/dist/web/install-button.js?module');
    if(version!==revision||!confirmed())return;
    const host=document.createElement('esp-web-install-button');
    host.setAttribute('manifest',target.manifest);
    const button=document.createElement('button');
    button.slot='activate';button.textContent='连接 USB 并安装候选固件';
    host.append(button);installer.replaceChildren(host);
    status.textContent='核对板型、接线和备份后，点击安装按钮并选择 USB 串口。';
    enable.hidden=true;
  }catch{
    if(version===revision)status.textContent='安装工具加载失败，请检查网络或网站的内容安全策略。';
  }finally{if(version===revision)enable.disabled=!confirmed();}
};
