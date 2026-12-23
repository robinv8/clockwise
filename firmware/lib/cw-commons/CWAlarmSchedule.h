#pragma once

#include <stdint.h>

enum class AlarmRepeat : uint8_t { Once, Weekdays, Daily };

inline uint8_t alarmDaysInMonth(uint16_t year, uint8_t month)
{
  constexpr uint8_t days[] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
  if (month < 1 || month > 12)
    return 0;
  const bool leap = year % 4 == 0 && (year % 100 != 0 || year % 400 == 0);
  return days[month - 1] + (month == 2 && leap);
}

inline bool alarmDateValid(uint32_t date)
{
  const uint8_t day = date % 100;
  return date >= 20000101 && date <= 20991231 && day &&
      day <= alarmDaysInMonth(date / 10000, date / 100 % 100);
}

inline uint32_t alarmNextDate(uint32_t date)
{
  if (date % 100 < alarmDaysInMonth(date / 10000, date / 100 % 100))
    return date + 1;
  return date / 100 % 100 == 12 ? (date / 10000 + 1) * 10000 + 101 : (date / 100 + 1) * 100 + 1;
}

struct AlarmSchedule
{
  uint32_t lastDate = 0;
  uint16_t minute = 420;
  uint8_t seconds = 30;
  AlarmRepeat repeat = AlarmRepeat::Once;
  uint8_t enabled = 0;
  // Use the existing padding so older firmware can still read the NVS record.
  uint8_t revisionBytes[3] = {};
  uint32_t firstDate = 0;

  uint32_t revision() const
  {
    return revisionBytes[0] | (uint32_t(revisionBytes[1]) << 8) | (uint32_t(revisionBytes[2]) << 16);
  }

  void advanceRevision(uint32_t previous)
  {
    const uint32_t next = previous + 1;
    revisionBytes[0] = next;
    revisionBytes[1] = next >> 8;
    revisionBytes[2] = next >> 16;
  }

  bool valid() const
  {
    return minute < 1440 && (seconds == 30 || seconds == 60) &&
        static_cast<uint8_t>(repeat) <= static_cast<uint8_t>(AlarmRepeat::Daily) &&
        enabled <= 1 && (firstDate == 0 ||
            (repeat == AlarmRepeat::Once && alarmDateValid(firstDate)));
  }

  bool due(uint32_t date, uint8_t weekday, uint16_t localMinute) const
  {
    return enabled && (!firstDate || date == firstDate) && date > lastDate && minute == localMinute &&
        (repeat != AlarmRepeat::Weekdays || (weekday >= 2 && weekday <= 6));
  }

  void markFired(uint32_t date)
  {
    lastDate = date;
    if (repeat == AlarmRepeat::Once)
      enabled = 0;
  }

  bool expired(uint32_t date, uint16_t localMinute) const
  {
    return enabled && firstDate && (date > firstDate || (date == firstDate && localMinute > minute));
  }

  uint32_t nextDate(uint32_t date, uint8_t weekday, uint16_t localMinute) const
  {
    if (!enabled || !alarmDateValid(date) || weekday < 1 || weekday > 7)
      return 0;
    if (repeat == AlarmRepeat::Once && firstDate)
      return firstDate > lastDate && (firstDate > date || (firstDate == date && minute > localMinute))
          ? firstDate : 0;
    for (uint8_t offset = 0; offset < 8 && alarmDateValid(date); ++offset)
    {
      if ((offset || minute > localMinute) && due(date, weekday, minute))
        return date;
      date = alarmNextDate(date);
      weekday = weekday % 7 + 1;
    }
    return 0;
  }
};

static_assert(sizeof(AlarmSchedule) == 16, "Keep the stored alarm layout compatible");

inline bool alarmStillRinging(uint32_t started, uint32_t duration, uint32_t now)
{
  return now - started < duration;
}

class AlarmSnooze
{
public:
  void schedule(uint32_t now, uint32_t ringDuration)
  {
    started = now;
    duration = ringDuration;
  }

  uint32_t takeDue(uint32_t now)
  {
    if (!duration || now - started < 600000)
      return 0;
    const uint32_t next = duration;
    duration = 0;
    return next;
  }

  uint32_t remaining(uint32_t now) const
  {
    const uint32_t elapsed = now - started;
    return duration && elapsed < 600000 ? 600000 - elapsed : 0;
  }

private:
  uint32_t started = 0;
  uint32_t duration = 0;
};

class AlarmButton
{
public:
  enum class Action { None, StopMusic, StopAlarm, Snooze };

  Action update(uint32_t now, bool down, bool ringing, bool music)
  {
    if (down != rawDown)
    {
      rawDown = down;
      changed = now;
    }
    if (down != pressed && now - changed >= 25)
    {
      pressed = down;
      if (pressed)
      {
        alarmPress = ringing;
        handled = false;
        began = now;
        if (!ringing && music)
          return Action::StopMusic;
      }
      else if (alarmPress && !handled && ringing)
        return Action::StopAlarm;
    }
    if (pressed && rawDown && alarmPress && !handled && ringing && now - began >= 2000)
    {
      handled = true;
      return Action::Snooze;
    }
    return Action::None;
  }

private:
  uint32_t changed = 0;
  uint32_t began = 0;
  bool rawDown = false;
  bool pressed = false;
  bool alarmPress = false;
  bool handled = false;
};
