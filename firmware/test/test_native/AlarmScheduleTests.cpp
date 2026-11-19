#include <unity.h>
#include "../../lib/cw-commons/CWAlarmSchedule.h"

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
