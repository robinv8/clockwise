#pragma once

#include <stdint.h>

namespace cw {

enum class WiFiRecoveryAction { None, Reassociate, RestartRadio };

// Treat a target as evidence only after it has answered. In particular, a
// router that filters ICMP or a powered-off LAN server must not cause a loop.
class ReachabilityProbe
{
public:
  ReachabilityProbe(uint8_t missesRequired, uint8_t attemptsAllowed)
      : missesRequired(missesRequired), attemptsAllowed(attemptsAllowed) {}

  void observe(bool replied)
  {
    if (replied)
    {
      attempts = attemptsAllowed;
      misses = 0;
    }
    else if (attempts && misses < missesRequired)
    {
      ++misses;
    }
  }

  bool failed() const { return attempts && misses == missesRequired; }

  WiFiRecoveryAction retry()
  {
    const bool restart = attemptsAllowed == 2 && attempts == 1;
    --attempts;
    misses = 0;
    return restart ? WiFiRecoveryAction::RestartRadio : WiFiRecoveryAction::Reassociate;
  }

  void clearMisses() { misses = 0; }
  void reset() { attempts = misses = 0; }

private:
  const uint8_t missesRequired;
  const uint8_t attemptsAllowed;
  uint8_t misses = 0;
  uint8_t attempts = 0;
};

class WiFiReachability
{
public:
  static constexpr uint32_t retryInterval = 45000;
  static constexpr uint32_t reconnectGrace = 8000;

  ReachabilityProbe gateway{3, 2};
  ReachabilityProbe peer{4, 1};

  WiFiRecoveryAction update(uint32_t now, bool stationReady)
  {
    if (stationReady)
      offline = false;
    else if (!offline)
    {
      offline = true;
      offlineSince = now;
      gateway.clearMisses();
      peer.clearMisses();
    }

    if (attempted && now - lastAttempt < retryInterval)
      return WiFiRecoveryAction::None;

    WiFiRecoveryAction action = WiFiRecoveryAction::None;
    if (offline)
    {
      if (now - offlineSince >= reconnectGrace)
        action = WiFiRecoveryAction::Reassociate;
    }
    else if (gateway.failed())
      action = gateway.retry();
    else if (peer.failed())
      action = peer.retry();

    if (action != WiFiRecoveryAction::None)
    {
      attempted = true;
      lastAttempt = now;
      gateway.clearMisses();
      peer.clearMisses();
    }
    return action;
  }

private:
  bool offline = false;
  bool attempted = false;
  uint32_t offlineSince = 0;
  uint32_t lastAttempt = 0;
};

} // namespace cw
