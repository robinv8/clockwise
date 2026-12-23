#pragma once

#include <stdint.h>

struct CWNightSchedule
{
  bool enabled = false;
  uint16_t start = 22 * 60 + 30;
  uint16_t end = 7 * 60;
  uint8_t brightness = 8;

  bool valid() const { return start < 1440 && end < 1440 && start != end && brightness > 0; }

  bool active(uint16_t minute) const
  {
    return enabled && minute < 1440 && (start < end ? minute >= start && minute < end
                                                    : minute >= start || minute < end);
  }

  uint32_t encode() const
  {
    return brightness | (uint32_t(start) << 8) | (uint32_t(end) << 19) | (uint32_t(enabled) << 30);
  }

  static CWNightSchedule decode(uint32_t value)
  {
    CWNightSchedule schedule;
    schedule.enabled = (value >> 30) & 1;
    schedule.start = (value >> 8) & 2047;
    schedule.end = (value >> 19) & 2047;
    schedule.brightness = value & 255;
    return schedule.valid() ? schedule : CWNightSchedule{};
  }
};
