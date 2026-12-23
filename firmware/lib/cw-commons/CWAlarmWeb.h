#pragma once

#include <WiFi.h>
#include "CWAlarm.h"
#include "CWDateTime.h"

static CWDateTime* alarmWebClock = nullptr;

static const char ALARM_PAGE[] PROGMEM = R"html(
<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>闹钟 · Clockwise</title>
<style>
body{font:1rem system-ui;margin:2rem auto;padding:0 1rem;max-width:42rem}
fieldset{margin:1rem 0;padding:1rem;border:1px solid #aaa;border-radius:.5rem}
label{display:block;margin:.55rem 0}button,input,select{font:inherit;min-height:2.5rem}p{min-height:1.4em}
</style>
<a href="/">返回设备设置</a>
<h1>闹钟</h1>
<p id="status" role="status">正在读取设备设置…</p>
<div id="alarms"></div>
<template id="alarm-form">
  <form><fieldset>
    <legend></legend>
    <label><input name="enabled" type="checkbox"> 启用</label>
    <label>时间 <input name="time" type="time" required></label>
    <label>重复 <select name="repeat">
      <option value="0">一次</option><option value="1">工作日</option><option value="2">每天</option>
    </select></label>
    <label>响铃时长 <select name="seconds">
      <option value="30">30 秒</option><option value="60">1 分钟</option>
    </select></label>
    <button>保存</button>
  </fieldset></form>
</template>
<script>
const statusLine = document.querySelector('#status');
const alarms = document.querySelector('#alarms');
const template = document.querySelector('#alarm-form');
const pad = value => String(value).padStart(2, '0');
async function load() {
  const response = await fetch('/api/alarms', {cache: 'no-store'});
  if (!response.ok) throw Error();
  const state = await response.json();
  statusLine.textContent = state.available ? '' : '这个固件没有启用扬声器输出。';
  alarms.replaceChildren();
  if (!state.date) statusLine.textContent = '时钟尚未校时，暂时无法确认新的闹钟。';
  state.alarms.forEach((alarm, slot) => {
    const form = template.content.firstElementChild.cloneNode(true);
    form.querySelector('legend').textContent = '闹钟 ' + (slot + 1);
    const fields = form.elements;
    fields.enabled.checked = alarm.enabled;
    fields.time.value = pad(Math.floor(alarm.minute / 60)) + ':' + pad(alarm.minute % 60);
    fields.repeat.value = alarm.repeat;
    fields.seconds.value = alarm.seconds;
    if (alarm.enabled && alarm.nextDate) {
      const date = String(alarm.nextDate);
      form.querySelector('legend').textContent += ' · 下次 ' + date.slice(0, 4) + '-' +
        date.slice(4, 6) + '-' + date.slice(6);
    }
    form.querySelector('fieldset').disabled = !state.available;
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const button = form.querySelector('button');
      button.disabled = true;
      const [hours, minutes] = fields.time.value.split(':').map(Number);
      try {
        const result = await fetch('/api/alarms', {
          method: 'POST', headers: {'Content-Type': 'application/json', 'X-Clockwise-Alarm': '1'},
          body: JSON.stringify({
            slot, revision: alarm.revision, enabled: fields.enabled.checked, minute: hours * 60 + minutes,
            repeat: Number(fields.repeat.value), seconds: Number(fields.seconds.value),
            firstDate: Number(fields.repeat.value) === 0 && alarm.enabled ? alarm.firstDate : 0
          })
        });
        if (result.status === 409) throw Error('这条闹钟有变化或时间不可用。页面将重新读取。');
        if (!result.ok) throw Error('保存失败，请重试。');
        await load();
        statusLine.textContent = '已保存闹钟 ' + (slot + 1);
      } catch (error) {
        if (error.message.includes('重新读取')) await load().catch(() => {});
        statusLine.textContent = error.message || '保存失败，请重试。';
      } finally {
        button.disabled = false;
      }
    });
    alarms.append(form);
  });
}
load().catch(() => { statusLine.textContent = '读取闹钟失败，请重新加载。'; });
</script>
</html>
)html";

inline void alarmHttpStatus(WiFiClient& client, const char* status, bool keepAlive)
{
  client.printf("HTTP/1.1 %s\r\nContent-Length: 0\r\nConnection: %s\r\n\r\n",
      status, keepAlive ? "keep-alive" : "close");
}

inline void clockwiseHttpJson(WiFiClient& client, const char* status, const JsonDocument& doc, bool keepAlive)
{
  String body;
  serializeJson(doc, body);
  client.printf("HTTP/1.1 %s\r\nContent-Type: application/json\r\n"
      "Cache-Control: no-store\r\nContent-Length: %u\r\nConnection: %s\r\n\r\n",
      status, static_cast<unsigned>(body.length()), keepAlive ? "keep-alive" : "close");
  client.print(body);
}

inline void alarmHttpGet(WiFiClient& client, bool keepAlive)
{
  StaticJsonDocument<1024> doc;
  const auto& service = CWAlarm::instance();
  uint8_t weekday = 0;
  uint16_t minute = 0;
  const uint32_t date = alarmWebClock ? alarmWebClock->getAlarmTime(weekday, minute) : 0;
  doc["available"] = service.available();
  doc["date"] = date;
  doc["minute"] = minute;
  service.writeSlots(doc.createNestedArray("alarms"), date, weekday, minute);
  clockwiseHttpJson(client, "200 OK", doc, keepAlive);
}

inline void alarmHttpSave(WiFiClient& client, const String& body, bool keepAlive)
{
  StaticJsonDocument<256> doc;
  if (deserializeJson(doc, body) || !doc["slot"].is<uint8_t>() ||
      (!doc["revision"].isNull() && !doc["revision"].is<uint32_t>()))
  {
    alarmHttpStatus(client, "400 Bad Request", keepAlive);
    return;
  }
  const uint8_t slot = doc["slot"];
  if (slot >= CWAlarm::count)
  {
    alarmHttpStatus(client, "400 Bad Request", keepAlive);
    return;
  }

  auto& service = CWAlarm::instance();
  AlarmSchedule alarm = service.get(slot);
  const auto revision = doc["revision"];
  const bool conflict = !revision.isNull() && revision.as<uint32_t>() != alarm.revision();
  uint8_t weekday = 0;
  uint16_t minute = 0;
  const uint32_t date = alarmWebClock ? alarmWebClock->getAlarmTime(weekday, minute) : 0;
  if (!service.readEdit(doc.as<JsonObjectConst>(), alarm))
    alarmHttpStatus(client, "400 Bad Request", keepAlive);
  else if (!service.available())
    alarmHttpStatus(client, "503 Service Unavailable", keepAlive);
  else if (conflict || (alarm.enabled && !alarm.nextDate(date, weekday, minute)))
    alarmHttpStatus(client, "409 Conflict", keepAlive);
  else if (!service.save(slot, alarm))
    alarmHttpStatus(client, "500 Internal Server Error", keepAlive);
  else
    alarmHttpStatus(client, "204 No Content", keepAlive);
}
