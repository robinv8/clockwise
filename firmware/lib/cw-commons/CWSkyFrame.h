#pragma once
#include <stdint.h>

// Four ordered sky frames: dawn, day, dusk, night. Input is local minutes since midnight.
constexpr uint8_t cwSkyFrame(uint16_t minute) {
  return minute < 300 || minute >= 1140 ? 3 : minute < 480 ? 0 : minute < 1020 ? 1 : 2;
}
