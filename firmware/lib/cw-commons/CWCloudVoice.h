#pragma once

#ifdef CW_CLOUD_VOICE
#include <atomic>
#include <WiFi.h>
#include <esp_spiffs.h>
#include <esp_websocket_client.h>
#include <freertos/stream_buffer.h>
#include <sys/time.h>
#include <CWVoiceCloudConfig.h>
#include "CWAlarm.h"
#include "CWAlarmAudio.h"
#include "CWDateTime.h"

extern "C" {
#include <esp_afe_sr_models.h>
}

namespace CWCloudVoice
{
constexpr char modelPath[] = "/srmodel";
char wakeWordModel[] = "wn9_nihaoxiaozhi";
constexpr size_t audioPacket = 2048;
constexpr size_t controlPacket = 512;
constexpr size_t speakerBufferSize = 49152;
constexpr size_t microphoneBufferSize = 65536;
constexpr size_t rawMicrophoneBufferSize = 98304;
constexpr size_t creditInterval = 4096;
constexpr int32_t microphoneGain = 12;
constexpr int32_t wakeMaxGain = 24;
constexpr int32_t wakePeakLimit = 15000;  // Leave headroom for the audio front end's gain.
constexpr size_t microphoneChannels = 2;
constexpr size_t preRollFrames = 3200;

struct Message
{
  char text[controlPacket];
};

enum class Phase { Idle, Recording, Waiting, Playing, Draining };
Phase phase = Phase::Idle;
bool listening = false;
bool finished = false;
bool available = false;
uint32_t drainStarted = 0;
uint32_t lastActivity = 0;
size_t consumed = 0;
size_t outputSent = 0;
size_t outputFrames = 0;
int16_t output[256][2];

std::atomic<bool> connected{false};
std::atomic<bool> failed{false};
std::atomic<bool> sendFailed{false};
std::atomic<bool> uploading{false};
std::atomic<bool> capturing{false};
std::atomic<bool> captureOverrun{false};
std::atomic<int> wakeChannel{-1};
esp_websocket_client_handle_t socket = nullptr;
StreamBufferHandle_t rawMicrophone = nullptr;
StreamBufferHandle_t microphone = nullptr;
StreamBufferHandle_t speaker = nullptr;
QueueHandle_t incomingControl = nullptr;
QueueHandle_t outgoingControl = nullptr;
uint8_t receivedPacket[audioPacket];

esp_afe_sr_data_t* audioFrontEnd = nullptr;
int16_t* wakeSamples = nullptr;
size_t wakeCount = 0;
size_t wakeUsed = 0;
int16_t preRoll[preRollFrames][microphoneChannels];
size_t preRollNext = 0;
size_t preRollUsed = 0;
int32_t microphoneSum[microphoneChannels]{};
unsigned microphoneSamples = 0;
size_t captureChannel = 0;
uint32_t microphoneWindow = 0;
unsigned wakeFrames = 0;
unsigned wakePeak[microphoneChannels]{};
int32_t framePeak = 0;

void resetTurn()
{
  if ((phase == Phase::Playing || phase == Phase::Draining) && !WaveShareAlarmAudio::playing)
    digitalWrite(WaveShareAlarmAudio::amplifier, LOW);
  phase = Phase::Idle;
  uploading = false;
  xStreamBufferReset(microphone);
  xStreamBufferReset(speaker);
  wakeUsed = 0;
  framePeak = 0;
  preRollNext = preRollUsed = 0;
  wakeChannel = -1;
  microphoneSamples = 0;
  for (auto& sum : microphoneSum)
    sum = 0;
  outputSent = outputFrames = consumed = 0;
  finished = false;
}

void enqueue(JsonDocument& doc)
{
  Message message{};
  if (measureJson(doc) >= sizeof(message.text) ||
      serializeJson(doc, message.text, sizeof(message.text)) == 0 ||
      xQueueSend(outgoingControl, &message, 0) != pdTRUE)
    failed = true;
}

void signal(const char* kind)
{
  StaticJsonDocument<64> doc;
  doc["type"] = kind;
  enqueue(doc);
}

void pushCredit()
{
  if (consumed == 0)
    return;
  StaticJsonDocument<96> doc;
  doc["type"] = "credit";
  doc["bytes"] = consumed;
  enqueue(doc);
  consumed = 0;
}

void onWebSocket(void*, esp_event_base_t, int32_t event, void* eventData)
{
  if (event == WEBSOCKET_EVENT_CONNECTED)
  {
    connected = true;
    return;
  }
  if (event == WEBSOCKET_EVENT_DISCONNECTED || event == WEBSOCKET_EVENT_CLOSED)
  {
    connected = false;
    failed = true;
    return;
  }
  if (event != WEBSOCKET_EVENT_DATA)
    return;
  const auto* frame = static_cast<esp_websocket_event_data_t*>(eventData);
  if (frame->op_code != 1 && frame->op_code != 2)
    return;
  if (frame->payload_len <= 0 || frame->payload_len > static_cast<int>(sizeof(receivedPacket)) ||
      frame->payload_offset < 0 || frame->data_len < 0 ||
      frame->payload_offset + frame->data_len > frame->payload_len)
  {
    failed = true;
    return;
  }
  memcpy(receivedPacket + frame->payload_offset, frame->data_ptr, frame->data_len);
  if (frame->payload_offset + frame->data_len != frame->payload_len)
    return;
  const size_t length = frame->payload_len;
  if (frame->op_code == 1)
  {
    Message message{};
    if (length >= sizeof(message.text))
    {
      failed = true;
      return;
    }
    memcpy(message.text, receivedPacket, length);
    if (xQueueSend(incomingControl, &message, 0) != pdTRUE)
      failed = true;
  }
  else if (length % 2 || xStreamBufferSpacesAvailable(speaker) < length ||
           xStreamBufferSend(speaker, receivedPacket, length, 0) != length)
  {
    failed = true;
  }
}

void networkTask(void*)
{
  Message message{};
  char pcm[audioPacket];
  for (;;)
  {
    if (connected && xQueueReceive(outgoingControl, &message, 0) == pdTRUE)
    {
      const int length = strlen(message.text);
      if (esp_websocket_client_send_text(socket, message.text, length, pdMS_TO_TICKS(750)) != length)
        sendFailed = true;
    }
    else if (connected && uploading && xStreamBufferBytesAvailable(microphone) >= 1280)
    {
      const int length = xStreamBufferReceive(microphone, pcm, sizeof(pcm), 0);
      if (length && esp_websocket_client_send_bin(socket, pcm, length, pdMS_TO_TICKS(750)) != length)
        sendFailed = true;
    }
    else
    {
      vTaskDelay(pdMS_TO_TICKS(5));
    }
  }
}

StreamBufferHandle_t audioBuffer(size_t capacity, StaticStreamBuffer_t& control)
{
  auto* data = static_cast<uint8_t*>(heap_caps_malloc(capacity + 1, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
  return data ? xStreamBufferCreateStatic(capacity + 1, 1, data, &control) : nullptr;
}

void captureTask(void*)
{
  int16_t input[256][microphoneChannels];
  for (;;)
  {
    size_t got = 0;
    i2s_read(WaveShareAlarmAudio::port, input, sizeof(input), &got, pdMS_TO_TICKS(25));
    if (got == 0)
    {
      vTaskDelay(1);
      continue;
    }
    if (capturing && (xStreamBufferSpacesAvailable(rawMicrophone) < got ||
                      xStreamBufferSend(rawMicrophone, input, got, 0) != got))
      captureOverrun = true;
  }
}

void wakeTask(void*)
{
  for (;;)
  {
    const auto* result = esp_afe_sr_v1.fetch(audioFrontEnd);
    if (result && result->ret_value == ESP_OK)
    {
      if (result->wakeup_state == WAKENET_DETECTED)
        wakeChannel = result->trigger_channel_id == 1 ? 1 : 0;
    }
    else
      vTaskDelay(1);
  }
}

void begin()
{
  if (!WaveShareAlarmAudio::microphoneReady)
    return;
  esp_vfs_spiffs_conf_t files{};
  files.base_path = modelPath;
  files.partition_label = "spiffs";
  files.max_files = 5;
  files.format_if_mount_failed = false;
  if (esp_vfs_spiffs_register(&files) != ESP_OK)
  {
    Serial.println("[Voice] WakeNet model partition did not mount");
    return;
  }
  // With a missing model, WakeNet's static loader can assert.
  for (const char* name : {"wn9_nihaoxiaozhi/wn9_data", "wn9_nihaoxiaozhi/wn9_index",
                          "wn9_nihaoxiaozhi/_MODEL_INFO_"})
  {
    const String path = String(modelPath) + "/" + name;
    FILE* file = fopen(path.c_str(), "rb");
    if (!file)
    {
      Serial.println("[Voice] WakeNet model files are missing");
      return;
    }
    fclose(file);
  }
  afe_config_t config{};
  config.se_init = true;
  config.wakenet_init = true;
  config.wakenet_model_name = wakeWordModel;
  config.wakenet_mode = DET_MODE_2CH_90;
  config.afe_mode = SR_MODE_LOW_COST;
  config.afe_perferred_priority = 5;
  config.afe_ringbuf_size = 50;
  config.memory_alloc_mode = AFE_MEMORY_ALLOC_MORE_PSRAM;
  config.agc_mode = AFE_MN_PEAK_AGC_MODE_2;
  config.pcm_config = {microphoneChannels, microphoneChannels, 0, 16000};
  audioFrontEnd = esp_afe_sr_v1.create_from_config(&config);
  if (!audioFrontEnd || esp_afe_sr_v1.get_samp_rate(audioFrontEnd) != 16000 ||
      esp_afe_sr_v1.get_total_channel_num(audioFrontEnd) != microphoneChannels)
    return;
  const int count = esp_afe_sr_v1.get_feed_chunksize(audioFrontEnd);
  if (count <= 0 || count > 4096)
    return;
  wakeCount = count;
  wakeSamples = static_cast<int16_t*>(malloc(microphoneChannels * wakeCount * sizeof(int16_t)));
  static StaticStreamBuffer_t micStream;
  static StaticStreamBuffer_t rawMicStream;
  static StaticStreamBuffer_t speakerStream;
  rawMicrophone = audioBuffer(rawMicrophoneBufferSize, rawMicStream);
  microphone = audioBuffer(microphoneBufferSize, micStream);
  speaker = audioBuffer(speakerBufferSize, speakerStream);
  incomingControl = xQueueCreate(6, sizeof(Message));
  outgoingControl = xQueueCreate(6, sizeof(Message));
  available = wakeSamples && rawMicrophone && microphone && speaker && incomingControl && outgoingControl &&
      xTaskCreate(captureTask, "voice-mic", 3072, nullptr, 3, nullptr) == pdPASS &&
      xTaskCreate(wakeTask, "voice-wake", 4096, nullptr, 3, nullptr) == pdPASS;
  if (available)
    Serial.println("[Voice] WakeNet audio front end ready: 你好小智");
}

void connect()
{
  if (!available || socket || ezt::timeStatus() == timeNotSet)
    return;
  static uint32_t lastAttempt = 0;
  const uint32_t now = millis();
  if (now - lastAttempt < 2000)
    return;
  lastAttempt = now;
  // ezTime keeps its own UTC clock. TLS checks the system clock.
  const timeval utc{UTC.now(), 0};
  if (settimeofday(&utc, nullptr) != 0)
    return;
  esp_websocket_client_config_t config{};
  config.uri = cloudVoiceUri;
  config.cert_pem = cloudVoiceCertificate;
  config.headers = cloudVoiceHeaders;
  config.buffer_size = audioPacket;
  config.task_stack = 6144;
  config.ping_interval_sec = 15;
  config.pingpong_timeout_sec = 15;
  socket = esp_websocket_client_init(&config);
  if (!socket)
    return;
  if (esp_websocket_register_events(socket, WEBSOCKET_EVENT_ANY, onWebSocket, nullptr) != ESP_OK ||
      esp_websocket_client_start(socket) != ESP_OK ||
      xTaskCreate(networkTask, "voice-tx", 4096, nullptr, 2, nullptr) != pdPASS)
  {
    esp_websocket_client_destroy(socket);
    socket = nullptr;
    Serial.println("[Voice] Could not start cloud connection");
  }
}

void alarmState(CWDateTime& clock)
{
  StaticJsonDocument<640> doc;
  uint8_t weekday = 0;
  uint16_t minute = 0;
  const uint32_t date = clock.getAlarmTime(weekday, minute);
  doc["type"] = "alarm_state";
  doc["date"] = date;
  doc["minute"] = minute;
  auto& alarms = CWAlarm::instance();
  doc["available"] = alarms.available();
  auto slots = doc.createNestedArray("alarms");
  for (uint8_t slot = 0; slot < CWAlarm::count; ++slot)
  {
    auto item = slots.createNestedObject();
    item["enabled"] = alarms.get(slot).enabled != 0;
    item["firstDate"] = alarms.get(slot).firstDate;
  }
  enqueue(doc);
}

void saveAlarm(JsonObjectConst settings)
{
  const uint8_t slot = settings["slot"] | static_cast<uint8_t>(CWAlarm::count);
  auto& alarms = CWAlarm::instance();
  AlarmSchedule alarm;
  alarm.minute = settings["minute"] | static_cast<uint16_t>(1440);
  alarm.seconds = settings["seconds"] | static_cast<uint8_t>(0);
  alarm.repeat = static_cast<AlarmRepeat>(settings["repeat"] | static_cast<uint8_t>(255));
  alarm.firstDate = settings["firstDate"] | UINT32_MAX;
  alarm.enabled = 1;
  const bool saved = settings["slot"].is<uint8_t>() && settings["enabled"] == true &&
      settings["minute"].is<uint16_t>() && settings["seconds"].is<uint8_t>() &&
      settings["repeat"].is<uint8_t>() && settings["firstDate"].is<uint32_t>() &&
      slot < CWAlarm::count && alarms.available() && !alarms.get(slot).enabled &&
      alarm.valid() && alarms.save(slot, alarm);
  StaticJsonDocument<96> reply;
  reply["type"] = "alarm_saved";
  reply["ok"] = saved;
  enqueue(reply);
}

void handleControl(const Message& message, CWDateTime& clock, uint32_t now)
{
  StaticJsonDocument<512> doc;
  if (deserializeJson(doc, message.text))
  {
    failed = true;
    return;
  }
  const char* kind = doc["type"] | "";
  lastActivity = now;
  if (strcmp(kind, "ready") == 0)
  {
    resetTurn();
    listening = true;
  }
  else if (strcmp(kind, "stop") == 0 && phase == Phase::Recording)
  {
    uploading = false;
    phase = Phase::Waiting;
    xStreamBufferReset(microphone);
  }
  else if (strcmp(kind, "alarm_get") == 0 && phase == Phase::Waiting)
    alarmState(clock);
  else if (strcmp(kind, "alarm_save") == 0 && phase == Phase::Waiting)
    saveAlarm(doc["settings"].as<JsonObjectConst>());
  else if (strcmp(kind, "finish") == 0 && (phase == Phase::Waiting || phase == Phase::Playing))
    finished = true;
  else if (strcmp(kind, "error") == 0)
  {
    Serial.printf("[Voice] %s\n", doc["message"] | "语音请求失败");
    resetTurn();
    listening = false;
  }
}

void startRecording(size_t channel, uint32_t now)
{
  captureChannel = channel;
  Serial.println("[Voice] Wake word detected");
  signal("start");
  phase = Phase::Recording;
  lastActivity = now;

  // Preserve speech that arrived while the audio front end was detecting the wake word.
  int16_t packet[128];
  size_t start = (preRollNext + preRollFrames - preRollUsed) % preRollFrames;
  while (preRollUsed)
  {
    const size_t count = min(preRollUsed, sizeof(packet) / sizeof(packet[0]));
    for (size_t i = 0; i < count; ++i)
    {
      const int32_t raw = preRoll[start][channel];
      packet[i] = constrain(raw * microphoneGain, -32768, 32767);
      start = (start + 1) % preRollFrames;
    }
    const size_t bytes = count * sizeof(packet[0]);
    if (xStreamBufferSend(microphone, packet, bytes, 0) != bytes)
    {
      failed = true;
      return;
    }
    preRollUsed -= count;
  }
  uploading = true;
}

void readMicrophone(uint32_t now)
{
  if (phase == Phase::Idle && now - microphoneWindow >= 3000)
  {
    if (microphoneWindow != 0)
      Serial.printf("[Voice] Wake input: %u frames in %lu ms, channel peaks %u %u\n", wakeFrames,
                    static_cast<unsigned long>(now - microphoneWindow), wakePeak[0], wakePeak[1]);
    microphoneWindow = now;
    wakeFrames = wakePeak[0] = wakePeak[1] = 0;
  }
  int16_t input[256][microphoneChannels];
  if (!capturing)
  {
    // Drop audio left from a prior turn before resuming wake detection.
    while (xStreamBufferReceive(rawMicrophone, input, sizeof(input), 0) != 0) {}
    captureOverrun = false;
    wakeChannel = -1;
    capturing = true;
  }
  if (captureOverrun.exchange(false))
  {
    Serial.println("[Voice] Microphone buffer overrun");
    if (phase == Phase::Recording)
      failed = true;
  }
  const int triggered = wakeChannel.exchange(-1);
  if (phase == Phase::Idle && triggered >= 0)
    startRecording(static_cast<size_t>(triggered), now);
  for (unsigned block = 0; block < 8; ++block)
  {
    const size_t got = xStreamBufferReceive(rawMicrophone, input, sizeof(input), 0);
    if (!got)
      return;
    int16_t packet[86];
    size_t packetSize = 0;
    for (size_t frame = 0; frame < got / sizeof(input[0]); ++frame)
    {
      for (size_t channel = 0; channel < microphoneChannels; ++channel)
        microphoneSum[channel] += input[frame][channel];
      if (++microphoneSamples != 3)
        continue;
      microphoneSamples = 0;
      for (size_t channel = 0; channel < microphoneChannels; ++channel)
      {
        const int32_t raw = microphoneSum[channel] / 3;
        microphoneSum[channel] = 0;
        if (phase == Phase::Idle)
        {
          wakeSamples[wakeUsed * microphoneChannels + channel] = raw;
          preRoll[preRollNext][channel] = raw;
          framePeak = max(framePeak, abs(raw));
          wakePeak[channel] = max(wakePeak[channel], static_cast<unsigned>(abs(raw)));
        }
        else if (channel == captureChannel)
          packet[packetSize++] = constrain(raw * microphoneGain, -32768, 32767);
      }
      if (phase == Phase::Recording)
        continue;
      preRollNext = (preRollNext + 1) % preRollFrames;
      preRollUsed = min(preRollFrames, preRollUsed + 1);
      if (++wakeUsed < wakeCount)
        continue;
      wakeUsed = 0;
      ++wakeFrames;
      const int32_t gain = constrain(wakePeakLimit / max(framePeak, int32_t{1}), int32_t{1}, wakeMaxGain);
      for (size_t i = 0; i < microphoneChannels * wakeCount; ++i)
        wakeSamples[i] = constrain(wakeSamples[i] * gain, -32768, 32767);
      framePeak = 0;
      esp_afe_sr_v1.feed(audioFrontEnd, wakeSamples);
    }
    const size_t bytes = packetSize * sizeof(int16_t);
    if (bytes && (xStreamBufferSpacesAvailable(microphone) < bytes ||
                  xStreamBufferSend(microphone, packet, bytes, 0) != bytes))
      failed = true;
  }
}

void play(uint32_t now)
{
  if (outputSent == outputFrames)
  {
    int16_t mono[128];
    const size_t bytes = xStreamBufferReceive(speaker, mono, sizeof(mono), 0);
    if (!bytes)
    {
      if (finished)
      {
        pushCredit();
        phase = Phase::Draining;
        drainStarted = now;
      }
      return;
    }
    if (phase != Phase::Playing)
    {
      phase = Phase::Playing;
      digitalWrite(WaveShareAlarmAudio::amplifier, HIGH);
    }
    lastActivity = now;
    outputSent = 0;
    outputFrames = bytes;  // Two stereo output frames for every 16-bit mono sample.
    for (size_t frame = 0; frame < outputFrames; ++frame)
      output[frame][0] = output[frame][1] = mono[frame / 2] / 3;
  }
  size_t written = 0;
  i2s_write(WaveShareAlarmAudio::port, output + outputSent,
            (outputFrames - outputSent) * sizeof(output[0]), &written, 0);
  outputSent += written / sizeof(output[0]);
  if (outputSent == outputFrames)
  {
    consumed += outputFrames;
    if (consumed >= creditInterval)
      pushCredit();
  }
}

void update(CWDateTime& clock, uint32_t now)
{
  if (!available || !socket)
    return;
  if (sendFailed.exchange(false))
  {
    resetTurn();
    listening = false;
    xQueueReset(outgoingControl);
    // Recover delivery ambiguity by reconnecting the device session.
    esp_websocket_client_stop(socket);
    esp_websocket_client_start(socket);
    return;
  }
  if (failed.exchange(false))
  {
    const bool cancel = connected && phase != Phase::Idle;
    resetTurn();
    if (!connected)
    {
      listening = false;
      xQueueReset(outgoingControl);
    }
    else if (cancel)
    {
      listening = false;
      signal("cancel");
    }
  }
  Message message{};
  while (xQueueReceive(incomingControl, &message, 0) == pdTRUE)
    handleControl(message, clock, now);
  if (!connected || !listening)
  {
    capturing = false;
    return;
  }
  if (WaveShareAlarmAudio::playing)
  {
    capturing = false;
    if (phase != Phase::Idle)
    {
      signal("cancel");
      resetTurn();
      listening = false;
    }
    return;
  }
  if (phase == Phase::Idle || phase == Phase::Recording)
  {
    readMicrophone(now);
    return;
  }
  capturing = false;
  if (phase == Phase::Waiting || phase == Phase::Playing)
  {
    play(now);
    if (now - lastActivity >= 90000)
    {
      signal("cancel");
      resetTurn();
      listening = false;
    }
  }
  else if (now - drainStarted >= 45)
  {
    signal("played");
    resetTurn();
  }
}
}

extern "C" char* get_model_base_path()
{
  return const_cast<char*>(CWCloudVoice::modelPath);
}

// WakeNet9 uses the filesystem coefficients. The linked archive also
// contains older detectors whose unused coefficient resolver is referenced.
extern "C" void* srmodel_get_model_coeff(char*)
{
  return nullptr;
}
#endif
