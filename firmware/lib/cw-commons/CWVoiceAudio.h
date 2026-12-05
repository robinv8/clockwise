#pragma once

#ifdef CW_S3_PROTOTYPE
#include <WiFi.h>
#include <esp_heap_caps.h>
#include "CWAlarmAudio.h"

namespace CWVoice
{
constexpr unsigned recordRate = 16000;
constexpr unsigned replyRate = 24000;
constexpr size_t captureBytes = recordRate * 2 * 5;
constexpr size_t bufferBytes = replyRate * 2 * 8;
constexpr uint8_t bootPin = 0;
enum class State { Idle, Armed, Recording, Ready, Upload, Speaking, Drain };

State state = State::Idle;
String token;
uint8_t* audio = nullptr;
size_t used = 0;
size_t framesSent = 0;
bool replyComplete = false;
uint32_t since = 0;
bool previousBoot = false;
int32_t sum = 0;
unsigned accumulated = 0;

void begin()
{
  if (!WaveShareAlarmAudio::microphoneReady)
    return;
  audio = static_cast<uint8_t*>(heap_caps_malloc(bufferBytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
  pinMode(bootPin, INPUT_PULLUP);
  previousBoot = digitalRead(bootPin) == LOW;
}

void reset(bool keepToken = false)
{
  if ((state == State::Speaking || state == State::Drain) && !WaveShareAlarmAudio::playing)
    digitalWrite(WaveShareAlarmAudio::amplifier, LOW);
  state = State::Idle;
  if (!keepToken)
    token = "";
  used = 0;
  replyComplete = false;
}

void update(uint32_t now)
{
  if (!audio)
    return;
  const bool pressed = digitalRead(bootPin) == LOW;
  const bool startRecording = pressed && !previousBoot && state == State::Armed;
  previousBoot = pressed;

  // The existing hardware alarm always takes priority over recording and speech.
  if (WaveShareAlarmAudio::playing || (state != State::Idle && now - since >= (state == State::Armed ? 90000U : 180000U)))
    reset();

  if (state == State::Armed || state == State::Recording)
  {
    int16_t frames[256][2];
    for (unsigned block = 0; block < 8; ++block)
    {
      size_t got = 0;
      i2s_read(WaveShareAlarmAudio::port, frames, sizeof(frames), &got, 0);
      if (!got)
        break;
      if (state != State::Recording)
        continue;
      for (size_t i = 0; i < got / sizeof(frames[0]); ++i)
      {
        if (used >= captureBytes)
          break;
        sum += (static_cast<int32_t>(frames[i][0]) + frames[i][1]) / 2;
        if (++accumulated == 3)
        {
          reinterpret_cast<int16_t*>(audio)[used / 2] = static_cast<int16_t>(sum / 3);
          used += 2;
          sum = 0;
          accumulated = 0;
        }
      }
    }
    if (startRecording && state == State::Armed)
    {
      used = 0;
      sum = 0;
      accumulated = 0;
      since = now;
      state = State::Recording;
    }
    if (state == State::Recording && (used == captureBytes || now - since >= 5100))
    {
      since = now;
      state = State::Ready;
    }
  }
  else if (state == State::Speaking)
  {
    const size_t total = used; // 24 kHz mono to 48 kHz stereo.
    if (framesSent < total)
    {
      int16_t frames[256][2];
      const size_t count = min(static_cast<size_t>(256), total - framesSent);
      for (size_t i = 0; i < count; ++i)
      {
        const int16_t value = reinterpret_cast<const int16_t*>(audio)[(framesSent + i) / 2] / 3;
        frames[i][0] = frames[i][1] = value;
      }
      size_t wrote = 0;
      i2s_write(WaveShareAlarmAudio::port, frames, count * sizeof(frames[0]), &wrote, 0);
      framesSent += wrote / sizeof(frames[0]);
    }
    if (replyComplete && framesSent >= total)
    {
      since = now;
      state = State::Drain;
    }
  }
  else if (state == State::Drain && now - since >= 45)
  {
    reset(true);
  }
}

void response(WiFiClient& client, const char* status, const void* data, size_t length, bool keepAlive)
{
  client.setNoDelay(true);
  client.printf("HTTP/1.1 %s\r\nContent-Type: application/octet-stream\r\n"
      "Content-Length: %u\r\nCache-Control: no-store\r\nConnection: %s\r\n\r\n",
      status, static_cast<unsigned>(length), keepAlive ? "keep-alive" : "close");
  if (length)
    client.write(static_cast<const uint8_t*>(data), length);
}

void handle(WiFiClient& client, const String& method, const String& path, const String& value,
    const String& headers, const char* body, size_t length, bool keepAlive)
{
  const char* header = "\r\nx-clockwise-voice: ";
  const int start = headers.indexOf(header);
  String id;
  if (start >= 0)
  {
    const int first = start + strlen(header);
    const int end = headers.indexOf("\r\n", first);
    if (end == first + 32)
      id = headers.substring(first, end);
  }
  const char* result = "409 Conflict";
  if (!audio)
    result = "503 Service Unavailable";
  else if (id.length() != 32)
    result = "403 Forbidden";
  else if (method == "POST" && path == "/api/voice/arm" && state == State::Idle &&
           !WaveShareAlarmAudio::playing)
  {
    state = State::Armed;
    since = millis();
    token = id;
    result = "204 No Content";
  }
  else if (id != token)
    result = "403 Forbidden";
  else if (method == "GET" && path == "/api/voice/state")
  {
    const char* phase = state == State::Idle ? "idle" : state == State::Armed ? "armed"
        : state == State::Recording ? "recording" : state == State::Ready ? "ready" : "busy";
    response(client, "200 OK", phase, strlen(phase), keepAlive);
    return;
  }
  else if (method == "GET" && ((path == "/api/voice/audio" && state == State::Ready)
           || (path == "/api/voice/capture" && (state == State::Recording || state == State::Ready))))
  {
    size_t offset = 0;
    for (unsigned i = 0; i < value.length(); ++i)
    {
      if (value[i] < '0' || value[i] > '9' || offset > bufferBytes)
      {
        response(client, "400 Bad Request", nullptr, 0, keepAlive);
        return;
      }
      offset = offset * 10 + (value[i] - '0');
    }
    if (offset > used || offset % 2)
    {
      response(client, "400 Bad Request", nullptr, 0, keepAlive);
      return;
    }
    const size_t count = min(static_cast<size_t>(4096), used - offset);
    if (!count && state == State::Recording)
    {
      response(client, "204 No Content", nullptr, 0, keepAlive);
      return;
    }
    response(client, "200 OK", audio + (count ? offset : 0), count, keepAlive);
    return;
  }
  else if (method == "POST" && path == "/api/voice/stop" &&
           (state == State::Recording || state == State::Ready))
  {
    since = millis();
    state = State::Ready;
    result = "204 No Content";
  }
  else if (method == "POST" && path == "/api/voice/reply" &&
           (state == State::Ready || state == State::Upload ||
            (state == State::Speaking && !replyComplete)))
  {
    const size_t offset = state == State::Ready ? 0 : used;
    if (length && length % 2 == 0 && length <= bufferBytes - offset)
    {
      memcpy(audio + offset, body, length);
      used = offset + length;
      if (state != State::Speaking)
        state = State::Upload;
      result = "204 No Content";
    }
  }
  else if (method == "POST" && (path == "/api/voice/play" || path == "/api/voice/play-stream") &&
           state == State::Upload)
  {
    framesSent = 0;
    since = millis();
    replyComplete = path == "/api/voice/play";
    state = State::Speaking;
    digitalWrite(WaveShareAlarmAudio::amplifier, HIGH);
    result = "204 No Content";
  }
  else if (method == "POST" && path == "/api/voice/finish" && state == State::Speaking)
  {
    replyComplete = true;
    result = "204 No Content";
  }
  else if (method == "POST" && path == "/api/voice/cancel" &&
           state != State::Drain && (state != State::Speaking || !replyComplete))
  {
    reset();
    result = "204 No Content";
  }
  response(client, result, nullptr, 0, keepAlive);
}
}
#endif
