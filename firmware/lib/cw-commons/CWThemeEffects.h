#pragma once

#include <Adafruit_GFX.h>
#include <algorithm>
#include "CWDateTime.h"

// Live details on top of the matching 64×64 Canvas artwork.
class CWThemeEffects
{
public:
  void invalidate() { lastKey = -2; }

  // True when the current theme supplies its own music visualization.
  bool update(Adafruit_GFX& face, CWDateTime& clock, const String& theme, uint32_t now,
              bool music, const uint8_t* levels)
  {
    if (theme != selectedTheme)
    {
      selectedTheme = theme;
      effect = forTheme(theme);
      invalidate();
    }
    const bool themedMusic = music && (effect == Effect::Vinyl || effect == Effect::Cassette);
    if (effect == Effect::None || (lastKey != -2 && now - lastFrame < 66 && themedMusic == wasPlaying))
      return themedMusic;

    lastFrame = now;
    const uint32_t seconds = clock.getLocalSeconds();
    const unsigned minuteSecond = seconds % 60;
    const unsigned hourSecond = seconds % 3600;
    const uint8_t bass = themedMusic ? levels[0] : 0;
    const uint8_t mid = themedMusic ? levels[1] : 0;
    const uint8_t treble = themedMusic ? levels[2] : 0;
    int key = 0;
    switch (effect)
    {
      case Effect::Handheld: key = seconds / 3600 % 5; break;
      case Effect::Racer: key = minuteSecond / 4; break;
      case Effect::Fighter: key = hourSecond < 2 ? 60 : hourSecond / 60; break;
      case Effect::Stadium: key = seconds / 60; break;
      case Effect::Vinyl:
      case Effect::Cassette: key = themedMusic ? (now / 90 + bass / 5) % 8 : 0; break;
      case Effect::Mech: key = hourSecond < 3 ? (hourSecond * 1000 + clock.getMilliseconds()) / 66 : -1; break;
      case Effect::Sonar: key = now / 100 % 16; break;
      case Effect::Lava: key = now / 120 % 24; break;
      case Effect::Metro: key = minuteSecond < 5 ? (minuteSecond * 1000 + clock.getMilliseconds()) / 55 : -1; break;
      case Effect::None: break;
    }
    if (key == lastKey && themedMusic == wasPlaying && !themedMusic)
      return themedMusic;
    lastKey = key;
    wasPlaying = themedMusic;
    switch (effect)
    {
      case Effect::Handheld: battery(face, key); break;
      case Effect::Racer: revLights(face, key); break;
      case Effect::Fighter: fighter(face, key); break;
      case Effect::Stadium: stadium(face, seconds); break;
      case Effect::Vinyl: vinyl(face, key, bass, mid, treble); break;
      case Effect::Cassette: cassette(face, key, bass); break;
      case Effect::Mech: cockpit(face, key); break;
      case Effect::Sonar: sonar(face, key); break;
      case Effect::Lava: lava(face, key); break;
      case Effect::Metro: metro(face, key); break;
      case Effect::None: break;
    }
    return themedMusic;
  }

private:
  enum class Effect { None, Handheld, Racer, Fighter, Stadium, Vinyl, Cassette, Mech, Sonar, Lava, Metro };

  static Effect forTheme(const String& theme)
  {
    static constexpr struct { const char* id; Effect effect; } themes[] = {
        {"user-e31692106c905392280d3c7c", Effect::Handheld},
        {"user-af58f85fbe14206ddfce8863", Effect::Racer},
        {"user-dacfff8d6cc4519939c712d5", Effect::Fighter},
        {"user-62f84fec0a734bea61a6e238", Effect::Stadium},
        {"user-23056adc4afde2a5f5350393", Effect::Vinyl},
        {"user-60bc7e467a1a6b0f50b0faf4", Effect::Cassette},
        {"user-f73364ce999e485525f85685", Effect::Mech},
        {"user-1f109836700441ba4c0a3e5c", Effect::Sonar},
        {"user-317f2a60f95987cd36131c86", Effect::Lava},
        {"user-6655960f378cf315b6a434d5", Effect::Metro},
    };
    for (const auto& entry : themes)
      if (theme == entry.id)
        return entry.effect;
    return Effect::None;
  }

  static constexpr uint16_t color(uint32_t rgb)
  {
    return ((rgb >> 8) & 0xF800) | ((rgb >> 5) & 0x07E0) | ((rgb >> 3) & 0x001F);
  }

  static void battery(Adafruit_GFX& face, int hours)
  {
    for (int bar = 0; bar < 4; ++bar)
      face.drawFastVLine(45 + bar * 2, 15, 3, color(bar < 4 - hours ? 0x59653F : 0xB6C36E));
  }

  static void revLights(Adafruit_GFX& face, int count)
  {
    for (int light = 0; light < 14; ++light)
      face.fillRect(4 + light * 4, 44, 3, 6,
                    color(light >= count ? 0x4B3036 : light < 8 ? 0xF6A342 : 0xFF4C54));
  }

  static void fighter(Adafruit_GFX& face, int step)
  {
    const bool round = step == 60;
    const int health = round ? 24 : 24 - step * 23 / 59;
    face.fillRect(4, 10, 24, 6, color(0x4B254D));
    face.fillRect(36, 10, 24, 6, color(0x4B254D));
    face.fillRect(28 - health, 10, health, 6, color(round ? 0xFFD881 : 0xE96088));
    face.fillRect(36, 10, health, 6, color(round ? 0xFFD881 : 0xE96088));
    face.fillRect(17, 44, 30, 8, color(0x1C102D));
    if (round)
    {
      face.setFont(nullptr);
      constexpr char text[] = "ROUND";
      for (int i = 0; i < 5; ++i)
        face.drawChar(17 + i * 6, 44, text[i], color(0xFFE8AF), color(0x1C102D), 1);
    }
  }

  static void stadium(Adafruit_GFX& face, uint32_t seconds)
  {
    constexpr uint16_t glyphs[] = {
        0b111101101101111, 0b010110010010111, 0b111001111100111, 0b111001111001111,
        0b101101111001001, 0b111100111001111, 0b111100111101111, 0b111001001001001,
        0b111101111101111, 0b111101111001111,
    };
    const unsigned hour = seconds / 3600;
    const unsigned minute = seconds / 60 % 60;
    const unsigned digits[] = {hour / 10, hour % 10, minute / 10, minute % 10};
    constexpr int columns[] = {8, 20, 37, 49};
    face.fillRect(5, 14, 54, 22, color(0x210E17));
    for (unsigned digit = 0; digit < 4; ++digit)
      for (int pixel = 0; pixel < 15; ++pixel)
        face.fillRect(columns[digit] + (pixel % 3) * 3, 17 + (pixel / 3) * 3, 2, 2,
                      color(glyphs[digits[digit]] & (1 << (14 - pixel)) ? 0xFF614F : 0x3C2025));
    face.fillRect(31, 21, 2, 2, color(0xFFAE77));
    face.fillRect(31, 27, 2, 2, color(0xFFAE77));
  }

  static void vinyl(Adafruit_GFX& face, int phase, uint8_t bass, uint8_t mid, uint8_t treble)
  {
    constexpr int8_t orbit[8][2] = {{0, -9}, {6, -6}, {9, 0}, {6, 6}, {0, 9}, {-6, 6}, {-9, 0}, {-6, -6}};
    face.fillCircle(15, 26, 12, color(0x160F20));
    face.drawCircle(15, 26, 9, color(0x493344));
    face.drawCircle(15, 26, 6, color(0x33253B));
    face.fillCircle(15, 26, 3, color(bass >= 10 ? 0xF6B278 : 0xDD7B71));
    face.fillRect(15 + orbit[phase][0], 26 + orbit[phase][1], 2, 2, color(0xBD8194));
    face.fillRect(6, 47, 52, 11, color(0x2E2335));
    const uint8_t bands[] = {bass, mid, treble};
    for (int band = 0; band < 3; ++band)
      face.fillRect(7 + 17 * band, 51, 1 + static_cast<int>(bands[band]) * 14 / 24, 2, color(0xD4848B));
  }

  static void cassette(Adafruit_GFX& face, int phase, uint8_t bass)
  {
    constexpr int8_t orbit[8][2] = {{0, -4}, {3, -3}, {4, 0}, {3, 3}, {0, 4}, {-3, 3}, {-4, 0}, {-3, -3}};
    constexpr int reels[] = {16, 47};
    for (int x : reels)
    {
      face.fillCircle(x, 23, 5, color(0xA18189));
      face.fillCircle(x, 23, 2, color(0x2C2640));
      const int mark = x == 16 ? phase : (phase + 3) % 8;
      face.drawPixel(x + orbit[mark][0], 23 + orbit[mark][1], color(0xF6D399));
      face.drawPixel(x - orbit[mark][0], 23 - orbit[mark][1], color(0xF6D399));
    }
    face.fillRect(26, 22, 12, 4, color(0x141B30));
    if (bass)
      face.drawFastHLine(26, 23, 1 + static_cast<int>(bass) * 11 / 24, color(0xFFBD75));
  }

  static void cockpit(Adafruit_GFX& face, int phase)
  {
    face.fillRect(9, 8, 46, 9, color(0x172D3A));
    if (phase >= 0 && phase < 42)
    {
      face.fillRect(9 + phase, 9, 5, 7, color(0x398A96));
      face.drawFastVLine(13 + phase, 8, 9, color(0x9CF5DF));
    }
  }

  static void sonar(Adafruit_GFX& face, int phase)
  {
    constexpr uint8_t points[16][2] = {{31, 2}, {42, 4}, {52, 10}, {58, 20}, {60, 31}, {58, 42},
        {52, 52}, {42, 58}, {31, 60}, {20, 58}, {10, 52}, {4, 42}, {2, 31}, {4, 20}, {10, 10}, {20, 4}};
    constexpr uint32_t shades[] = {0x99FFDC, 0x4DD4BD, 0x2F9D9C, 0x267078, 0x15515F};
    for (int i = 0; i < 16; ++i)
    {
      const int age = (phase + 16 - i) % 16;
      face.fillRect(points[i][0], points[i][1], 2, 2, color(age < 5 ? shades[age] : 0x071F2A));
    }
  }

  static void lava(Adafruit_GFX& face, int phase)
  {
    face.fillRect(0, 45, 64, 10, color(0x210F25));
    constexpr int vents[] = {5, 19, 31, 43, 57};
    for (int i = 0; i < 5; ++i)
    {
      const int height = (phase + 4 * i) % 10;
      face.fillRect(vents[i] + (height % 3), 54 - height, height < 3 ? 2 : 1, 1,
                    color(height < 5 ? 0xFFB34F : 0xF06A5F));
    }
  }

  static void metro(Adafruit_GFX& face, int phase)
  {
    face.fillRect(0, 42, 64, 12, color(0x0D1B2B));
    if (phase < 0)
      return;
    const int x = phase - 26;
    for (int car = 0; car < 2; ++car)
    {
      const int left = x + car * 13;
      face.fillRect(left, 44, 12, 9, color(car ? 0xB4D9CA : 0x77B6AD));
      face.drawFastHLine(left, 50, 12, color(0xD46059));
      for (int window = 0; window < 2; ++window)
        face.fillRect(left + 2 + 5 * window, 46, 3, 2, color(0xFFE1A2));
      face.drawPixel(left + 2, 53, color(0x838E9C));
      face.drawPixel(left + 9, 53, color(0x838E9C));
    }
  }

  String selectedTheme;
  Effect effect = Effect::None;
  int lastKey = -2;
  uint32_t lastFrame = 0;
  bool wasPlaying = false;
};
