#pragma once

#include <Arduino.h>
#include <driver/i2c_master.h>
#include <driver/i2s_std.h>
#include <driver/i2s_tdm.h>
#include <esp_codec_dev.h>
#include <esp_codec_dev_defaults.h>
#include "CWPreferences.h"

namespace WaveShareAlarmAudio
{
constexpr uint8_t amplifier = 11;
constexpr uint32_t sampleRate = 16000;
constexpr size_t playbackDmaFrames = 128;
constexpr size_t playbackDmaBuffers = 4;
constexpr uint32_t playbackDmaMs = 1000 * playbackDmaFrames * playbackDmaBuffers / sampleRate;
constexpr size_t wakeCueFirst = 8 * playbackDmaFrames;
constexpr size_t wakeCueGap = 3 * playbackDmaFrames;
constexpr size_t wakeCueSecond = 12 * playbackDmaFrames;
constexpr size_t wakeCueFrames = wakeCueFirst + wakeCueGap + wakeCueSecond;
constexpr size_t busSlots = 2;
constexpr unsigned microphoneGainDb = 30;
constexpr int alarmVolume = 70;
using Frame = int16_t[1];
bool playing = false;
bool voicePlaying = false;
bool microphoneReady = false;
bool playbackReady = false;
uint32_t sample = 0;
i2s_chan_handle_t tx = nullptr;
esp_codec_dev_handle_t mic = nullptr;
esp_codec_dev_handle_t speaker = nullptr;

bool begin()
{
  pinMode(amplifier, OUTPUT);
  digitalWrite(amplifier, LOW);

  i2c_master_bus_config_t busConfig{};
  busConfig.i2c_port = I2C_NUM_0;
  busConfig.sda_io_num = GPIO_NUM_47;
  busConfig.scl_io_num = GPIO_NUM_48;
  busConfig.clk_source = I2C_CLK_SRC_DEFAULT;
  busConfig.glitch_ignore_cnt = 7;
  busConfig.flags.enable_internal_pullup = true;
  i2c_master_bus_handle_t bus = nullptr;
  if (i2c_new_master_bus(&busConfig, &bus) != ESP_OK)
    return false;

  i2s_chan_handle_t rx = nullptr;
  i2s_chan_config_t channels = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
  channels.dma_desc_num = playbackDmaBuffers;
  channels.dma_frame_num = playbackDmaFrames;
  channels.auto_clear_after_cb = true;
  if (i2s_new_channel(&channels, &tx, &rx) != ESP_OK)
    return false;

  i2s_std_config_t playback{};
  playback.clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(sampleRate);
  playback.slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_STEREO);
  playback.gpio_cfg = {GPIO_NUM_12, GPIO_NUM_43, GPIO_NUM_38, GPIO_NUM_21, I2S_GPIO_UNUSED, {}};

  i2s_tdm_config_t capture{};
  capture.clk_cfg = I2S_TDM_CLK_DEFAULT_CONFIG(sampleRate);
  capture.slot_cfg = I2S_TDM_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_STEREO,
      static_cast<i2s_tdm_slot_mask_t>(I2S_TDM_SLOT0 | I2S_TDM_SLOT1));
  capture.slot_cfg.total_slot = 4;
  capture.gpio_cfg = {GPIO_NUM_12, GPIO_NUM_43, GPIO_NUM_38, I2S_GPIO_UNUSED, GPIO_NUM_39, {}};
  if (i2s_channel_init_std_mode(tx, &playback) != ESP_OK ||
      i2s_channel_init_tdm_mode(rx, &capture) != ESP_OK ||
      i2s_channel_enable(tx) != ESP_OK || i2s_channel_enable(rx) != ESP_OK)
    return false;

  audio_codec_i2s_cfg_t i2s{};
  i2s.port = I2S_NUM_0;
  i2s.rx_handle = rx;
  i2s.tx_handle = tx;
  const auto* data = audio_codec_new_i2s_data(&i2s);
  if (!data)
    return false;

  audio_codec_i2c_cfg_t control{};
  control.port = I2C_NUM_0;
  control.bus_handle = bus;
  control.addr = ES8311_CODEC_DEFAULT_ADDR;
  es8311_codec_cfg_t dac{};
  dac.ctrl_if = audio_codec_new_i2c_ctrl(&control);
  dac.gpio_if = audio_codec_new_gpio();
  dac.codec_mode = ESP_CODEC_DEV_WORK_MODE_DAC;
  dac.pa_pin = -1;
  dac.use_mclk = true;
  dac.hw_gain.pa_voltage = 5.0;
  dac.hw_gain.codec_dac_voltage = 3.3;
  esp_codec_dev_cfg_t output{};
  output.dev_type = ESP_CODEC_DEV_TYPE_OUT;
  output.codec_if = es8311_codec_new(&dac);
  output.data_if = data;
  speaker = output.codec_if ? esp_codec_dev_new(&output) : nullptr;
  esp_codec_dev_sample_info_t format{};
  format.sample_rate = sampleRate;
  format.bits_per_sample = 16;
  format.channel = 1;
  if (!speaker || esp_codec_dev_open(speaker, &format) != ESP_CODEC_DEV_OK ||
      esp_codec_dev_set_out_vol(speaker, alarmVolume) != ESP_CODEC_DEV_OK)
    return false;
  playbackReady = true;

  control.addr = ES7210_CODEC_DEFAULT_ADDR;
  es7210_codec_cfg_t adc{};
  adc.ctrl_if = audio_codec_new_i2c_ctrl(&control);
  adc.mic_selected = ES7210_SEL_MIC1 | ES7210_SEL_MIC2 | ES7210_SEL_MIC3 | ES7210_SEL_MIC4;
  esp_codec_dev_cfg_t input{};
  input.dev_type = ESP_CODEC_DEV_TYPE_IN;
  input.codec_if = es7210_codec_new(&adc);
  input.data_if = data;
  mic = input.codec_if ? esp_codec_dev_new(&input) : nullptr;
  format.channel = 4;
  format.channel_mask = ESP_CODEC_DEV_MAKE_CHANNEL_MASK(0) | ESP_CODEC_DEV_MAKE_CHANNEL_MASK(1);
  microphoneReady = mic && esp_codec_dev_open(mic, &format) == ESP_CODEC_DEV_OK &&
      esp_codec_dev_set_in_channel_gain(mic, ESP_CODEC_DEV_MAKE_CHANNEL_MASK(0), microphoneGainDb) == ESP_CODEC_DEV_OK;
  return true;
}

void setMonoFrame(Frame& frame, int16_t value)
{
  frame[0] = value;
}

void readAudio(void* data, size_t size, size_t* read)
{
  *read = esp_codec_dev_read(mic, data, size) == ESP_CODEC_DEV_OK ? size : 0;
}

void writeAudio(const void* data, size_t size, size_t* written)
{
  // Use the codec's configured I2S format with a nonblocking DMA write.
  if (playbackReady)
    i2s_channel_write(tx, data, size, written, 0);
}

size_t writeWakeCue(size_t offset)
{
  // Two rising notes at 1 and 1.5 kHz, with a short silence between them.
  constexpr int16_t wave[] = {
    0, 2341, 4592, 6667, 8485, 9978, 11087, 11769,
    12000, 11769, 11087, 9978, 8485, 6667, 4592, 2341,
    0, -2341, -4592, -6667, -8485, -9978, -11087, -11769,
    -12000, -11769, -11087, -9978, -8485, -6667, -4592, -2341,
  };
  constexpr size_t fade = 64;
  Frame frames[playbackDmaFrames];
  const size_t count = min(playbackDmaFrames, wakeCueFrames - offset);
  for (size_t i = 0; i < count; ++i)
  {
    const size_t pos = offset + i;
    const bool first = pos < wakeCueFirst;
    const bool second = pos >= wakeCueFirst + wakeCueGap;
    int16_t value = 0;
    if (first || second)
    {
      const size_t notePosition = first ? pos : pos - wakeCueFirst - wakeCueGap;
      const size_t duration = first ? wakeCueFirst : wakeCueSecond;
      const size_t gain = min(fade, min(notePosition, duration - 1 - notePosition));
      const size_t index = (notePosition * (first ? 2 : 3)) % (sizeof(wave) / sizeof(wave[0]));
      value = wave[index] * static_cast<int32_t>(gain) / static_cast<int32_t>(fade);
    }
    setMonoFrame(frames[i], value);
  }
  size_t bytes = 0;
  writeAudio(frames, count * sizeof(Frame), &bytes);
  return bytes / sizeof(Frame);
}

void setPlaying(bool on)
{
  playing = on;
  if (on)
  {
    sample = 0;
    esp_codec_dev_set_out_vol(speaker, alarmVolume);
  }
  digitalWrite(amplifier, on ? HIGH : LOW);
}

void setVoicePlaying(bool on)
{
  voicePlaying = on;
  if (on && playbackReady)
    esp_codec_dev_set_out_vol(speaker, ClockwiseParams::getInstance()->speakerVolume);
  digitalWrite(amplifier, on ? HIGH : LOW);
}

bool applySpeakerVolume(uint8_t level)
{
  return !voicePlaying || playing || (playbackReady && esp_codec_dev_set_out_vol(speaker, level) == ESP_CODEC_DEV_OK);
}

bool saveVoiceVolume(uint8_t level)
{
  auto* params = ClockwiseParams::getInstance();
  const uint8_t previous = params->speakerVolume;
  if (!playbackReady || !applySpeakerVolume(level))
    return false;
  if (previous == level || params->saveSpeakerVolume(level))
    return true;
  applySpeakerVolume(previous);
  return false;
}

void update()
{
  if (!playing)
    return;

  constexpr uint32_t period = sampleRate / 1000;
  Frame frames[256];
  for (size_t i = 0; i < 256; ++i)
  {
    const uint32_t position = (sample + i) % (sampleRate / 2);
    setMonoFrame(frames[i], position < sampleRate / 5
        ? (position % period < period / 2 ? 1800 : -1800) : 0);
  }
  size_t written = 0;
  writeAudio(frames, sizeof(frames), &written);
  sample = (sample + written / sizeof(Frame)) % (sampleRate / 2);
}
}
