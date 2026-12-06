// ============================================================================
//  Car 1 - LEADER
//  * soft-AP "Rolling"; changes movement every MOVE_INTERVAL_MS
//  * every TX_INTERVAL_MS sends the SAME plaintext twice: SROT frame -> SROT follower,
//    AES-128-CTR frame -> AES follower (order alternates each tick to cancel ordering bias)
//  * measures encrypt/MAC cycles, measures RTT from follower ACKs (single clock = accurate)
//  * relays follower telemetry to the PC (PC announces itself with a "HELLO" datagram)
// ============================================================================
#pragma once
#include "convoy_common.h"
#include <Preferences.h>
#include "convoy_ctrl.h"

static WiFiUDP g_udpData, g_udpAck, g_udpTel;
static IPAddress g_pcIP;
static bool g_pcKnown = false, g_info_now = false;
static IPAddress g_fIP[3];
static bool g_fKnown[3] = {false, false, false};

static uint32_t g_session = 0, g_seq = 0, g_epoch = 0;
static uint8_t g_cmd = CMD_STOP, g_move_idx = 0;
static uint32_t g_tx_total[3] = {0, 0, 0}, g_ack_total[3] = {0, 0, 0};
static const uint8_t MOVE_PLAN[] = {CMD_FWD, CMD_LEFT, CMD_FWD, CMD_RIGHT, CMD_BACK, CMD_STOP};

// ---- control state (changed by authenticated dashboard commands) ----
static uint8_t  g_mode = 0;                         // 0 = AUTO (5 s plan), 1 = MANUAL (dashboard drives)
static uint8_t  g_speed = MOTOR_SPEED;
static uint32_t g_tx_interval_ms = TX_INTERVAL_MS;
static bool     g_tx_on = true;
static uint32_t g_last_move_ms = 0, g_last_drive_ms = 0;
static unsigned long long g_ctl_last = 0;
static uint32_t g_ctl_ok = 0, g_ctl_rej = 0;
static const char* g_ctl_result = "BOOT";
static void leader_set_move(uint8_t idx);           // defined below

struct Pending {
  bool used; uint8_t algo; uint32_t session, seq, sent_ms, sent_us, t_ms;
  uint16_t len, wire; uint32_t enc_setup, enc_crypt, mac, tx_total; uint8_t cmd;
};
static Pending g_pend[32];

static void telem_transport(const char* json, size_t n) {
  if (!g_pcKnown) return;
  g_udpTel.beginPacket(g_pcIP, UDP_TELEM_PORT);
  g_udpTel.write((const uint8_t*)json, n);
  g_udpTel.endPacket();
}

static void emit_tx(const Pending& p, long rtt_us, unsigned long proc_us) {
  char js[560];
  snprintf(js, sizeof js,
    "{\"ev\":\"TX\",\"src\":\"ESP32\",\"node\":\"" NODE_NAME "\",\"t\":%lu,\"algo\":\"%s\",\"session\":%lu,\"seq\":%lu,"
    "\"len\":%u,\"wire\":%u,\"enc_setup_cyc\":%lu,\"enc_crypt_cyc\":%lu,\"mac_cyc\":%lu,\"tx_total\":%lu,"
    "\"cmd\":%u,\"rtt_us\":%ld,\"ack_proc_us\":%lu,\"heap\":%lu}",
    (unsigned long)p.t_ms, algo_name(p.algo), (unsigned long)p.session, (unsigned long)p.seq,
    (unsigned)p.len, (unsigned)p.wire, (unsigned long)p.enc_setup, (unsigned long)p.enc_crypt, (unsigned long)p.mac,
    (unsigned long)p.tx_total, (unsigned)p.cmd, rtt_us, proc_us, (unsigned long)ESP.getFreeHeap());
  telem_emit(js);
}

static int pending_alloc() {
  for (int i = 0; i < 32; i++) if (!g_pend[i].used) return i;
  int oldest = 0;                                     // table full: evict oldest as "no ACK"
  for (int i = 1; i < 32; i++) if (g_pend[i].sent_ms < g_pend[oldest].sent_ms) oldest = i;
  emit_tx(g_pend[oldest], -1, 0); g_pend[oldest].used = false;
  return oldest;
}

static void leader_send(uint8_t algo, uint32_t seq, const uint8_t* pt, uint16_t len) {
  if (!g_fKnown[algo]) return;                         // follower has not announced itself yet
  static uint8_t frame[MAX_FRAME];
  uint8_t nonce[8]; make_nonce(nonce, g_session, seq);
  frame_header(frame, algo, g_session, seq, len);
  CryptoTime ct = crypto_run(algo, nonce, pt, frame + HDR_BYTES, len);
  uint32_t mac_cyc = mac_compute(frame, HDR_BYTES + len, frame + HDR_BYTES + len);
  size_t wire = HDR_BYTES + len + TAG_BYTES;

  g_udpData.beginPacket(g_fIP[algo], UDP_DATA_PORT);
  g_udpData.write(frame, wire);
  g_udpData.endPacket();
  uint32_t sent_us = micros();

  g_tx_total[algo]++;
  int i = pending_alloc();
  Pending& p = g_pend[i];
  p.used = true; p.algo = algo; p.session = g_session; p.seq = seq; p.sent_ms = millis(); p.sent_us = sent_us; p.t_ms = p.sent_ms;
  p.len = len; p.wire = (uint16_t)wire; p.enc_setup = ct.setup; p.enc_crypt = ct.crypt; p.mac = mac_cyc;
  p.tx_total = g_tx_total[algo]; p.cmd = g_cmd;
}

static void leader_tick() {
  g_seq++;
  uint16_t len = PAYLOAD_SIZES[g_seq % N_PAYLOAD_SIZES];
  static uint8_t pt[MAX_PAYLOAD];
  payload_build(pt, len, g_cmd, g_speed, g_seq, g_epoch);
  uint8_t first  = (g_seq & 1) ? ALGO_AES  : ALGO_SROT;
  uint8_t second = (g_seq & 1) ? ALGO_SROT : ALGO_AES;
  leader_send(first, g_seq, pt, len);
  leader_send(second, g_seq, pt, len);
}

static void leader_poll_acks() {
  while (g_udpAck.parsePacket() > 0) {
    uint32_t now_us = micros();
    uint8_t b[32];
    int r = g_udpAck.read(b, sizeof b);
    if (r < 14 || b[0] != 'A') continue;
    uint8_t algo = b[1]; uint32_t session = get_be32(b + 2), seq = get_be32(b + 6), proc = get_be32(b + 10);
    for (int i = 0; i < 32; i++) {
      Pending& p = g_pend[i];
      if (p.used && p.algo == algo && p.seq == seq && p.session == session) {
        emit_tx(p, (long)(now_us - p.sent_us), (unsigned long)proc);
        if (algo <= ALGO_AES) g_ack_total[algo]++;
        p.used = false;
        break;
      }
    }
  }
}

static void leader_expire_pending() {
  uint32_t now = millis();
  for (int i = 0; i < 32; i++)
    if (g_pend[i].used && (now - g_pend[i].sent_ms) > ACK_TIMEOUT_MS) { emit_tx(g_pend[i], -1, 0); g_pend[i].used = false; }
}

static void emit_ctl() {
  char js[360];
  snprintf(js, sizeof js,
    "{\"ev\":\"CTL\",\"src\":\"ESP32\",\"node\":\"" NODE_NAME "\",\"t\":%lu,\"mode\":\"%s\",\"cmd\":\"%s\","
    "\"speed\":%u,\"tx_hz\":%lu,\"tx_on\":%d,\"last\":\"%s\",\"ok\":%lu,\"rej\":%lu}",
    (unsigned long)millis(), g_mode ? "MANUAL" : "AUTO", cmd_name(g_cmd), (unsigned)g_speed,
    (unsigned long)(1000 / g_tx_interval_ms), g_tx_on ? 1 : 0, g_ctl_result, (unsigned long)g_ctl_ok, (unsigned long)g_ctl_rej);
  telem_emit(js);
}

static void leader_handle_ctrl(char* buf) {
  convoy_ctrl_msg m;
  convoy_ctrl_status st = convoy_ctrl_parse(buf, MAC_KEY, sizeof(MAC_KEY), g_ctl_last, &m);
  if (st != CONVOY_CTRL_OK) {                                   // unauthenticated / stale / malformed: no state change
    g_ctl_rej++;
    g_ctl_result = st == CONVOY_CTRL_BAD_TAG ? "BAD_TAG" : st == CONVOY_CTRL_REPLAY ? "REPLAY" :
                   st == CONVOY_CTRL_BAD_FORMAT ? "BAD_FORMAT" : st == CONVOY_CTRL_BAD_VERB ? "BAD_VERB" : "BAD_ARG";
    emit_ctl();
    return;
  }
  g_ctl_last = m.counter; g_ctl_ok++; g_ctl_result = "OK";
  if (!strcmp(m.verb, "MODE")) {
    g_mode = (uint8_t)m.arg;
    if (g_mode == 0) leader_set_move(g_move_idx);               // back to the automatic plan
    else { g_cmd = CMD_STOP; g_epoch++; g_last_drive_ms = millis(); motors_apply(CMD_STOP, 0); }   // entering MANUAL: stop first
  } else if (!strcmp(m.verb, "DRIVE")) {
    if (g_mode != 1 || g_cmd != (uint8_t)m.arg) g_epoch++;
    g_mode = 1; g_cmd = (uint8_t)m.arg; g_last_drive_ms = millis();
    motors_apply(g_cmd, g_speed);
  } else if (!strcmp(m.verb, "SPEED")) {
    g_speed = (uint8_t)m.arg; motors_apply(g_cmd, g_speed);
  } else if (!strcmp(m.verb, "RATE")) {
    g_tx_interval_ms = 1000 / (uint32_t)m.arg;
  } else if (!strcmp(m.verb, "TX")) {
    g_tx_on = (m.arg != 0);
  } else if (!strcmp(m.verb, "STOP")) {
    g_mode = 1; g_cmd = CMD_STOP; g_epoch++; motors_apply(CMD_STOP, 0);
  }
  emit_ctl();
}

static void leader_poll_telemetry() {
  static char buf[768];
  while (g_udpTel.parsePacket() > 0) {
    int r = g_udpTel.read((uint8_t*)buf, sizeof(buf) - 1);
    if (r <= 0) continue;
    buf[r] = 0;
    IPAddress from = g_udpTel.remoteIP();
    if (strncmp(buf, "CTRL|", 5) == 0) { leader_handle_ctrl(buf); continue; }   // signed control command from the dashboard
    if (strncmp(buf, "HELLO", 5) == 0) {                      // PC announcing itself
      if (!g_pcKnown || !(g_pcIP == from)) { g_pcIP = from; g_pcKnown = true; g_info_now = true; }
      continue;
    }
    if (strstr(buf, "\"ev\":\"JOIN\"")) {                      // follower announcing its IP + algorithm
      uint8_t a = strstr(buf, "\"algo\":\"SROT\"") ? ALGO_SROT : (strstr(buf, "\"algo\":\"AES128CTR\"") ? ALGO_AES : 0);
      if (a) { g_fIP[a] = from; g_fKnown[a] = true; }
    }
    telem_transport(buf, (size_t)r);                           // relay verbatim to the PC
  }
}

static void leader_set_move(uint8_t idx) {
  g_move_idx = idx % sizeof(MOVE_PLAN);
  g_cmd = MOVE_PLAN[g_move_idx];
  g_epoch++;
  g_last_move_ms = millis();
  motors_apply(g_cmd, g_speed);
}

static void leader_setup() {
  Serial.begin(115200);
  crypto_boot();
  motors_init();
  lcd_start();
  g_sketch_bytes = ESP.getSketchSize();

  Preferences prefs;                                           // boot counter => session id => nonces never repeat across reboots
  prefs.begin("convoy", false);
  g_session = prefs.getUInt("boot", 0) + 1;
  prefs.putUInt("boot", g_session);
  prefs.end();

  WiFi.mode(WIFI_AP);
  WiFi.softAP(WIFI_SSID, WIFI_PASS);
  delay(300);
  g_udpTel.begin(UDP_TELEM_PORT);
  g_udpAck.begin(UDP_ACK_PORT);
  Serial.printf("[leader] AP '%s' up, session=%lu, cpu=%luMHz, cyc_ovh=%lu\n", WIFI_SSID,
                (unsigned long)g_session, (unsigned long)ESP.getCpuFreqMHz(), (unsigned long)g_cyc_ovh);
  leader_set_move(0);
}

static void leader_loop() {
  static uint32_t last_tx = 0, last_stats = 0, last_info = 0, last_lcd = 0, last_print = 0, last_ctl = 0;
  uint32_t now = millis();

  if (g_mode == 0 && now - g_last_move_ms >= MOVE_INTERVAL_MS) leader_set_move(g_move_idx + 1);

  if (g_mode == 1 && g_cmd != CMD_STOP && now - g_last_drive_ms > MANUAL_FAILSAFE_MS) {   // dashboard went silent
    g_cmd = CMD_STOP; g_epoch++; motors_apply(CMD_STOP, 0); g_ctl_result = "FAILSAFE"; emit_ctl();
  }

  if (g_tx_on && now - last_tx >= g_tx_interval_ms) {
    last_tx = (now - last_tx > 2 * g_tx_interval_ms) ? now : last_tx + g_tx_interval_ms;
    leader_tick();
  }

  leader_poll_acks();
  leader_poll_telemetry();
  leader_expire_pending();

  if (g_pcKnown && (g_info_now || now - last_info >= INFO_INTERVAL_MS)) {
    g_info_now = false; last_info = now; send_info("leader", "SROT+AES128CTR"); emit_ctl();
  }
  if (g_pcKnown && now - last_ctl >= CTL_REPORT_MS) { last_ctl = now; emit_ctl(); }
  if (g_pcKnown && now - last_stats >= STATS_INTERVAL_MS) {
    last_stats = now;
    char js[400];
    snprintf(js, sizeof js,
      "{\"ev\":\"STAT\",\"src\":\"ESP32\",\"node\":\"" NODE_NAME "\",\"t\":%lu,\"session\":%lu,\"seq\":%lu,"
      "\"tx_srot\":%lu,\"tx_aes\":%lu,\"ack_srot\":%lu,\"ack_aes\":%lu,\"stations\":%d,\"heap\":%lu,\"min_heap\":%lu}",
      (unsigned long)now, (unsigned long)g_session, (unsigned long)g_seq,
      (unsigned long)g_tx_total[ALGO_SROT], (unsigned long)g_tx_total[ALGO_AES],
      (unsigned long)g_ack_total[ALGO_SROT], (unsigned long)g_ack_total[ALGO_AES],
      (int)WiFi.softAPgetStationNum(), (unsigned long)ESP.getFreeHeap(), (unsigned long)ESP.getMinFreeHeap());
    telem_emit(js);
  }
  if (now - last_lcd >= LCD_INTERVAL_MS) {
    last_lcd = now;
    char a[24], b[24];
    snprintf(a, sizeof a, "LEAD %-5s %c#%lu", cmd_name(g_cmd), g_mode ? 'M' : 'A', (unsigned long)g_seq);
    snprintf(b, sizeof b, "S%lu A%lu %s", (unsigned long)g_ack_total[ALGO_SROT], (unsigned long)g_ack_total[ALGO_AES],
             (g_fKnown[ALGO_SROT] && g_fKnown[ALGO_AES]) ? (g_pcKnown ? "PC+" : "F+") : "wait");
    lcd_set(a, b);
  }
  if (now - last_print >= 5000) {
    last_print = now;
    Serial.printf("[leader] seq=%lu cmd=%s followers(SROT=%d,AES=%d) pc=%d tx(S=%lu,A=%lu) ack(S=%lu,A=%lu)\n",
      (unsigned long)g_seq, cmd_name(g_cmd), g_fKnown[ALGO_SROT], g_fKnown[ALGO_AES], g_pcKnown,
      (unsigned long)g_tx_total[ALGO_SROT], (unsigned long)g_tx_total[ALGO_AES],
      (unsigned long)g_ack_total[ALGO_SROT], (unsigned long)g_ack_total[ALGO_AES]);
  }
  yield();
}
