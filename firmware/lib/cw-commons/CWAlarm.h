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
    if (!storage.begin("cw-alarms"))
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

  bool available() const { return play != nullptr; }
  const AlarmSchedule& get(uint8_t slot) const { return alarms[slot]; }

  bool save(uint8_t slot, const AlarmSchedule& alarm)
  {
    const char key[] = { 'a', static_cast<char>('0' + slot), '\0' };
    if (storage.putBytes(key, &alarm, sizeof(alarm)) != sizeof(alarm))
      return false;
    alarms[slot] = alarm;
    return true;
  }

  void tick(uint32_t now, uint32_t date, uint8_t weekday, uint16_t minute)
  {
    if (!play)
      return;

    if (ringing && !alarmStillRinging(ringStarted, ringDuration, now))
    {
      play(false);
      ringing = false;
    }
    if (date == 0 || (date == lastCheckedDate && minute == lastCheckedMinute))
      return;
    lastCheckedDate = date;
    lastCheckedMinute = minute;

    uint32_t duration = 0;
    for (uint8_t slot = 0; slot < count; ++slot)
    {
      AlarmSchedule alarm = alarms[slot];
      if (!alarm.due(date, weekday, minute))
        continue;
      alarm.markFired(date);
      if (!save(slot, alarm))
        alarms[slot] = alarm;
      const uint32_t alarmDuration = static_cast<uint32_t>(alarm.seconds) * 1000;
      if (alarmDuration > duration)
        duration = alarmDuration;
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
  bool ringing = false;
};
