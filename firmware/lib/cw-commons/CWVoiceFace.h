#pragma once

#include <Adafruit_GFX.h>
#include <algorithm>

// The clockface keeps drawing here during a voice turn. Keep its full image
// so incremental Canvas themes can resume without reloading or losing pixels.
class CWVoiceFace : public Adafruit_GFX
{
public:
  enum class Mode { Clock, Listening, Thinking, Speaking, Music };

  explicit CWVoiceFace(Adafruit_GFX& panel)
      : Adafruit_GFX(panel.width(), panel.height()), panel(panel) {}

  void drawPixel(int16_t x, int16_t y, uint16_t color) override
  {
    if (x < 0 || x >= width() || y < 0 || y >= height())
      return;
    clockPixels[y * width() + x] = color;
    if (mode == Mode::Clock)
      panel.drawPixel(x, y, color);
  }

  void fillRect(int16_t x, int16_t y, int16_t w, int16_t h, uint16_t color) override
  {
    const int right = std::min<int>(x + w, width());
    const int bottom = std::min<int>(y + h, height());
    const int left = std::max<int>(x, 0);
    const int top = std::max<int>(y, 0);
    if (left >= right || top >= bottom)
      return;
    for (int row = top; row < bottom; ++row)
      std::fill_n(clockPixels + row * width() + left, right - left, color);
    if (mode == Mode::Clock)
      panel.fillRect(left, top, right - left, bottom - top, color);
  }

  void drawFastHLine(int16_t x, int16_t y, int16_t w, uint16_t color) override
  {
    fillRect(x, y, w, 1, color);
  }

  void drawFastVLine(int16_t x, int16_t y, int16_t h, uint16_t color) override
  {
    fillRect(x, y, 1, h, color);
  }

  void restoreClock()
  {
    mode = Mode::Clock;
    panel.drawRGBBitmap(0, 0, clockPixels, width(), height());
  }

  void update(Mode next, uint32_t now, uint8_t speechLevel, const uint8_t* musicLevels = nullptr)
  {
    const Mode previous = mode;
    if (next != previous)
    {
      mode = next;
      modeStarted = now;
      if (mode == Mode::Clock)
      {
        restoreClock();
        return;
      }
      if (mode == Mode::Music)
        panel.fillScreen(background);
      else if (previous == Mode::Clock || previous == Mode::Music)
        drawBear();
    }
    if (mode == Mode::Clock)
      return;
    if (mode == previous && now - lastFrame < 40)
      return;
    lastFrame = now;
    if (mode == Mode::Music)
    {
      drawMusic(musicLevels, previous != mode);
      return;
    }

    const uint32_t age = now - modeStarted;
    const bool listening = mode == Mode::Listening;
    const bool blink = listening && age % 2800 >= 2690;
    const uint8_t eyeHeight = blink || (listening && age < 55) ? 3 :
                             listening && age < 115 ? 8 : 14;
    const int8_t gaze = mode == Mode::Thinking ? (age / 450 % 2 ? 2 : -2) : 0;
    const uint8_t mouth = mode == Mode::Speaking ? speechLevel : 0;
    if (mode != previous || eyeHeight != lastEyeHeight || gaze != lastGaze)
    {
      drawEye(20, eyeHeight, gaze);
      drawEye(44, eyeHeight, gaze);
      lastEyeHeight = eyeHeight;
      lastGaze = gaze;
    }
    if (mode != previous || mouth != lastMouth)
    {
      drawMouth(mouth);
      lastMouth = mouth;
    }
  }

private:
  static constexpr uint16_t background = 0x2108;
  static constexpr uint16_t fur = 0xF5AF;
  static constexpr uint16_t innerEar = 0xCBCC;
  static constexpr uint16_t blush = 0xF3F1;
  static constexpr uint16_t muzzle = 0xFF7A;
  static constexpr uint16_t dark = 0x4946;
  static constexpr uint16_t highlight = 0xFFBD;
  static constexpr uint16_t tongue = 0xFCD5;

  void drawBear()
  {
    panel.fillScreen(background);
    panel.fillCircle(15, 15, 10, fur);
    panel.fillCircle(49, 15, 10, fur);
    panel.fillCircle(15, 15, 5, innerEar);
    panel.fillCircle(49, 15, 5, innerEar);
    panel.fillRoundRect(5, 15, 54, 45, 19, fur);
    panel.fillRoundRect(9, 42, 10, 5, 2, blush);
    panel.fillRoundRect(45, 42, 10, 5, 2, blush);
    panel.fillRoundRect(19, 39, 26, 19, 9, muzzle);
    panel.fillRoundRect(28, 42, 8, 5, 2, dark);
  }

  void drawEye(int16_t centerX, uint8_t height, int8_t gaze)
  {
    constexpr int16_t centerY = 32;
    panel.fillRect(centerX - 8, centerY - 7, 16, 14, fur);
    const int16_t left = centerX - 6 + gaze;
    const int16_t top = centerY - height / 2;
    panel.fillRoundRect(left, top, 12, height, height > 3 ? 5 : 1, dark);
    if (height >= 8)
    {
      panel.fillCircle(left + 4, top + 3, 1, highlight);
      if (height == 14)
        panel.drawPixel(left + 8, top + 9, highlight);
    }
  }

  void drawMouth(uint8_t level)
  {
    panel.fillRect(24, 47, 16, 9, muzzle);
    if (level == 0)
    {
      panel.drawFastVLine(31, 47, 3, dark);
      panel.drawLine(31, 49, 28, 52, dark);
      panel.drawLine(31, 49, 35, 52, dark);
      panel.drawPixel(27, 51, dark);
      panel.drawPixel(36, 51, dark);
      return;
    }
    const int16_t height = level == 1 ? 5 : 8;
    panel.fillRoundRect(26, 47, 12, height, height / 2, dark);
    if (height == 8)
      panel.drawFastHLine(29, 52, 6, tongue);
  }

  void drawMusic(const uint8_t* levels, bool entering)
  {
    constexpr uint8_t bands[] = {2, 1, 0, 1, 2};
    constexpr uint16_t colors[] = {blush, fur, muzzle, fur, blush};
    for (size_t bar = 0; bar < 5; ++bar)
    {
      const uint8_t height = levels ? levels[bands[bar]] : 0;
      if (!entering && height == musicHeights[bar])
        continue;
      const int16_t x = 6 + bar * 11;
      panel.fillRect(x, 6, 8, 52, background);
      panel.fillRoundRect(x, 30 - height, 8, 4 + height * 2, 3, colors[bar]);
      musicHeights[bar] = height;
    }
  }

  Adafruit_GFX& panel;
  uint16_t clockPixels[64 * 64]{};
  Mode mode = Mode::Clock;
  uint32_t modeStarted = 0;
  uint32_t lastFrame = 0;
  int8_t lastGaze = 0;
  uint8_t lastEyeHeight = 0;
  uint8_t lastMouth = 0;
  uint8_t musicHeights[5]{};
};
