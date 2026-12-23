#pragma once

#include <WiFi.h>
#include <CWPreferences.h>
#include "StatusController.h"
#include "SettingsWebPage.h"
#include "CWMcp.h"
#include "HttpRequestReader.h"
#include "CWAlarmWeb.h"
#ifdef CW_FACTORY_WAKE
#include "CWFactoryAudio.h"
#include "CWThemeSwitch.h"
#include "CWMiniTimePage.h"
#endif
#if defined(CW_S3_PROTOTYPE) && !defined(CW_CLOUD_VOICE)
#include "CWVoiceAudio.h"
#endif

#ifndef CLOCKFACE_NAME
  #define CLOCKFACE_NAME "UNKNOWN"
#endif

WiFiServer server(80);

struct ClockwiseWebServer
{
  HttpRequestSession<WiFiClient> session;
  const char* HEADER_TEMPLATE_D = "X-%s: %d\r\n";
  const char* HEADER_TEMPLATE_S = "X-%s: %s\r\n";
#ifdef CW_FACTORY_WAKE
  void (*applyDisplayLevel)(uint8_t) = nullptr;
  bool (*voiceConnected)() = nullptr;
#endif

#ifndef MCP_MAX_BODY
  #define MCP_MAX_BODY 2048
#endif
 
  static ClockwiseWebServer *getInstance()
  {
    static ClockwiseWebServer base;
    return &base;
  }

  void startWebServer()
  {
    server.begin();
    StatusController::getInstance()->blink_led(100, 3);
  }

  void stopWebServer()
  {
    session.close();
    server.stop();
  }

  void handleHttpRequest()
  {
    const uint32_t now = millis();
    if (session.restartReady(now))
    {
      session.close();
      StatusController::getInstance()->forceRestart();
      return;
    }
    if (session.restarting())
      return;

    if (!session.active())
    {
      WiFiClient client = server.available();
      if (!client)
        return;
      session.accept(client, now);
    }

    session.poll(now, [this](WiFiClient& client, const HttpRequestReader& request) {
      // Keep binary PCM in std::string; only decode the request headers as text.
      String httpBuffer(request.request().substr(0, request.headerEnd()).c_str());
      const int method_pos = httpBuffer.indexOf(' ');
      const int path_pos = httpBuffer.indexOf(' ', method_pos + 1);
      if (method_pos <= 0 || path_pos <= method_pos)
      {
        client.print("HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n");
        return false;
      }
      String method = httpBuffer.substring(0, method_pos);
      String path = httpBuffer.substring(method_pos + 1, path_pos);
      String key = "";
      String value = "";
      if (path.indexOf('?') > 0)
      {
        key = path.substring(path.indexOf('?') + 1, path.indexOf('='));
        value = path.substring(path.indexOf('=') + 1);
        path = path.substring(0, path.indexOf('?'));
      }
      String headers = httpBuffer;
      headers.toLowerCase();
      const bool persistent = headers.indexOf("\r\nconnection: keep-alive\r\n") >= 0;
#if defined(CW_S3_PROTOTYPE) && !defined(CW_CLOUD_VOICE)
      if (path.startsWith("/api/voice/"))
      {
        CWVoice::handle(client, method, path, value, headers,
            request.request().data() + request.headerEnd(), request.contentLength(), persistent);
        return persistent;
      }
#endif
      String body(request.request().c_str() + request.headerEnd());
      const bool keepAlive = method == "POST" && path == "/mcp" && persistent;
#ifdef CW_FACTORY_WAKE
      if (path == "/api/mini-time" || path == "/api/theme")
      {
        if (method == "POST" && (request.request().find('\0') != std::string::npos ||
            headers.indexOf("\r\nx-clockwise-control: 1\r\n") < 0))
          alarmHttpStatus(client, "403 Forbidden", false);
        else if (path == "/api/mini-time")
          miniTimeRequest(client, method, body);
        else
          themeRequest(client, method, key, value, body);
        return false;
      }
#endif
      if (method == "GET" && path == "/api/alarms")
      {
        alarmHttpGet(client, persistent);
        return persistent;
      }
      if (method == "POST" && path == "/api/alarms")
      {
        // Same-origin UI. Cross-origin forms cannot supply the custom header.
        if (request.request().find('\0') != std::string::npos ||
            headers.indexOf("\r\nx-clockwise-alarm: 1\r\n") < 0)
          alarmHttpStatus(client, "403 Forbidden", persistent);
        else
          alarmHttpSave(client, body, persistent);
        return persistent;
      }
      processRequest(client, method, path, key, value, body, keepAlive);
      // Both MCP and the settings page schedule restart after the response.
      if (mcpTakeRestartRequest())
        session.requestRestart(millis());
      return keepAlive;
    });
  }

  void processRequest(WiFiClient client, String method, String path, String key, String value, String body, bool keepAlive)
  {
#ifdef CW_FACTORY_WAKE
    if (method == "GET" && (path == "/" || path == "/themes"))
    {
      client.print("HTTP/1.0 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n\r\n");
      client.print(MINI_TIME_PAGE);
      return;
    }
#endif
    if (method == "GET" && (path == "/" || path == "/advanced")) {
      client.println("HTTP/1.0 200 OK");
      client.println("Content-Type: text/html");
      client.println();
      client.println(SETTINGS_PAGE);
    } else if (method == "GET" && path == "/alarms") {
      client.print("HTTP/1.0 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n\r\n");
      client.print(ALARM_PAGE);
    } else if (method == "GET" && path == "/get") {
      getCurrentSettings(client);
    } else if (method == "GET" && path == "/read") {
      if (key == "pin") {
        readPin(client, key, value.toInt());
      }
    } else if (method == "POST" && path == "/mcp") {
      mcpHandleHttpRequest(client, body, keepAlive);
    } else if (method == "GET" && path == "/mcp") {
      // No server-initiated messages: the SSE stream is intentionally absent.
      client.println("HTTP/1.1 405 Method Not Allowed");
      client.println("Allow: POST");
      client.println();
    } else if (method == "POST" && path == "/restart") {
      client.print("HTTP/1.0 204 No Content\r\n\r\n");
      session.requestRestart(millis());
    } else if (method == "POST" && path == "/set") {
#ifdef CW_FACTORY_WAKE
      auto* params = ClockwiseParams::getInstance();
      if (key == params->PREF_SPEAKER_VOLUME)
      {
        if (!value.length() || value.length() > 3 || strspn(value.c_str(), "0123456789") != value.length() || value.toInt() > 100)
          client.print("HTTP/1.0 400 Bad Request\r\n\r\n");
        else if (!WaveShareAlarmAudio::saveVoiceVolume(value.toInt()))
          client.print("HTTP/1.0 500 Internal Server Error\r\n\r\n");
        else
          client.print("HTTP/1.0 204 No Content\r\n\r\n");
        return;
      }
#endif
      ClockwiseParams::getInstance()->load();
      //a baby seal has died due this ifs
      if (key == ClockwiseParams::getInstance()->PREF_DISPLAY_BRIGHT) {
        ClockwiseParams::getInstance()->displayBright = value.toInt();
      } else if (key == ClockwiseParams::getInstance()->PREF_WIFI_SSID) {
        ClockwiseParams::getInstance()->wifiSsid = value;
      } else if (key == ClockwiseParams::getInstance()->PREF_WIFI_PASSWORD) {
        ClockwiseParams::getInstance()->wifiPwd = value;
      } else if (key == "autoBright") {   //autoBright=0010,0800
        ClockwiseParams::getInstance()->autoBrightMin = value.substring(0,4).toInt();
        ClockwiseParams::getInstance()->autoBrightMax = value.substring(5,9).toInt();
      } else if (key == ClockwiseParams::getInstance()->PREF_SWAP_BLUE_GREEN) {
        ClockwiseParams::getInstance()->swapBlueGreen = (value == "1");
      } else if (key == ClockwiseParams::getInstance()->PREF_SWAP_BLUE_RED) {
        ClockwiseParams::getInstance()->swapBlueRed = (value == "1");
      } else if (key == ClockwiseParams::getInstance()->PREF_USE_24H_FORMAT) {
        ClockwiseParams::getInstance()->use24hFormat = (value == "1");
      } else if (key == ClockwiseParams::getInstance()->PREF_LDR_PIN) {
        ClockwiseParams::getInstance()->ldrPin = value.toInt();
      } else if (key == ClockwiseParams::getInstance()->PREF_TIME_ZONE) {
        ClockwiseParams::getInstance()->timeZone = value;
      } else if (key == ClockwiseParams::getInstance()->PREF_NTP_SERVER) {
        ClockwiseParams::getInstance()->ntpServer = value;
      } else if (key == ClockwiseParams::getInstance()->PREF_CANVAS_FILE) {
        ClockwiseParams::getInstance()->canvasFile = value;
      } else if (key == ClockwiseParams::getInstance()->PREF_CANVAS_SERVER) {
        ClockwiseParams::getInstance()->canvasServer = value;
      } else if (key == ClockwiseParams::getInstance()->PREF_MANUAL_POSIX) {
        ClockwiseParams::getInstance()->manualPosix = value;
      } else if (key == ClockwiseParams::getInstance()->PREF_DISPLAY_ROTATION) {
        ClockwiseParams::getInstance()->displayRotation = value.toInt();
      } else if (key == ClockwiseParams::getInstance()->PREF_DRIVER) {
        ClockwiseParams::getInstance()->driver = value.toInt();
      }  else if (key == ClockwiseParams::getInstance()->PREF_I2CSPEED) {
        ClockwiseParams::getInstance()->i2cSpeed = value.toInt();
      }  else if (key == ClockwiseParams::getInstance()->PREF_E_PIN) {
        ClockwiseParams::getInstance()->E_pin = value.toInt();
      }
      ClockwiseParams::getInstance()->save();
      client.println("HTTP/1.0 204 No Content");
    }
  }

#ifdef CW_FACTORY_WAKE
  void miniTimeState(WiFiClient& client)
  {
    const auto* params = ClockwiseParams::getInstance();
    StaticJsonDocument<768> doc;
#ifdef CW_CANVAS_THEME_RELOAD
    doc["theme"] = CWThemeSwitch::instance().current();
    doc["themeName"] = CWThemeSwitch::instance().currentLabel();
    doc["previousTheme"] = CWThemeSwitch::instance().last();
#else
    doc["theme"] = params->canvasFile;
#endif
    doc["brightness"] = (params->displayBright * 100 + 127) / 255;
    doc["volume"] = params->speakerVolume;
    doc["voice"] = voiceConnected && voiceConnected();
    doc["themeManager"] = params->themeManager;
    auto night = doc.createNestedObject("night");
    night["enabled"] = params->night.enabled;
    night["start"] = params->night.start;
    night["end"] = params->night.end;
    night["brightness"] = (params->night.brightness * 100 + 127) / 255;
    night["active"] = params->nightActive;
    uint8_t weekday = 0;
    uint16_t minute = 0;
    const uint32_t date = alarmWebClock ? alarmWebClock->getAlarmTime(weekday, minute) : 0;
    doc["timeValid"] = date != 0;
    uint32_t nextDate = 0;
    uint16_t nextMinute = 0;
    for (uint8_t slot = 0; slot < CWAlarm::count; ++slot)
    {
      const auto& alarm = CWAlarm::instance().get(slot);
      const uint32_t day = alarm.nextDate(date, weekday, minute);
      if (day && (!nextDate || day < nextDate || (day == nextDate && alarm.minute < nextMinute)))
      {
        nextDate = day;
        nextMinute = alarm.minute;
      }
    }
    const auto remaining = CWAlarm::instance().snoozeRemaining(millis());
    if (date && remaining)
    {
      const uint32_t snoozeMinute = (alarmWebClock->getLocalSeconds() + (remaining + 999) / 1000) / 60;
      const uint32_t snoozeDate = snoozeMinute >= 1440 ? alarmNextDate(date) : date;
      if (!nextDate || snoozeDate < nextDate || (snoozeDate == nextDate && snoozeMinute % 1440 <= nextMinute))
      {
        nextDate = snoozeDate;
        nextMinute = snoozeMinute % 1440;
        doc["nextIsSnooze"] = true;
      }
    }
    doc["nextDate"] = nextDate;
    doc["nextMinute"] = nextMinute;
    clockwiseHttpJson(client, "200 OK", doc, false);
  }

  void miniTimeRequest(WiFiClient& client, const String& method, const String& body)
  {
    if (method == "GET")
    {
      miniTimeState(client);
      return;
    }
    StaticJsonDocument<420> doc;
    if (method != "POST" || deserializeJson(doc, body) || doc.size() != 1)
    {
      alarmHttpStatus(client, "400 Bad Request", false);
      return;
    }
    auto* params = ClockwiseParams::getInstance();
    bool valid = true;
    bool saved = false;
    if (doc["brightness"].is<uint8_t>() && doc["brightness"].as<uint8_t>() <= 100)
    {
      const uint8_t level = (doc["brightness"].as<uint8_t>() * 255 + 50) / 100;
      saved = params->saveDisplayBrightness(level);
    }
    else if (doc["volume"].is<uint8_t>() && doc["volume"].as<uint8_t>() <= 100)
      saved = WaveShareAlarmAudio::saveVoiceVolume(doc["volume"].as<uint8_t>());
    else if (doc["night"].is<JsonObject>())
    {
      const auto night = doc["night"];
      CWNightSchedule schedule;
      schedule.enabled = night["enabled"] | false;
      schedule.start = night["start"] | uint16_t(1440);
      schedule.end = night["end"] | uint16_t(1440);
      const uint8_t percent = night["brightness"] | uint8_t(0);
      schedule.brightness = (percent * 255 + 50) / 100;
      valid = percent <= 100 && night["enabled"].is<bool>() && schedule.valid();
      if (valid && (saved = params->saveNight(schedule)))
      {
        uint8_t weekday = 0;
        uint16_t minute = 0;
        params->nightActive = alarmWebClock && alarmWebClock->getAlarmTime(weekday, minute) && schedule.active(minute);
      }
    }
    else if (doc["themeManager"].is<const char*>())
    {
      const String url = doc["themeManager"].as<const char*>();
      valid = url.length() <= 180 && (url.isEmpty() || ((url.startsWith("http://") || url.startsWith("https://")) &&
          strpbrk(url.c_str(), "\\<> \"\r\n\t") == nullptr));
      if (valid)
        saved = params->saveThemeManager(url.c_str());
    }
    else
      valid = false;
    if (!valid || !saved)
      alarmHttpStatus(client, valid ? "500 Internal Server Error" : "400 Bad Request", false);
    else
    {
      if (applyDisplayLevel && (doc.containsKey("brightness") || doc.containsKey("night")))
        applyDisplayLevel(params->displayBright);
      miniTimeState(client);
    }
  }

  void themeRequest(WiFiClient& client, const String& method, const String& key, const String& value, const String& body)
  {
#ifdef CW_CANVAS_THEME_RELOAD
    auto& themes = CWThemeSwitch::instance();
    StaticJsonDocument<160> response;
    if (method == "GET" && key == "id" && value.length() && value.length() <= 10 &&
        strspn(value.c_str(), "0123456789") == value.length())
    {
      const auto result = themes.result(strtoul(value.c_str(), nullptr, 10));
      response["state"] = result == CWThemeSwitch::Result::Loading ? "loading" :
          result == CWThemeSwitch::Result::Applied ? "applied" :
          result == CWThemeSwitch::Result::Failed ? "failed" : "unknown";
      response["theme"] = themes.current();
      clockwiseHttpJson(client, "200 OK", response, false);
      return;
    }
    if (method == "POST")
    {
      StaticJsonDocument<160> doc;
      if (!deserializeJson(doc, body) && doc.size() == 1 && CWThemeSwitch::validId(doc["theme"] | ""))
      {
        uint8_t weekday = 0;
        uint16_t minute = 0;
        if (!alarmWebClock || !alarmWebClock->getAlarmTime(weekday, minute))
        {
          alarmHttpStatus(client, "503 Service Unavailable", false);
          return;
        }
        const auto id = themes.request(doc["theme"].as<const char*>());
        if (id)
        {
          response["id"] = id;
          clockwiseHttpJson(client, "202 Accepted", response, false);
        }
        else
          alarmHttpStatus(client, "409 Conflict", false);
        return;
      }
    }
    alarmHttpStatus(client, "400 Bad Request", false);
#else
    alarmHttpStatus(client, "404 Not Found", false);
#endif
  }
#endif


  void readPin(WiFiClient client, String key, uint16_t pin) {
    ClockwiseParams::getInstance()->load();

    client.println("HTTP/1.0 204 No Content");
#ifdef CW_S3_PROTOTYPE
    client.printf(HEADER_TEMPLATE_D, key, -1); // Unsupported on this board.
#else
    client.printf(HEADER_TEMPLATE_D, key, analogRead(pin));
#endif
    
    client.println();
  }


  void getCurrentSettings(WiFiClient client) {
    ClockwiseParams::getInstance()->load();

    client.println("HTTP/1.0 204 No Content");

    client.printf(HEADER_TEMPLATE_D, ClockwiseParams::getInstance()->PREF_DISPLAY_BRIGHT, ClockwiseParams::getInstance()->displayBright);
#ifdef CW_FACTORY_WAKE
    client.printf(HEADER_TEMPLATE_D, ClockwiseParams::getInstance()->PREF_SPEAKER_VOLUME, ClockwiseParams::getInstance()->speakerVolume);
#endif
    client.printf(HEADER_TEMPLATE_D, ClockwiseParams::getInstance()->PREF_DISPLAY_ABC_MIN, ClockwiseParams::getInstance()->autoBrightMin);
    client.printf(HEADER_TEMPLATE_D, ClockwiseParams::getInstance()->PREF_DISPLAY_ABC_MAX, ClockwiseParams::getInstance()->autoBrightMax);
    client.printf(HEADER_TEMPLATE_D, ClockwiseParams::getInstance()->PREF_SWAP_BLUE_GREEN, ClockwiseParams::getInstance()->swapBlueGreen);
    client.printf(HEADER_TEMPLATE_D, ClockwiseParams::getInstance()->PREF_SWAP_BLUE_RED, ClockwiseParams::getInstance()->swapBlueRed);
    client.printf(HEADER_TEMPLATE_D, ClockwiseParams::getInstance()->PREF_USE_24H_FORMAT, ClockwiseParams::getInstance()->use24hFormat);
    client.printf(HEADER_TEMPLATE_D, ClockwiseParams::getInstance()->PREF_LDR_PIN, ClockwiseParams::getInstance()->ldrPin);    
    client.printf(HEADER_TEMPLATE_S, ClockwiseParams::getInstance()->PREF_TIME_ZONE, ClockwiseParams::getInstance()->timeZone.c_str());
    client.printf(HEADER_TEMPLATE_S, ClockwiseParams::getInstance()->PREF_WIFI_SSID, ClockwiseParams::getInstance()->wifiSsid.c_str());
    client.printf(HEADER_TEMPLATE_S, ClockwiseParams::getInstance()->PREF_NTP_SERVER, ClockwiseParams::getInstance()->ntpServer.c_str());
    client.printf(HEADER_TEMPLATE_S, ClockwiseParams::getInstance()->PREF_CANVAS_FILE, ClockwiseParams::getInstance()->canvasFile.c_str());
    client.printf(HEADER_TEMPLATE_S, ClockwiseParams::getInstance()->PREF_CANVAS_SERVER, ClockwiseParams::getInstance()->canvasServer.c_str());
    client.printf(HEADER_TEMPLATE_S, ClockwiseParams::getInstance()->PREF_MANUAL_POSIX, ClockwiseParams::getInstance()->manualPosix.c_str());
    client.printf(HEADER_TEMPLATE_D, ClockwiseParams::getInstance()->PREF_DISPLAY_ROTATION, ClockwiseParams::getInstance()->displayRotation);
    client.printf(HEADER_TEMPLATE_D, ClockwiseParams::getInstance()->PREF_DRIVER, ClockwiseParams::getInstance()->driver);
    client.printf(HEADER_TEMPLATE_D, ClockwiseParams::getInstance()->PREF_I2CSPEED, ClockwiseParams::getInstance()->i2cSpeed);
    client.printf(HEADER_TEMPLATE_D, ClockwiseParams::getInstance()->PREF_E_PIN, ClockwiseParams::getInstance()->E_pin);

    client.printf(HEADER_TEMPLATE_S, "CW_FW_VERSION", CW_FW_VERSION);
    client.printf(HEADER_TEMPLATE_S, "CW_FW_NAME", CW_FW_NAME);
    client.printf(HEADER_TEMPLATE_S, "CLOCKFACE_NAME", CLOCKFACE_NAME);
#ifdef CW_S3_PROTOTYPE
    client.printf(HEADER_TEMPLATE_D, "CW_WAVESHARE_S3", 1);
#endif
#if defined(CW_FACTORY_WAKE) && defined(CW_CANVAS_THEME_RELOAD)
    client.printf(HEADER_TEMPLATE_D, "CW_THEME_RUNTIME", 1);
#endif
    client.println();
  }
  
};
