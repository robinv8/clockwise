'use strict';
function rgb(n){return 'rgb('+[(n>>11)*255/31,((n>>5)&63)*255/63,(n&31)*255/31].join(',')+')';}
function glyph(c,text,cmd){
  const fixed=cmd.font==='big-fixed',big=fixed||cmd.font==='big';
  const metrics=fixed?BIG_FIXED_GLYPHS:big?BIG_GLYPHS:ATARI_GLYPHS;
  const bits=big?BIG_BITS:ATARI_BITS;
  let left=+cmd.x||0;
  c.fillStyle=rgb(cmd.fgColor);
  for(const char of text){
    const g=metrics[char.charCodeAt(0)-(fixed?48:32)];
    if(!g)continue;
    const [off,w,h,advance,xo,yo]=g;
    for(let n=0;n<w*h;n++)if(bits[off+(n>>3)]&(128>>(n%8)))c.fillRect(left+xo+n%w,cmd.y+yo+Math.floor(n/w),1,1);
    left+=advance;
  }
}

const faceViews=new Map(),pendingFaces=new WeakMap();
let facePhase=-1,facesPaused=matchMedia('(prefers-reduced-motion: reduce)').matches;
function stopFace(canvas){
  faceViews.delete(canvas);pendingFaces.delete(canvas);
  canvas.width=canvas.height=64;
}
async function showFace(canvas,theme){
  stopFace(canvas);
  const request={};
  pendingFaces.set(canvas,request);
  const images=new Map();
  const setup=theme.setup||[],loops=theme.loop||[];
  const tracks=loops.filter(x=>x.type==='sprite'&&theme.sprites?.[x.sprite]?.length);
  const tiles=setup.filter(x=>x.type==='image').concat(tracks.flatMap(x=>theme.sprites[x.sprite]));
  await Promise.all(tiles.map(async tile=>{
    const img=new Image();
    img.src='data:image/png;base64,'+tile.image;
    await img.decode();images.set(tile,img);
  }));
  if(pendingFaces.get(canvas)!==request||!canvas.isConnected)return;
  const ctx=canvas.getContext('2d');
  let elapsed=0,previous=performance.now(),last='';
  function draw(date,ms){
    if(!facesPaused)elapsed+=ms-previous;
    previous=ms;
    const h=date.getHours(),time=String(h).padStart(2,'0')+':'+String(date.getMinutes()).padStart(2,'0');
    const phase=facePhase>=0?facePhase:h<5||h>=19?3:h<8?0:h<17?1:2;
    const frames=tracks.map(x=>x.solar?phase:Math.floor(elapsed/(x.frameDelay||theme.delay||300))%theme.sprites[x.sprite].length);
    const key=time+'-'+frames.join('.');
    if(key===last)return;
    last=key;
    ctx.fillStyle=rgb(theme.bgColor);ctx.fillRect(0,0,64,64);
    for(const cmd of setup){
      if(images.has(cmd))ctx.drawImage(images.get(cmd),cmd.x||0,cmd.y||0);
      const text=({'H:i':time,H:time.slice(0,2),i:time.slice(3)})[cmd.content];
      if(cmd.type==='datetime'&&typeof text==='string'&&cmd.fgColor!==cmd.bgColor)glyph(ctx,text,cmd);
    }
    tracks.forEach((x,i)=>{
      const img=images.get(theme.sprites[x.sprite][frames[i]]);
      if(img)ctx.drawImage(img,x.x||0,x.y||0);
    });
  }
  faceViews.set(canvas,draw);draw(new Date(),previous);
}
function tickFaces(){
  const date=new Date(),ms=performance.now();
  for(const [canvas,draw] of faceViews){
    if(!canvas.isConnected)faceViews.delete(canvas);
    else if(canvas.offsetWidth)draw(date,ms);
  }
}
setInterval(()=>{if(!document.hidden)tickFaces();},60);
