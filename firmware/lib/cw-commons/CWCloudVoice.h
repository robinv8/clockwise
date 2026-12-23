#pragma once

#ifdef CW_CLOUD_VOICE
#include <atomic>
#include <WiFi.h>
#include <esp_heap_caps.h>
#include <esp_spiffs.h>
#include <esp_websocket_client.h>
#include <freertos/stream_buffer.h>
#include <mbedtls/platform.h>
#include <sys/time.h>
#include <CWVoiceCloudConfig.h>
#include "CWAlarm.h"
#include "CWAlarmAudio.h"
#include "CWDateTime.h"
#include "CWPreferences.h"
#include "CWThemeSwitch.h"

extern "C" {
#include <esp_afe_sr_models.h>
#ifdef CW_FACTORY_WAKE
#include <model_path.h>
#endif
}

namespace CWCloudVoice
{
#ifdef CW_FACTORY_WAKE
extern const uint8_t factoryModel[] asm("_binary_srmodels_bin_start");
const esp_afe_sr_iface_t* wakeEngine = nullptr;
#else
constexpr char modelPath[] = "/srmodel";
char wakeWordModel[] = "wn9_nihaoxiaozhi";
const auto* wakeEngine = &esp_afe_sr_v1;
#endif
constexpr size_t audioPacket = 2048;
constexpr size_t controlPacket = 576;
constexpr size_t speakerBufferSize = 49152;
constexpr size_t microphoneBufferSize = 65536;
constexpr size_t rawMicrophoneBufferSize = 98304;
constexpr size_t creditInterval = 4096;
constexpr size_t playbackPrefill = 3 * audioPacket;  // 128 ms of 24 kHz mono PCM.
#ifdef CW_FACTORY_WAKE
// Apply this gain only to audio sent to the NAS. WakeNet receives the codec's original samples.
constexpr int32_t microphoneGain = 4;
#else
constexpr int32_t microphoneGain = 12;
#endif
#ifdef CW_VOICE_DIRECT_CAPTURE
constexpr size_t microphoneChannels = 1;
constexpr size_t referenceChannels = 1;
constexpr size_t captureStackSize = 4096;
#else
constexpr size_t microphoneChannels = 2;
constexpr size_t referenceChannels = 0;
constexpr size_t captureStackSize = 3072;
constexpr int32_t wakeMaxGain = 24;
constexpr int32_t wakePeakLimit = 15000;  // Leave headroom for the audio front end's gain.
#endif
constexpr size_t wakeInputChannels = microphoneChannels + referenceChannels;
#ifdef CW_FACTORY_WAKE
constexpr size_t preRollFrames = 8000;
constexpr uint32_t followUpWindowMs = 8000;
#else
constexpr size_t preRollFrames = 3200;
#endif
constexpr uint32_t wakeSampleRate = 16000;
constexpr uint32_t captureRatio = WaveShareAlarmAudio::sampleRate / wakeSampleRate;

struct Message
{
  char text[controlPacket];
};

enum class Phase { Idle, WakeCue, Recording, Waiting, Playing, Draining };
Phase phase = Phase::Idle;
bool listening = false;
bool finished = false;
bool musicPlaying = false;
bool visualControl = false;
#if defined(CW_FACTORY_WAKE) && defined(CW_CANVAS_THEME_RELOAD)
uint32_t pendingTheme = 0;
#endif
#ifdef CW_FACTORY_WAKE
bool followUpOpen = false;
uint32_t followUpStarted = 0;
uint32_t followUpSoundAt = 0;
std::atomic<unsigned> speechFrames{0};
std::atomic<bool> interruptingMusic{false};
size_t cueFramesSent = 0;
uint32_t cueRequestedAt = 0;
uint32_t cueDrainStarted = 0;
uint32_t cueHoldMs = 0;
uint32_t cueSpeakerStartedAt = 0;
bool cueSpeakerOn = false;
#endif
uint8_t musicLevels[3]{};
int32_t bassSample = 0;
int32_t midSample = 0;
uint32_t musicEnergy[3]{};
unsigned musicSamples = 0;
bool available = false;
uint32_t drainStarted = 0;
uint32_t lastActivity = 0;
size_t consumed = 0;
size_t outputSent = 0;
size_t outputFrames = 0;
size_t outputSourceBytes = 0;
#ifdef CW_VOICE_DIRECT_CAPTURE
unsigned outputWeight = 0;
int32_t outputSum = 0;
#endif
WaveShareAlarmAudio::Frame output[256];
uint8_t outputSpeechLevel = 0;
uint8_t speechLevel = 0;
uint32_t lastSpeech = 0;
void (*applyBrightness)(uint8_t) = nullptr;
bool (*applyTheme)(const char*) = nullptr;

std::atomic<bool> connected{false};
std::atomic<bool> failed{false};
std::atomic<bool> sendFailed{false};
std::atomic<bool> restartRequested{false};
uint32_t lastSessionReady = 0;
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
#ifdef CW_FACTORY_WAKE
char* outboundAudio = nullptr;
#endif

esp_afe_sr_data_t* audioFrontEnd = nullptr;
int16_t* wakeSamples = nullptr;
size_t wakeCount = 0;
size_t wakeUsed = 0;
#ifdef CW_FACTORY_WAKE
int16_t (*preRoll)[wakeInputChannels] = nullptr;
#else
int16_t preRoll[preRollFrames][wakeInputChannels];
#endif
size_t preRollNext = 0;
size_t preRollUsed = 0;
int32_t microphoneSum[wakeInputChannels]{};
unsigned microphoneSamples = 0;
size_t captureChannel = 0;
uint32_t microphoneWindow = 0;
unsigned wakeFrames = 0;
unsigned wakePeak[wakeInputChannels]{};
#ifndef CW_VOICE_DIRECT_CAPTURE
int32_t framePeak = 0;
#endif
#ifdef CW_WIFI_DIAGNOSTICS
std::atomic<unsigned> wakeFramesFetched{0};
std::atomic<unsigned> wakeFetchFailures{0};
std::atomic<unsigned> wakeDetections{0};
std::atomic<unsigned> wakeChannelsVerified{0};
#if defined(CW_VOICE_DIRECT_CAPTURE) && !defined(CW_FACTORY_WAKE)
std::atomic<unsigned> tdmPeak[WaveShareAlarmAudio::busSlots]{};
#endif
#endif

void resetTurn()
{
  if ((phase == Phase::WakeCue || phase == Phase::Playing || phase == Phase::Draining) && !WaveShareAlarmAudio::playing)
    WaveShareAlarmAudio::setVoicePlaying(false);
  phase = Phase::Idle;
  musicPlaying = false;
  visualControl = false;
#if defined(CW_FACTORY_WAKE) && defined(CW_CANVAS_THEME_RELOAD)
  pendingTheme = 0;
#endif
#ifdef CW_FACTORY_WAKE
  followUpOpen = false;
  followUpSoundAt = 0;
  speechFrames = 0;
  interruptingMusic = false;
#endif
  bassSample = midSample = 0;
  musicSamples = 0;
  for (size_t band = 0; band < 3; ++band)
  {
    musicEnergy[band] = 0;
    musicLevels[band] = 0;
  }
  uploading = false;
  xStreamBufferReset(microphone);
  xStreamBufferReset(speaker);
  wakeUsed = 0;
#ifndef CW_VOICE_DIRECT_CAPTURE
  framePeak = 0;
#endif
  preRollNext = preRollUsed = 0;
  wakeChannel = -1;
  microphoneSamples = 0;
  for (auto& sum : microphoneSum)
    sum = 0;
  outputSent = outputFrames = outputSourceBytes = consumed = 0;
#ifdef CW_VOICE_DIRECT_CAPTURE
  outputWeight = 0;
  outputSum = 0;
#endif
  speechLevel = 0;
  finished = false;
}

uint8_t mouthLevel(uint32_t now)
{
  return now - lastSpeech < 60 ? speechLevel : 0;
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

void interruptForLocalAlarm()
{
  if (!available)
    return;
  const bool notify = connected && phase != Phase::Idle && phase != Phase::WakeCue;
  resetTurn();
  capturing = false;
  if (notify)
  {
    listening = false;
    signal("cancel");
  }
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
  if (restartRequested)
    return;
  if (event == WEBSOCKET_EVENT_CONNECTED)
  {
    connected = true;
    Serial.println("[Voice] NAS transport connected");
    return;
  }
  if (event == WEBSOCKET_EVENT_DISCONNECTED || event == WEBSOCKET_EVENT_CLOSED)
  {
    connected = false;
    failed = true;
    Serial.println(event == WEBSOCKET_EVENT_CLOSED ? "[Voice] NAS transport closed" :
                                                    "[Voice] NAS transport disconnected");
    return;
  }
#ifdef CW_FACTORY_WAKE
  if (event == WEBSOCKET_EVENT_ERROR && eventData)
  {
    const auto& error = static_cast<const esp_websocket_event_data_t*>(eventData)->error_handle;
    Serial.printf("[Voice] NAS transport error=%d, TLS=%d, socket errno=%d\n",
                  static_cast<int>(error.error_type), error.esp_tls_stack_err, error.esp_transport_sock_errno);
    return;
  }
#endif
  if (event != WEBSOCKET_EVENT_DATA)
    return;
  const auto* frame = static_cast<esp_websocket_event_data_t*>(eventData);
  if (frame->op_code != 1 && frame->op_code != 2)
    return;
#ifdef CW_FACTORY_WAKE
  if (frame->op_code == 2 && interruptingMusic)
    return;
#endif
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
#ifdef CW_FACTORY_WAKE
  char* pcm = outboundAudio;
  bool sentAudio = false;
#else
  char pcm[audioPacket];
#endif
  for (;;)
  {
#ifdef CW_FACTORY_WAKE
    if (!uploading)
      sentAudio = false;
#endif
    if (restartRequested)
    {
      // Wait for the SDK task here, away from the display and alarm loop.
      esp_websocket_client_stop(socket);
      connected = false;
      failed = false;
      sendFailed = false;
      xQueueReset(incomingControl);
      xQueueReset(outgoingControl);
      restartRequested = false;
      if (esp_websocket_client_start(socket) != ESP_OK)
        Serial.println("[Voice] Could not reopen NAS connection");
    }
    else if (connected && xQueueReceive(outgoingControl, &message, 0) == pdTRUE)
    {
      const int length = strlen(message.text);
      if (esp_websocket_client_send_text(socket, message.text, length, pdMS_TO_TICKS(750)) != length)
        sendFailed = true;
    }
    else if (connected && uploading && xStreamBufferBytesAvailable(microphone) >= 1280)
    {
      const int length = xStreamBufferReceive(microphone, pcm, audioPacket, 0);
      if (length && esp_websocket_client_send_bin(socket, pcm, length, pdMS_TO_TICKS(750)) != length)
        sendFailed = true;
#ifdef CW_FACTORY_WAKE
      else if (length && !sentAudio)
      {
        sentAudio = true;
        Serial.println("[Voice] Microphone audio sent to NAS");
      }
#endif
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
  constexpr size_t slots = WaveShareAlarmAudio::busSlots;
  int16_t input[256 * slots];
  for (;;)
  {
    size_t got = 0;
    WaveShareAlarmAudio::readAudio(input, sizeof(input), &got);
    if (got == 0)
    {
      vTaskDelay(1);
      continue;
    }
    if (!capturing)
      continue;
#if defined(CW_VOICE_DIRECT_CAPTURE) && !defined(CW_FACTORY_WAKE)
    const size_t frames = got / (slots * sizeof(int16_t));
    for (size_t index = 0; index < frames; ++index)
    {
      const size_t source = index * slots;
#ifdef CW_WIFI_DIAGNOSTICS
      for (size_t slot = 0; slot < slots; ++slot)
      {
        const unsigned peak = static_cast<unsigned>(abs(static_cast<int>(input[source + slot])));
        if (peak > tdmPeak[slot].load(std::memory_order_relaxed))
          tdmPeak[slot].store(peak, std::memory_order_relaxed);
      }
#endif
      // BoxAudioCodec reads slot 0 as mic and slot 1 as the playback reference.
      input[index * wakeInputChannels] = input[source];
      input[index * wakeInputChannels + 1] = input[source + 1];
    }
    got = frames * wakeInputChannels * sizeof(int16_t);
#endif
    if (got && (xStreamBufferSpacesAvailable(rawMicrophone) < got ||
                xStreamBufferSend(rawMicrophone, input, got, 0) != got))
      captureOverrun = true;
  }
}

void wakeTask(void*)
{
  for (;;)
  {
#ifdef CW_FACTORY_WAKE
    const auto* result = wakeEngine->fetch_with_delay(audioFrontEnd, portMAX_DELAY);
#else
    const auto* result = wakeEngine->fetch(audioFrontEnd);
#endif
    if (result && result->ret_value == ESP_OK)
    {
#ifdef CW_FACTORY_WAKE
      const unsigned recent = speechFrames.load(std::memory_order_relaxed);
      speechFrames.store(result->vad_state == VAD_SPEECH ? min(recent + 1, 8U) : 0U,
                         std::memory_order_relaxed);
#endif
#ifdef CW_WIFI_DIAGNOSTICS
      ++wakeFramesFetched;
      if (result->wakeup_state == WAKENET_DETECTED)
        ++wakeDetections;
      else if (result->wakeup_state == WAKENET_CHANNEL_VERIFIED)
        ++wakeChannelsVerified;
#endif
      if (result->wakeup_state == WAKENET_DETECTED)
        wakeChannel = microphoneChannels == 2 && result->trigger_channel_id == 1 ? 1 : 0;
    }
    else
    {
#ifdef CW_WIFI_DIAGNOSTICS
      ++wakeFetchFailures;
#endif
      vTaskDelay(1);
    }
  }
}

void begin()
{
  if (!WaveShareAlarmAudio::microphoneReady)
    return;
#ifdef CW_FACTORY_WAKE
  auto* models = srmodel_load(const_cast<uint8_t*>(factoryModel));
  const char* model = models ? esp_srmodel_filter(models, ESP_WN_PREFIX, nullptr) : nullptr;
  if (!model || strcmp(model, "wn9_nihaoxiaozhi_tts") != 0)
  {
    Serial.println("[Voice] Factory WakeNet model is missing");
    return;
  }
  auto* config = afe_config_init("MR", models, AFE_TYPE_SR, AFE_MODE_HIGH_PERF);
  if (!config)
    return;
  config->aec_init = true;
  config->aec_mode = AEC_MODE_SR_HIGH_PERF;
  config->memory_alloc_mode = AFE_MEMORY_ALLOC_MORE_PSRAM;
  wakeEngine = esp_afe_handle_from_config(config);
  audioFrontEnd = wakeEngine ? wakeEngine->create_from_config(config) : nullptr;
  afe_config_free(config);
  if (!audioFrontEnd || wakeEngine->get_samp_rate(audioFrontEnd) != wakeSampleRate ||
      wakeEngine->get_feed_channel_num(audioFrontEnd) != wakeInputChannels)
    return;
  Serial.printf("[Voice] Factory WakeNet model %s, 16 kHz MR\n", model);
#else
  // TLS record buffers need contiguous memory. Keep them off the internal heap
  // so the next handshake can succeed after Wi-Fi and the display are active.
  mbedtls_platform_set_calloc_free([](size_t count, size_t size) {
    return heap_caps_calloc_prefer(count, size, 2,
        MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
  }, heap_caps_free);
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
#ifdef CW_VOICE_DIRECT_CAPTURE
  config.aec_init = true;
  config.wakenet_mode = DET_MODE_90;
#else
  config.se_init = true;
  config.wakenet_mode = DET_MODE_2CH_90;
#endif
  config.wakenet_init = true;
  config.wakenet_model_name = wakeWordModel;
  config.afe_mode = SR_MODE_LOW_COST;
  config.afe_perferred_priority = 5;
  config.afe_ringbuf_size = 50;
  config.memory_alloc_mode = AFE_MEMORY_ALLOC_MORE_PSRAM;
  config.agc_mode = AFE_MN_PEAK_AGC_MODE_2;
  config.pcm_config = {wakeInputChannels, microphoneChannels, referenceChannels, wakeSampleRate};
  audioFrontEnd = wakeEngine->create_from_config(&config);
  if (!audioFrontEnd || wakeEngine->get_samp_rate(audioFrontEnd) != wakeSampleRate ||
      wakeEngine->get_total_channel_num(audioFrontEnd) != wakeInputChannels)
    return;
#endif
  const int count = wakeEngine->get_feed_chunksize(audioFrontEnd);
  if (count <= 0 || count > 4096)
    return;
  wakeCount = count;
#ifdef CW_FACTORY_WAKE
  constexpr auto externalRam = MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT;
  wakeSamples = static_cast<int16_t*>(heap_caps_calloc(wakeInputChannels * wakeCount, sizeof(int16_t), externalRam));
  preRoll = static_cast<int16_t (*)[wakeInputChannels]>(heap_caps_calloc(preRollFrames, sizeof(*preRoll), externalRam));
  outboundAudio = static_cast<char*>(heap_caps_malloc(audioPacket, externalRam));
  if (!preRoll || !outboundAudio)
    return;
#else
  wakeSamples = static_cast<int16_t*>(calloc(wakeInputChannels * wakeCount, sizeof(int16_t)));
#endif
  static StaticStreamBuffer_t micStream;
  static StaticStreamBuffer_t rawMicStream;
  static StaticStreamBuffer_t speakerStream;
  rawMicrophone = audioBuffer(rawMicrophoneBufferSize, rawMicStream);
  microphone = audioBuffer(microphoneBufferSize, micStream);
  speaker = audioBuffer(speakerBufferSize, speakerStream);
  incomingControl = xQueueCreate(6, sizeof(Message));
  outgoingControl = xQueueCreate(6, sizeof(Message));
  available = wakeSamples && rawMicrophone && microphone && speaker && incomingControl && outgoingControl &&
      xTaskCreate(captureTask, "voice-mic", captureStackSize, nullptr, 3, nullptr) == pdPASS &&
      xTaskCreate(wakeTask, "voice-wake", 4096, nullptr, 3, nullptr) == pdPASS;
  if (available)
  {
    Serial.println("[Voice] WakeNet audio front end ready: 你好小智");
    Serial.printf("[Voice] I2S capture %lu Hz, WakeNet input %lu Hz, ES7210 gain %u dB\n",
        static_cast<unsigned long>(WaveShareAlarmAudio::sampleRate), static_cast<unsigned long>(wakeSampleRate),
        WaveShareAlarmAudio::microphoneGainDb);
#ifdef CW_VOICE_DIRECT_CAPTURE
    Serial.println("[Voice] TDM capture: four slots, AFE input mic slot 0 and reference slot 1");
#endif
  }
}

void reopenSession(const char* reason)
{
  if (!socket || restartRequested)
    return;
  connected = false;
  listening = false;
  capturing = false;
  resetTurn();
  lastSessionReady = millis();
  Serial.printf("[Voice] Reopening NAS connection: %s\n", reason);
  restartRequested = true;
}

void connect()
{
#ifdef CW_S3_PROTOTYPE
  // SNTP sets the system clock used by TLS directly on the S3.
  if (!available || !CWDateTime::hasValidSystemTime())
#else
  if (!available || ezt::timeStatus() == timeNotSet)
#endif
    return;
  const uint32_t now = millis();
  if (socket)
  {
    if (connected && listening)
      lastSessionReady = now;
    else if (now - lastSessionReady >= 30000)
      reopenSession("no ready session for 30 seconds");
    return;
  }

  static uint32_t lastAttempt = 0;
  if (now - lastAttempt < 2000)
    return;
  lastAttempt = now;
  lastSessionReady = now;
#ifndef CW_S3_PROTOTYPE
  // ezTime keeps its own UTC clock. TLS checks the system clock.
  const timeval utc{UTC.now(), 0};
  if (settimeofday(&utc, nullptr) != 0)
    return;
#endif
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
  StaticJsonDocument<1024> doc;
  uint8_t weekday = 0;
  uint16_t minute = 0;
  const uint32_t date = clock.getAlarmTime(weekday, minute);
  doc["type"] = "alarm_state";
  doc["date"] = date;
  doc["minute"] = minute;
  auto& alarms = CWAlarm::instance();
  doc["available"] = alarms.available();
  alarms.writeSlots(doc.createNestedArray("alarms"), date, weekday, minute);
  enqueue(doc);
}

void saveAlarm(JsonObjectConst request, CWDateTime& clock)
{
  const JsonObjectConst settings = request["settings"];
  const uint8_t slot = settings["slot"] | static_cast<uint8_t>(CWAlarm::count);
  auto& alarms = CWAlarm::instance();
  uint8_t weekday = 0;
  uint16_t minute = 0;
  const auto date = clock.getAlarmTime(weekday, minute);
  bool saved = false;
  if (slot < CWAlarm::count && alarms.available() && date)
  {
    AlarmSchedule alarm = alarms.get(slot);
    const auto revision = settings["revision"];
    const bool allowed = revision.isNull()
        ? !alarm.enabled && settings["enabled"] == true
        : revision.is<uint32_t>() && revision.as<uint32_t>() == alarm.revision();
    saved = allowed && alarms.readEdit(settings, alarm) &&
        (!alarm.enabled || alarm.nextDate(date, weekday, minute)) && alarms.save(slot, alarm);
  }
  StaticJsonDocument<160> reply;
  reply["type"] = "alarm_saved";
  reply["ok"] = saved;
  if (request["requestId"].is<uint32_t>())
    reply["requestId"] = request["requestId"].as<uint32_t>();
  enqueue(reply);
}

void controlDisplay(JsonObjectConst request, CWDateTime& clock)
{
  auto* params = ClockwiseParams::getInstance();
  const char* action = request["action"] | "";
  StaticJsonDocument<256> reply;
  reply["type"] = "display_result";
  reply["ok"] = false;
  const bool brightness = applyBrightness && strcmp(action, "brightness") == 0;
#ifdef CW_FACTORY_WAKE
  const bool volume = strcmp(action, "volume") == 0;
#else
  const bool volume = false;
#endif
  if ((brightness || volume) && request["percent"].is<int>())
  {
    int percent = request["percent"].as<int>();
    const char* mode = request["mode"] | "";
    if ((strcmp(mode, "set") == 0 && percent >= 0 && percent <= 100) ||
        (strcmp(mode, "adjust") == 0 && percent >= -100 && percent <= 100 && percent != 0))
    {
      if (brightness)
      {
        if (strcmp(mode, "adjust") == 0)
          percent = constrain((params->displayLevel() * 100 + 127) / 255 + percent, 0, 100);
        uint8_t level = (percent * 255 + 50) / 100;
        bool saved;
        if (params->nightActive)
        {
          auto night = params->night;
          night.brightness = max<uint8_t>(3, level);
          saved = night.brightness == params->night.brightness || params->saveNight(night);
        }
        else
          saved = level == params->displayBright || params->saveDisplayBrightness(level);
        if (saved)
        {
          applyBrightness(level);
          visualControl = true;
          reply["percent"] = (params->displayLevel() * 100 + 127) / 255;
          reply["ok"] = true;
        }
      }
#ifdef CW_FACTORY_WAKE
      else
      {
        if (strcmp(mode, "adjust") == 0)
          percent = constrain(params->speakerVolume + percent, 0, 100);
        if (WaveShareAlarmAudio::saveVoiceVolume(percent))
        {
          reply["percent"] = percent;
          reply["ok"] = true;
        }
      }
#endif
    }
  }
  else if (strcmp(action, "theme_get") == 0)
  {
#if defined(CW_FACTORY_WAKE) && defined(CW_CANVAS_THEME_RELOAD)
    reply["theme"] = CWThemeSwitch::instance().current();
    reply["ok"] = true;
#else
    reply["theme"] = params->canvasFile;
    reply["ok"] = applyTheme != nullptr;
#endif
  }
  else if (strcmp(action, "theme_set") == 0)
  {
    const char* theme = request["theme"] | "";
#if defined(CW_FACTORY_WAKE) && defined(CW_CANVAS_THEME_RELOAD)
    uint8_t weekday = 0;
    uint16_t minute = 0;
    if (clock.getAlarmTime(weekday, minute))
      pendingTheme = CWThemeSwitch::instance().request(theme);
    if (pendingTheme)
    {
      visualControl = true;
      return;
    }
#else
    constexpr char allowed[] = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-";
    const size_t length = strlen(theme);
    if (applyTheme && length && length <= 64 && theme[0] != '-' && theme[0] != '_' && strspn(theme, allowed) == length)
      reply["ok"] = applyTheme(theme);
#endif
  }
  enqueue(reply);
}

void requestRecording(bool continued)
{
  StaticJsonDocument<320> startMessage;
  startMessage["type"] = "start";
  startMessage["display"] = applyBrightness != nullptr;
#if defined(CW_FACTORY_WAKE) && defined(CW_CANVAS_THEME_RELOAD)
  startMessage["themes"] = true;
#else
  startMessage["themes"] = applyTheme != nullptr;
#endif
  startMessage["music"] = true;
  startMessage["clock_actions"] = true;
  startMessage["alarm_edit"] = true;
  startMessage["continued"] = continued;
#ifdef CW_FACTORY_WAKE
  startMessage["follow_up"] = true;
  startMessage["volume"] = true;
#endif
  enqueue(startMessage);
  uploading = true;
}

#ifdef CW_FACTORY_WAKE
void startWakeCue(size_t channel, uint32_t now, uint32_t holdMs = 0)
{
  followUpOpen = false;
  capturing = false;
  captureChannel = channel;
  cueFramesSent = 0;
  cueRequestedAt = now;
  cueDrainStarted = now;
  cueHoldMs = holdMs;
  cueSpeakerOn = false;
  phase = Phase::WakeCue;
}
#endif

void handleControl(const Message& message, CWDateTime& clock, uint32_t now)
{
  StaticJsonDocument<512> doc;
  if (deserializeJson(doc, message.text))
  {
    failed = true;
    return;
  }
  const char* kind = doc["type"] | "";
#ifdef CW_FACTORY_WAKE
  if (interruptingMusic)
  {
    if (strcmp(kind, "ready") == 0)
    {
      xStreamBufferReset(speaker);
      outputSent = outputFrames = outputSourceBytes = consumed = 0;
#ifdef CW_VOICE_DIRECT_CAPTURE
      outputWeight = 0;
      outputSum = 0;
#endif
      finished = false;
      interruptingMusic = false;
      listening = true;
      lastActivity = now;
      startWakeCue(captureChannel, now, WaveShareAlarmAudio::playbackDmaMs);
    }
    return;
  }
#endif
  lastActivity = now;
  if (strcmp(kind, "ready") == 0)
  {
    resetTurn();
    listening = true;
    Serial.println("[Voice] NAS session ready for wake detection");
  }
  else if (strcmp(kind, "stop") == 0 && phase == Phase::Recording)
  {
#ifdef CW_FACTORY_WAKE
    Serial.println("[Voice] NAS finished receiving the command");
#endif
    uploading = false;
    phase = Phase::Waiting;
    xStreamBufferReset(microphone);
  }
  else if (strcmp(kind, "alarm_get") == 0 && phase == Phase::Waiting)
    alarmState(clock);
  else if (strcmp(kind, "clock_time_get") == 0 && phase == Phase::Waiting)
  {
    uint8_t weekday = 0;
    uint16_t minute = 0;
    const auto date = clock.getAlarmTime(weekday, minute);
    StaticJsonDocument<96> reply;
    reply["type"] = "clock_time_result";
    if (date)
      reply["minute"] = minute;
    enqueue(reply);
  }
  else if (strcmp(kind, "session_end") == 0 && phase == Phase::Waiting)
  {
    resetTurn();
    capturing = false;
    listening = true;
    signal("session_ended");
    Serial.println("[Voice] Conversation ended; clock face restored");
  }
  else if (strcmp(kind, "alarm_save") == 0 && phase == Phase::Waiting)
    saveAlarm(doc.as<JsonObjectConst>(), clock);
  else if (strcmp(kind, "display") == 0 && phase == Phase::Waiting)
    controlDisplay(doc.as<JsonObjectConst>(), clock);
  else if (strcmp(kind, "music_start") == 0 && phase == Phase::Waiting)
  {
    musicPlaying = true;
    Serial.println("[Voice] Playing NAS music");
  }
#ifdef CW_FACTORY_WAKE
  else if (strcmp(kind, "follow_up") == 0 && phase == Phase::Idle && listening)
  {
    speechFrames = 0;
    followUpOpen = true;
    followUpStarted = now;
    followUpSoundAt = 0;
    Serial.println("[Voice] Follow-up listening window opened");
  }
#endif
  else if (strcmp(kind, "finish") == 0 && (phase == Phase::Waiting || phase == Phase::Playing))
    finished = true;
  else if (strcmp(kind, "error") == 0)
  {
    Serial.printf("[Voice] %s\n", doc["message"] | "语音请求失败");
    resetTurn();
    listening = false;
  }
}

void startRecording(size_t channel, uint32_t now, size_t preRollLimit = 3200, bool continued = false)
{
  captureChannel = channel;
#ifdef CW_FACTORY_WAKE
  followUpOpen = false;
#endif
  phase = Phase::Recording;
  lastActivity = now;

  // Preserve speech that arrived while the audio front end was detecting the wake word.
  preRollUsed = min(preRollUsed, preRollLimit);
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
  requestRecording(continued);
}

#ifdef CW_FACTORY_WAKE
void updateWakeCue(uint32_t now)
{
  using namespace WaveShareAlarmAudio;
  if (now - cueRequestedAt < cueHoldMs)
    return;
  const auto* params = ClockwiseParams::getInstance();
  if (!playbackReady || params->nightActive || params->speakerVolume == 0 || now - cueRequestedAt >= 500)
  {
    if (cueSpeakerOn)
      setVoicePlaying(false);
    startRecording(captureChannel, now, 0);
    return;
  }
  if (!cueSpeakerOn)
  {
    setVoicePlaying(true);
    cueSpeakerOn = true;
    cueSpeakerStartedAt = now;
  }
  // Let the amplifier settle before sending the first audible sample.
  if (now - cueSpeakerStartedAt < 24)
    return;
  for (size_t block = 0; block < playbackDmaBuffers && cueFramesSent < wakeCueFrames; ++block)
  {
    const size_t sent = writeWakeCue(cueFramesSent);
    if (sent == 0)
      break;
    cueFramesSent += sent;
    cueDrainStarted = now;
  }
  if (cueFramesSent == wakeCueFrames && now - cueDrainStarted >= playbackDmaMs)
  {
    setVoicePlaying(false);
    startRecording(captureChannel, now, 0);
  }
}
#endif

void readMicrophone(uint32_t now)
{
  if (phase == Phase::Idle && now - microphoneWindow >= 3000)
  {
    if (microphoneWindow != 0)
    {
      Serial.printf("[Voice] Wake input: %u frames in %lu ms, channel peaks %u %u\n", wakeFrames,
                    static_cast<unsigned long>(now - microphoneWindow), wakePeak[0], wakePeak[1]);
#ifdef CW_WIFI_DIAGNOSTICS
      Serial.printf("[Voice] WakeNet: %u fetched, %u failed, %u detected, %u channel verified\n",
                    wakeFramesFetched.exchange(0), wakeFetchFailures.exchange(0),
                    wakeDetections.exchange(0), wakeChannelsVerified.exchange(0));
#if defined(CW_VOICE_DIRECT_CAPTURE) && !defined(CW_FACTORY_WAKE)
      Serial.printf("[Voice] TDM peaks: %u %u %u %u\n", tdmPeak[0].exchange(0),
                    tdmPeak[1].exchange(0), tdmPeak[2].exchange(0), tdmPeak[3].exchange(0));
#endif
#endif
    }
    microphoneWindow = now;
    wakeFrames = wakePeak[0] = wakePeak[1] = 0;
  }
  int16_t input[256][wakeInputChannels];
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
  if (triggered >= 0 && phase == Phase::Idle)
  {
    Serial.println("[Voice] Wake word detected");
#ifdef CW_FACTORY_WAKE
    startWakeCue(static_cast<size_t>(triggered), now);
#else
    startRecording(static_cast<size_t>(triggered), now, preRollFrames);
#endif
  }
#ifdef CW_FACTORY_WAKE
  else if (triggered >= 0 && musicPlaying)
  {
    // Mute the old track until the NAS acknowledges cancellation. The cue then
    // signals that a new recording is ready.
    interruptingMusic = true;
    WaveShareAlarmAudio::setVoicePlaying(false);
    musicPlaying = false;
    listening = false;
    capturing = false;
    captureChannel = static_cast<size_t>(triggered);
    lastActivity = now;
    signal("cancel");
    Serial.println("[Voice] Wake word interrupted NAS music");
  }
  else if (phase == Phase::Idle && followUpOpen && now - followUpStarted >= 250 &&
           followUpSoundAt != 0 && now - followUpSoundAt <= 200 &&
           speechFrames.load(std::memory_order_relaxed) >= 4)
  {
    Serial.println("[Voice] Follow-up speech detected");
    startRecording(0, now, preRollFrames, true);
  }
#endif
  for (unsigned block = 0; block < 8; ++block)
  {
    const size_t got = xStreamBufferReceive(rawMicrophone, input, sizeof(input), 0);
    if (!got)
      return;
    int16_t packet[(256 + captureRatio - 1) / captureRatio];
    size_t packetSize = 0;
#ifdef CW_FACTORY_WAKE
    unsigned blockPeak = 0;
#endif
    for (size_t frame = 0; frame < got / sizeof(input[0]); ++frame)
    {
      for (size_t channel = 0; channel < wakeInputChannels; ++channel)
        microphoneSum[channel] += input[frame][channel];
      if (++microphoneSamples != captureRatio)
        continue;
      microphoneSamples = 0;
      for (size_t channel = 0; channel < wakeInputChannels; ++channel)
      {
        const int32_t raw = microphoneSum[channel] / static_cast<int32_t>(captureRatio);
        microphoneSum[channel] = 0;
        if (phase != Phase::Recording)
        {
#ifdef CW_FACTORY_WAKE
          if (channel == 0 && followUpOpen)
            blockPeak = max(blockPeak, static_cast<unsigned>(abs(raw)));
#endif
          wakeSamples[wakeUsed * wakeInputChannels + channel] = raw;
          preRoll[preRollNext][channel] = raw;
#ifndef CW_VOICE_DIRECT_CAPTURE
          framePeak = max(framePeak, abs(raw));
#endif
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
#ifndef CW_VOICE_DIRECT_CAPTURE
      const int32_t gain = constrain(wakePeakLimit / max(framePeak, int32_t{1}), int32_t{1}, wakeMaxGain);
      for (size_t i = 0; i < wakeInputChannels * wakeCount; ++i)
        wakeSamples[i] = constrain(wakeSamples[i] * gain, -32768, 32767);
      framePeak = 0;
#endif
      wakeEngine->feed(audioFrontEnd, wakeSamples);
    }
#ifdef CW_FACTORY_WAKE
    if (blockPeak >= 600)
      followUpSoundAt = now;
#endif
    const size_t bytes = packetSize * sizeof(int16_t);
    if (bytes && (xStreamBufferSpacesAvailable(microphone) < bytes ||
                  xStreamBufferSend(microphone, packet, bytes, 0) != bytes))
      failed = true;
  }
}

void measureMusic(size_t start, size_t count)
{
  constexpr unsigned window = WaveShareAlarmAudio::sampleRate / 40;
  constexpr int32_t bassCoefficient = 9 * 16000 / WaveShareAlarmAudio::sampleRate;
  constexpr int32_t midCoefficient = 42 * 16000 / WaveShareAlarmAudio::sampleRate;
  for (size_t frame = start; frame < start + count; ++frame)
  {
    const int32_t pcm = output[frame][0];
    bassSample += (pcm - bassSample) * bassCoefficient / 256;
    midSample += (pcm - midSample) * midCoefficient / 256;
    musicEnergy[0] += abs(bassSample);
    musicEnergy[1] += abs(midSample - bassSample);
    musicEnergy[2] += abs(pcm - midSample);
    if (++musicSamples == window)
    {
      for (size_t band = 0; band < 3; ++band)
      {
        const uint8_t level = std::min<uint32_t>(24, musicEnergy[band] / (window * (190 - 35 * band)));
        const uint8_t falling = musicLevels[band] > 2 ? musicLevels[band] - 2 : 0;
        musicLevels[band] = max(level, falling);
        musicEnergy[band] = 0;
      }
      musicSamples = 0;
    }
  }
}

bool playChunk(uint32_t now)
{
  if (outputSent == outputFrames)
  {
#if defined(CW_FACTORY_WAKE) && defined(CW_VOICE_DIRECT_CAPTURE)
    // 192 input samples at 24 kHz fill one 128-frame I2S DMA buffer at 16 kHz.
    // The driver can advance to a fresh DMA buffer when its free queue backs up.
    // A full block avoids leaving a silent tail on a partially filled buffer.
    static_assert(WaveShareAlarmAudio::playbackDmaFrames % 2 == 0);
    int16_t mono[WaveShareAlarmAudio::playbackDmaFrames * 3 / 2];
    if (!finished && xStreamBufferBytesAvailable(speaker) < sizeof(mono))
      return false;
#else
    int16_t mono[128];
#endif
    const size_t bytes = xStreamBufferReceive(speaker, mono, sizeof(mono), 0);
    if (!bytes)
    {
      if (finished)
      {
        pushCredit();
        phase = Phase::Draining;
        drainStarted = now;
      }
      return false;
    }
    if (phase != Phase::Playing)
    {
      phase = Phase::Playing;
      WaveShareAlarmAudio::setVoicePlaying(true);
    }
    lastActivity = now;
    outputSent = 0;
    outputFrames = 0;
    outputSourceBytes = bytes;
    int peak = 0;
    for (size_t sample = 0; sample < bytes / sizeof(mono[0]); ++sample)
    {
#ifdef CW_FACTORY_WAKE
      int16_t pcm = mono[sample];
#else
      int16_t pcm = mono[sample] / 3;
#endif
#ifdef CW_VOICE_DIRECT_CAPTURE
      // Convert the NAS's 24 kHz PCM to two 16 kHz frames for every three input samples.
      constexpr unsigned inputWeight = 2;
      constexpr unsigned frameWeight = 3;
      const unsigned needed = frameWeight - outputWeight;
      if (needed > inputWeight)
      {
        outputSum += static_cast<int32_t>(inputWeight) * pcm;
        outputWeight += inputWeight;
        continue;
      }
      const int16_t inputPcm = pcm;
      pcm = (outputSum + static_cast<int32_t>(needed) * inputPcm) / static_cast<int32_t>(frameWeight);
      outputWeight = inputWeight - needed;
      outputSum = static_cast<int32_t>(outputWeight) * inputPcm;
#else
      WaveShareAlarmAudio::setMonoFrame(output[outputFrames], pcm);
      ++outputFrames;
#endif
      WaveShareAlarmAudio::setMonoFrame(output[outputFrames], pcm);
      ++outputFrames;
      peak = max(peak, abs(static_cast<int>(pcm)));
    }
#if defined(CW_FACTORY_WAKE) && defined(CW_VOICE_DIRECT_CAPTURE)
    while (outputFrames < WaveShareAlarmAudio::playbackDmaFrames)
    {
      WaveShareAlarmAudio::setMonoFrame(output[outputFrames], 0);
      ++outputFrames;
    }
#endif
#ifdef CW_FACTORY_WAKE
    peak /= 3;  // Keep the speaking animation's sensitivity independent of speaker volume.
#endif
    outputSpeechLevel = peak >= 2200 ? 2 : peak >= 350 ? 1 : 0;
  }
  size_t written = 0;
  WaveShareAlarmAudio::writeAudio(output + outputSent,
                                 (outputFrames - outputSent) * sizeof(output[0]), &written);
  if (written && outputSpeechLevel)
  {
    speechLevel = outputSpeechLevel;
    lastSpeech = now;
  }
  const size_t writtenFrames = written / sizeof(output[0]);
  if (musicPlaying && writtenFrames)
    measureMusic(outputSent, writtenFrames);
  outputSent += writtenFrames;
  if (outputSent == outputFrames)
  {
    consumed += outputSourceBytes;
    if (consumed >= creditInterval)
      pushCredit();
  }
  return writtenFrames != 0;
}

void play(uint32_t now)
{
  if (phase == Phase::Waiting && !finished && xStreamBufferBytesAvailable(speaker) < playbackPrefill)
    return;

  // Refill the DMA queue in bursts when the display or Wi-Fi delayed the main loop.
  // Stop as soon as the hardware queue fills, so playback never blocks that loop.
  for (unsigned chunk = 0; chunk < 4 && playChunk(now); ++chunk) {}
}

void update(CWDateTime& clock, uint32_t now, bool stopMusic)
{
  if (!available || !socket || restartRequested)
    return;
  if (sendFailed.exchange(false))
  {
    reopenSession("previous send did not complete");
    return;
  }
  if (failed.exchange(false))
  {
    const bool cancel = connected && phase != Phase::Idle && phase != Phase::WakeCue;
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
#if defined(CW_FACTORY_WAKE) && defined(CW_CANVAS_THEME_RELOAD)
  if (pendingTheme)
  {
    auto& themes = CWThemeSwitch::instance();
    const auto result = themes.result(pendingTheme);
    if (result != CWThemeSwitch::Result::Loading)
    {
      const bool applied = result == CWThemeSwitch::Result::Applied;
      StaticJsonDocument<192> reply;
      reply["type"] = "display_result";
      reply["ok"] = applied;
      if (applied)
        reply["theme"] = themes.current();
      enqueue(reply);
      pendingTheme = 0;
    }
  }
#endif
#ifdef CW_FACTORY_WAKE
  if (followUpOpen && now - followUpStarted >= followUpWindowMs)
  {
    followUpOpen = false;
    signal("session_idle");
  }
  if (connected && interruptingMusic)
  {
    if (now - lastActivity >= 1400)
      reopenSession("music interruption was not acknowledged");
    return;
  }
#endif
  if (!connected || !listening)
  {
    capturing = false;
    return;
  }
  if (WaveShareAlarmAudio::playing || (musicPlaying && stopMusic))
  {
    capturing = false;
    if (phase != Phase::Idle)
    {
      const bool cancel = phase != Phase::WakeCue;
      resetTurn();
      if (cancel)
      {
        signal("cancel");
        listening = false;
      }
    }
    return;
  }
#ifdef CW_FACTORY_WAKE
  if (phase == Phase::WakeCue)
  {
    updateWakeCue(now);
    return;
  }
#endif
  if (phase == Phase::Idle || phase == Phase::Recording)
  {
    readMicrophone(now);
    return;
  }
#ifdef CW_FACTORY_WAKE
  if (musicPlaying)
  {
    readMicrophone(now);
    if (interruptingMusic)
      return;
  }
  else
#endif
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
#ifdef CW_WIFI_DIAGNOSTICS
    Serial.println(musicPlaying ? "[Voice] Music playback finished" : "[Voice] Reply playback finished");
#endif
    signal("played");
    resetTurn();
  }
}
}

#ifndef CW_FACTORY_WAKE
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
#endif
