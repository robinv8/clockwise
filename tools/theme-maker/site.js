'use strict';
{
  const header=document.getElementById('site');
  const path=location.pathname;
  const control=['/control','/index.html','/maker'].includes(path);
  if(path!=='/')document.body.classList.add('inside');
  header.innerHTML=`<a href="/" class="brand"><svg viewBox="0 0 32 32" aria-hidden="true"><path d="M5 1H27V5H31V27H27V31H5V27H1V5H5Z" fill="currentColor"/><path d="M8 10H12V15H8ZM20 10H24V15H20ZM10 19H13V21H19V19H22V23H19V25H13V23H10Z" fill="#ffd48e"/></svg>迷你时光</a>
    <button id="menuButton" aria-controls="pages" aria-expanded="false">菜单 ☰</button>
    <nav id="pages" aria-label="主导航"><a href="/">首页</a><a href="/collection">时光画集</a>
    <a href="/guide.html">从零制作指南</a><a href="/flash/">固件烧录</a></nav>
    <a class="btn dark" id="open" href="/control">控制台 <span>↗</span></a>
    <button class="btn dark" id="connect" hidden>连接时钟</button>`;
  const menu=header.querySelector('#menuButton');
  const pages=header.querySelector('#pages');
  header.querySelector('#open').hidden=control;
  header.querySelector('#connect').hidden=!control;
  for(const a of pages.children)if(a.pathname===path)a.setAttribute('aria-current','page');
  const toggle=open=>{
    menu.setAttribute('aria-expanded',String(open));
    pages.classList.toggle('expanded',open);
  };
  menu.onclick=()=>toggle(menu.getAttribute('aria-expanded')!=='true');
  document.addEventListener('click',e=>{if(!menu.contains(e.target))toggle(false);});
  document.addEventListener('keydown',e=>{if(e.key==='Escape')toggle(false);});
}

if(document.body.classList.contains('inside')){
  const scene=document.createElement('canvas');
  scene.id='banner';scene.setAttribute('aria-hidden','true');
  document.body.prepend(scene);
  function renderBanner(){
    const width=scene.width=Math.ceil(innerWidth/3),h=scene.height=123;
    const ctx=scene.getContext('2d');
    let seed=68;
    const random=()=> (seed=seed*16807%2147483647)/2147483647;
    ctx.fillStyle='#fffb';
    for(let i=0;i<width/3;i++){
      const x=Math.floor(random()*width),y=Math.floor(random()*86);
      ctx.fillRect(x,y,1,1);
      if(i%9===0){ctx.fillRect(x-1,y,3,1);ctx.fillRect(x,y-1,1,3);}
    }
    for(const [x,y] of [[width*.79,48],[width*.94,57],[-13,65]]){
      ctx.fillStyle='#fff4ee';
      for(let i=0;i<8;i++)ctx.fillRect(Math.round(x)+i*5,y,6,-Math.round(2+Math.sin(i*.48)*7+random()*2));
      ctx.fillRect(Math.round(x)-5,y,49,1);
      ctx.fillRect(Math.round(x)+6,y+3,19,1);
    }
    for(const [j,color] of ['#cd92b6','#9676ad','#56467d','#332c59'].entries()){
      ctx.fillStyle=color;
      let noise=0;
      for(let x=0;x<width;x++){
        noise=noise*.84+random()*1.8-.9;
        const d=Math.abs(x/width-.48)*2;
        const y=Math.round(106+6*j-17*d+6*Math.sin(x*.061+j)+noise);
        ctx.fillRect(x,y,1,h-y);
        if(j>1&&random()<.18){
          const height=Math.round(3+random()*11);
          for(let n=0;n<height;n++){
            const r=Math.floor(n*.24);
            ctx.fillRect(x-r,y-height+n+1,r*2+1,1);
          }
        }
      }
    }
  }
  addEventListener('resize',renderBanner);renderBanner();
}
