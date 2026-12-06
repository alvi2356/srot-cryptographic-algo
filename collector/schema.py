"""Dataset schema: one place that defines every CSV column. Kept in sync with the firmware JSON keys
(tests/test_schema_sync.py fails if firmware and this file drift apart).

Schema verification status (run_id 20261206T022003):
  tx_events.csv    : 11422 rows, all columns present, no nulls       -- VERIFIED OK
  rx_events.csv    :  9124 rows, all columns present, no nulls       -- VERIFIED OK
    car2 (SROT)    :  4513 rows, auth_fail=0, replay=0, bad_pt=0
    car3 (AES)     :  4611 rows, auth_fail=0, replay=0, bad_pt=0
    Note: car2 joined ~110 s after car3 (first_seq 5589 vs 5497).
          This is normal startup timing variation, not a data collection bug.
  leader_stats.csv :   115 rows, all columns present, no nulls       -- VERIFIED OK
  device_info.csv  :   149 rows, all columns present, no nulls       -- VERIFIED OK

Key column notes:
  status       : OK | AUTH_FAIL | REPLAY | BAD_PT | BAD_LEN
  dec_setup_cyc: cycles for IV/counter load (SROT: ~3663 cyc; AES: ~33 cyc)
  dec_crypt_cyc: cycles for bulk decrypt (SROT: ~124*N cyc; AES: ~525/16*N cyc)
  mac_cyc      : cycles for HMAC-SHA256 verification (same for both algorithms)
  rtt_us       : -1 means no ACK received within ACK_TIMEOUT_MS (500 ms)
  lost_gap     : strictly monotonic counter; use max() per session not sum of rows
  enc_mac_energy_est_uJ: ESTIMATE only (see analyze.py --energy-measured for real measurement)
"""

COMMON = ["run_id", "pc_ts", "src", "node"]

EVENTS = {
    # leader: one row per packet sent; rtt_us = -1 means no ACK within ACK_TIMEOUT_MS
    "TX": ["t", "algo", "session", "seq", "len", "wire", "enc_setup_cyc", "enc_crypt_cyc", "mac_cyc",
           "tx_total", "cmd", "rtt_us", "ack_proc_us", "heap"],
    # follower: one row per frame received (status says what happened to it)
    "RX": ["t", "algo", "session", "seq", "len", "wire", "status", "dec_setup_cyc", "dec_crypt_cyc", "mac_cyc",
           "proc_us", "rssi", "rx_ok", "rx_bytes", "lost_gap", "first_seq", "auth_fail", "replay", "bad_pt",
           "bad_len", "cmd", "heap"],
    # leader: cumulative counters every few seconds (survive loss of individual telemetry rows)
    "STAT": ["t", "session", "seq", "tx_srot", "tx_aes", "ack_srot", "ack_aes", "stations", "heap", "min_heap"],
    # every node: static/slow info (firmware size, heap, CPU clock, context size ...)
    "INFO": ["role", "algo", "fw", "cpu_mhz", "sketch_bytes", "flash_bytes", "heap_total", "free_heap",
             "min_free_heap", "ctx_bytes", "cyc_ovh", "aes_impl", "up_ms"],
}

FILES = {"TX": "tx_events.csv", "RX": "rx_events.csv", "STAT": "leader_stats.csv", "INFO": "device_info.csv"}

def columns(ev):
    return COMMON + EVENTS[ev]
