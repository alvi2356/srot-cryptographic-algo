// Feeds simple_lcd.h a fake Wire that records every I2C byte, then decodes the stream exactly as an
// HD44780 behind a PCF8574 would, and checks the text that would appear on the 16x2 screen.
#include <stdio.h>
#include <string>
#include <vector>
#include "Arduino.h"
#include "Wire.h"
static std::vector<uint8_t> g_bytes; static uint8_t g_cur; static int g_acks = 1;
void TwoWire::beginTransmission(uint8_t) {}
size_t TwoWire::write(uint8_t b) { g_cur = b; return 1; }
uint8_t TwoWire::endTransmission() { g_bytes.push_back(g_cur); return g_acks ? 0 : 2; }
bool TwoWire::begin(int,int){return true;} void TwoWire::setClock(uint32_t){}
TwoWire Wire;
void delay(uint32_t) {} void delayMicroseconds(unsigned int) {}
#include "simple_lcd.h"

int main() {
  SimpleLcd lcd(0x27);
  lcd.init(); lcd.backlight();
  lcd.setCursor(0, 0); lcd.print("LEAD FWD   #1234");
  lcd.setCursor(0, 1); lcd.print("S98 A97 PC+");

  int bad = 0;
  for (uint8_t b : g_bytes) if (!(b & 0x08)) { printf("FAIL: backlight bit missing in 0x%02X\n", b); bad++; break; }

  std::vector<std::pair<uint8_t,uint8_t>> nibs;                       // (nibble, rs) latched on E falling edge
  for (size_t i = 1; i < g_bytes.size(); i++)
    if ((g_bytes[i-1] & 0x04) && !(g_bytes[i] & 0x04)) nibs.push_back({(uint8_t)(g_bytes[i-1] >> 4), (uint8_t)(g_bytes[i-1] & 1)});
  if (nibs.size() < 4 || nibs[0].first != 3 || nibs[1].first != 3 || nibs[2].first != 3 || nibs[3].first != 2) { printf("FAIL: bad 4-bit init sequence\n"); bad++; }

  char ddram[128]; for (int i = 0; i < 128; i++) ddram[i] = ' ';
  int addr = 0; std::vector<uint8_t> cmds;
  for (size_t i = 4; i + 1 < nibs.size(); i += 2) {
    uint8_t v = (uint8_t)((nibs[i].first << 4) | nibs[i+1].first), rs = nibs[i].second;
    if (rs) { ddram[addr & 0x7F] = (char)v; addr++; }
    else { cmds.push_back(v); if (v == 0x01) addr = 0; else if (v & 0x80) addr = v & 0x7F; }
  }
  const uint8_t want[4] = {0x28, 0x0C, 0x01, 0x06};
  for (int i = 0; i < 4; i++) if (cmds.size() <= (size_t)i || cmds[i] != want[i]) { printf("FAIL: init command %d\n", i); bad++; }
  std::string l1(ddram, 16), l2(ddram + 0x40, 16);
  printf("decoded line 1: [%s]\ndecoded line 2: [%s]\n", l1.c_str(), l2.c_str());
  if (l1 != "LEAD FWD   #1234") { printf("FAIL: line 1 wrong\n"); bad++; }
  if (l2.substr(0, 11) != "S98 A97 PC+") { printf("FAIL: line 2 wrong\n"); bad++; }

  g_acks = 0; if (lcd.probe(0x27)) { printf("FAIL: probe should report missing device\n"); bad++; }
  g_acks = 1; if (!lcd.probe(0x27)) { printf("FAIL: probe should report present device\n"); bad++; }
  printf("%s\n", bad ? "LCD DRIVER: FAILED" : "LCD DRIVER: OK (init sequence, both lines, backlight, probe)");
  return bad ? 1 : 0;
}
