#include "unity.h"
#include "../../lib/cw-commons/WiFiReachability.h"

using cw::WiFiReachability;
using cw::WiFiRecoveryAction;

static void assertAction(WiFiRecoveryAction expected, WiFiRecoveryAction actual)
{
  TEST_ASSERT_EQUAL_INT(static_cast<int>(expected), static_cast<int>(actual));
}

void test_unverified_targets_and_isolated_packet_loss_do_not_reconnect()
{
  WiFiReachability network;
  for (uint32_t now = 8000; now <= 48000; now += 8000)
  {
    network.gateway.observe(false);
    network.peer.observe(false);
    assertAction(WiFiRecoveryAction::None, network.update(now, true));
  }
  network.gateway.observe(true);
  network.gateway.observe(false);
  network.gateway.observe(false);
  network.gateway.observe(true);
  network.gateway.observe(false);
  assertAction(WiFiRecoveryAction::None, network.update(80000, true));
}

void test_connected_station_with_dead_gateway_reassociates_then_can_restart_radio()
{
  WiFiReachability network;
  network.gateway.observe(true);
  for (unsigned i = 0; i < 3; ++i)
    network.gateway.observe(false);
  assertAction(WiFiRecoveryAction::Reassociate, network.update(24000, true));

  for (unsigned i = 0; i < 3; ++i)
    network.gateway.observe(false);
  assertAction(WiFiRecoveryAction::None, network.update(48000, true));
  assertAction(WiFiRecoveryAction::RestartRadio, network.update(69000, true));

  for (unsigned i = 0; i < 6; ++i)
    network.gateway.observe(false);
  assertAction(WiFiRecoveryAction::None, network.update(120000, true));
}

void test_lan_peer_failure_triggers_once_until_peer_replies_again()
{
  WiFiReachability network;
  network.gateway.observe(true);
  network.peer.observe(true);
  for (unsigned i = 0; i < 4; ++i)
    network.peer.observe(false);
  assertAction(WiFiRecoveryAction::Reassociate, network.update(32000, true));

  for (unsigned i = 0; i < 8; ++i)
    network.peer.observe(false);
  assertAction(WiFiRecoveryAction::None, network.update(110000, true));

  network.peer.observe(true);
  for (unsigned i = 0; i < 4; ++i)
    network.peer.observe(false);
  assertAction(WiFiRecoveryAction::Reassociate, network.update(150000, true));
}

void test_station_disconnect_grace_and_backoff_survive_timer_wrap()
{
  WiFiReachability network;
  const uint32_t downSince = UINT32_MAX - 2000;
  assertAction(WiFiRecoveryAction::None, network.update(downSince, false));
  assertAction(WiFiRecoveryAction::None, network.update(downSince + 7999, false));
  assertAction(WiFiRecoveryAction::Reassociate, network.update(downSince + 8000, false));
  assertAction(WiFiRecoveryAction::None, network.update(downSince + 52999, false));
  assertAction(WiFiRecoveryAction::Reassociate, network.update(downSince + 53000, false));
}

void run_wifi_reachability_tests()
{
  RUN_TEST(test_unverified_targets_and_isolated_packet_loss_do_not_reconnect);
  RUN_TEST(test_connected_station_with_dead_gateway_reassociates_then_can_restart_radio);
  RUN_TEST(test_lan_peer_failure_triggers_once_until_peer_replies_again);
  RUN_TEST(test_station_disconnect_grace_and_backoff_survive_timer_wrap);
}
