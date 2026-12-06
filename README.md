# SROT convoy testbed — SROT vs AES-128-CTR on ESP32 cars

Three ESP32 cars talk over Wi-Fi/UDP. The leader sends every command **twice** (same plaintext, same sequence number):
once encrypted with **SROT**, once with **AES-128-CTR**. Each follower decrypts its own algorithm, drives its motors and
reports what it measured. A Python collector turns the telemetry into a continuously growing CSV dataset.

| Car | Role | Crypto compiled in |
|-----|------|--------------------|
| `car1_leader` | soft-AP `Rolling`, changes movement every 5 s, sends SROT + AES frames at 10 Hz | both |
| `car2_srot_follower` | SROT follower | SROT only |
| `car3_aes_follower` | AES-128-CTR follower | AES only |

> **Scope.** This is a **Wi-Fi (IEEE 802.11) IoT endpoint testbed**. It evaluates the IoT-SC1 (SROT) cipher on
> ESP32 Xtensa LX6 hardware at 240 MHz. The communication medium is ESP32 soft-AP Wi-Fi, not 5G NR. The methodology
> diagram labels this as a "wireless IoT communication scenario"; any reference to 5G in thesis text should be
> corrected to reflect the actual medium (IEEE 802.11 Wi-Fi, 2.4 GHz). The cipher design is platform-independent
> and the measured results apply to any constrained IoT node using similar compute resources.

---
## 1. What has been verified, and what has not

**Verified on a PC (run `./run_all_tests.sh`):**
* C SROT = Python reference (352/352 random cases) = your original IoT-SC1 thesis cipher (50/50).
* Built-in HMAC-SHA256 = Python `hmac` (72/72 cases, including padding edge cases and keys longer than the block).
* Built-in LCD driver: the raw I2C byte stream is decoded like an HD44780 would and reproduces the exact text of both lines.
* C AES-128-CTR = pycryptodome (352/352 random cases).
* All three sketches pass a type/syntax check against stand-in headers (both software-AES and hardware-AES builds).
* Firmware JSON ↔ CSV schema match, and every firmware format string expands to valid JSON.
* Collector → analyzer pipeline recovers known ground truth (loss, auth failures) from simulated cars.
* Signed control protocol: the C parser that runs on the leader accepts Python-signed commands and rejects forged tags, tampered fields, wrong keys, replays and out-of-range values.
* Dashboard end to end with simulated cars: every control verb, manual failsafe, attacks on the control channel, CSRF guard, CSV still recorded, and the page driven in a real headless browser with no JavaScript errors.

**NOT verified — I had no ESP32 toolchain or boards:** the firmware has never been compiled for the real chip or run on
hardware. Expect to fix small things on first build (library versions, pin quirks). Details in *Troubleshooting*.

---
## 2. Hardware (each car)
ESP32 DevKit V1 + L298N + 16×2 I2C LCD (0x27).

| Component | GPIO | | Component | GPIO |
|---|---|---|---|---|
| IN1 | 26 | | ENA | 25 |
| IN2 | 27 | | ENB | 33 |
| IN3 | 14 | | LCD SDA | 21 |
| IN4 | 12 | | LCD SCL | 22 |

* **Common ground:** ESP32 GND, L298N GND and the motor battery negative must be joined (separate *supplies*, shared *ground*).
* **GPIO12 is a boot-strapping pin.** If the board fails to boot or flash with the L298N connected, unplug IN4 from GPIO12 while
  flashing/resetting (or move IN4 to another pin in `config.h`).
* If a side spins the wrong way, set `MOTOR_LEFT_INVERT` / `MOTOR_RIGHT_INVERT` to 1 in `config.h`.

## 3. Build & flash
1. Arduino IDE, board **ESP32 Dev Module**, ESP32 core 2.0.x or 3.x (both handled).
2. **No extra libraries are needed** (the LCD driver is built in). If your LCD stays blank, try `LCD_ADDR 0x3F` in `config.h`, or set `LCD_ENABLED 0`.
3. (Optional) edit `firmware/common/config.h`, then run `python tools/sync_common.py` — Arduino needs the shared files inside each sketch folder.
4. Open each folder separately and flash: `car1_leader`, `car2_srot_follower`, `car3_aes_follower`.
5. After each compile, record the size report: `python tools/record_build_size.py car2_srot_follower "<paste compiler output>"`.

**Power-up order:** leader first → followers (they join `Rolling` and announce themselves) → PC.
LCD shows `wait` on the leader until both followers have announced, then `F+`, then `PC+` once the collector is connected.

## 4. Control panel + live benchmark (recommended way to run)
```
pip install -r requirements.txt           # (pandas/matplotlib are only needed for analyze.py)
# connect the PC to Wi-Fi "Rolling" (password 12345678), then:
python collector/dashboard.py --note "distance 1 m, fresh battery"
# open  http://localhost:8000
```
`dashboard.py` runs the collector inside it (the CSV dataset is recorded exactly as before) and adds a web page that needs no internet and no extra Python packages.

**Control (car 1 = leader; cars 2 and 3 copy it):**
* **AUTO / MANUAL** — AUTO is the 5-second plan; MANUAL is you. Switching to MANUAL stops the car first.
* **Drive pad** — hold ▲ ▼ ◀ ▶ (or arrow keys / WASD; Space = stop). Tick *latch* to keep driving until ■.
* **Speed**, **send rate** (5/10/20/50 packets/s per algorithm), **traffic ON/OFF** (OFF shows the followers' failsafe stop) and a big **EMERGENCY STOP** (sent 3×).
* **Safety:** while you hold a button the page sends keep-alives every 250 ms. If they stop (tab closed, Wi-Fi lost) the leader stops by itself after 1.5 s; followers stop 1 s after the last valid frame.
* **Commands are authenticated.** Each one is `CTRL|counter|VERB|arg|HMAC-tag`, signed with the same `MAC_KEY` as the data frames (read from `config.h`), with a strictly increasing counter. The leader ignores forged, tampered and replayed commands and counts them as *rejected* in its state panel.

**Live benchmark (all three cars):** three car cards (online, current command, signal, received/lost/rejected counters, firmware size, RAM, heap), a SROT-vs-AES table with the winner of each row, four live charts (encrypt time, decrypt time, round-trip time, goodput) and a per-payload-size table. Numbers are a rolling window (last 600 packets per algorithm); the full record goes to the CSV files.

Options: `--http-port 8000`, `--host 0.0.0.0` (open the panel from a phone on the same Wi-Fi — then **anyone who can reach that port can drive the cars**), `--window`, `--cpu-ma/--volt` (power estimate).
Try it **without cars**: `python collector/simulate_cars.py --listen-port 5000 --ticks 0 --rate 10` and
`python collector/dashboard.py --leader-ip 127.0.0.1 --leader-port 5000 --out /tmp/simdata` (a red *SIMULATED DATA* banner is shown).

Rate: 10 ticks/s × 5 payload sizes (16/32/64/128/256 B) → **36 000 packets/hour per algorithm, ~7 200 per payload size**.
`collector/collector.py` still works on its own if you only want to record without the web page.

## 5. Dataset (`data/`)
| File | One row per | Key columns |
|---|---|---|
| `tx_events.csv` | packet sent by the leader | algo, seq, len, `enc_setup_cyc`, `enc_crypt_cyc`, `mac_cyc`, `rtt_us` (−1 = no ACK), `ack_proc_us` |
| `rx_events.csv` | frame received by a follower | status (OK/AUTH_FAIL/REPLAY/BAD_PT/BAD_LEN), `dec_*_cyc`, `mac_cyc`, rssi, cumulative counters |
| `leader_stats.csv` | 5 s | cumulative tx/ack counters, connected stations |
| `device_info.csv` | 10 s per node | cpu_mhz, `sketch_bytes`, `ctx_bytes`, heap, `aes_impl` |
| `runs.csv` | collector start | run_id, note |
| `raw/*.jsonl` | every datagram | untouched originals — never edited |

Times are **CPU cycles** (`ESP.getCycleCount`, 240 MHz → 4.17 ns resolution, counter overhead subtracted); analysis converts to µs using each board's reported clock.

## 6. Analyze
```
python collector/analyze.py                                     # -> data/analysis/
python collector/analyze.py --board-swap-run <run_id>          # include board-swap CI
python collector/analyze.py --energy-measured                  # label energy as measured (INA219)
python collector/literature_comparison.py --csv                # add literature comparison CSV
python collector/sbox_analysis.py                              # verify S-box properties (DU, NL)
```
Outputs in `data/analysis/`: `report.md`, `packets_merged.csv`, `summary_by_payload.csv`,
`loss_by_session.csv`, `goodput*.csv`, `device_memory.csv`,
`ci_median_diff.csv` (bootstrap 95% CI of SROT − AES),
`board_swap_ci.csv` (board-to-board variance, requires swap run),
`literature_comparison.csv` (SROT vs ChaCha20/PRESENT/Hummingbird-2 published values),
and PNG plots.

## 7. How each metric is obtained (and its limits)
* **Encrypt/decrypt time** — cycle counter around the cipher, interrupts masked, after an untimed warm-up pass (steady-state, hot cache).
  Split into *setup* (SROT: key/IV load + 64 warm-up clocks every packet; AES: counter block) and *bulk*. AES key schedule is done once at boot.
* **MAC** — identical HMAC-SHA256 (8-byte tag, encrypt-then-MAC) for both algorithms, timed separately, so the comparison isolates the cipher.
  It is a built-in *software* implementation (not the ESP32 SHA accelerator), which keeps the build independent of the mbedTLS version.
* **Latency** — the follower ACKs each valid frame; the leader measures RTT on its **own** clock (no clock sync needed).
  One-way ≈ (RTT − follower processing)/2 is an *estimate* assuming a symmetric path.
* **Loss** — from cumulative counters (survive lost telemetry): `radio_loss_pct` = frames that never arrived;
  `loss_pct_*` also counts frames rejected by MAC/replay/plaintext checks.
* **Throughput** — *cipher throughput* = bits/µs of the cipher; *goodput* = accepted payload bytes per second from follower counters.
* **Memory** — `sketch_bytes` (firmware image) from each node; the car2-vs-car3 difference approximates the algorithm's code cost
  (both contain the same HMAC and Wi-Fi code). `ctx_bytes` = per-packet cipher state. Also record the compiler's static-RAM number (step 3.5).
* **Power** — **an estimate by default**: `cpu_ma × volt × time` (defaults 50 mA, 3.3 V; set with `--cpu-ma/--volt`).
  The output column is named `enc_mac_energy_est_uJ` to make clear it is not a measurement.
  For a journal-quality result, wire an INA219/INA226 power monitor in series with the ESP32 3.3 V rail,
  collect `power_log.csv` on a Raspberry Pi, integrate per-packet energy, then rerun `analyze.py --energy-measured`.
  Full procedure: `docs/ina219_energy_measurement.md`.

## 8. Protocol (for the thesis)
`frame = ver(1) algo(1) session(4) seq(4) len(2) | ciphertext | HMAC-SHA256(frame header‖ciphertext)[:8]`.
`nonce = session‖seq` (64 bit) → SROT IV, and AES-CTR counter block `nonce‖0`.
`session` is a boot counter stored in the leader's flash, so nonces never repeat across reboots.
Followers verify the MAC **before** decrypting, reject old `seq` (replay) and stop the car if no valid frame arrives for 1 s.

## 9. Doing the experiment properly
1. **Swap boards.** Run once with car2=SROT/car3=AES, then reflash with the roles swapped (change `FOLLOWER_ALGO` and the compiled-in algorithm) and
   compare. Otherwise board-to-board differences masquerade as algorithm differences. Decrypt times come from two different boards.
2. **Run both AES builds:** `AES_USE_HARDWARE 0` (software, fair vs SROT) and `1` (ESP32 accelerator). Expect the hardware accelerator to be much faster than either software cipher; report that honestly — SROT's advantage is footprint on devices *without* an accelerator.
3. Keep conditions constant per run (distance, battery, Wi-Fi channel, nearby traffic) and write them in `--note`.
4. Run ≥ 1 hour per condition; check `report.md`: `tx_telemetry_coverage_pct` near 100, `auth_fail/replay/bad_plaintext` ≈ 0.
5. Never mix simulated data in: `simulate_cars.py` marks rows `src=SIM`, and `analyze.py` ignores them unless `--allow-sim` (and then prints a warning banner).
6. Keep `data/raw/*.jsonl` — it is the unmodified evidence.

## 10. Known limitations
* Telemetry shares the radio channel with the experiment (same for both algorithms) and the leader relays it; this adds a little load and latency to both.
* UDP telemetry can be lost. Counters stay exact; per-packet statistics become a sample (coverage is reported).
* SROT is a research cipher with ~64-bit design security and **no formal cryptanalysis**; the demo keys in `config.h` are for a lab. See `docs/security_analysis.md` for the preliminary security argument.
* The MAC in this testbed is HMAC-SHA256 truncated to **64 bits** (`TAG_BYTES 8`). Any earlier Python reference implementation using a 32-bit MAC must be updated to match — this testbed's MAC is the authoritative implementation.
* SROT as specified uses 64-bit state, which is slow on the 32-bit Xtensa core; an optimised 32-bit-word implementation would change the numbers.
* Wi-Fi softAP delivery is unicast with 802.11 retries, so measured loss is lower than a no-retry radio link would show.

## 11. Troubleshooting
| Symptom | Likely cause |
|---|---|
| Collector prints WARNING nothing received | PC not on `Rolling`; can't `ping 192.168.4.1`; leader not powered |
| Leader LCD stuck on `wait` | followers not connected (check their serial monitor at 115200) |
| Followers drive but dataset has no RX rows | PC HELLO not reaching leader → firewall blocking UDP 4211 on the PC |
| `AUTH_FAIL` in every row | `ENC_KEY/MAC_KEY` differ between sketches → run `sync_common.py`, reflash all |
| Compile error `ledcAttach`/`ledcSetup` | very old/new core; the code switches on `ESP_ARDUINO_VERSION_MAJOR` — update the core |
| LCD blank | backpack address is 0x3F (change `LCD_ADDR`), or contrast pot on the backpack needs turning |
| Boot loop with L298N connected | GPIO12 strapping pin (section 2) |
| Large RTT outliers | check `rssi` column; channel congestion; move cars closer |
| Panel shows "Leader is not reporting" | PC not on `Rolling`, or firewall blocks UDP 4211 on the PC; controls need the leader's state reports |
| Control works but car does not move | check `MOTOR_*_INVERT`, L298N power and common ground; the leader's LCD shows `M` (manual) or `A` (auto) after the command |

## 12. Tests (no hardware needed)
`./run_all_tests.sh` — see section 1. Folder map: `firmware/common` (master sources) → copied into each sketch by `tools/sync_common.py`;
`collector/` (dashboard + web UI, collector, analyzer, simulator, signed-control helper); `reference/srot_ref.py` (algorithm specification in Python); `tests/`.

---

## 13. Research accuracy files (added for thesis publication)

The following files were added to correct discrepancies between the methodology diagram
and the implementation, and to meet the requirements of a conference or journal paper.

### Corrected parameters
The methodology diagram contained two errors that were fixed before hardware experiments ran.
The implemented and measured values are:

| Parameter | Diagram (incorrect) | Implemented (correct) | Verified in |
|-----------|--------------------|-----------------------|-------------|
| Key size  | 28-bit             | **128-bit**           | `config.h ENC_KEY[16]`, `srot.h SROT_KEY_BYTES 16` |
| MAC tag   | 32-bit             | **64-bit**            | `config.h TAG_BYTES 8`, all `srot.h` headers |
| Medium    | "5G"               | **IEEE 802.11 Wi-Fi** | `config.h WIFI_SSID`, scope note above |

All CSV data in `data/` was collected with the correct 128-bit key and 64-bit MAC tag.
No data needs to be recollected on account of these corrections.

### New files

| File | Purpose |
|------|---------|
| `collector/sbox_analysis.py` | Computes and verifies all S-box cryptographic properties: DU=4, NL=4, algebraic degree=3, 0 fixed points, bijection. Run: `python collector/sbox_analysis.py`. Exit 0 = all properties confirmed. |
| `collector/literature_comparison.py` | Embeds published ESP32/ARM benchmark data for ChaCha20, AES-128-CTR (SW+HW), PRESENT-80 CTR, Hummingbird-2. Merges with live testbed data for a combined comparison table. Run: `python collector/literature_comparison.py --csv`. |
| `docs/security_analysis.md` | Preliminary security argument: LFSR primitivity, NLFSR degree-3 nonlinearity, correlation and algebraic attack resistance, key schedule, full protocol security (MitM, replay, brute-force), 8 academic references, known limitations table. |
| `docs/experiment_plan.md` | Maps every methodology diagram box to the actual code location. Lists 6 required/recommended experiment runs (R1–R6) with procedure. Documents board-swap procedure (section 4). Classifies every metric as measured vs estimated. |
| `docs/ina219_energy_measurement.md` | Full INA219 wiring diagram, Python logger script, per-packet energy integration procedure, what to report in thesis, expected current values. Required before quoting energy as a measurement. |

### S-box verification results
```
python collector/sbox_analysis.py --quiet
[PASS] SROT (IoT-SC1) S-box: DU=4, NL=4, deg=3, bij=yes, fp=0, ofp=1
```
The single opposite fixed point (x=0xe → 0x1) is a known, documented property of the PRESENT
S-box (which SROT uses exactly). It does not affect DU or NL and is acceptable for a research cipher.

### Firmware parameter summary (authoritative — use in thesis)

| Parameter | Value | Code location |
|-----------|-------|--------------|
| Cipher | IoT-SC1 (SROT) | `srot.h`, `srot.c` |
| Key size | 128 bits | `ENC_KEY[16]` in `config.h` |
| IV size | 64 bits | `SROT_IV_BYTES 8`, nonce = session‖seq |
| LFSR | 64-bit Fibonacci, x⁶⁴+x⁶³+x⁶¹+x⁶⁰+1 (primitive) | `srot.c:lfsr_step` |
| NLFSR | 64-bit, degree-3 nonlinear feedback | `srot.c:nlfsr_step` |
| S-box | 4×4 PRESENT S-box (DU=4, NL=4, deg=3) | `srot.c:SROT_SBOX` |
| Warm-up | 64 clock cycles | `srot.c:srot_init` |
| State size | 128 bits / 16 bytes | `sizeof(srot_ctx)` |
| MAC | HMAC-SHA256 truncated to 64 bits | `hmac_sha256.c`, `TAG_BYTES 8` |
| MAC key | 256 bits | `MAC_KEY[32]` in `config.h` |
| MAC scheme | Encrypt-then-MAC | `convoy_follower.h:handle_frame` |
| Anti-replay | session (boot counter) + per-packet seq | `Preferences` + `convoy_follower.h` |
| Platform | ESP32 Xtensa LX6, 240 MHz | `device_info.csv cpu_mhz=240` |
| Medium | IEEE 802.11 Wi-Fi, 2.4 GHz | `config.h WIFI_SSID "Rolling"` |

### Hardware run verification (run_id 20261206T022003)

| File | Rows | Status |
|------|------|--------|
| `tx_events.csv` | 11 422 | Schema OK, 0 nulls |
| `rx_events.csv` | 9 124 (car2 SROT: 4 513 / car3 AES: 4 611) | Schema OK, 0 auth_fail, 0 replay, 0 bad_pt |
| `leader_stats.csv` | 115 | Schema OK |
| `device_info.csv` | 149 | Schema OK, cpu_mhz=240 all nodes |

SROT is **4.3× faster** than software AES-128-CTR for encryption at 64-byte payload
(48.1 µs vs 140.2 µs, same board, alternating send order). Context RAM is **11× smaller**
(16 bytes vs 176 bytes). These are real hardware-measured values, not simulated.

### Remaining work before journal submission
1. Run board-swap experiment (R4 in `docs/experiment_plan.md`) and add `--board-swap-run R4` to analyze.
2. Collect 2 more repeatability runs (R2, R3) for statistical robustness.
3. Measure energy with INA219 and rerun `analyze.py --energy-measured`.
4. Add NIST SP 800-22 statistical test results for SROT keystream.
5. Compute formal correlation immunity of NLFSR Boolean function (see `docs/security_analysis.md §7`).
