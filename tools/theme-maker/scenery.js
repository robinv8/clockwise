'use strict';
const $ = id => document.getElementById(id);
const mobile = ['/control','/maker','/index.html'].includes(location.pathname);
$('panel').hidden = $('connect').hidden = !mobile;
$('landing').hidden = $('open').hidden = mobile;
const palettes = [
  ['暮色山湖','#706ed7','#ffa8c8','#ffe1b2','#db99b8','#a879ad','#675491','#342f62','#ffefac'],
  ['薄荷海岸','#338da3','#adebdc','#ffeba9','#95c2a6','#52949a','#31638a','#20385c','#fff7d4'],
  ['落日余晖','#bd5187','#ff9b95','#ffcd80','#df726e','#a6456d','#6e386e','#372251','#fff3b9'],
  ['深蓝星夜','#282565','#5144a9','#cc8ac6','#795cb4','#503e93','#322966','#171442','#ffe8ac'],
  ['雪山清晨','#4177c6','#b6deff','#ffe7d7','#96a6d5','#7385c0','#485796','#303464','#fff9da'],
  ['紫藤花谷','#8453c1','#f6bdeb','#ffdfca','#d18dbe','#9663a4','#6b478b','#392759','#fff4c9']
];
const pad = n => String(n).padStart(2,'0');
const timeText = n => pad(Math.floor(n/60))+':'+pad(n%60);
const now = () => {const t=new Date();return timeText(t.getHours()*60+t.getMinutes());};
function paint(canvas, index, full=false) {
  const [,top,mid,light,far,hill,tree,ink,sun]=palettes[index];
  const w=canvas.width=full?Math.round(canvas.clientWidth/3):64;
  const h=canvas.height=full?Math.round(canvas.clientHeight/3):64;
  const c=canvas.getContext('2d');
  let seed=1234+index;
  const rand=()=> (seed=seed*16807%2147483647)/2147483647;
  function box(x,y,a,b,color){
    c.fillStyle=color;c.fillRect(Math.round(x),Math.round(y),Math.ceil(a),Math.ceil(b));
  }
  const horizon=full?Math.floor(h*.87):48;
  const grad=c.createLinearGradient(0,0,0,horizon);
  grad.addColorStop(0,full?'#b0b6fb':top);
  grad.addColorStop(.62,full?'#fadae7':mid);
  grad.addColorStop(1,full?'#ffcfac':light);
  box(0,0,w,h,grad);
  for(let i=0;i<(full?100:30);i++){
    const x=rand()*w,y=rand()*horizon*.72;
    box(x,y,1,1,'#fff9');
    if(i%8===0){box(x-1,y,3,1,'#fffb');box(x,y-1,1,3,'#fffb');}
  }
  function cloud(x,y,size){
    for(let j=0;j<9;j++){
      const height=Math.round((Math.sin(j*.4)*.17+rand()*.095)*size/2)*2;
      box(x+j*size*.1,y-height,size*.18,height+1,'#fff5ed');
      box(x+j*size*.1,y-height+2,size*.18,Math.max(1,height-1),'#ffe9e8');
    }
    box(x-size*.18,y+1,size*1.33,2,'#fff4ef');
    box(x+size*.24,y+5,size*.6,1,'#fff4ef');
  }
  if(full){
    cloud(-w*.09,h*.21,w*.14);cloud(w*.44,h*.18,w*.11);
    cloud(w*.90,h*.34,w*.2);cloud(w*.35,h*.75,w*.18);
    cloud(-w*.1,h*.72,w*.18);
  }else{
    box(0,0,w,26,'#21155755');
    for(let y=-7;y<=7;y++){
      const r=Math.round(Math.sqrt(52-y*y));
      box(42-r,y+35,2*r+1,1,sun);
    }
    box(5,32,15,1,'#fff6');box(9,30,8,2,'#fff6');box(45,36,17,1,'#fff9');
  }
  const water=c.createLinearGradient(0,horizon,0,h);
  water.addColorStop(0,light);water.addColorStop(1,hill);
  box(0,horizon,w,h-horizon,water);
  for(let i=0;i<w*2;i++){
    const y=rand()*(h-horizon);
    box(rand()*w,horizon+y,1+rand()*w*.06,1,rand()<.5?'#fff5':hill+'66');
    if(i%3===0)box(w*(full?.54:.66)+(rand()-.5)*(y*.8+2),horizon+y,1+rand()*4,1,sun);
  }
  function pine(x,y,s,color){
    box(x,y-s,1,s,color);
    for(let j=1;j<s*.9;j++){
      const r=Math.floor(j*.23*(j%4===0?.62:1));
      box(x-r,y-s+j,r*2+1,1,color);
    }
  }
  for(let layer=0;layer<4;layer++){
    const shade=[far,hill,tree,ink][layer];
    let noise=0;
    for(let x=0;x<w;x++){
      const u=x/w,edge=Math.abs(u-(full?.54:.64))*2;
      noise=noise*.91+(rand()-.5)*1.8;
      const ridge=Math.abs(Math.sin(u*12+index+layer*4))*.4+Math.abs(Math.sin(u*29+layer))*.17;
      const y=Math.floor(horizon+(full?h*.035:4)*layer-(full?h*.135:14)*(edge*.86+ridge-.16)+noise);
      const base=horizon+Math.floor(layer*(full?h*.045:5.5));
      if(y>=base)continue;
      box(x,y,1,base-y,shade);
      if(layer===0&&ridge>.4)box(x,y,1,(ridge-.4)*(full?35:14),'#ffe5da');
      if(layer>1&&rand()<.21)pine(x,y+1,(full?6:3)+Math.floor(rand()*edge*(full?22:7)),shade);
    }
  }
  if(!full)glyph(c,now(),{x:8,y:21,font:'big-fixed',fgColor:65535});
}
if(!mobile){
  let index=0;
  const draw=()=>{paint($('heroClock'),index);$('faceName').textContent=palettes[index][0];};
  const change=delta=>{index=(index+delta+palettes.length)%palettes.length;draw();};
  $('prev').onclick=()=>change(-1);
  $('next').onclick=()=>change(1);
  new ResizeObserver(()=>paint($('sky'),0,true)).observe($('sky'));
  draw();setInterval(draw,1000);
}else controls();
