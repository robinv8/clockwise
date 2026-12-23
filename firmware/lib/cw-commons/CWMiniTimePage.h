#pragma once

static const char MINI_TIME_PAGE[] PROGMEM = R"html(
<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>迷你时光</title>
<style>
:root{color-scheme:light dark;--paper:#f7f5f0;--card:#fffefa;--ink:#22281f;--muted:#4e5e51;--line:#d0d9cc;--accent:#265a46}
@media(prefers-color-scheme:dark){:root{--paper:#171d19;--card:#222a25;--ink:#eff5ea;--muted:#b7c8b8;--line:#455348;--accent:#89c7a6}}
*{box-sizing:border-box}body{max-width:34rem;margin:auto;padding:1.5rem 1rem 3rem;background:var(--paper);color:var(--ink);font:1rem/1.5 system-ui,sans-serif}
header{margin-bottom:1.25rem}h1{font-size:1.9rem;letter-spacing:.05em;margin:.4rem 0}h2{font-size:1rem;margin:0 0 .65rem}
main{display:grid;gap:.8rem}section,form.card{background:var(--card);border:1px solid var(--line);border-radius:1rem;padding:1rem;min-width:0}
p{margin:.2rem 0;overflow-wrap:anywhere}small,#connection{color:var(--muted)}
a{color:var(--accent)}nav{display:flex;gap:1rem;flex-wrap:wrap}nav a{display:inline-flex;min-height:2.75rem;align-items:center}
input,button{font:inherit;accent-color:var(--accent)}input,button{min-height:2.75rem;max-width:100%}input:not([type=checkbox]){min-width:0}
input[type=range]{flex:1;min-width:4rem}input[type=url],input[type=text]{width:100%;padding:.4rem}
button{padding:.3rem .7rem;color:var(--ink);background:var(--card);border:1px solid var(--accent);border-radius:.55rem}
button:disabled,fieldset:disabled{opacity:.65}fieldset{border:0;margin:0;padding:0;min-width:0}
.row{display:flex;align-items:center;gap:.5rem;flex-wrap:wrap}.times{display:grid;grid-template-columns:repeat(auto-fit,minmax(8rem,1fr));gap:.5rem}
.times label{display:grid;gap:.25rem}output{min-width:2.8rem;text-align:center}
#status{min-height:1.6rem;margin:.7rem 0}footer{margin-top:.9rem}
[hidden]{display:none!important}
</style>
<header>
  <a id="back" href="/" hidden>返回首页</a>
  <h1 id="title">迷你时光</h1>
  <p id="connection">正在连接时钟…</p>
  <p id="status" role="status"></p>
</header>
<main id="home" hidden>
  <section><h2>当前表盘</h2><p id="current"></p><nav><a href="/themes">更换表盘</a>
    <a id="homeGallery" hidden>主题库与图片制作</a></nav></section>
  <section><h2>下一次闹钟</h2><p id="next"></p><nav><a href="/alarms">管理闹钟</a></nav></section>
  <form class="card" id="brightness"><h2><label for="bright">日间亮度</label></h2><fieldset disabled class="row">
    <input id="bright" type="range" min="0" max="100"><output for="bright"></output><button>保存</button>
  </fieldset></form>
  <form class="card" id="volume"><h2><label for="loud">音量</label></h2><fieldset disabled class="row">
    <input id="loud" type="range" min="0" max="100"><output for="loud"></output><button>保存</button>
  </fieldset></form>
  <form class="card" id="night"><h2>夜间模式</h2><fieldset disabled>
    <label class="row"><input id="nightOn" type="checkbox"> 启用定时调暗</label>
    <div class="times"><label>开始<input id="start" type="time" required></label>
      <label>结束<input id="end" type="time" required></label></div>
    <label for="dim">夜间亮度上限</label>
    <div class="row"><input id="dim" type="range" min="1" max="100"><output for="dim"></output><button>保存</button></div>
  </fieldset></form>
</main>
<main id="themes" hidden>
  <section><h2>当前表盘</h2><p id="themeCurrent"></p>
    <nav><a id="gallery" hidden>打开 NAS 主题库与图片制作</a></nav>
    <button id="previous" type="button" disabled>换回上一张</button>
  </section>
  <form class="card" id="switcher"><h2><label for="themeId">主题编号</label></h2>
    <fieldset disabled><input id="themeId" type="text" pattern="[a-zA-Z0-9][a-zA-Z0-9_\-]{0,63}" required autocapitalize="off" spellcheck="false">
      <button>切换表盘</button></fieldset>
  </form>
  <form class="card" id="manager"><h2><label for="managerUrl">NAS 主题库地址</label></h2>
    <fieldset disabled><input id="managerUrl" type="url" maxlength="180" placeholder="http://nas.local:8787">
      <button>保存地址</button></fieldset>
  </form>
</main>
<footer id="advanced" hidden><nav><a href="/advanced">高级设置</a></nav></footer>
<script>
const $ = id => document.getElementById(id);
const themePage = location.pathname === '/themes';
$(themePage ? 'themes' : 'home').hidden = false;
$('advanced').hidden = themePage;
$('back').hidden = !themePage;
if (themePage) $('title').textContent = '更换表盘';
const settingsPath = '/api/mini-time';
const timeout = ms => new Promise(resolve => setTimeout(resolve, ms));
const pad = n => String(n).padStart(2, '0');
const clock = minute => pad(Math.floor(minute / 60)) + ':' + pad(minute % 60);
const minutes = value => { const [h, m] = value.split(':').map(Number); return 60 * h + m; };
const dateText = n => String(n).replace(/^(\d{4})(\d\d)(\d\d)$/, '$1-$2-$3');
let state;
const changed = new Set();
document.querySelectorAll('form').forEach(form => form.addEventListener('input', () => changed.add(form.id)));
async function request(path, body) {
  const options = {cache:'no-store', signal:AbortSignal.timeout(3500)};
  if (body !== undefined) Object.assign(options, {method:'POST',
    headers:{'Content-Type':'application/json','X-Clockwise-Control':'1'}, body:JSON.stringify(body)});
  const response = await fetch(path, options);
  if (!response.ok) {
    const messages = {400:'请检查输入后重试。',409:'时钟正在处理另一项操作，请稍后再试。',
      503:'时钟暂时无法执行这项操作。',500:'设备保存失败。请核对当前状态后重试。'};
    throw Error(messages[response.status] || '时钟没有确认操作。');
  }
  return response.json();
}
function range(id, value) {
  $(id).value = value;
  document.querySelector('output[for="' + id + '"]').value = $(id).value + '%';
}
for (const id of ['bright','loud','dim']) $(id).addEventListener('input', () => range(id, $(id).value));
function render(next, preserveInputs = false) {
  state = next;
  $('connection').textContent = 'Wi-Fi 已连接 · NAS 语音' + (state.voice ? '已连接' : '未连接') +
    (state.timeValid ? '' : ' · 等待校时') + (state.night.active ? ' · 夜间模式生效中' : '');
  $('current').textContent = $('themeCurrent').textContent = state.themeName || state.theme || '基础表盘';
  $('next').textContent = !state.timeValid ? '校时后显示' : state.nextDate
    ? dateText(state.nextDate) + ' ' + clock(state.nextMinute) + (state.nextIsSnooze ? ' · 贪睡' : '') : '暂无待响闹钟';
  $('previous').disabled = !state.previousTheme;
  $('gallery').hidden = !state.themeManager;
  $('homeGallery').hidden = !state.themeManager;
  if (state.themeManager) $('gallery').href = $('homeGallery').href = state.themeManager;
  if (!preserveInputs || !changed.has('brightness')) range('bright', state.brightness);
  if (!preserveInputs || !changed.has('volume')) range('loud', state.volume);
  if (!preserveInputs || !changed.has('night')) {
    range('dim', state.night.brightness);
    $('nightOn').checked = state.night.enabled;
    $('start').value = clock(state.night.start);
    $('end').value = clock(state.night.end);
  }
  if (!preserveInputs || !changed.has('manager')) $('managerUrl').value = state.themeManager || '';
}
let busy = false;
async function operate(form, work, message) {
  if (busy) return;
  busy = true;
  const fieldset = form?.querySelector('fieldset');
  if (fieldset) fieldset.disabled = true;
  $('previous').disabled = true;
  $('status').textContent = '等待设备确认…';
  try {
    await work();
    if (form) changed.delete(form.id);
    render(await request(settingsPath), true);
    $('status').textContent = message;
  } catch (error) {
    $('status').textContent = error instanceof TypeError || error.name === 'TimeoutError'
      ? '设备连接中断，操作尚未确认。' : error.message;
    if (form) changed.delete(form.id);
    try { render(await request(settingsPath), true); } catch {}
  } finally {
    busy = false;
    if (fieldset) fieldset.disabled = false;
    $('previous').disabled = !state?.previousTheme;
  }
}
function save(id, body) {
  const form = $(id);
  form.addEventListener('submit', event => {
    event.preventDefault();
    operate(form, () => request(settingsPath, body()), '已保存。');
  });
}
save('brightness', () => ({brightness:Number($('bright').value)}));
save('volume', () => ({volume:Number($('loud').value)}));
save('night', () => ({night:{enabled:$('nightOn').checked,start:minutes($('start').value),
  end:minutes($('end').value),brightness:Number($('dim').value)}}));
save('manager', () => ({themeManager:$('managerUrl').value.trim()}));
function changeTheme(theme) {
  operate($('switcher'), async () => {
    const {id} = await request('/api/theme', {theme});
    const deadline = Date.now() + 8000;
    do {
      const result = await request('/api/theme?id=' + id);
      if (result.state === 'applied' && result.theme === theme) return;
      if (result.state !== 'loading') throw Error('表盘加载失败。可以重试或选择其他主题。');
      await timeout(150);
    } while (Date.now() < deadline);
    throw Error('表盘加载超时。请查看当前表盘后重试。');
  }, '表盘已切换。');
}
$('switcher').addEventListener('submit', event => {event.preventDefault();changeTheme($('themeId').value);});
$('previous').addEventListener('click', () => {if (state.previousTheme) changeTheme(state.previousTheme);});
async function refresh() {
  if (busy) return;
  try {
    render(await request(settingsPath), !!state);
    document.querySelectorAll('fieldset').forEach(fieldset => fieldset.disabled = false);
  } catch {
    $('connection').textContent = '时钟连接中断，正在重试…';
    document.querySelectorAll('fieldset').forEach(fieldset => fieldset.disabled = true);
  }
}
refresh();
setInterval(refresh, 5000);
</script>
</html>
)html";
