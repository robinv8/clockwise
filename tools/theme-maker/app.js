'use strict';
const $ = id => document.getElementById(id);
const state = { image: null, time: '10:08' };
const background = document.createElement('canvas'); background.width = background.height = 64;
const display = document.createElement('canvas'); display.width = display.height = 64;
const bgCtx = background.getContext('2d', { willReadFrequently: true });
const displayCtx = display.getContext('2d', { willReadFrequently: true });
const pixel = $('pixel').getContext('2d');
const led = $('led').getContext('2d');
let selectedThemePreview=null;
const inputs = ['zoom','x','y','bg','name'];
const bg565 = color => { const n = parseInt(color.slice(1), 16); return ((n >> 19) << 11) | (((n >> 10) & 63) << 5) | ((n >> 3) & 31); };
function quantize(value) { const r=(value>>11)&31,g=(value>>5)&63,b=value&31; return [Math.floor(r*255/31),Math.floor(g*255/63),Math.floor(b*255/31)]; }
function drawBackground() {
  bgCtx.fillStyle = '#101b21'; bgCtx.fillRect(0,0,64,64);
  if(state.image) {
    const image = state.image, zoom = Number($('zoom').value);
    const scale = Math.max(64/image.width,64/image.height)*zoom;
    const w=image.width*scale,h=image.height*scale;
    const x=(64-w)/2 + Number($('x').value)/100 * Math.max(0,(w-64)/2);
    const y=(64-h)/2 + Number($('y').value)/100 * Math.max(0,(h-64)/2);
    bgCtx.imageSmoothingEnabled=true; bgCtx.imageSmoothingQuality='high'; bgCtx.drawImage(image,x,y,w,h);
  }
  const imageData=bgCtx.getImageData(0,0,64,64), data=imageData.data;
  for(let i=0;i<data.length;i+=4){const v=((data[i]>>3)<<11)|((data[i+1]>>2)<<5)|(data[i+2]>>3); const rgb=quantize(v); data[i]=rgb[0];data[i+1]=rgb[1];data[i+2]=rgb[2];data[i+3]=255;}
  bgCtx.putImageData(imageData,0,0);
  const rgb=quantize(bg565($('bg').value)); bgCtx.fillStyle=`rgb(${rgb.join(',')})`; bgCtx.fillRect(4,5,56,17);
}
function drawText(ctx,text,color) {
  ctx.fillStyle=color; let pen=15;
  for(const ch of text){const g=ATARI_GLYPHS[ch.charCodeAt(0)-32]; if(!g) continue; const [off,w,h,advance,xo,yo]=g;
    for(let y=0;y<h;y++)for(let x=0;x<w;x++){const n=y*w+x;if(ATARI_BITS[off+(n>>3)]&(0x80>>(n%8)))ctx.fillRect(pen+xo+x,16+yo+y,1,1);} pen+=advance;
  }
}
function render() {
  $('zoomOut').textContent=Math.round(+$('zoom').value*100)+'%'; $('xOut').textContent=$('x').value; $('yOut').textContent=$('y').value;
  displayCtx.clearRect(0,0,64,64);
  if(selectedThemePreview)drawSelectedTheme(selectedThemePreview);
  else {drawBackground();displayCtx.drawImage(background,0,0);drawText(displayCtx,state.time,'#ffffff');}
  pixel.clearRect(0,0,64,64);pixel.drawImage(display,0,0);
  const data=displayCtx.getImageData(0,0,64,64).data;led.fillStyle='#04060a';led.fillRect(0,0,640,640);
  for(let y=0;y<64;y++)for(let x=0;x<64;x++){const i=(y*64+x)*4;led.fillStyle=`rgb(${data[i]},${data[i+1]},${data[i+2]})`;led.beginPath();led.arc(x*10+5,y*10+5,3.3,0,Math.PI*2);led.fill();}
}
async function loadFile(file) {
  if(!file || !file.type.startsWith('image/')) { $('status').textContent='请选择 JPG、PNG 或 WebP 图片。'; return; }
  try { const url=URL.createObjectURL(file); const image=new Image(); image.onload=()=>{URL.revokeObjectURL(url);state.image=image;previewRequest++;selectedThemePreview=null;$('download').disabled=false;$('status').textContent='调整画面后，连接时钟即可使用。';render()};image.onerror=()=>{URL.revokeObjectURL(url);$('status').textContent='图片无法读取，请尝试其他图片。'};image.src=url; } catch { $('status').textContent='图片无法读取，请尝试其他图片。'; }
}
$('file').addEventListener('change',e=>loadFile(e.target.files[0]));
for(const event of ['dragenter','dragover'])$('drop').addEventListener(event,e=>{e.preventDefault();$('drop').classList.add('drag')});
for(const event of ['dragleave','drop'])$('drop').addEventListener(event,e=>{e.preventDefault();$('drop').classList.remove('drag')});
$('drop').addEventListener('drop',e=>loadFile(e.dataTransfer.files[0]));
inputs.forEach(id=>$(id).addEventListener('input',()=>{previewRequest++;selectedThemePreview=null;render();}));
$('reset').addEventListener('click',()=>{$('zoom').value=1;$('x').value=0;$('y').value=0;render()});
function pngData(x,y,w,h) { const c=document.createElement('canvas');c.width=w;c.height=h;c.getContext('2d').drawImage(background,x,y,w,h,0,0,w,h);return c.toDataURL('image/png').split(',')[1]; }
function decodedSize(base64){return Math.floor(base64.length*3/4)-(base64.endsWith('==')?2:base64.endsWith('=')?1:0)}
function encodeTile(x,y,w,h,commands){const image=pngData(x,y,w,h); if(decodedSize(image)<1024){commands.push({type:'image',x,y,image});return;} if(w===1&&h===1)throw new Error('图片分片无法编码'); if(w>=h&&w>1){const a=Math.floor(w/2);encodeTile(x,y,a,h,commands);encodeTile(x+a,y,w-a,h,commands);}else{const a=Math.floor(h/2);encodeTile(x,y,w,a,commands);encodeTile(x,y+a,w,h-a,commands);}}
function generate(){const setup=[];for(let y=0;y<64;y+=4)encodeTile(0,y,64,4,setup);const color=bg565($('bg').value);setup.push({type:'datetime',content:'88:88',font:'square',fgColor:color,bgColor:color,x:15,y:16},{type:'datetime',content:'H:i',font:'square',fgColor:65535,bgColor:color,x:15,y:16});return {name:$('name').value.trim()||'My Theme',version:1,author:'Personal',bgColor:color,delay:300,setup,sprites:[],loop:[]};}
$('download').addEventListener('click',async()=>{
  if(!state.image)return;
  const button=$('download');button.disabled=true;let savedId=null;
  try {
    drawBackground();const theme=generate(),json=JSON.stringify(theme);
    if(new TextEncoder().encode(json).length>22000)throw new Error('图片细节过多，超出了时钟主题容量；请换一张更简洁的图片。');
    $('status').textContent='正在保存主题…';
    const saved=await serviceRequest('/api/themes',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({theme})});
    if(!saved.id)throw new Error('服务未返回主题编号，请检查主题列表。');
    savedId=saved.id;$('status').textContent='主题已保存，正在请求时钟切换…';
    const result=await serviceRequest('/api/switch',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({theme:savedId})});
    if(!result.configurationConfirmed||!result.restartRequested)throw new Error(result.message||'未能确认时钟配置和重启请求。');
    $('status').textContent='已保存主题并请求时钟重启；屏幕显示效果请以实物为准。';
    await connectService();
  } catch(error) {
    $('status').textContent=savedId?`主题已保存，但切换未确认：${error.message||'请检查时钟状态'}。请先查看时钟状态再重试。`:(error.message||'保存失败，请重试。');
  } finally {button.disabled=!state.image;}
});
function updateTime(){const now=new Date();state.time=String(now.getHours()).padStart(2,'0')+':'+String(now.getMinutes()).padStart(2,'0');render()};updateTime();setInterval(updateTime,10000);

// The same LED canvas is the front face of the model, so every edit is reflected
// immediately. The geometry is illustrative and is not a hardware drawing.
const clockStage=$('clockStage'), clockObject=$('clockObject');
let viewX=-5, viewY=12, dragPoint=null;
const clamp=(value,min,max)=>Math.max(min,Math.min(max,value));
function updateView(){clockObject.style.transform=`rotateX(${viewX}deg) rotateY(${viewY}deg)`;}
clockStage.addEventListener('pointerdown',event=>{
  if(event.button!==0)return;
  dragPoint={id:event.pointerId,x:event.clientX,y:event.clientY};
  clockStage.setPointerCapture(event.pointerId);
});
clockStage.addEventListener('pointermove',event=>{
  if(!dragPoint||dragPoint.id!==event.pointerId)return;
  viewY=clamp(viewY+(event.clientX-dragPoint.x)*0.4,-45,45);
  viewX=clamp(viewX-(event.clientY-dragPoint.y)*0.4,-30,30);
  dragPoint.x=event.clientX;dragPoint.y=event.clientY;updateView();
});
function endDrag(event){if(dragPoint&&dragPoint.id===event.pointerId)dragPoint=null;}
clockStage.addEventListener('pointerup',endDrag);
clockStage.addEventListener('pointercancel',endDrag);
clockStage.addEventListener('lostpointercapture',endDrag);
clockStage.addEventListener('keydown',event=>{
  if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(event.key))return;
  event.preventDefault();
  if(event.key==='ArrowLeft')viewY=clamp(viewY-5,-45,45);
  if(event.key==='ArrowRight')viewY=clamp(viewY+5,-45,45);
  if(event.key==='ArrowUp')viewX=clamp(viewX-5,-30,30);
  if(event.key==='ArrowDown')viewX=clamp(viewX+5,-30,30);
  updateView();
});
$('resetView').addEventListener('click',()=>{viewX=0;viewY=0;updateView();});

// The access key is persisted only after an explicit opt-in and successful connection.
const serviceStatus=$('serviceStatus'), themeList=$('themeList'), accessKey=$('accessKey');
const rememberKey=$('rememberKey'), clearKey=$('clearKey'), storageStatus=$('storageStatus');
const TOKEN_STORAGE_KEY='clockwise.access-token.v1';
function readRememberedToken(storage) {
  try { return {token:storage.getItem(TOKEN_STORAGE_KEY)||'', available:true}; }
  catch { return {token:'',available:false}; }
}
function writeRememberedToken(storage, token) {
  try { if(token) storage.setItem(TOKEN_STORAGE_KEY,token); else storage.removeItem(TOKEN_STORAGE_KEY); return true; }
  catch { return false; }
}
let tokenStorage;
try { tokenStorage=window.localStorage; } catch { tokenStorage=null; }
const remembered=readRememberedToken(tokenStorage);
if(remembered.token){ accessKey.value=remembered.token; rememberKey.checked=true; }
if(!remembered.available) storageStatus.textContent='浏览器不允许保存口令，本次仍可手动输入。';
let connectionRequest=0;
clearKey.addEventListener('click',()=>{
  ++connectionRequest;
  const cleared=writeRememberedToken(tokenStorage,'');
  accessKey.value=''; rememberKey.checked=false;
  themeList.replaceChildren(); $('switchTheme').disabled=true;
  ++galleryRequest;themePreviewCache.clear();$('themeCards').replaceChildren();
  const empty=document.createElement('p');empty.className='theme-cards-empty';empty.textContent='连接时钟后显示可用主题。';$('themeCards').appendChild(empty);
  selectedThemePreview=null; ++previewRequest; render();
  storageStatus.textContent=cleared?'已清除本机保存的口令。':'无法访问浏览器存储，请在浏览器设置中清除该站点数据。';
  serviceStatus.textContent='输入口令以连接主题服务。';
});
rememberKey.addEventListener('change',()=>{
  if(!rememberKey.checked){
    const cleared=writeRememberedToken(tokenStorage,'');
    storageStatus.textContent=cleared?'已取消记住并清除本机口令。':'无法访问浏览器存储，请在浏览器设置中清除该站点数据。';
  } else storageStatus.textContent='连接成功后会记住口令；请勿在共用设备勾选。';
});
let previewRequest=0, galleryRequest=0, currentDeviceTheme='';
const themePreviewCache=new Map();
const color565=value=>`rgb(${quantize(Number(value)||0).join(',')})`;
function renderGlyphString(ctx,text,cmd){
  const font=cmd.font||'square';let pen=Number(cmd.x)||0;
  let bits=ATARI_BITS,glyphs=ATARI_GLYPHS,first=32;
  if(font==='big'||font==='big-fixed'){bits=BIG_BITS;glyphs=font==='big'?BIG_GLYPHS:BIG_FIXED_GLYPHS;first=font==='big'?32:48;}
  ctx.fillStyle=color565(cmd.fgColor);
  for(const ch of text){const g=glyphs[ch.charCodeAt(0)-first];if(!g)continue;const [off,w,h,advance,xo,yo]=g;
    for(let y=0;y<h;y++)for(let x=0;x<w;x++){const n=y*w+x;if(bits[off+(n>>3)]&(0x80>>(n%8)))ctx.fillRect(pen+xo+x,(Number(cmd.y)||0)+yo+y,1,1);}pen+=advance;}
}
function drawSelectedTheme(preview,ctx=displayCtx){
  ctx.fillStyle=color565(preview.theme.bgColor);ctx.fillRect(0,0,64,64);
  for(const cmd of preview.commands){
    if(cmd.type==='image'&&cmd.decoded)ctx.drawImage(cmd.decoded,Number(cmd.x)||0,Number(cmd.y)||0);
    else if(cmd.type==='datetime'&&cmd.fgColor!==cmd.bgColor){const content=cmd.content==='H:i'?state.time:cmd.content==='H'?state.time.slice(0,2):cmd.content==='i'?state.time.slice(3):null;if(content!==null)renderGlyphString(ctx,content,cmd);}
  }
}
async function getThemePreview(id){
  if(themePreviewCache.has(id))return themePreviewCache.get(id);
  const key=accessKey.value.trim(), generation=galleryRequest;
  const theme=await serviceRequest(`/api/themes/${encodeURIComponent(id)}/file`);
  const commands=Array.isArray(theme.setup)?theme.setup:[];
  await Promise.all(commands.filter(c=>c.type==='image').map(c=>new Promise((resolve,reject)=>{const img=new Image();img.onload=()=>{c.decoded=img;resolve();};img.onerror=()=>reject(new Error('主题图片无法读取。'));img.src='data:image/png;base64,'+c.image;})));
  const incomplete=!!(commands.some(c=>!['image','datetime'].includes(c.type)||(c.type==='datetime'&&(!['square','big','big-fixed'].includes(c.font||'square')||!['88:88','H:i','H','i'].includes(c.content))))||(theme.loop&&theme.loop.length)||(theme.sprites&&theme.sprites.length));
  const preview={theme,commands,incomplete};
  if(key===accessKey.value.trim()&&generation===galleryRequest)themePreviewCache.set(id,preview);
  return preview;
}
function updateCardSelection(){
  document.querySelectorAll('#themeCards .theme-card').forEach(card=>{
    card.setAttribute('aria-pressed',String(card.dataset.theme===themeList.value));
  });
}
async function renderThemeCards(themes,deviceTheme){
  const generation=++galleryRequest,container=$('themeCards');container.replaceChildren();themePreviewCache.clear();
  if(!themes.length){const p=document.createElement('p');p.className='theme-cards-empty';p.textContent='服务中暂无可用主题。';container.appendChild(p);return;}
  for(const theme of themes){
    const card=document.createElement('button');card.type='button';card.className='theme-card';card.dataset.theme=theme.id;
    card.setAttribute('aria-pressed',String(theme.id===themeList.value));
    const canvas=document.createElement('canvas');canvas.width=canvas.height=64;canvas.setAttribute('aria-hidden','true');
    const title=document.createElement('span');title.className='theme-card-title';title.textContent=theme.name||theme.id;
    const info=document.createElement('span');info.className='theme-card-info';info.textContent='预览加载中…';
    card.append(canvas,title,info);container.appendChild(card);
    card.addEventListener('click',()=>{themeList.value=theme.id;updateCardSelection();$('switchTheme').disabled=false;showSelectedTheme();});
    getThemePreview(theme.id).then(preview=>{
      if(generation!==galleryRequest)return;
      drawSelectedTheme(preview,canvas.getContext('2d'));
      info.textContent=(theme.id===deviceTheme?'当前时钟 · ':'')+(preview.incomplete?'静态预览':'画面预览');
    }).catch(()=>{if(generation===galleryRequest){info.textContent=(theme.id===deviceTheme?'当前时钟 · ':'')+'预览不可用';}});
  }
}
async function showSelectedTheme(){
  const id=themeList.value, request=++previewRequest;if(!id)return;
  serviceStatus.textContent='正在读取主题预览…';
  try{
    const preview=await getThemePreview(id);
    if(request!==previewRequest)return;
    selectedThemePreview=preview;render();
    serviceStatus.textContent=preview.incomplete?`正在预览 ${id} 的静态画面，部分元素或动画未模拟。`:`正在预览 ${id}，时间按本机时间模拟；实屏颜色可能不同。`;
  }catch(error){if(request===previewRequest){selectedThemePreview=null;render();serviceStatus.textContent=error.message||'无法读取主题预览。';}}
}
async function serviceRequest(path, options={}) {
  const key=accessKey.value.trim();
  if(!key) throw new Error('请先输入访问口令。');
  const response=await fetch(path,{...options,headers:{'X-Clock-Token':key,...options.headers},cache:'no-store'});
  let body; try { body=await response.json(); } catch { throw new Error('服务返回的数据无法读取。'); }
  if(!response.ok) throw new Error(body.error||`请求失败（${response.status}）`);
  return body;
}
async function connectService({automatic=false}={}){
  const button=$('connectService');if(button.disabled)return;
  const request=++connectionRequest, key=accessKey.value.trim();
  button.disabled=true;serviceStatus.textContent=automatic?'正在使用已保存的口令加载主题…':'正在连接主题服务…';
  try {
    const [themes,status]=await Promise.all([serviceRequest('/api/themes'),serviceRequest('/api/status')]);
    if(request!==connectionRequest || key!==accessKey.value.trim())return;
    if(rememberKey.checked){
      storageStatus.textContent=writeRememberedToken(tokenStorage,accessKey.value.trim())?'已在此浏览器记住口令。':'浏览器不允许保存口令，本次连接仍可使用。';
    }
    themeList.replaceChildren();
    for(const theme of themes.themes){const option=document.createElement('option');option.value=theme.id;option.textContent=theme.name||theme.id;themeList.appendChild(option);}
    themeList.value=status.theme;currentDeviceTheme=status.theme||'';
    await renderThemeCards(themes.themes,currentDeviceTheme);
    $('switchTheme').disabled=!themeList.value;
    serviceStatus.textContent=`时钟当前主题：${status.theme}。`;
    if(themeList.value)await showSelectedTheme();
  }catch(error){if(request===connectionRequest && key===accessKey.value.trim()){themeList.replaceChildren();$('switchTheme').disabled=true;++galleryRequest;themePreviewCache.clear();$('themeCards').replaceChildren();const empty=document.createElement('p');empty.className='theme-cards-empty';empty.textContent='连接失败，暂时无法加载主题。';$('themeCards').appendChild(empty);serviceStatus.textContent=(automatic?'自动连接失败：':'连接失败：')+(error.message||'请检查服务。');}}
  finally{button.disabled=false;}
}
$('connectService').addEventListener('click',()=>connectService());
themeList.addEventListener('change',()=>{$('switchTheme').disabled=!themeList.value;updateCardSelection();showSelectedTheme();});
$('switchTheme').addEventListener('click',async()=>{
  if(!themeList.value)return;
  const button=$('switchTheme');button.disabled=true;serviceStatus.textContent='正在请求切换主题…';
  try {
    const result=await serviceRequest('/api/switch',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({theme:themeList.value})});
    if(!result.configurationConfirmed||!result.restartRequested)throw new Error(result.message||'未能确认时钟配置和重启请求。');
    serviceStatus.textContent=`已请求时钟切换为 ${result.requestedTheme} 并重启；屏幕显示效果尚未确认。`;
  }catch(error){serviceStatus.textContent=error.message||'切换失败，请检查时钟连接。';}
  finally{button.disabled=!themeList.value;}
});
if(remembered.token.trim()) connectService({automatic:true});
