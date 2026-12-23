'use strict';
const byId=id=>document.getElementById(id);
const grid=byId('grid'),large=byId('large');
const entries=Object.entries(SERIES);
let visible=[],current=0,download;
const groups=['全部',...new Set(entries.map(([,t])=>t.series))];
function detail(index){
  current=(index+visible.length)%visible.length;
  const [id,theme]=visible[current];
  byId('title').textContent=theme.name;
  byId('try').hidden=location.protocol==='file:';
  byId('try').href='/control#'+id;
  showFace(large.querySelector('canvas'),theme);
  if(download)URL.revokeObjectURL(download);
  download=URL.createObjectURL(new Blob([JSON.stringify(theme)],{type:'application/json'}));
  byId('download').href=download;
  byId('download').download=id+'.json';
  if(!large.open)large.showModal();
}
function filter(group){
  for(const b of byId('filters').children)b.setAttribute('aria-pressed',b.textContent===group);
  visible=entries.filter(([,t])=>group==='全部'||t.series===group);
  byId('count').textContent=visible.length+' 款表盘';
  grid.replaceChildren();
  visible.forEach(([,theme],i)=>{
    const button=document.createElement('button'),canvas=document.createElement('canvas');
    const name=document.createElement('b'),tag=document.createElement('small');
    name.textContent=theme.name;
    tag.textContent=theme.series+(theme.loop.some(x=>x.solar)?' · 随时段变化':'');
    button.className='tile';button.append(canvas,name,tag);
    button.onclick=()=>detail(i);
    grid.append(button);showFace(canvas,theme);
  });
}
for(const group of groups){
  const b=document.createElement('button');b.textContent=group;b.onclick=()=>filter(group);
  byId('filters').append(b);
}
byId('back').onclick=()=>detail(current-1);
byId('forward').onclick=()=>detail(current+1);
byId('close').onclick=()=>large.close();
large.onclose=()=>{URL.revokeObjectURL(download);stopFace(large.querySelector('canvas'));};
large.onkeydown=e=>{
  if(e.key==='ArrowLeft')detail(current-1);
  if(e.key==='ArrowRight')detail(current+1);
};
byId('phase').onchange=e=>{facePhase=Number(e.target.value);tickFaces();};
byId('pause').onclick=()=>{
  facesPaused=!facesPaused;
  byId('pause').textContent=facesPaused?'播放动画':'暂停动画';
};
if(facesPaused)byId('pause').textContent='播放动画';
filter('全部');
