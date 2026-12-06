// Minimal 16x2 HD44780 driver for the common PCF8574 I2C backpack (address 0x27 or 0x3F).
// Replaces the LiquidCrystal_I2C library: only needs Wire, which ships with the ESP32 core.
// Backpack bit map: P0=RS P1=RW P2=E P3=Backlight P4..P7=D4..D7.
#pragma once
#include <Arduino.h>
#include <Wire.h>

struct SimpleLcd {
  uint8_t addr, bl;
  explicit SimpleLcd(uint8_t a) : addr(a), bl(0x08) {}

  void raw(uint8_t b) { Wire.beginTransmission(addr); Wire.write((uint8_t)(b | bl)); Wire.endTransmission(); }
  void nibble(uint8_t n, uint8_t rs) {
    uint8_t b = (uint8_t)((n << 4) | rs);
    raw(b); raw((uint8_t)(b | 0x04)); delayMicroseconds(1); raw((uint8_t)(b & ~0x04)); delayMicroseconds(50);
  }
  void send(uint8_t v, uint8_t rs) { nibble(v >> 4, rs); nibble(v & 0x0F, rs); }

  bool probe(uint8_t a) { Wire.beginTransmission(a); return Wire.endTransmission() == 0; }

  void init() {
    delay(50);
    nibble(0x3, 0); delay(5); nibble(0x3, 0); delayMicroseconds(150); nibble(0x3, 0); nibble(0x2, 0);   // enter 4-bit mode
    send(0x28, 0);          // 4-bit, 2 lines, 5x8 font
    send(0x0C, 0);          // display on, cursor off
    send(0x01, 0); delay(2);// clear
    send(0x06, 0);          // entry mode: increment
  }
  void backlight() { bl = 0x08; raw(0); }
  void setCursor(uint8_t col, uint8_t row) { send((uint8_t)(0x80 | (col + (row ? 0x40 : 0x00))), 0); }
  size_t print(const char* s) { size_t n = 0; while (*s) { send((uint8_t)*s++, 1); n++; } return n; }
};
