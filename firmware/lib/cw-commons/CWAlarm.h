#pragma once

#include <Arduino.h>
#include <ArduinoJson.h>
#include <Preferences.h>
#include <stddef.h>
#include "CWAlarmSchedule.h"

class CWAlarm
{
public:
  static constexpr uint8_t count = 4;
  using Output = void (*)(bool);

  static CWAlarm& instance()
  {
    static CWAlarm alarm;
    return alarm;
  }

  void begin(Output output)
  {
    play = output;
    storageReady = storage.begin("cw-alarms");
    if (!storageReady)
      return;
    for (uint8_t index = 0; index < count; ++index)
    {
      const char key[] = { 'a', static_cast<char>('0' + index), '\0' };
      AlarmSchedule saved;
      const size_t storedSize = storage.getBytesLength(key);
      // The original record ended before the optional start date.
      if ((storedSize == sizeof(saved) || storedSize == offsetof(AlarmSchedule, firstDate)) &&
          storage.getBytes(key, &saved, sizeof(saved)) == storedSize && saved.valid())
        alarms[index] = saved;
    }
  }

  bool available() const { return play != nullptr && storageReady; }
  bool isRinging() const { return ringing; }
  uint32_t snoozeRemaining(uint32_t now) const { return snoozeTimer.remaining(now); }
  const AlarmSchedule& get(uint8_t slot) const { return alarms[slot]; }

  void writeSlots(JsonArray list, uint32_t date, uint8_t weekday, uint16_t minute) const
  {
    for (const auto& alarm : alarms)
    {
      auto item = list.createNestedObject();
      item["enabled"] = alarm.enabled != 0;
      item["minute"] = alarm.minute;
      item["seconds"] = alarm.seconds;
      item["repeat"] = static_cast<uint8_t>(alarm.repeat);
      item["firstDate"] = alarm.firstDate;
      item["nextDate"] = alarm.nextDate(date, weekday, minute);
      item["revision"] = alarm.revision();
    }
  }

  bool readEdit(JsonObjectConst settings, AlarmSchedule& alarm) const
  {
    if (!settings["enabled"].is<bool>() || !settings["minute"].is<uint16_t>() ||
        !settings["seconds"].is<uint8_t>() || !settings["repeat"].is<uint8_t>() ||
        (!settings["firstDate"].isNull() && !settings["firstDate"].is<uint32_t>()))
      return false;
    const auto minute = settings["minute"].as<uint16_t>();
    const uint32_t firstDate = settings["firstDate"] | 0UL;
    const auto repeat = static_cast<AlarmRepeat>(settings["repeat"].as<uint8_t>());
    const bool enabled = settings["enabled"].as<bool>();
    if (alarm.minute != minute || alarm.firstDate != firstDate || alarm.repeat != repeat ||
        (!alarm.enabled && enabled))
      alarm.lastDate = 0;
    alarm.minute = minute;
    alarm.firstDate = firstDate;
    alarm.seconds = settings["seconds"].as<uint8_t>();
    alarm.repeat = repeat;
    alarm.enabled = enabled;
    return alarm.valid();
  }

  bool save(uint8_t slot, AlarmSchedule alarm)
  {
    if (!storageReady || slot >= count || !alarm.valid())
      return false;
    alarm.advanceRevision(alarms[slot].revision());
    const char key[] = { 'a', static_cast<char>('0' + slot), '\0' };
    AlarmSchedule saved;
    if (storage.putBytes(key, &alarm, sizeof(alarm)) != sizeof(alarm) ||
        storage.getBytes(key, &saved, sizeof(saved)) != sizeof(saved) ||
        memcmp(&saved, &alarm, sizeof(saved)) != 0)
      return false;
    alarms[slot] = saved;
    return true;
  }

  void stop()
  {
    if (!ringing)
      return;
    play(false);
    ringing = false;
  }

  void snooze(uint32_t now)
  {
    if (!ringing)
      return;
    snoozeTimer.schedule(now, ringDuration);
    stop();
  }

  void tick(uint32_t now, uint32_t date, uint8_t weekday, uint16_t minute)
  {
    if (!play)
      return;

    if (ringing && !alarmStillRinging(ringStarted, ringDuration, now))
      stop();

    uint32_t duration = snoozeTimer.takeDue(now);
    if (date && (date != lastCheckedDate || minute != lastCheckedMinute))
    {
      lastCheckedDate = date;
      lastCheckedMinute = minute;
      for (uint8_t slot = 0; slot < count; ++slot)
      {
        AlarmSchedule alarm = alarms[slot];
        const bool due = alarm.due(date, weekday, minute);
        if (!due && !alarm.expired(date, minute))
          continue;
        if (due)
          alarm.markFired(date);
        else
          alarm.enabled = 0;
        if (!save(slot, alarm))
        {
          alarm.advanceRevision(alarms[slot].revision());
          alarms[slot] = alarm;
          Serial.println("[Alarm] Could not persist alarm after its scheduled time");
        }
        if (!due)
          continue;
        const uint32_t alarmDuration = static_cast<uint32_t>(alarm.seconds) * 1000;
        if (alarmDuration > duration)
          duration = alarmDuration;
      }
    }
    if (!duration)
      return;
    if (ringing)
    {
      const uint32_t remaining = ringDuration - (now - ringStarted);
      if (remaining > duration)
        duration = remaining;
    }
    ringStarted = now;
    ringDuration = duration;
    if (!ringing)
      play(true);
    ringing = true;
  }

private:
  Preferences storage;
  AlarmSchedule alarms[count];
  Output play = nullptr;
  uint32_t lastCheckedDate = 0;
  uint16_t lastCheckedMinute = 0;
  uint32_t ringStarted = 0;
  uint32_t ringDuration = 0;
  AlarmSnooze snoozeTimer;
  bool storageReady = false;
  bool ringing = false;
};
