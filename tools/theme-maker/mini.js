
'use strict';
function controls(){
  document.title='时钟控制台 · 迷你时光';
  const M='/api/mini-time',A='/api/alarms';
  const demo=()=>({theme:Object.keys(SERIES)[0],brightness:65,volume:36,night:{enabled:true,brightness:4,start:1350,end:420}});
  let token='',s=demo(),list=[],alarms=[],slot=0,selection='',busy=false,epoch=0;
  const f=id=>$(id).elements;
  const minutes=v=>Number(v.slice(0,2))*60+Number(v.slice(3));
  const notice=text=>$('notice').textContent=text;
  const rules=['一次','工作日','每天'];
  const ranges=()=>document.querySelectorAll('#panel input[type=range]').forEach(input=>{
    input.oninput=()=>input.previousElementSibling.value=input.value+'%';
    input.oninput();
  });
  async function api(path,body){
    const options={headers:{'X-Clock-Token':token},cache:'no-store',signal:AbortSignal.timeout(15000),redirect:'error'};
    if(body!==undefined)Object.assign(options,{method:'POST',body:JSON.stringify(body),headers:{...options.headers,'Content-Type':'application/json'}});
    const res=await fetch(path,options);
    if(!res.ok)throw Error(({401:'访问口令不正确。',400:'请检查输入的时间和设置。',409:'闹钟已变化或时间不可用，请刷新后重试。',503:'设备暂不可用。'})[res.status]||'设备未确认操作，请刷新核对。');
    return res.json();
  }
  async function work(fn){
    if(busy)return;
    busy=true;
    for(const id of ['panel','auth','connect'])$(id).inert=true;
    notice('请稍候…');
    try{await fn();}
    catch(e){
      const msg=e instanceof TypeError||e.name==='TimeoutError'?'连接中断，请刷新核对设备状态。':e.message;
      if($('login').open)$('error').textContent=msg;
      notice(msg);
    }finally{
      for(const id of ['panel','auth','connect'])$(id).inert=false;
      busy=false;
    }
  }
  async function preview(canvas,id){
    const generation=epoch;
    stopFace(canvas);
    canvas.dataset.id=id;
    const theme=token?await api('/api/themes/'+encodeURIComponent(id)+'/file'):SERIES[id];
    if(generation!==epoch||canvas.dataset.id!==id)return;
    await showFace(canvas,theme);
  }
  function select(id){
    selection=id;
    for(const card of $('cards').children)card.setAttribute('aria-pressed',card.dataset.id===id);
    $('apply').disabled=!id||id===s.theme;
    $('apply').textContent=id===s.theme?'当前表盘':'应用表盘';
    $('current').textContent=list.find(t=>t.id===id)?.name||s.themeName||'当前表盘';
    $('deviceStatus').textContent=id!==s.theme?'预览中 · 尚未应用':token?'当前表盘 · 预览':'示例表盘';
    preview($('screen'),id).catch(()=>{if(selection===id)$('deviceStatus').textContent='预览不可用';});
  }
  function gallery(){
    $('cards').replaceChildren();
    for(const t of list){
      const btn=document.createElement('button'),canvas=document.createElement('canvas');
      btn.dataset.id=t.id;btn.append(canvas,t.name);btn.onclick=()=>select(t.id);
      $('cards').append(btn);
      preview(canvas,t.id).catch(()=>canvas.replaceWith('无预览'));
    }
  }
  function tab(id){
    for(const b of document.querySelectorAll('[data-tab]')){
      const chosen=b.dataset.tab===id;
      b.setAttribute('aria-selected',chosen);$(b.dataset.tab).hidden=!chosen;
    }
    if(id==='gallery'&&!$('cards').children.length)gallery();
    if(id==='alarms'){$('slots').hidden=false;$('alarm').hidden=true;}
    select(s.theme);notice('');
  }
  function render(){
    epoch++;
    $('cards').replaceChildren();
    $('connect').textContent=token?'断开连接':'连接时钟';
    $('mode').textContent=token?'已连接 · NAS 语音'+(s.voice?'在线':'离线'):'体验模式 · 不影响设备';
    $('sync').textContent=token?'上次同步 '+now()+(s.night.active?' · 夜间模式生效中':''):'当前使用示例数据';
    $('refresh').textContent=token?'刷新状态 ↻':'重置体验 ↻';
    $('upcoming').textContent=token?(!s.timeValid?'等待校时':s.nextDate?'下次'+(s.nextIsSnooze?'贪睡':'闹钟')+' '+String(s.nextDate).slice(4,6)+'/'+String(s.nextDate).slice(6)+' '+timeText(s.nextMinute):'暂无待响闹钟'):'体验模式 · 不会响铃';
    for(const key of ['brightness','volume'])f('levels')[key].value=s[key];
    for(const key of ['start','end'])f('plan')[key].value=timeText(s.night[key]);
    f('plan').enabled.checked=s.night.enabled;f('plan').brightness.value=s.night.brightness;
    ranges();select(s.theme);
    $('slots').replaceChildren();
    alarms.forEach((a,i)=>{
      const btn=document.createElement('button');
      btn.className='slot';
      const b=document.createElement('b');b.textContent=timeText(a.minute);
      btn.append(b,rules[a.repeat],a.enabled?'已启用 ›':'已关闭 ›');
      btn.onclick=()=>{
        slot=i;$('slots').hidden=true;$('alarm').hidden=false;
        $('slotTitle').textContent='闹钟 '+(i+1);
        f('alarm').enabled.checked=a.enabled;f('alarm').minute.value=timeText(a.minute);
        for(const k of ['seconds','repeat'])f('alarm')[k].value=a[k];
        notice('');
      };
      $('slots').append(btn);
    });
    if(!$('gallery').hidden)gallery();
  }
  function reset(){
    clearPhoto();token='';s=demo();list=Object.entries(SERIES).map(([id,t])=>({id,name:t.name}));
    alarms=[450,480,780,1320].map((minute,i)=>({minute,repeat:i?0:1,enabled:i===0,seconds:30,revision:0,firstDate:0}));
    $('cards').replaceChildren();tab('daily');render();
  }
  async function refresh(){
    const next=await api(M),data=await api(A),themes=await api('/api/themes');
    if(data.available===false)throw Error('这台设备不支持闹钟。');
    if(!Array.isArray(data.alarms)||!next.night||!Array.isArray(themes.themes))throw Error('时钟版本不兼容。');
    s=next;alarms=data.alarms;list=themes.themes;
    $('slots').hidden=false;$('alarm').hidden=true;
    render();notice('');
  }
  const oldKey='clockwise.access-token.v1';
  try{$('forget').hidden=!localStorage.getItem(oldKey);}catch{}
  $('forget').onclick=()=>{
    try{localStorage.removeItem(oldKey);$('forget').hidden=true;$('error').textContent='已清除旧版口令。';}
    catch{$('error').textContent='请在浏览器设置中清除此站点数据。';}
  };
  $('connect').onclick=()=>{
    if(token){reset();return;}
    $('error').textContent='';$('login').showModal();
  };
  $('close').onclick=()=>$('login').close();
  $('login').onclose=()=>$('auth').reset();
  $('login').oncancel=e=>{if(busy)e.preventDefault();};
  $('auth').onsubmit=e=>{
    e.preventDefault();
    work(async()=>{
      token=f('auth').key.value.trim();
      try{await refresh();$('login').close();}
      catch(err){token='';throw err;}
    });
  };
  $('refresh').onclick=()=>work(()=>token?refresh():reset());
  for(const b of document.querySelectorAll('[data-tab]'))b.onclick=()=>tab(b.dataset.tab);
  $('browse').onclick=()=>tab('gallery');
  $('cancel').onclick=()=>tab('alarms');
  function saved(){
    render();notice(token?'已保存，时钟已确认。':'体验设置已更新，未操作设备。');
  }
  $('apply').onclick=()=>work(async()=>{
    if(token){
      const res=await api('/api/switch',{theme:selection});
      confirmDisplay(res);
      s=await api(M);
      if(s.theme!==selection)throw Error('当前表盘已变化，请刷新。');
    }else s.theme=selection;
    saved();
  });
  $('levels').onsubmit=e=>{
    e.preventDefault();
    work(async()=>{
      const changes=['brightness','volume'].map(key=>[key,+f('levels')[key].value]).filter(([k,v])=>s[k]!==v);
      if(!changes.length){notice('设置未变化。');return;}
      let count=0;
      for(const [k,v] of changes){
        try{s=token?await api(M,{[k]:v}):{...s,[k]:v};}
        catch(error){
          if(count)throw Error('部分设置已保存，请刷新核对。');
          throw error;
        }
        count++;
      }
      saved();
    });
  };
  $('plan').onsubmit=e=>{
    e.preventDefault();
    const f=e.target.elements,night={enabled:f.enabled.checked,start:minutes(f.start.value),end:minutes(f.end.value),brightness:+f.brightness.value};
    if(night.start===night.end){notice('开始和结束时间不能相同。');return;}
    work(async()=>{s=token?await api(M,{night}):{...s,night};saved();});
  };
  $('alarm').onsubmit=e=>{
    e.preventDefault();
    const f=e.target.elements,a=alarms[slot];
    const item={slot,revision:a.revision,minute:minutes(f.minute.value),enabled:f.enabled.checked,
      seconds:+f.seconds.value,repeat:+f.repeat.value,firstDate:a.enabled&&+f.repeat.value===0?a.firstDate:0};
    work(async()=>{
      if(token){alarms=(await api(A,item)).alarms;s=await api(M);}
      else alarms[slot]=item;
      tab('alarms');saved();
    });
  };
  const clearPhoto=photoEditor({
    connected:()=>Boolean(token),
    login:()=>$('connect').click(),
    async publish(theme){
      const saved=await api('/api/themes',{theme});
      if(!saved.id)throw Error('未收到表盘编号，请刷新核对。');
      list=[{id:saved.id,name:theme.name},...list.filter(t=>t.id!==saved.id)];
      gallery();select(saved.id);
      notice('已保存到表盘库。点击“应用表盘”才会切换时钟。');
    }
  });
  reset();
  if(['/maker','/index.html'].includes(location.pathname)){
    history.replaceState(null,'','/control#gallery');
  }
  if(location.hash==='#gallery')tab('gallery');
  const sample=location.hash.slice(1);
  if(Object.hasOwn(SERIES,sample)){
    tab('gallery');
    select(sample);
    $('cards').querySelector('[aria-pressed=true]')?.scrollIntoView({block:'nearest'});
  }
}
