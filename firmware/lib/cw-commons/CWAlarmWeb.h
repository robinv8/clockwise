#pragma once

#include <WiFi.h>
#include "CWAlarm.h"

static const char ALARM_PAGE[] PROGMEM = R"html(
<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>闹钟 · Clockwise</title>
<style>
body{font:1rem system-ui;margin:2rem auto;padding:0 1rem;max-width:42rem}
fieldset{margin:1rem 0;padding:1rem;border:1px solid #aaa;border-radius:.5rem}
label{display:block;margin:.55rem 0}button,input,select{font:inherit}p{min-height:1.4em}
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
  state.alarms.forEach((alarm, slot) => {
    const form = template.content.firstElementChild.cloneNode(true);
    form.querySelector('legend').textContent = '闹钟 ' + (slot + 1);
    const fields = form.elements;
    fields.enabled.checked = alarm.enabled;
    fields.time.value = pad(Math.floor(alarm.minute / 60)) + ':' + pad(alarm.minute % 60);
    fields.repeat.value = alarm.repeat;
    fields.seconds.value = alarm.seconds;
    if (alarm.enabled && alarm.firstDate) {
      const date = String(alarm.firstDate);
      form.querySelector('legend').textContent += ' · ' + date.slice(0, 4) + '-' +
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
            slot, enabled: fields.enabled.checked, minute: hours * 60 + minutes,
            repeat: Number(fields.repeat.value), seconds: Number(fields.seconds.value),
            firstDate: Number(fields.repeat.value) === 0 && hours * 60 + minutes === alarm.minute
              ? alarm.firstDate : 0
          })
        });
        if (!result.ok) throw Error();
        statusLine.textContent = '已保存闹钟 ' + (slot + 1);
      } catch {
        statusLine.textContent = '保存失败，请重试。';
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

inline void alarmHttpGet(WiFiClient& client, bool keepAlive)
{
  StaticJsonDocument<512> doc;
  const auto& service = CWAlarm::instance();
  doc["available"] = service.available();
  auto list = doc.createNestedArray("alarms");
  for (uint8_t index = 0; index < CWAlarm::count; ++index)
  {
    const auto& alarm = service.get(index);
    auto item = list.createNestedObject();
    item["minute"] = alarm.minute;
    item["seconds"] = alarm.seconds;
    item["repeat"] = static_cast<uint8_t>(alarm.repeat);
    item["enabled"] = alarm.enabled != 0;
    item["firstDate"] = alarm.firstDate;
  }
  client.printf("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
      "Cache-Control: no-store\r\nContent-Length: %u\r\nConnection: %s\r\n\r\n",
      static_cast<unsigned>(measureJson(doc)), keepAlive ? "keep-alive" : "close");
  serializeJson(doc, client);
}

inline void alarmHttpSave(WiFiClient& client, const String& body, bool keepAlive)
{
  StaticJsonDocument<256> doc;
  if (deserializeJson(doc, body) || !doc["slot"].is<uint8_t>() ||
      !doc["enabled"].is<bool>() || !doc["minute"].is<uint16_t>() ||
      !doc["seconds"].is<uint8_t>() || !doc["repeat"].is<uint8_t>() ||
      (!doc["firstDate"].isNull() && !doc["firstDate"].is<uint32_t>()))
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
  const uint32_t date = doc["firstDate"] | 0UL;
  const uint16_t minute = doc["minute"];
  if (alarm.minute != minute || alarm.firstDate != date)
    alarm.lastDate = 0;
  alarm.minute = minute;
  alarm.firstDate = date;
  alarm.seconds = doc["seconds"];
  alarm.repeat = static_cast<AlarmRepeat>(doc["repeat"].as<uint8_t>());
  alarm.enabled = doc["enabled"].as<bool>();
  if (!alarm.valid())
    alarmHttpStatus(client, "400 Bad Request", keepAlive);
  else if (!service.available())
    alarmHttpStatus(client, "503 Service Unavailable", keepAlive);
  else if (!service.save(slot, alarm))
    alarmHttpStatus(client, "500 Internal Server Error", keepAlive);
  else
    alarmHttpStatus(client, "204 No Content", keepAlive);
}
