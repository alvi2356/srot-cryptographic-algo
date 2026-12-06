#pragma once
#include "Arduino.h"
struct TwoWire { bool begin(int,int); void setClock(uint32_t); void beginTransmission(uint8_t); size_t write(uint8_t); uint8_t endTransmission(); };
extern TwoWire Wire;
