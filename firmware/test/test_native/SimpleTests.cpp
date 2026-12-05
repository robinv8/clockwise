#include "unity.h"

void setUp(void) {
  // set stuff up here
}

void tearDown(void) {
  // tear stuff down here
}

void testAlarmSchedule();
void testAlarmDuration();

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
  RUN_TEST(testAlarmSchedule);
  RUN_TEST(testAlarmDuration);
  run_wifi_setup_state_machine_tests();
  run_mcp_json_rpc_tests();
  run_http_request_tests();
  run_wifi_reachability_tests();
  return UNITY_END();
}


int main() {
  runUnityTests();  
}
