// ============================================================================
//  SROT convoy testbed - shared configuration
//
//  IoT-SC1 (SROT) algorithm parameter summary:
//    Key size    : 128 bits  (ENC_KEY[16])
//    IV size     : 64 bits   (session||seq, each 32-bit big-endian)
//    MAC tag     : 64 bits   (TAG_BYTES 8, truncated HMAC-SHA256)
//    MAC key     : 256 bits  (MAC_KEY[32])
//    MAC scheme  : Encrypt-then-MAC
//    LFSR        : 64-bit Fibonacci, polynomial x^64+x^63+x^61+x^60+1 (primitive)
//    NLFSR       : 64-bit, degree-3 nonlinear feedback
//    S-box       : 4x4 PRESENT-like, DU=4, NL=4 (see collector/sbox_analysis.py)
//    Warm-up     : 64 clock cycles
//    State bytes : 16 (srot_ctx: two uint64_t)
//    Frame hdr   : 12 bytes  ver(1) algo(1) session(4) seq(4) len(2)
//    Platform    : ESP32 (Xtensa LX6, 240 MHz) over IEEE 802.11 Wi-Fi
//
//  Edit this file, then run  python tools/sync_common.py  to copy it into all sketches.
// ============================================================================
#pragma once
#include <stdint.h>

#define FW_VERSION "1.0"

// ---- algorithm ids (also used on the wire) ---------------------------------
#define ALGO_SROT 1
#define ALGO_AES  2

// ---- Wi-Fi / UDP ------------------------------------------------------------
#define WIFI_SSID        "Rolling"
#define WIFI_PASS        "12345678"
#define UDP_DATA_PORT    4210          // leader -> follower encrypted frames
#define UDP_TELEM_PORT   4211          // follower -> leader telemetry; leader -> PC relay; PC HELLO -> leader
#define UDP_ACK_PORT     4212          // follower -> leader ACK (used for RTT)
#define LEADER_IP_OCTETS 192,168,4,1   // ESP32 soft-AP default address

// ---- timing -----------------------------------------------------------------
#define TX_INTERVAL_MS     100         // one tick = one SROT frame + one AES frame (10 Hz)
#define MOVE_INTERVAL_MS   5000        // leader changes movement every 5 s
#define ACK_TIMEOUT_MS     500         // no ACK after this -> RTT recorded as -1
#define FAILSAFE_MS        1000        // follower stops motors if no valid frame for this long
#define MANUAL_FAILSAFE_MS 1500        // leader stops in MANUAL mode if the dashboard stops sending DRIVE keep-alives
#define CTL_REPORT_MS      2000        // leader reports its control state (mode/speed/rate) this often
#define STATS_INTERVAL_MS  5000
#define INFO_INTERVAL_MS   10000
#define JOIN_INTERVAL_MS   2000
#define LCD_INTERVAL_MS    500

// ---- pins (ESP32 DevKit V1 + L298N) ----------------------------------------
#define PIN_IN1 26
#define PIN_IN2 27
#define PIN_IN3 14
#define PIN_IN4 12                     // GPIO12 is a boot-strapping pin: see README
#define PIN_ENA 25
#define PIN_ENB 33
#define LCD_SDA  21
#define LCD_SCL  22
#define LCD_ADDR 0x27                  // 16x2 I2C LCD (some backpacks use 0x3F)
#ifndef LCD_ENABLED
#define LCD_ENABLED 1                  // 0 = run without an LCD
#endif
#define MOTOR_PWM_FREQ 1000
#define MOTOR_SPEED    180             // 0..255
#define MOTOR_LEFT_INVERT  0           // set 1 if a side spins the wrong way
#define MOTOR_RIGHT_INVERT 0

// ---- crypto / frame ---------------------------------------------------------
#ifndef AES_USE_HARDWARE
#define AES_USE_HARDWARE 0             // 0 = compact software AES (fair vs SROT), 1 = ESP32 HW accelerator
#endif
#define TAG_BYTES    8                 // 64-bit truncated HMAC-SHA256 tag (same MAC for BOTH algorithms)
#define HDR_BYTES    12                // ver(1) algo(1) session(4) seq(4) len(2)
#define MAX_PAYLOAD  256
#define MAX_FRAME    (HDR_BYTES + MAX_PAYLOAD + TAG_BYTES)
#define FRAME_VER    1

// Payload sizes rotate every tick so the dataset covers several sizes evenly.
static const uint16_t PAYLOAD_SIZES[] = {16, 32, 64, 128, 256};
#define N_PAYLOAD_SIZES (sizeof(PAYLOAD_SIZES) / sizeof(PAYLOAD_SIZES[0]))

// ---- telemetry --------------------------------------------------------------
#define TELEMETRY_SERIAL 0             // 1 = also print every telemetry JSON line to USB serial

// ---- DEMO KEYS: change for anything beyond a lab test -----------------------
static const uint8_t ENC_KEY[16] = {0x3a,0x91,0xc4,0x07,0xde,0x58,0xb2,0x6f,0x10,0xa9,0x4c,0xe3,0x75,0x2d,0x88,0xf1};
static const uint8_t MAC_KEY[32] = {0x71,0x0c,0xe9,0x35,0xa4,0x1b,0x8f,0xd2,0x5e,0x63,0x97,0x2a,0xc0,0x48,0xb7,0x1d,
                                    0xf3,0x86,0x29,0xae,0x54,0xcb,0x0e,0x92,0x67,0xd8,0x3f,0xa1,0x4b,0xe5,0x7c,0x10};
