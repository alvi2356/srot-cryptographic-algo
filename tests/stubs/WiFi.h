#pragma once
#include "Arduino.h"
struct IPAddress { uint32_t v; IPAddress():v(0){} IPAddress(int a,int b,int c,int d):v((a<<24)|(b<<16)|(c<<8)|d){}
  bool operator==(const IPAddress& o) const { return v==o.v; } };
#define WL_CONNECTED 3
#define WIFI_AP 2
#define WIFI_STA 1
struct WiFiClass { void mode(int); void softAP(const char*, const char*); void begin(const char*, const char*); int status();
  int RSSI(); void setSleep(bool); void setAutoReconnect(bool); bool reconnect(); int softAPgetStationNum(); };
extern WiFiClass WiFi;
