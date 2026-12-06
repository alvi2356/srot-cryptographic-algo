// ============================================================================
//  Shared helpers: timing, crypto wrappers, MAC, frame, payload, motors, LCD, telemetry
//  Header-only on purpose (included once by each sketch).
// ============================================================================
#pragma once
#include "config.h"
#include <Arduino.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include <Wire.h>
#include <string.h>
#include <stdio.h>
#if AES_USE_HARDWARE
#include <mbedtls/aes.h>
#endif
#include "srot.h"
#include "aes128.h"
#include "hmac_sha256.h"
#include "simple_lcd.h"

#if !defined(CONVOY_HAS_SROT) || !defined(CONVOY_HAS_AES)
#error "Define CONVOY_HAS_SROT and CONVOY_HAS_AES (0/1) in the .ino before including this header"
#endif

// ----------------------------------------------------------------------------
//  Cycle-accurate timing
// ----------------------------------------------------------------------------
static portMUX_TYPE g_mux = portMUX_INITIALIZER_UNLOCKED;
static uint32_t g_cyc_ovh = 0;          // cost of reading the counter, measured at boot
static uint32_t g_sketch_bytes = 0;     // cached: ESP.getSketchSize() is slow, call once in setup

static inline uint32_t cyc() { return ESP.getCycleCount(); }
static inline uint32_t cyc_sub(uint32_t d) { return d > g_cyc_ovh ? d - g_cyc_ovh : 0; }

// ----------------------------------------------------------------------------
//  Crypto: one function runs either cipher, timed separately for setup and bulk crypt.
//  A warm-up pass on scratch memory runs first so results are steady-state (hot cache).
//  Only the algorithms compiled in (CONVOY_HAS_*) are linked -> follower firmware sizes
//  differ only by the algorithm they use.
// ----------------------------------------------------------------------------
struct CryptoTime { uint32_t setup; uint32_t crypt; };

#if CONVOY_HAS_AES
  #if AES_USE_HARDWARE
    static mbedtls_aes_context g_aes_hw;
  #else
    static aes128_ctx g_aes_sw;
  #endif
#endif

static void crypto_boot() {
  uint32_t best = 0xFFFFFFFFu;
  for (int i = 0; i < 200; i++) { uint32_t a = cyc(); uint32_t b = cyc(); uint32_t d = b - a; if (d < best) best = d; }
  g_cyc_ovh = best;
#if CONVOY_HAS_AES
  #if AES_USE_HARDWARE
    mbedtls_aes_init(&g_aes_hw);
    mbedtls_aes_setkey_enc(&g_aes_hw, ENC_KEY, 128);
  #else
    convoy_aes128_init(&g_aes_sw, ENC_KEY);          // key schedule once at boot (not per packet)
  #endif
#endif
}

static unsigned crypto_ctx_bytes() {
  unsigned n = 0;
#if CONVOY_HAS_SROT
  n += (unsigned)sizeof(srot_ctx);
#endif
#if CONVOY_HAS_AES
  #if AES_USE_HARDWARE
    n += (unsigned)sizeof(mbedtls_aes_context);
  #else
    n += (unsigned)sizeof(aes128_ctx);
  #endif
#endif
  return n;
}

static void crypto_pass(uint8_t algo, const uint8_t nonce[8], const uint8_t* in, uint8_t* out, size_t len, CryptoTime* t) {
#if CONVOY_HAS_SROT
  if (algo == ALGO_SROT) {
    srot_ctx c;
    uint32_t t0 = cyc();
    srot_init(&c, ENC_KEY, nonce);            // per-packet setup: load key/IV + 64 warm-up clocks
    uint32_t t1 = cyc();
    srot_crypt(&c, in, out, len);
    uint32_t t2 = cyc();
    if (t) { t->setup = t1 - t0; t->crypt = t2 - t1; }
    return;
  }
#endif
#if CONVOY_HAS_AES
  if (algo == ALGO_AES) {
    uint8_t ctr[16] = {0};
  #if AES_USE_HARDWARE
    uint8_t sb[16]; size_t off = 0;
    uint32_t t0 = cyc();
    memcpy(ctr, nonce, 8);                    // per-packet setup: counter block = nonce || 0
    uint32_t t1 = cyc();
    mbedtls_aes_crypt_ctr(&g_aes_hw, len, &off, ctr, sb, in, out);
    uint32_t t2 = cyc();
  #else
    uint32_t t0 = cyc();
    memcpy(ctr, nonce, 8);
    uint32_t t1 = cyc();
    convoy_aes128_ctr_crypt(&g_aes_sw, ctr, in, out, len);
    uint32_t t2 = cyc();
  #endif
    if (t) { t->setup = t1 - t0; t->crypt = t2 - t1; }
    return;
  }
#endif
}

static CryptoTime crypto_run(uint8_t algo, const uint8_t nonce[8], const uint8_t* in, uint8_t* out, size_t len) {
  static uint8_t scratch[MAX_PAYLOAD];
  CryptoTime t = {0, 0};
  crypto_pass(algo, nonce, in, scratch, len, NULL);          // warm-up (untimed)
  portENTER_CRITICAL(&g_mux);                                // no preemption during the measured pass
  crypto_pass(algo, nonce, in, out, len, &t);
  portEXIT_CRITICAL(&g_mux);
  t.setup = cyc_sub(t.setup);
  t.crypt = cyc_sub(t.crypt);
  return t;
}

// ----------------------------------------------------------------------------
//  MAC: HMAC-SHA256 truncated to TAG_BYTES, identical for both algorithms (encrypt-then-MAC).
//  Self-contained software implementation (hmac_sha256.c): no mbedTLS dependency, so it builds on
//  any ESP32 core version, and the MAC cost is the same for SROT and AES.
// ----------------------------------------------------------------------------
static void hmac_full(const uint8_t* msg, size_t n, uint8_t out[32]) {
  convoy_hmac_sha256(MAC_KEY, sizeof(MAC_KEY), msg, n, out);
}

static uint32_t mac_compute(const uint8_t* msg, size_t n, uint8_t tag[TAG_BYTES]) {
  uint8_t full[32];
  hmac_full(msg, n, full);                                   // warm-up (untimed)
  portENTER_CRITICAL(&g_mux);
  uint32_t t0 = cyc();
  hmac_full(msg, n, full);
  uint32_t t1 = cyc();
  portEXIT_CRITICAL(&g_mux);
  memcpy(tag, full, TAG_BYTES);
  return cyc_sub(t1 - t0);
}

static bool tag_equal(const uint8_t* a, const uint8_t* b) {   // constant time
  uint8_t d = 0;
  for (int i = 0; i < TAG_BYTES; i++) d |= (uint8_t)(a[i] ^ b[i]);
  return d == 0;
}

// ----------------------------------------------------------------------------
//  Frame + payload
// ----------------------------------------------------------------------------
static void put_be32(uint8_t* p, uint32_t v) { p[0] = v >> 24; p[1] = v >> 16; p[2] = v >> 8; p[3] = v; }
static uint32_t get_be32(const uint8_t* p) { return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | p[3]; }

static void make_nonce(uint8_t n[8], uint32_t session, uint32_t seq) { put_be32(n, session); put_be32(n + 4, seq); }

static void frame_header(uint8_t* h, uint8_t algo, uint32_t session, uint32_t seq, uint16_t len) {
  h[0] = FRAME_VER; h[1] = algo; put_be32(h + 2, session); put_be32(h + 6, seq); h[10] = len >> 8; h[11] = len & 0xFF;
}

enum { CMD_STOP = 0, CMD_FWD = 1, CMD_BACK = 2, CMD_LEFT = 3, CMD_RIGHT = 4 };
static const char* cmd_name(uint8_t c) {
  switch (c) { case CMD_FWD: return "FWD"; case CMD_BACK: return "BACK"; case CMD_LEFT: return "LEFT"; case CMD_RIGHT: return "RIGHT"; default: return "STOP"; }
}
static const char* algo_name(uint8_t a) { return a == ALGO_SROT ? "SROT" : "AES128CTR"; }

// payload: [0]=cmd [1]=speed [2..3]=0 [4..7]=seq [8..11]=cmd epoch [12..15]='SROT' magic [16..]=deterministic filler
static const uint32_t PAYLOAD_MAGIC = 0x53524F54u;
static void filler_fill(uint8_t* p, size_t n, uint32_t seq) {
  uint32_t x = seq ^ 0x9E3779B9u; if (x == 0) x = 1;
  for (size_t i = 0; i < n; i++) { x ^= x << 13; x ^= x >> 17; x ^= x << 5; p[i] = (uint8_t)x; }
}
static void payload_build(uint8_t* pt, size_t len, uint8_t cmd, uint8_t speed, uint32_t seq, uint32_t epoch) {
  memset(pt, 0, 16);
  pt[0] = cmd; pt[1] = speed; put_be32(pt + 4, seq); put_be32(pt + 8, epoch); put_be32(pt + 12, PAYLOAD_MAGIC);
  if (len > 16) filler_fill(pt + 16, len - 16, seq);
}
static bool payload_check(const uint8_t* pt, size_t len, uint32_t seq, uint8_t* cmd, uint8_t* speed) {
  if (len < 16 || get_be32(pt + 12) != PAYLOAD_MAGIC || get_be32(pt + 4) != seq || pt[0] > CMD_RIGHT) return false;
  if (len > 16) {
    uint8_t exp[MAX_PAYLOAD];
    filler_fill(exp, len - 16, seq);
    if (memcmp(exp, pt + 16, len - 16) != 0) return false;
  }
  *cmd = pt[0]; *speed = pt[1];
  return true;
}

// ----------------------------------------------------------------------------
//  Motors (L298N)
// ----------------------------------------------------------------------------
#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
  #define PWM_ATTACH(pin, ch) ledcAttach((pin), MOTOR_PWM_FREQ, 8)
  #define PWM_WRITE(pin, ch, duty) ledcWrite((pin), (duty))
#else
  #define PWM_ATTACH(pin, ch) do { ledcSetup((ch), MOTOR_PWM_FREQ, 8); ledcAttachPin((pin), (ch)); } while (0)
  #define PWM_WRITE(pin, ch, duty) ledcWrite((ch), (duty))
#endif

static void motors_init() {
  pinMode(PIN_IN1, OUTPUT); pinMode(PIN_IN2, OUTPUT); pinMode(PIN_IN3, OUTPUT); pinMode(PIN_IN4, OUTPUT);
  digitalWrite(PIN_IN1, LOW); digitalWrite(PIN_IN2, LOW); digitalWrite(PIN_IN3, LOW); digitalWrite(PIN_IN4, LOW);
  PWM_ATTACH(PIN_ENA, 0); PWM_ATTACH(PIN_ENB, 1);
  PWM_WRITE(PIN_ENA, 0, 0); PWM_WRITE(PIN_ENB, 1, 0);
}

static void motors_apply(uint8_t cmd, uint8_t speed) {
  bool lf = false, lb = false, rf = false, rb = false;
  switch (cmd) {
    case CMD_FWD:   lf = true; rf = true; break;
    case CMD_BACK:  lb = true; rb = true; break;
    case CMD_LEFT:  lb = true; rf = true; break;   // spin left
    case CMD_RIGHT: lf = true; rb = true; break;   // spin right
    default: speed = 0; break;
  }
  if (MOTOR_LEFT_INVERT)  { bool t = lf; lf = lb; lb = t; }
  if (MOTOR_RIGHT_INVERT) { bool t = rf; rf = rb; rb = t; }
  digitalWrite(PIN_IN1, lf); digitalWrite(PIN_IN2, lb);
  digitalWrite(PIN_IN3, rf); digitalWrite(PIN_IN4, rb);
  PWM_WRITE(PIN_ENA, 0, speed); PWM_WRITE(PIN_ENB, 1, speed);
}

// ----------------------------------------------------------------------------
//  LCD (built-in driver, own task on core 0 so slow I2C writes never delay packet handling on core 1)
// ----------------------------------------------------------------------------
// Built-in driver for the common 16x2 LCD + PCF8574 I2C backpack (no library needed).
// Backpack wiring: P0=RS P1=RW P2=EN P3=backlight P4..P7=D4..D7.
static char g_lcd_l1[17] = "SROT convoy", g_lcd_l2[17] = "starting...";
static portMUX_TYPE g_lcd_mux = portMUX_INITIALIZER_UNLOCKED;

static void lcd_set(const char* a, const char* b) {
  portENTER_CRITICAL(&g_lcd_mux);
  snprintf(g_lcd_l1, sizeof g_lcd_l1, "%-16.16s", a);
  snprintf(g_lcd_l2, sizeof g_lcd_l2, "%-16.16s", b);
  portEXIT_CRITICAL(&g_lcd_mux);
}

#if LCD_ENABLED
static void lcd_i2c(uint8_t b) { Wire.beginTransmission(LCD_ADDR); Wire.write(b); Wire.endTransmission(); }
static void lcd_nibble(uint8_t nib, uint8_t rs) {
  uint8_t d = (uint8_t)((nib << 4) | 0x08 | (rs ? 1 : 0));      // 0x08 = backlight on
  lcd_i2c((uint8_t)(d | 0x04)); delayMicroseconds(2);           // EN high
  lcd_i2c((uint8_t)(d & 0xFB)); delayMicroseconds(60);          // EN low (latches)
}
static void lcd_byte(uint8_t v, uint8_t rs) { lcd_nibble(v >> 4, rs); lcd_nibble(v & 0x0F, rs); }
static void lcd_cmd(uint8_t c) { lcd_byte(c, 0); if (c <= 0x03) delay(2); }
static void lcd_pos(int col, int row) { lcd_cmd((uint8_t)(0x80 | (col + (row ? 0x40 : 0)))); }
static void lcd_text(const char* t) { while (*t) lcd_byte((uint8_t)*t++, 1); }

static void lcd_task(void*) {
  Wire.begin(LCD_SDA, LCD_SCL);
  Wire.setClock(100000);
  delay(50);
  lcd_nibble(3, 0); delay(5); lcd_nibble(3, 0); delay(5); lcd_nibble(3, 0); delay(1); lcd_nibble(2, 0); delay(1);
  lcd_cmd(0x28); lcd_cmd(0x0C); lcd_cmd(0x01); lcd_cmd(0x06);   // 4-bit, 2 lines / display on / clear / entry mode
  char a[17], b[17];
  for (;;) {                                                     // own task on core 0: slow I2C never delays packet handling
    portENTER_CRITICAL(&g_lcd_mux);
    memcpy(a, g_lcd_l1, 17); memcpy(b, g_lcd_l2, 17);
    portEXIT_CRITICAL(&g_lcd_mux);
    lcd_pos(0, 0); lcd_text(a);
    lcd_pos(0, 1); lcd_text(b);
    vTaskDelay(pdMS_TO_TICKS(LCD_INTERVAL_MS));
  }
}
static void lcd_start() { xTaskCreatePinnedToCore(lcd_task, "lcd", 4096, NULL, 1, NULL, 0); }
#else
static void lcd_start() {}
#endif

// ----------------------------------------------------------------------------
//  Telemetry (JSON, one object per UDP datagram). Transport is role-specific.
// ----------------------------------------------------------------------------
static void telem_transport(const char* json, size_t n);       // defined by leader/follower header

static void telem_emit(const char* json) {
#if TELEMETRY_SERIAL
  Serial.println(json);
#endif
  telem_transport(json, strlen(json));
}

static void send_info(const char* role, const char* algo_label) {
  char js[640];
  snprintf(js, sizeof js,
    "{\"ev\":\"INFO\",\"src\":\"ESP32\",\"node\":\"" NODE_NAME "\",\"role\":\"%s\",\"algo\":\"%s\",\"fw\":\"" FW_VERSION "\","
    "\"cpu_mhz\":%lu,\"sketch_bytes\":%lu,\"flash_bytes\":%lu,\"heap_total\":%lu,\"free_heap\":%lu,\"min_free_heap\":%lu,"
    "\"ctx_bytes\":%u,\"cyc_ovh\":%lu,\"aes_impl\":\"%s\",\"up_ms\":%lu}",
    role, algo_label,
    (unsigned long)ESP.getCpuFreqMHz(), (unsigned long)g_sketch_bytes, (unsigned long)ESP.getFlashChipSize(),
    (unsigned long)ESP.getHeapSize(), (unsigned long)ESP.getFreeHeap(), (unsigned long)ESP.getMinFreeHeap(),
    crypto_ctx_bytes(), (unsigned long)g_cyc_ovh, AES_USE_HARDWARE ? "HW" : "SW", (unsigned long)millis());
  telem_emit(js);
}
