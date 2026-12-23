#pragma once

#if defined(CW_FACTORY_WAKE) && defined(CW_CANVAS_THEME_RELOAD)
#include <atomic>
#include "CWPreferences.h"
#include <Clockface.h>

class CWThemeSwitch
{
public:
  enum class Result { Unknown, Loading, Applied, Failed };

  static CWThemeSwitch& instance()
  {
    static CWThemeSwitch service;
    return service;
  }

  static bool validId(const char* theme)
  {
    constexpr char allowed[] = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-";
    const size_t length = strlen(theme);
    return length && length <= 64 && theme[0] != '-' && theme[0] != '_' &&
        strspn(theme, allowed) == length;
  }

  uint32_t request(const char* theme)
  {
    if (!validId(theme) || WiFi.status() != WL_CONNECTED)
      return 0;
    if (pending)
      return strcmp(requested, theme) == 0 ? pending : 0;
    if (!sequence)
      sequence = esp_random();
    if (!++sequence)
      ++sequence;
    pending = sequence;
    strlcpy(requested, theme, sizeof(requested));
    server = ClockwiseParams::getInstance()->canvasServer;
    workerDone.store(false, std::memory_order_relaxed);
    if (xTaskCreate(fetch, "canvas-load", 6144, this, 1, nullptr) != pdPASS)
    {
      pending = 0;
      return 0;
    }
    return pending;
  }

  bool update(Clockface& clockface, bool canApply)
  {
    if (!pending || !workerDone.load(std::memory_order_acquire) || !canApply)
      return false;
    const String name = next["name"] | static_cast<const char*>(requested);
    const bool applied = downloaded && clockface.applyTheme(requested, std::move(next));
    next = DynamicJsonDocument(0);
    if (applied && active != requested)
    {
      previous = active;
      active = requested;
    }
    if (applied)
      label = name.substring(0, 100);
    history[historyPosition] = {pending, applied ? Result::Applied : Result::Failed};
    historyPosition = (historyPosition + 1) % 4;
    pending = 0;
    return applied;
  }

  Result result(uint32_t id) const
  {
    if (id && id == pending)
      return Result::Loading;
    for (const auto& entry : history)
      if (id && entry.id == id)
        return entry.result;
    return Result::Unknown;
  }

  const String& current() const { return active; }
  const String& last() const { return previous; }
  const String& currentLabel() const { return label; }

private:
  static void fetch(void* argument)
  {
    auto& self = *static_cast<CWThemeSwitch*>(argument);
    self.next = DynamicJsonDocument(32768);
    self.downloaded = Clockface::downloadTheme(self.requested, self.server.c_str(), self.next);
    self.workerDone.store(true, std::memory_order_release);
    vTaskDelete(nullptr);
  }

  struct Completed
  {
    uint32_t id = 0;
    Result result = Result::Unknown;
  };
  Completed history[4];
  uint8_t historyPosition = 0;
  uint32_t sequence = 0;
  uint32_t pending = 0;
  char requested[65]{};
  String server;
  String active;
  String previous;
  String label;
  DynamicJsonDocument next{0};
  bool downloaded = false;
  std::atomic<bool> workerDone{false};
};
#endif
