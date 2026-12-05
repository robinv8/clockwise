#pragma once

#if defined(CW_FACTORY_WAKE)
#include "CWFactoryAudio.h"
#elif defined(CW_S3_PROTOTYPE)
#include <Arduino.h>
#include <Wire.h>
#include <driver/i2s.h>

// Waveshare ESP32-S3-RGB-Matrix: ES8311 DAC and amplifier.
namespace WaveShareAlarmAudio
{
constexpr auto port = I2S_NUM_0;
constexpr uint8_t amplifier = 11;
#ifdef CW_VOICE_DIRECT_CAPTURE
constexpr uint32_t sampleRate = 16000;
constexpr size_t busSlots = 4;
// Use the ES7210 gain from Waveshare's Matrix Audio example for this build.
constexpr uint8_t microphoneGainRegister = 0x1a;  // PGA enabled, 30 dB.
#else
constexpr uint32_t sampleRate = 48000;
constexpr size_t busSlots = 2;
constexpr uint8_t microphoneGainRegister = 0x18;  // PGA enabled, 24 dB.
#endif
constexpr unsigned microphoneGainDb = (microphoneGainRegister & 0x0f) * 3;
constexpr uint32_t chimePeriod = sampleRate / 1000;
using Frame = int16_t[busSlots];
bool playing = false;
bool microphoneReady = false;
uint32_t sample = 0;

void setMonoFrame(Frame& frame, int16_t value)
{
  frame[0] = value;
#ifdef CW_VOICE_DIRECT_CAPTURE
  // Keep a 64-bit bus frame for the ADC. The DAC reads the first 16 bits of each half.
  frame[1] = 0;
  frame[2] = value;
  frame[3] = 0;
#else
  frame[1] = value;
#endif
}

bool writeCodec(uint8_t reg, uint8_t value)
{
  Wire.beginTransmission(0x18);
  Wire.write(reg);
  Wire.write(value);
  return Wire.endTransmission() == 0;
}

// ES7210 slave with a 256fs MCLK.
bool beginMicrophone()
{
  const uint8_t registers[][2] = {
    {0x00, 0xff}, {0x00, 0x41}, {0x01, 0x3f}, {0x09, 0x30},
    {0x0a, 0x30}, {0x23, 0x2a}, {0x22, 0x0a}, {0x08, 0x00},
    {0x40, 0x43}, {0x41, 0x70}, {0x07, 0x20}, {0x02, 0xc1},
    {0x04, 0x01}, {0x05, 0x00}, {0x06, 0x00}, {0x11, 0x60},
#ifdef CW_VOICE_DIRECT_CAPTURE
    {0x20, 0x0a}, {0x21, 0x2a}, {0x42, 0x70},
    {0x12, 0x02}, {0x47, 0x08}, {0x48, 0x08}, {0x49, 0x08},
    {0x4a, 0x08}, {0x4b, 0x00}, {0x4c, 0x00}, {0x43, microphoneGainRegister},
    {0x44, microphoneGainRegister}, {0x45, microphoneGainRegister},
    {0x46, microphoneGainRegister}, {0x01, 0x20}, {0x00, 0x71}, {0x00, 0x41},
#else
    {0x12, 0x00}, {0x47, 0x08}, {0x48, 0x08}, {0x49, 0xff},
    {0x4a, 0xff}, {0x4b, 0x00}, {0x4c, 0xff}, {0x43, microphoneGainRegister},
    {0x44, microphoneGainRegister}, {0x01, 0x34}, {0x00, 0x71}, {0x00, 0x41},
#endif
  };
  for (const auto& setting : registers)
  {
    Wire.beginTransmission(0x40);
    Wire.write(setting[0]);
    Wire.write(setting[1]);
    if (Wire.endTransmission() != 0)
      return false;
  }
  return true;
}

bool begin()
{
  pinMode(amplifier, OUTPUT);
  digitalWrite(amplifier, LOW);
  if (!Wire.begin(47, 48, 400000) || !writeCodec(0x00, 0x1f))
    return false;
  delay(20);

  // ES8311 slave, external 256fs MCLK, Philips I2S, 16-bit stereo input.
  const uint8_t registers[][2] = {
    {0x00, 0x00}, {0x00, 0x80}, {0x01, 0x3f}, {0x02, 0x00},
    {0x03, 0x10}, {0x04, sampleRate == 16000 ? 0x20 : 0x10}, {0x05, 0x00}, {0x06, 0x03},
    {0x07, 0x00}, {0x08, 0xff}, {0x09, 0x0c}, {0x0a, 0x0c},
    {0x0d, 0x01}, {0x0e, 0x02}, {0x12, 0x00}, {0x13, 0x10},
    {0x1c, 0x6a}, {0x32, 0xb0}, {0x37, 0x08},
  };
  for (const auto& setting : registers)
    if (!writeCodec(setting[0], setting[1]))
      return false;

  i2s_config_t config = {};
  config.mode = static_cast<i2s_mode_t>(I2S_MODE_MASTER | I2S_MODE_TX | I2S_MODE_RX);
  config.sample_rate = sampleRate;
  config.bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT;
#ifdef CW_VOICE_DIRECT_CAPTURE
  config.channel_format = I2S_CHANNEL_FMT_MULTIPLE;
  config.chan_mask = static_cast<i2s_channel_t>(I2S_TDM_ACTIVE_CH0 | I2S_TDM_ACTIVE_CH1 |
                                                I2S_TDM_ACTIVE_CH2 | I2S_TDM_ACTIVE_CH3);
  config.total_chan = busSlots;
#else
  config.channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT;
#endif
  config.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  config.dma_buf_count = 6;
  config.dma_buf_len = 256;
  config.tx_desc_auto_clear = true;
  config.mclk_multiple = I2S_MCLK_MULTIPLE_256;
  if (i2s_driver_install(port, &config, 0, nullptr) != ESP_OK)
    return false;

  i2s_pin_config_t pins = {};
  pins.mck_io_num = 12;
  pins.bck_io_num = 43;
  pins.ws_io_num = 38;
  pins.data_out_num = 21;
  pins.data_in_num = 39;
  if (i2s_set_pin(port, &pins) == ESP_OK)
  {
    microphoneReady = beginMicrophone();
    return true;
  }
  i2s_driver_uninstall(port);
  return false;
}

void readAudio(void* data, size_t size, size_t* read)
{
  i2s_read(port, data, size, read, pdMS_TO_TICKS(25));
}

void writeAudio(const void* data, size_t size, size_t* written)
{
  i2s_write(port, data, size, written, 0);
}

void setPlaying(bool on)
{
  playing = on;
  if (on)
    sample = 0;
  digitalWrite(amplifier, on ? HIGH : LOW);
}

void setVoicePlaying(bool on)
{
  digitalWrite(amplifier, on ? HIGH : LOW);
}

void update()
{
  if (!playing)
    return;

  // A short chime every half second, with bounded, nonblocking I2S writes.
  Frame frames[256];
  for (unsigned i = 0; i < 256; ++i)
  {
    const uint32_t position = (sample + i) % (sampleRate / 2);
    const int16_t value = position < sampleRate / 5
        ? (position % chimePeriod < chimePeriod / 2 ? 1800 : -1800) : 0;
    setMonoFrame(frames[i], value);
  }
  size_t written = 0;
  writeAudio(frames, sizeof(frames), &written);
  sample = (sample + written / sizeof(frames[0])) % (sampleRate / 2);
}
}
#endif
