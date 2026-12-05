#pragma once

#include <stdint.h>

enum class AlarmRepeat : uint8_t { Once, Weekdays, Daily };

struct AlarmSchedule
{
  uint32_t lastDate = 0;
  uint16_t minute = 420;
  uint8_t seconds = 30;
  AlarmRepeat repeat = AlarmRepeat::Once;
  uint8_t enabled = 0;
  uint32_t firstDate = 0;

  bool valid() const
  {
    return minute < 1440 && (seconds == 30 || seconds == 60) &&
        static_cast<uint8_t>(repeat) <= static_cast<uint8_t>(AlarmRepeat::Daily) &&
        enabled <= 1 && (firstDate == 0 ||
            (repeat == AlarmRepeat::Once && firstDate >= 20000101 && firstDate <= 20991231));
  }

  bool due(uint32_t date, uint8_t weekday, uint16_t localMinute) const
  {
    return enabled && date >= firstDate && date > lastDate && minute == localMinute &&
        (repeat != AlarmRepeat::Weekdays || (weekday >= 2 && weekday <= 6));
  }

  void markFired(uint32_t date)
  {
    lastDate = date;
    if (repeat == AlarmRepeat::Once)
      enabled = 0;
  }
};

inline bool alarmStillRinging(uint32_t started, uint32_t duration, uint32_t now)
{
  return now - started < duration;
}
