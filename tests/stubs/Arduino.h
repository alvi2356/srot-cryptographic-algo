#pragma once
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#define OUTPUT 1
#define HIGH 1
#define LOW 0
struct EspClass { uint32_t getCycleCount(); uint32_t getCpuFreqMHz(); uint32_t getSketchSize(); uint32_t getFlashChipSize();
  uint32_t getHeapSize(); uint32_t getFreeHeap(); uint32_t getMinFreeHeap(); };
extern EspClass ESP;
void delayMicroseconds(uint32_t);
uint32_t millis(); uint32_t micros(); void delay(uint32_t); void delayMicroseconds(unsigned int); void yield();
void pinMode(int,int); void digitalWrite(int,int);
int ledcAttach(int,int,int); void ledcWrite(int,int);
typedef int portMUX_TYPE; typedef void* TaskHandle_t;
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(x) ((void)(x))
#define portEXIT_CRITICAL(x) ((void)(x))
#define pdMS_TO_TICKS(x) (x)
void vTaskDelay(int); void vTaskDelete(void*);
int xTaskCreatePinnedToCore(void(*)(void*), const char*, int, void*, int, TaskHandle_t*, int);
struct SerialClass { void begin(int); void println(const char*); int printf(const char*, ...) __attribute__((format(printf,2,3))); };
extern SerialClass Serial;
#define ESP_ARDUINO_VERSION_MAJOR 3
