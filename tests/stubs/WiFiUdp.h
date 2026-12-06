#pragma once
#include "WiFi.h"
struct WiFiUDP { uint8_t begin(uint16_t); int parsePacket(); int read(unsigned char*, size_t); IPAddress remoteIP();
  int beginPacket(IPAddress, uint16_t); size_t write(const uint8_t*, size_t); int endPacket(); };
