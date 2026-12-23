#include <Arduino.h>
#include <ArduinoOTA.h>
#include <ESP32-HUB75-MatrixPanel-I2S-DMA.h>

// Clockface
#include <Clockface.h>
// Commons
#include <WiFiController.h>
#include <CWDateTime.h>
#include <CWPreferences.h>
#include <CWWebServer.h>
#include <CWMcp.h>
#include <CWAlarmAudio.h>
#include <CWCloudVoice.h>
#include <StatusController.h>

#ifdef CW_CLOUD_VOICE
#include <CWVoiceFace.h>
#include <CWThemeEffects.h>

static CWVoiceFace* voiceFace;
static CWThemeEffects themeEffects;
static uint32_t themePreviewStarted;
static bool showingThemePreview;

static CWVoiceFace::Mode voiceFaceMode()
{
  if (CWCloudVoice::visualControl && CWCloudVoice::phase == CWCloudVoice::Phase::Waiting)
    return CWVoiceFace::Mode::Clock;
  switch (CWCloudVoice::phase)
  {
    case CWCloudVoice::Phase::WakeCue:
    case CWCloudVoice::Phase::Recording: return CWVoiceFace::Mode::Listening;
    case CWCloudVoice::Phase::Waiting: return CWVoiceFace::Mode::Thinking;
    case CWCloudVoice::Phase::Playing:
    case CWCloudVoice::Phase::Draining:
      return CWCloudVoice::musicPlaying ? CWVoiceFace::Mode::Music : CWVoiceFace::Mode::Speaking;
    default: return CWVoiceFace::Mode::Clock;
  }
}
#endif

#ifdef CW_WIFI_DIAGNOSTICS
#include <atomic>
#include <esp_system.h>
#include <esp_wifi.h>

static std::atomic<int> lastWiFiDisconnectReason{-1};

static void logWiFiEvent(arduino_event_t *event)
{
  switch (event->event_id)
  {
    case ARDUINO_EVENT_WIFI_STA_CONNECTED:
      Serial.printf("[WiFi diag] %lu ms associated, channel=%u\n", millis(),
          static_cast<unsigned>(event->event_info.wifi_sta_connected.channel));
      break;
    case ARDUINO_EVENT_WIFI_STA_DISCONNECTED:
    {
      const int reason = event->event_info.wifi_sta_disconnected.reason;
      lastWiFiDisconnectReason.store(reason, std::memory_order_relaxed);
      Serial.printf("[WiFi diag] %lu ms disconnected, reason=%d\n", millis(), reason);
      break;
    }
    case ARDUINO_EVENT_WIFI_STA_GOT_IP:
    {
      const IPAddress ip(event->event_info.got_ip.ip_info.ip.addr);
      Serial.printf("[WiFi diag] %lu ms got IP %s\n", millis(), ip.toString().c_str());
      break;
    }
    case ARDUINO_EVENT_WIFI_STA_LOST_IP:
      Serial.printf("[WiFi diag] %lu ms lost IP\n", millis());
      break;
    default:
      break;
  }
}

static void reportWiFiStatus()
{
  static uint32_t lastReport = 0;
  const uint32_t now = millis();
  if (now - lastReport < 5000)
    return;
  lastReport = now;

  const wl_status_t status = WiFi.status();
  const int reason = lastWiFiDisconnectReason.load(std::memory_order_relaxed);
#ifdef CW_FACTORY_WAKE
  constexpr auto internalHeap = MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT;
  Serial.printf("[WiFi diag] internal RAM free=%u largest=%u\n",
      static_cast<unsigned>(heap_caps_get_free_size(internalHeap)),
      static_cast<unsigned>(heap_caps_get_largest_free_block(internalHeap)));
#endif
  if (status == WL_CONNECTED)
  {
    Serial.printf("[WiFi diag] %lu ms status=%d ip=%s rssi=%ld dBm channel=%ld lastReason=%d\n",
        millis(), status, WiFi.localIP().toString().c_str(), static_cast<long>(WiFi.RSSI()),
        static_cast<long>(WiFi.channel()), reason);
  }
  else
  {
    Serial.printf("[WiFi diag] %lu ms status=%d lastReason=%d\n", millis(), status, reason);
  }
}
#endif

#define MIN_BRIGHT_DISPLAY_ON 4
#define MIN_BRIGHT_DISPLAY_OFF 0

#define ESP32_LED_BUILTIN 2

MatrixPanel_I2S_DMA *dma_display = nullptr;

Clockface *clockface;

WiFiController wifi;
CWDateTime cwDateTime;

bool autoBrightEnabled;
uint32_t autoBrightMillis = 0;
uint8_t currentBrightSlot = -1;

static void applyDisplayBrightness(uint8_t)
{
  dma_display->setBrightness8(ClockwiseParams::getInstance()->displayLevel());
}

bool isValidI2SSpeed(uint32_t speed) {
  return speed == 8000000 || speed == 16000000 || speed == 20000000;
}

bool isValidDriver(uint32_t drv) {
  return drv >= 0 && drv <= 5;
}



void displaySetup(bool swapBlueGreen, bool swapBlueRed, uint8_t displayBright, uint8_t displayRotation, uint8_t driver, uint32_t i2cSpeed, uint8_t E_pin)
{
  HUB75_I2S_CFG mxconfig(64, 64, 1);

#ifdef CW_S3_PROTOTYPE
  // Waveshare ESP32-S3-RGB-Matrix official board mapping; not generic S3.
  mxconfig.gpio.r1 = 4;  mxconfig.gpio.g1 = 5;  mxconfig.gpio.b1 = 6;
  mxconfig.gpio.r2 = 7;  mxconfig.gpio.g2 = 15; mxconfig.gpio.b2 = 16;
  mxconfig.gpio.a = 18;  mxconfig.gpio.b = 8; mxconfig.gpio.c = 3;
  mxconfig.gpio.d = 42;  mxconfig.gpio.e = 9;
  mxconfig.gpio.lat = 40; mxconfig.gpio.oe = 2; mxconfig.gpio.clk = 41;
  // Swaps preserve the existing sequential semantics but use this map.
  if (swapBlueGreen) {
    int t = mxconfig.gpio.b1; mxconfig.gpio.b1 = mxconfig.gpio.g1; mxconfig.gpio.g1 = t;
    t = mxconfig.gpio.b2; mxconfig.gpio.b2 = mxconfig.gpio.g2; mxconfig.gpio.g2 = t;
  }
  if (swapBlueRed) {
    int t = mxconfig.gpio.b1; mxconfig.gpio.b1 = mxconfig.gpio.r1; mxconfig.gpio.r1 = t;
    t = mxconfig.gpio.b2; mxconfig.gpio.b2 = mxconfig.gpio.r2; mxconfig.gpio.r2 = t;
  }
#else
  if (swapBlueGreen)
  {
    // Swap Blue and Green pins because the panel is RBG instead of RGB.
    mxconfig.gpio.b1 = 26;
    mxconfig.gpio.b2 = 12;
    mxconfig.gpio.g1 = 27;
    mxconfig.gpio.g2 = 13;
  }

  if (swapBlueRed)
  {
    // Swap Blue and Red pins. 
    mxconfig.gpio.b1 = 25;
    mxconfig.gpio.b2 = 14;
    mxconfig.gpio.r1 = 27;
    mxconfig.gpio.r2 = 13;
  }

  mxconfig.gpio.e = E_pin;
#endif
  mxconfig.clkphase = false;

  if (isValidDriver(driver)) {
    mxconfig.driver = static_cast<HUB75_I2S_CFG::shift_driver>(driver);
  } else {
    Serial.printf("[ERROR] Invalid driver from config:%d\n", driver);
  }
  if (isValidI2SSpeed(i2cSpeed)) {
    mxconfig.i2sspeed = static_cast<HUB75_I2S_CFG::clk_speed>(i2cSpeed);
  } else {
    Serial.printf("[ERROR] Invalid I2S speed from config:%lu\n", static_cast<unsigned long>(i2cSpeed));
  }

  // Display Setup
  dma_display = new MatrixPanel_I2S_DMA(mxconfig);
  dma_display->begin();
  dma_display->setBrightness8(displayBright);
  dma_display->clearScreen();
  dma_display->setRotation(displayRotation);
}

void refreshAutoBrightness()
{
  ClockwiseParams* params = ClockwiseParams::getInstance();
#ifdef CW_S3_PROTOTYPE
  // LDR GPIO35 conflicts with WROOM-2 octal memory; disable until mapped.
  autoBrightEnabled = false;
#else
  autoBrightEnabled = params->autoBrightMax > params->autoBrightMin;
#endif
  currentBrightSlot = 255; // Force the next sensor sample to apply its result.
  autoBrightMillis = millis() - 3001U;
#ifndef CW_S3_PROTOTYPE
  pinMode(params->ldrPin, INPUT);
#endif
  if (!autoBrightEnabled)
    applyDisplayBrightness(params->displayBright);
}

void automaticBrightControl()
{
  if (autoBrightEnabled) {
    if (millis() - autoBrightMillis > 3000)
    {
      int16_t currentValue = analogRead(ClockwiseParams::getInstance()->ldrPin);

      uint16_t ldrMin = ClockwiseParams::getInstance()->autoBrightMin;
      uint16_t ldrMax = ClockwiseParams::getInstance()->autoBrightMax;

      // Defend against invalid settings left by older firmware or the web UI.
      if (ldrMax == 0 || ldrMax <= ldrMin)
      {
        refreshAutoBrightness();
        return;
      }

      const uint8_t minBright = (currentValue < ldrMin ? MIN_BRIGHT_DISPLAY_OFF : MIN_BRIGHT_DISPLAY_ON);
      uint8_t maxBright = ClockwiseParams::getInstance()->displayBright;

      uint8_t slots = 10; //10 slots
      const int16_t boundedValue = currentValue < ldrMin ? ldrMin : (currentValue > ldrMax ? ldrMax : currentValue);
      uint8_t mapLDR = map(boundedValue, ldrMin, ldrMax, 1, slots);
      uint8_t mapBright = map(mapLDR, 1, slots, minBright, maxBright);

      // Serial.printf("LDR: %d, mapLDR: %d, Bright: %d\n", currentValue, mapLDR, mapBright);
      if(abs(currentBrightSlot - mapLDR ) >= 2 || mapBright == 0){
           dma_display->setBrightness8(mapBright);
           currentBrightSlot=mapLDR;
          //  Serial.printf("setBrightness: %d , Update currentBrightSlot to %d\n", mapBright, currentBrightSlot);
      }
      autoBrightMillis = millis();
    }
  }
}

void setupArduinoOta()
{
  ArduinoOTA.setHostname("clockwise");
  ArduinoOTA.onStart([]() {
    String type = (ArduinoOTA.getCommand() == U_FLASH) ? "sketch" : "filesystem";
    Serial.printf("[OTA] Start updating %s\n", type.c_str());
  });
  ArduinoOTA.onEnd([]() { Serial.println("[OTA] Done, rebooting"); });
  ArduinoOTA.onProgress([](unsigned int progress, unsigned int total) {
    Serial.printf("[OTA] Progress: %u%%\r", (progress * 100) / total);
  });
  ArduinoOTA.onError([](ota_error_t error) {
    Serial.printf("[OTA] Error %u\n", error);
  });
  ArduinoOTA.begin();
}

void setup()
{
#ifdef CW_FACTORY_WAKE
  // Keep ordinary larger allocations in PSRAM and leave internal RAM for radio and DMA tasks.
  heap_caps_malloc_extmem_enable(512);
#endif
  Serial.begin(115200);
#ifdef CW_WIFI_DIAGNOSTICS
  Serial.printf("[WiFi diag] reset reason=%d\n", esp_reset_reason());
  WiFi.onEvent(logWiFiEvent);
#endif
#ifndef CW_S3_PROTOTYPE
  pinMode(ESP32_LED_BUILTIN, OUTPUT);
  StatusController::getInstance()->blink_led(5, 100);
#endif

  ClockwiseParams::getInstance()->load();

#ifndef CW_S3_PROTOTYPE
  pinMode(ClockwiseParams::getInstance()->ldrPin, INPUT);
#endif

  uint8_t driver = ClockwiseParams::getInstance()->driver;
  uint32_t i2cSpeed = ClockwiseParams::getInstance()->i2cSpeed;
  uint8_t E_pin = ClockwiseParams::getInstance()->E_pin;
  
  displaySetup(ClockwiseParams::getInstance()->swapBlueGreen, ClockwiseParams::getInstance()->swapBlueRed, ClockwiseParams::getInstance()->displayBright, ClockwiseParams::getInstance()->displayRotation, driver, i2cSpeed, E_pin);
#ifdef CW_CLOUD_VOICE
  static CWVoiceFace display(*dma_display);
  voiceFace = &display;
  clockface = new Clockface(voiceFace);
#else
  clockface = new Clockface(dma_display);
#endif

  CWAlarm::Output alarmOutput = nullptr;
#ifdef CW_S3_PROTOTYPE
  pinMode(0, INPUT_PULLUP); // Waveshare BOOT
  if (WaveShareAlarmAudio::begin())
    alarmOutput = [](bool on) {
#ifdef CW_CLOUD_VOICE
      if (on)
        CWCloudVoice::interruptForLocalAlarm();
#endif
      WaveShareAlarmAudio::setPlaying(on);
    };
  else
    Serial.println("[Alarm] Speaker initialization failed");
#endif
  CWAlarm::instance().begin(alarmOutput);
  alarmWebClock = &cwDateTime;
#ifdef CW_S3_PROTOTYPE
#ifdef CW_CLOUD_VOICE
  CWCloudVoice::applyBrightness = applyDisplayBrightness;
#if defined(CW_CANVAS_THEME_RELOAD) && !defined(CW_FACTORY_WAKE)
  CWCloudVoice::applyTheme = [](const char* theme) {
    if (!clockface->reloadTheme(theme))
      return false;
    themeEffects.invalidate();
    return true;
  };
#endif
#ifndef CW_FACTORY_WAKE
  CWCloudVoice::begin();
#endif
#else
  CWVoice::begin();
#endif
#endif

  // MCP server runtime hooks: local time and immediate brightness apply.
  mcpSetTimeProvider([]() -> String { return cwDateTime.getFormattedTime(); });
  mcpSetBrightnessHandler(applyDisplayBrightness);
#ifdef CW_FACTORY_WAKE
  auto* web = ClockwiseWebServer::getInstance();
  web->applyDisplayLevel = applyDisplayBrightness;
  web->voiceConnected = []() { return CWCloudVoice::connected.load(); };
#endif

  mcpSetAutoBrightnessHandler(refreshAutoBrightness);
  refreshAutoBrightness();

  StatusController::getInstance()->clockwiseLogo();
  delay(1000);

  StatusController::getInstance()->wifiConnecting();
  wifi.begin(); // non-blocking; provisioning continues in loop()
}

// Runs once, as soon as Wi-Fi is up (stored credentials, Improv or AP portal).
void onNetworkReady()
{
  // Keep the radio awake now that Wi-Fi is initialized: modem sleep buffers
  // AP-side TCP handshakes (SYN) for whole beacon intervals, which stalls
  // the embedded web server. Must run after Wi-Fi init, otherwise
  // esp_wifi_set_ps() fails with ESP_ERR_WIFI_NOT_INIT and the call is lost.
#ifdef CW_WIFI_DIAGNOSTICS
  const bool sleepSet = WiFi.setSleep(false);
  wifi_ps_type_t powerSave = WIFI_PS_NONE;
  const esp_err_t result = esp_wifi_get_ps(&powerSave);
  Serial.printf("[WiFi diag] %lu ms disable sleep=%d read power save=%s mode=%d\n", millis(),
      sleepSet, esp_err_to_name(result), result == ESP_OK ? static_cast<int>(powerSave) : -1);
#else
  WiFi.setSleep(false);
#endif

  StatusController::getInstance()->ntpConnecting();
  cwDateTime.begin(ClockwiseParams::getInstance()->timeZone.c_str(), 
      ClockwiseParams::getInstance()->use24hFormat, 
      ClockwiseParams::getInstance()->ntpServer.c_str(),
      ClockwiseParams::getInstance()->manualPosix.c_str());
  clockface->setup(&cwDateTime);
#if defined(CW_FACTORY_WAKE) && defined(CW_CANVAS_THEME_RELOAD)
  CWThemeSwitch::instance().request(ClockwiseParams::getInstance()->canvasFile.c_str());
#endif

  setupArduinoOta();
#ifdef CW_FACTORY_WAKE
  // Reserve the radio's internal DMA buffers before creating the speech frontend.
  CWCloudVoice::begin();
#endif
}

void loop()
{
#ifdef CW_WIFI_DIAGNOSTICS
  reportWiFiStatus();
#endif
  cwDateTime.update();

  static uint8_t weekday = 0;
  static uint16_t minute = 0;
  static uint32_t date = 0;
  static uint32_t lastSample = 0;
  const uint32_t now = millis();
  if (now - lastSample >= 250)
  {
    lastSample = now;
    date = cwDateTime.getAlarmTime(weekday, minute);
#ifdef CW_S3_PROTOTYPE
    auto* params = ClockwiseParams::getInstance();
    const bool active = date && params->night.active(minute);
    if (active != params->nightActive)
    {
      params->nightActive = active;
      applyDisplayBrightness(params->displayBright);
    }
#endif
  }
  auto& alarms = CWAlarm::instance();
  alarms.tick(now, date, weekday, minute);
#ifdef CW_S3_PROTOTYPE
  static AlarmButton boot;
  static uint32_t snoozeNotice = 0;
  static bool showSnooze = false;
  const auto action = boot.update(now, digitalRead(0) == LOW, alarms.isRinging(),
#ifdef CW_CLOUD_VOICE
      CWCloudVoice::musicPlaying
#else
      false
#endif
  );
  if (action == AlarmButton::Action::StopAlarm)
    alarms.stop();
  if (action == AlarmButton::Action::Snooze)
  {
    alarms.snooze(now);
    snoozeNotice = now;
    showSnooze = true;
  }
#ifdef CW_CLOUD_VOICE
  CWCloudVoice::update(cwDateTime, now, action == AlarmButton::Action::StopMusic);
#else
  CWVoice::update(now);
#endif
  WaveShareAlarmAudio::update();
#endif
#if defined(CW_FACTORY_WAKE) && defined(CW_CANVAS_THEME_RELOAD)
  if (CWThemeSwitch::instance().update(*clockface, date && !showSnooze && !alarms.isRinging()))
  {
    themeEffects.invalidate();
    voiceFace->restoreClock();
    themePreviewStarted = now;
    showingThemePreview = true;
  }
#endif

  if (wifi.update()) // also services Improv Serial on every pass
  {
    onNetworkReady();
  }
#ifdef CW_S3_PROTOTYPE
  if (wifi.networkReconnected)
  {
    wifi.networkReconnected = false;
    ArduinoOTA.end();
    wifi.rebindLocalServices();
    setupArduinoOta();
#ifdef CW_CLOUD_VOICE
    CWCloudVoice::reopenSession("Wi-Fi got its address back");
#endif
  }
#endif

  if (wifi.isConnected())
  {
#ifdef CW_CLOUD_VOICE
    CWCloudVoice::connect();
#endif
    ClockwiseWebServer::getInstance()->handleHttpRequest();
    ArduinoOTA.handle();
#ifndef CW_S3_PROTOTYPE
    ezt::events();
#endif
  }

  if (wifi.connectionSucessfulOnce)
  {
#ifdef CW_S3_PROTOTYPE
    const bool snoozeMessage = showSnooze && now - snoozeNotice < 1600;
    static uint8_t displayedNotice = 0;
    const uint8_t notice = snoozeMessage ? 2 : (!date ? 1 : 0);
    if (notice != displayedNotice)
    {
      displayedNotice = notice;
      dma_display->clearScreen();
      if (notice)
      {
        dma_display->setTextColor(0xFD20);
        dma_display->setCursor(notice == 1 ? 8 : 2, 28);
        dma_display->print(notice == 1 ? "--:--" : "Zz 10 min");
      }
#ifdef CW_CLOUD_VOICE
      else
        voiceFace->restoreClock();
#endif
    }
    if (showSnooze && !snoozeMessage)
      showSnooze = false;
    if (!notice)
#endif
    {
      clockface->update();
#ifdef CW_CLOUD_VOICE
      if (showingThemePreview && now - themePreviewStarted >= 900)
        showingThemePreview = false;
      const auto mode = showingThemePreview ? CWVoiceFace::Mode::Clock : voiceFaceMode();
      const bool themedMusic = themeEffects.update(*voiceFace, cwDateTime,
          ClockwiseParams::getInstance()->canvasFile, now, mode == CWVoiceFace::Mode::Music,
          CWCloudVoice::musicLevels);
      voiceFace->update(themedMusic ? CWVoiceFace::Mode::Clock : mode, now,
          CWCloudVoice::mouthLevel(now), CWCloudVoice::musicLevels);
#endif
    }
  }

  automaticBrightControl();
#ifdef CW_FACTORY_WAKE
  delay(1);
#endif
}
