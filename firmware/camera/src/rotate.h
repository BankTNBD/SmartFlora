#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>

// Turns a width x height image of 3-byte pixels by 90 degrees into dst, which is height x width.
inline void rotate90(const uint8_t* src, uint8_t* dst, size_t width, size_t height, bool clockwise) {
  for (size_t y = 0; y < height; y++) {
    for (size_t x = 0; x < width; x++) {
      size_t dx = clockwise ? height - 1 - y : y;
      size_t dy = clockwise ? x : width - 1 - x;
      memcpy(dst + (dy * height + dx) * 3, src + (y * width + x) * 3, 3);
    }
  }
}
