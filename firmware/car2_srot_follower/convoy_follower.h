// ============================================================================
//  Car 2 (SROT follower) / Car 3 (AES-128-CTR follower)
//  Per frame: length check -> HMAC verify -> replay/sequence check -> decrypt -> plaintext
//  validation -> ACK to leader -> drive motors -> telemetry. Fails safe (stops) if the link dies.
// ============================================================================
#pragma once
#include "convoy_common.h"

#ifndef FOLLOWER_ALGO
#error "Define FOLLOWER_ALGO (ALGO_SROT or ALGO_AES) in the .ino"
#endif

static WiFiUDP g_udpData, g_udpTx;
static uint32_t g_cur_session = 0, g_last_seq = 0, g_first_seq = 0;
static bool g_have_seq = false, g_moving = false;
static uint32_t g_rx_ok = 0, g_rx_bytes = 0, g_lost_gap = 0, g_auth_fail = 0, g_replay = 0, g_bad_pt = 0, g_bad_len = 0;
static uint32_t g_last_valid_ms = 0;
static uint8_t g_cmd = CMD_STOP;

static void telem_transport(const char* json, size_t n) {
  if (WiFi.status() != WL_CONNECTED) return;
  g_udpTx.beginPacket(IPAddress(LEADER_IP_OCTETS), UDP_TELEM_PORT);
  g_udpTx.write((const uint8_t*)json, n);
  g_udpTx.endPacket();
}

static void emit_rx(const char* status, uint32_t session, uint32_t seq, uint16_t len, uint16_t wire,
                    uint32_t dec_setup, uint32_t dec_crypt, uint32_t mac_cyc, uint32_t proc_us) {
  char js[640];
  snprintf(js, sizeof js,
    "{\"ev\":\"RX\",\"src\":\"ESP32\",\"node\":\"" NODE_NAME "\",\"t\":%lu,\"algo\":\"%s\",\"session\":%lu,\"seq\":%lu,"
    "\"len\":%u,\"wire\":%u,\"status\":\"%s\",\"dec_setup_cyc\":%lu,\"dec_crypt_cyc\":%lu,\"mac_cyc\":%lu,\"proc_us\":%lu,"
    "\"rssi\":%d,\"rx_ok\":%lu,\"rx_bytes\":%lu,\"lost_gap\":%lu,\"first_seq\":%lu,\"auth_fail\":%lu,\"replay\":%lu,"
    "\"bad_pt\":%lu,\"bad_len\":%lu,\"cmd\":%u,\"heap\":%lu}",
    (unsigned long)millis(), algo_name(FOLLOWER_ALGO), (unsigned long)session, (unsigned long)seq,
    (unsigned)len, (unsigned)wire, status, (unsigned long)dec_setup, (unsigned long)dec_crypt, (unsigned long)mac_cyc, (unsigned long)proc_us,
    (int)WiFi.RSSI(), (unsigned long)g_rx_ok, (unsigned long)g_rx_bytes, (unsigned long)g_lost_gap, (unsigned long)g_first_seq,
    (unsigned long)g_auth_fail, (unsigned long)g_replay, (unsigned long)g_bad_pt, (unsigned long)g_bad_len,
    (unsigned)g_cmd, (unsigned long)ESP.getFreeHeap());
  telem_emit(js);
}

static void send_ack(uint32_t session, uint32_t seq, uint32_t proc_us) {
  uint8_t ack[14];
  ack[0] = 'A'; ack[1] = FOLLOWER_ALGO; put_be32(ack + 2, session); put_be32(ack + 6, seq); put_be32(ack + 10, proc_us);
  g_udpTx.beginPacket(IPAddress(LEADER_IP_OCTETS), UDP_ACK_PORT);
  g_udpTx.write(ack, sizeof ack);
  g_udpTx.endPacket();
}

static void handle_frame(const uint8_t* f, int n, uint32_t t_rx_us) {
  static uint8_t pt[MAX_PAYLOAD];
  if (n < HDR_BYTES + TAG_BYTES || f[0] != FRAME_VER) { g_bad_len++; emit_rx("BAD_LEN", 0, 0, 0, (uint16_t)n, 0, 0, 0, 0); return; }
  if (f[1] != FOLLOWER_ALGO) return;                                   // not for this follower
  uint32_t session = get_be32(f + 2), seq = get_be32(f + 6);
  uint16_t len = ((uint16_t)f[10] << 8) | f[11];
  if (len < 16 || len > MAX_PAYLOAD || n != HDR_BYTES + len + TAG_BYTES) {
    g_bad_len++; emit_rx("BAD_LEN", session, seq, len, (uint16_t)n, 0, 0, 0, 0); return;
  }

  uint8_t tag[TAG_BYTES];
  uint32_t mac_cyc = mac_compute(f, HDR_BYTES + len, tag);             // verify BEFORE any decryption
  if (!tag_equal(tag, f + HDR_BYTES + len)) {
    g_auth_fail++; emit_rx("AUTH_FAIL", session, seq, len, (uint16_t)n, 0, 0, mac_cyc, 0); return;
  }

  bool fresh;                                                          // anti-replay (only for authentic frames)
  if (!g_have_seq || session > g_cur_session) fresh = true;
  else if (session < g_cur_session) fresh = false;
  else fresh = seq > g_last_seq;
  if (!fresh) { g_replay++; emit_rx("REPLAY", session, seq, len, (uint16_t)n, 0, 0, mac_cyc, 0); return; }

  uint8_t nonce[8]; make_nonce(nonce, session, seq);
  CryptoTime ct = crypto_run(FOLLOWER_ALGO, nonce, f + HDR_BYTES, pt, len);

  uint8_t cmd, speed;
  if (!payload_check(pt, len, seq, &cmd, &speed)) {
    g_bad_pt++; emit_rx("BAD_PT", session, seq, len, (uint16_t)n, ct.setup, ct.crypt, mac_cyc, 0); return;
  }

  if (!g_have_seq || session > g_cur_session) { g_cur_session = session; g_first_seq = seq; g_have_seq = true; }
  else if (seq > g_last_seq + 1) g_lost_gap += seq - g_last_seq - 1;
  g_last_seq = seq;
  g_rx_ok++; g_rx_bytes += len;

  uint32_t proc_us = micros() - t_rx_us;
  send_ack(session, seq, proc_us);

  g_cmd = cmd;
  motors_apply(cmd, speed);
  g_moving = (cmd != CMD_STOP);
  g_last_valid_ms = millis();
  emit_rx("OK", session, seq, len, (uint16_t)n, ct.setup, ct.crypt, mac_cyc, proc_us);
}

static bool g_udp_bound = false;   // track whether UDP socket is open

static void follower_setup() {
  Serial.begin(115200);
  crypto_boot();
  motors_init();
  lcd_start();
  g_sketch_bytes = ESP.getSketchSize();
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  // Wait up to 10 s for initial connection so UDP binds on a live interface.
  Serial.printf("[%s] connecting to '%s'", NODE_NAME, WIFI_SSID);
  uint32_t t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 10000) {
    delay(250);
    Serial.print(".");
  }
  Serial.println();
  if (WiFi.status() == WL_CONNECTED) {
    g_udpData.begin(UDP_DATA_PORT);
    g_udpTx.begin(UDP_ACK_PORT);        // also open TX socket now
    g_udp_bound = true;
    Serial.printf("[%s] WiFi up, IP=%s, UDP bound on port %d\n", NODE_NAME,
                  WiFi.localIP().toString().c_str(), UDP_DATA_PORT);
  } else {
    Serial.printf("[%s] WiFi not up yet, will retry in loop\n", NODE_NAME);
  }
  Serial.printf("[%s] %s follower, cpu=%luMHz, cyc_ovh=%lu, sketch=%lu B\n", NODE_NAME, algo_name(FOLLOWER_ALGO),
                (unsigned long)ESP.getCpuFreqMHz(), (unsigned long)g_cyc_ovh, (unsigned long)g_sketch_bytes);
}

static void follower_loop() {
  static uint32_t last_join = 0, last_info = 0, last_lcd = 0, last_print = 0, last_reconn = 0;
  uint32_t now = millis();
  bool up = (WiFi.status() == WL_CONNECTED);

  // Bind UDP socket the first time we get a connection (or after a reconnect).
  if (up && !g_udp_bound) {
    g_udpData.stop();
    g_udpTx.stop();
    delay(10);
    g_udpData.begin(UDP_DATA_PORT);
    g_udpTx.begin(UDP_ACK_PORT);
    g_udp_bound = true;
    last_join = 0;                       // force immediate JOIN announcement
    Serial.printf("[%s] UDP re-bound on port %d, IP=%s\n", NODE_NAME,
                  UDP_DATA_PORT, WiFi.localIP().toString().c_str());
  }
  if (!up && g_udp_bound) {
    g_udp_bound = false;                 // mark as unbound so we re-bind on reconnect
  }

  if (g_udp_bound) {
    int n = g_udpData.parsePacket();
    if (n > 0) {
      uint32_t t_rx_us = micros();
      static uint8_t buf[MAX_FRAME + 16];
      int r = g_udpData.read(buf, sizeof buf);
      if (n > (int)sizeof buf) { g_bad_len++; emit_rx("BAD_LEN", 0, 0, 0, (uint16_t)n, 0, 0, 0, 0); }
      else if (r > 0) handle_frame(buf, r, t_rx_us);
    }
  }

  if (g_moving && (now - g_last_valid_ms) > FAILSAFE_MS) { motors_apply(CMD_STOP, 0); g_moving = false; g_cmd = CMD_STOP; }

  if (!up && now - last_reconn > 5000) { last_reconn = now; WiFi.reconnect(); }

  if (up && now - last_join >= JOIN_INTERVAL_MS) {
    last_join = now;
    char js[160];
    snprintf(js, sizeof js, "{\"ev\":\"JOIN\",\"src\":\"ESP32\",\"node\":\"" NODE_NAME "\",\"algo\":\"%s\",\"t\":%lu}",
             algo_name(FOLLOWER_ALGO), (unsigned long)now);
    telem_emit(js);
  }
  if (up && now - last_info >= INFO_INTERVAL_MS) { last_info = now; send_info("follower", algo_name(FOLLOWER_ALGO)); }

  if (now - last_lcd >= LCD_INTERVAL_MS) {
    last_lcd = now;
    char a[24], b[24];
    snprintf(a, sizeof a, "%s %s %-5s", NODE_NAME, FOLLOWER_ALGO == ALGO_SROT ? "SROT" : "AES ", cmd_name(g_cmd));
    snprintf(b, sizeof b, "ok%lu L%lu F%lu", (unsigned long)g_rx_ok, (unsigned long)g_lost_gap,
             (unsigned long)(g_auth_fail + g_replay + g_bad_pt));
    lcd_set(up ? a : "WiFi down", up ? b : "reconnecting");
  }
  if (now - last_print >= 5000) {
    last_print = now;
    Serial.printf("[%s] wifi=%d rssi=%d ok=%lu lost=%lu auth_fail=%lu replay=%lu bad_pt=%lu bad_len=%lu\n", NODE_NAME,
                  up, up ? WiFi.RSSI() : 0, (unsigned long)g_rx_ok, (unsigned long)g_lost_gap, (unsigned long)g_auth_fail,
                  (unsigned long)g_replay, (unsigned long)g_bad_pt, (unsigned long)g_bad_len);
  }
  yield();
}
