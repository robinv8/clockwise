#include <unity.h>
#include "../../lib/cw-commons/CWAlarmSchedule.h"
#include "../../lib/cw-commons/CWNightSchedule.h"
#include <stddef.h>

void testAlarmSchedule()
{
  AlarmSchedule alarm;
  TEST_ASSERT_TRUE(alarm.valid());
  TEST_ASSERT_FALSE(alarm.due(20261116, 2, 420));
  alarm.enabled = 1;
  alarm.repeat = AlarmRepeat::Weekdays;
  TEST_ASSERT_FALSE(alarm.due(20261115, 1, 420));
  TEST_ASSERT_FALSE(alarm.due(20261116, 2, 419));
  TEST_ASSERT_TRUE(alarm.due(20261116, 2, 420));
  alarm.markFired(20261116);
  TEST_ASSERT_FALSE(alarm.due(20261116, 2, 420));
  TEST_ASSERT_TRUE(alarm.due(20261117, 3, 420));
  alarm.repeat = AlarmRepeat::Once;
  alarm.firstDate = 20261117;
  alarm.lastDate = 0;
  TEST_ASSERT_TRUE(alarm.valid());
  TEST_ASSERT_FALSE(alarm.due(20261116, 2, 420));
  TEST_ASSERT_TRUE(alarm.due(20261117, 3, 420));
  alarm.markFired(20261117);
  TEST_ASSERT_FALSE(alarm.due(20261118, 4, 420));
  alarm.seconds = 60;
  TEST_ASSERT_TRUE(alarm.valid());
  alarm.seconds = 31;
  TEST_ASSERT_FALSE(alarm.valid());
}

void testAlarmDuration()
{
  TEST_ASSERT_TRUE(alarmStillRinging(1000, 30000, 30999));
  TEST_ASSERT_FALSE(alarmStillRinging(1000, 30000, 31000));
  TEST_ASSERT_TRUE(alarmStillRinging(UINT32_MAX - 999, 60000, 58999));
  TEST_ASSERT_FALSE(alarmStillRinging(UINT32_MAX - 999, 60000, 59000));
}

void testAlarmNextDateAndOldRecord()
{
  AlarmSchedule alarm;
  TEST_ASSERT_EQUAL(12, offsetof(AlarmSchedule, firstDate));
  TEST_ASSERT_EQUAL(8, offsetof(AlarmSchedule, enabled));
  alarm.enabled = 1;
  alarm.repeat = AlarmRepeat::Weekdays;
  TEST_ASSERT_EQUAL_UINT32(20261221, alarm.nextDate(20261218, 6, 420));
  TEST_ASSERT_EQUAL_UINT32(20261221, alarm.nextDate(20261219, 7, 0));
  alarm.repeat = AlarmRepeat::Daily;
  alarm.markFired(20261231);
  TEST_ASSERT_EQUAL_UINT32(20270101, alarm.nextDate(20261231, 5, 1439));
  TEST_ASSERT_FALSE(alarm.due(20261231, 5, 420));
  TEST_ASSERT_TRUE(alarm.due(20270101, 6, 420));
  alarm = AlarmSchedule{};
  alarm.enabled = 1;
  alarm.firstDate = 20280229;
  TEST_ASSERT_TRUE(alarm.valid());
  TEST_ASSERT_EQUAL_UINT32(20280229, alarm.nextDate(20280228, 2, 1439));
  TEST_ASSERT_FALSE(alarm.due(20280301, 4, 420));
  TEST_ASSERT_TRUE(alarm.expired(20280301, 0));
  TEST_ASSERT_FALSE(alarm.expired(20280229, 420));
  alarm.markFired(20280229);
  TEST_ASSERT_EQUAL_UINT32(0, alarm.nextDate(20280229, 3, 420));
  alarm.firstDate = 20290229;
  TEST_ASSERT_FALSE(alarm.valid());
  TEST_ASSERT_EQUAL_UINT32(0, alarm.nextDate(0, 0, 0));
  alarm.advanceRevision(0xFFFFFF);
  TEST_ASSERT_EQUAL_UINT32(0, alarm.revision());
}

void testAlarmButtonShortLongAndMusic()
{
  AlarmButton button;
  using Action = AlarmButton::Action;
  const auto update = [&button](uint32_t now, bool down, bool alarm, bool music = false) {
    return static_cast<int>(button.update(now, down, alarm, music));
  };
  TEST_ASSERT_EQUAL_INT(static_cast<int>(Action::None), update(0, true, true, true));
  TEST_ASSERT_EQUAL_INT(static_cast<int>(Action::None), update(26, true, true, true));
  TEST_ASSERT_EQUAL_INT(static_cast<int>(Action::None), update(40, false, true, true));
  TEST_ASSERT_EQUAL_INT(static_cast<int>(Action::StopAlarm), update(67, false, true, true));
  TEST_ASSERT_EQUAL_INT(static_cast<int>(Action::None), update(100, true, true));
  TEST_ASSERT_EQUAL_INT(static_cast<int>(Action::None), update(125, true, true));
  TEST_ASSERT_EQUAL_INT(static_cast<int>(Action::Snooze), update(2125, true, true));
  TEST_ASSERT_EQUAL_INT(static_cast<int>(Action::None), update(2130, false, false));
  TEST_ASSERT_EQUAL_INT(static_cast<int>(Action::None), update(2155, false, true));
  TEST_ASSERT_EQUAL_INT(static_cast<int>(Action::None), update(2300, true, false, true));
  TEST_ASSERT_EQUAL_INT(static_cast<int>(Action::StopMusic), update(2325, true, false, true));
  TEST_ASSERT_EQUAL_INT(static_cast<int>(Action::None), update(4600, true, true));
}

void testAlarmSnoozeAtTenMinutesEvenAcrossMillisWrap()
{
  AlarmSnooze snooze;
  snooze.schedule(UINT32_MAX - 200, 30000);
  TEST_ASSERT_EQUAL_UINT32(1, snooze.remaining(599798));
  TEST_ASSERT_EQUAL_UINT32(0, snooze.takeDue(599798));
  TEST_ASSERT_EQUAL_UINT32(30000, snooze.takeDue(599799));
  TEST_ASSERT_EQUAL_UINT32(0, snooze.takeDue(599800));
  TEST_ASSERT_EQUAL_UINT32(0, snooze.remaining(599800));
}

void testNightSchedulePersistenceAndMidnight()
{
  CWNightSchedule schedule;
  TEST_ASSERT_FALSE(schedule.active(0));
  schedule.enabled = true;
  schedule.brightness = 11;
  const auto saved = CWNightSchedule::decode(schedule.encode());
  TEST_ASSERT_EQUAL_UINT8(11, saved.brightness);
  TEST_ASSERT_FALSE(saved.active(1349));
  TEST_ASSERT_TRUE(saved.active(1350));
  TEST_ASSERT_TRUE(saved.active(1439));
  TEST_ASSERT_TRUE(saved.active(0));
  TEST_ASSERT_TRUE(saved.active(419));
  TEST_ASSERT_FALSE(saved.active(420));
  TEST_ASSERT_FALSE(saved.active(1440));
  CWNightSchedule daytime = saved;
  daytime.start = 500;
  daytime.end = 600;
  TEST_ASSERT_TRUE(daytime.active(500));
  TEST_ASSERT_FALSE(daytime.active(600));
  daytime.end = daytime.start;
  TEST_ASSERT_FALSE(CWNightSchedule::decode(daytime.encode()).enabled);
}
