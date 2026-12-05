#pragma once

#include <WiFi.h>
#include <atomic>
#include <ping/ping_sock.h>
#include "WiFiReachability.h"

// The ESP-IDF Ping worker waits for replies off the display/alarm loop.
class CWNetworkRecovery
{
public:
  void begin()
  {
    WiFi.onEvent([this](arduino_event_id_t event, arduino_event_info_t info) {
      if (event == ARDUINO_EVENT_WIFI_STA_DISCONNECTED || event == ARDUINO_EVENT_WIFI_STA_LOST_IP)
        addressLost = true;
      else if (event == ARDUINO_EVENT_WIFI_STA_GOT_IP &&
               (addressLost.exchange(false) || info.got_ip.ip_changed))
        ++ipGeneration;
    });
  }

  void firstConnection() { observedGeneration = ipGeneration.load(); }

  bool update(uint32_t now, const String& canvasHost, const String& ssid, const String& password)
  {
    if (now - lastCheck < 200)
      return false;
    lastCheck = now;
    const uint32_t generation = ipGeneration.load();
    const uint32_t stationAddress = WiFi.localIP();
    const bool ready = WiFi.status() == WL_CONNECTED && stationAddress != 0;
    const bool gotIp = ready && generation != observedGeneration;
    if (gotIp)
    {
      observedGeneration = generation;
      gateway.ignoreInFlight();
      peer.ignoreInFlight();
      policy.gateway.clearMisses();
      policy.peer.clearMisses();
      WiFi.setSleep(false);
    }

    const uint32_t router = ready ? static_cast<uint32_t>(WiFi.gatewayIP()) : 0;
    const uint32_t lanPeer = ready ? localCanvasPeer(canvasHost, stationAddress, WiFi.subnetMask(), router) : 0;
    gateway.update(now, ready, router, policy.gateway, "gateway");
    peer.update(now, ready, lanPeer, policy.peer, "LAN peer");

    const bool gatewayFailed = policy.gateway.failed();
    const auto action = policy.update(now, ready);
    if (action == cw::WiFiRecoveryAction::None)
      return gotIp;

    gateway.ignoreInFlight();
    peer.ignoreInFlight();
    const char* reason = !ready ? "station offline" : gatewayFailed ? "gateway timeout" : "LAN peer timeout";
    Serial.printf("[WiFi recovery] %s at %lu ms%s\n", reason, static_cast<unsigned long>(now),
                  action == cw::WiFiRecoveryAction::RestartRadio ? ", restarting radio" : ", reassociating");
    if (action == cw::WiFiRecoveryAction::RestartRadio || !WiFi.reconnect())
    {
      WiFi.mode(WIFI_OFF);
      WiFi.mode(WIFI_STA);
      WiFi.setSleep(false);
      WiFi.begin(ssid.c_str(), password.c_str());
    }
    return false;
  }

private:
  class Ping
  {
  public:
    void ignoreInFlight() { discard = true; }

    void update(uint32_t now, bool ready, uint32_t address, cw::ReachabilityProbe& health,
                const char* label)
    {
      if (!ready)
      {
        ignoreInFlight();
        return;
      }

      const Result outcome = result.load();
      if (outcome == Result::Pending)
        return;
      result.store(Result::Idle);

      if (address != target)
      {
        if (session)
          esp_ping_delete_session(session);
        session = nullptr;
        target = address;
        health.reset();
        announced = false;
      }
      else if (!discard && outcome != Result::Idle)
      {
        const bool replied = outcome == Result::Reply;
        health.observe(replied);
        if (replied && !announced)
        {
          announced = true;
          Serial.printf("[WiFi recovery] %s reachable at %lu ms\n", label,
                        static_cast<unsigned long>(now));
        }
      }

      if (!target || now - lastStart < 8000)
        return;
      lastStart = now;
      if (!session)
      {
        esp_ping_config_t config = ESP_PING_DEFAULT_CONFIG();
        config.count = 1;
        config.interval_ms = 0;
        config.timeout_ms = 1000;
        ip_addr_set_ip4_u32(&config.target_addr, target);
        esp_ping_callbacks_t callbacks{};
        callbacks.cb_args = this;
        callbacks.on_ping_end = recordReply;
        if (esp_ping_new_session(&config, &callbacks, &session) != ESP_OK)
          return;
      }

      discard = false;
      result.store(Result::Pending);
      if (esp_ping_start(session) != ESP_OK)
        result.store(Result::Idle);
    }

  private:
    enum class Result : uint8_t { Idle, Pending, Reply, Timeout };

    static void recordReply(esp_ping_handle_t handle, void* argument)
    {
      uint32_t replies = 0;
      esp_ping_get_profile(handle, ESP_PING_PROF_REPLY, &replies, sizeof(replies));
      static_cast<Ping*>(argument)->result.store(replies ? Result::Reply : Result::Timeout);
    }

    esp_ping_handle_t session = nullptr;
    std::atomic<Result> result{Result::Idle};
    uint32_t target = 0;
    uint32_t lastStart = 0;
    bool discard = false;
    bool announced = false;
  };

  static uint32_t localCanvasPeer(const String& host, uint32_t stationAddress, uint32_t mask, uint32_t gateway)
  {
    IPAddress address;
    if (!mask || !address.fromString(host.c_str()) || address[0] >= 224)
      return 0;
    const uint32_t peer = address;
    const uint32_t network = stationAddress & mask;
    if ((peer & mask) != network || peer == stationAddress || peer == gateway ||
        peer == network || peer == (network | ~mask))
      return 0;
    return peer;
  }

  std::atomic<uint32_t> ipGeneration{0};
  std::atomic<bool> addressLost{false};
  uint32_t observedGeneration = 0;
  uint32_t lastCheck = 0;
  cw::WiFiReachability policy;
  Ping gateway;
  Ping peer;
};
