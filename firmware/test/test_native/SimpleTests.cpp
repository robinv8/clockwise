#include "unity.h"
#include "../../lib/cw-commons/CWSkyFrame.h"

void testSkyChangesAtLocalBoundaries() {
  const uint16_t minutes[] = {0, 299, 300, 479, 480, 1019, 1020, 1139, 1140, 1439};
  const uint8_t frames[] = {3, 3, 0, 0, 1, 1, 2, 2, 3, 3};
  for (unsigned i = 0; i < sizeof(frames); ++i)
    TEST_ASSERT_EQUAL_UINT8(frames[i], cwSkyFrame(minutes[i]));
}

void setUp(void) {
  // set stuff up here
}

void tearDown(void) {
  // tear stuff down here
}

void testAlarmSchedule();
void testAlarmDuration();
void testAlarmNextDateAndOldRecord();
void testAlarmButtonShortLongAndMusic();
void testAlarmSnoozeAtTenMinutesEvenAcrossMillisWrap();
void testNightSchedulePersistenceAndMidnight();

void test_function_should_be_true(void) {
  TEST_ASSERT_TRUE(true);
}

// Defined in WiFiSetupStateMachineTests.cpp
void run_wifi_setup_state_machine_tests(void);

// Defined in McpJsonRpcTests.cpp
void run_mcp_json_rpc_tests(void);
void run_http_request_tests(void);
void run_wifi_reachability_tests(void);

int runUnityTests(void) {
  UNITY_BEGIN();
  RUN_TEST(test_function_should_be_true);
  RUN_TEST(testSkyChangesAtLocalBoundaries);
  RUN_TEST(testAlarmSchedule);
  RUN_TEST(testAlarmDuration);
  RUN_TEST(testAlarmNextDateAndOldRecord);
  RUN_TEST(testAlarmButtonShortLongAndMusic);
  RUN_TEST(testAlarmSnoozeAtTenMinutesEvenAcrossMillisWrap);
  RUN_TEST(testNightSchedulePersistenceAndMidnight);
  run_wifi_setup_state_machine_tests();
  run_mcp_json_rpc_tests();
  run_http_request_tests();
  run_wifi_reachability_tests();
  return UNITY_END();
}


int main() {
  runUnityTests();  
}
