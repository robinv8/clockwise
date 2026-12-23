'use strict';

// Photos stay in memory until an explicit save. The controller owns all network calls.
function photoEditor({connected,login,publish}){
  const dialog=$('photo'),form=$('photoForm'),button=$('photoSave'),status=$('photoStatus');
  const canvas=document.createElement('canvas');
  canvas.width=canvas.height=64;
  const ctx=canvas.getContext('2d',{willReadFrequently:true});
  const pixel=$('pixel').getContext('2d');
  let image=null,revision=0,saving=false;
  const color=()=>{
    const n=parseInt($('bg').value.slice(1),16);
    return ((n>>19)<<11)|(((n>>10)&63)<<5)|((n>>3)&31);
  };
  function render(){
    ctx.fillStyle='#181931';ctx.fillRect(0,0,64,64);
    if(image){
      const scale=Math.max(64/image.width,64/image.height)*Number($('zoom').value);
      const w=image.width*scale,h=image.height*scale;
      ctx.imageSmoothingQuality='high';
      ctx.drawImage(image,(64-w)*(1-$('x').value/100)/2,(64-h)*(1-$('y').value/100)/2,w,h);
    }
    ctx.fillStyle=rgb(color());ctx.fillRect(4,5,56,17);
    pixel.drawImage(canvas,0,0);
    glyph(pixel,now(),{font:'square',fgColor:65535,x:15,y:16});
    button.disabled=!image||saving;
    button.textContent=connected()?'保存到表盘库':'连接时钟后保存';
  }
  function encode(){
    const setup=[];
    function tile(y,h){
      const piece=document.createElement('canvas');
      piece.width=64;piece.height=h;
      piece.getContext('2d').drawImage(canvas,0,-y);
      const image=piece.toDataURL('image/png').split(',')[1];
      if(atob(image).length>1023){
        if(h===1)throw Error('图片分片太大，请换一张图片。');
        tile(y,h/2);tile(y+h/2,h/2);
      }else setup.push({type:'image',x:0,y,image});
    }
    for(let y=0;y<64;y+=4)tile(y,4);
    const bgColor=color();
    for(const content of ['88:88','H:i']){
      setup.push({type:'datetime',content,font:'square',fgColor:content==='H:i'?65535:bgColor,bgColor,x:15,y:16});
    }
    const theme={name:$('name').value.trim()||'我的时光',version:1,author:'Personal',bgColor,delay:300,setup,sprites:[],loop:[]};
    if(new TextEncoder().encode(JSON.stringify(theme)).length>22000)throw Error('画面细节太多，请换一张更简洁的图片。');
    return theme;
  }
  function clear(){
    revision++;image=null;form.reset();
    ctx.clearRect(0,0,64,64);pixel.clearRect(0,0,64,64);
    if(dialog.open)dialog.close();
  }
  const hint='原图留在本页。保存时仅上传 64 × 64 表盘，确认应用后才会切换。';
  function open(){
    status.textContent=hint;
    render();dialog.showModal();
  }
  $('photoOpen').onclick=open;
  $('photoClose').onclick=()=>dialog.close();
  dialog.oncancel=e=>{if(saving)e.preventDefault();};
  form.oninput=render;
  $('file').onchange=async e=>{
    const file=e.target.files[0];
    if(!file)return;
    const id=++revision,url=URL.createObjectURL(file);
    image=null;render();
    try{
      const next=new Image();next.src=url;await next.decode();
      if(revision!==id)return;
      image=next;status.textContent=hint;render();
    }catch{status.textContent='图片无法读取，请换一张照片。';}
    finally{URL.revokeObjectURL(url);}
  };
  form.onsubmit=async e=>{
    e.preventDefault();
    if(!image||saving)return;
    if(!connected()){
      dialog.close();
      $('login').addEventListener('close',()=>{if(image)open();},{once:true});
      login();return;
    }
    saving=true;form.inert=true;status.textContent='正在保存表盘…';
    try{await publish(encode());clear();}
    catch(error){status.textContent=error.message+' 请先刷新表盘库，核对是否已保存。';}
    finally{form.inert=false;saving=false;}
  };
  return clear;
}

function confirmDisplay(result){
  if(result.displayConfirmed===true&&result.configurationConfirmed===true&&!result.restartRequested)return;
  if(result.configurationConfirmed&&result.restartRequested)throw Error('旧版时钟已请求重启，显示结果待确认。');
  throw Error('时钟未确认显示，请刷新核对。');
}
