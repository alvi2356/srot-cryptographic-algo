# Experiment Plan — IoT-SC1 (SROT) vs AES-128-CTR on ESP32

This document maps the research methodology diagram to the actual testbed implementation,
lists the exact steps required for a publishable dataset, and documents what has already
been recorded in `data/`.

---

## 1. Methodology Diagram → Implementation Mapping

| Methodology Box | What Is Actually Implemented |
|----------------|------------------------------|
| **Requirement Analysis** — IoT constraints, security challenges | ESP32 at 240 MHz, Wi-Fi IoT endpoint, convoy motion-control use case |
| **Literature Review** — lightweight crypto, stream ciphers | AES-128-CTR (baseline), PRESENT S-box (adopted for SROT) |
| **Problem Identification** — overhead, latency, energy | Measured: `enc_us`, `dec_us`, `rtt_ms`, `sketch_bytes`, energy estimate |
| **System Architecture** — IoT devices, secure channel | 3×ESP32, Wi-Fi soft-AP, UDP, Encrypt-then-MAC protocol |
| **Proposed Cipher: IoT-SC1 (SROT)** | `firmware/common/srot.c` — LFSR+NLFSR+S-box |
| — 128-bit key | `ENC_KEY[16]` in `config.h` ✓ |
| — 64-bit IV | `session‖seq` nonce, 8 bytes ✓ |
| — 64-bit LFSR (primitive polynomial) | `lfsr_step()`, polynomial x⁶⁴+x⁶³+x⁶¹+x⁶⁰+1 ✓ |
| — NLFSR with degree ≥ 3 | `nlfsr_step()`, degree-3 cubic term ✓ |
| — PRESENT-like 4×4 S-box (DU=4, NL=4) | `SROT_SBOX` = PRESENT S-box; DU=4, NL=4 verified ✓ |
| — 64-bit MAC tag | `TAG_BYTES 8` = 64 bits ✓ (note: methodology diagram showed 32-bit — corrected to 64-bit) |
| **Algorithm Implementation** — Python, Google Colab | `reference/srot_ref.py` reference implementation; `collector/sbox_analysis.py` analysis |
| **Experiment Setup** — ESP32, IoT sensors, Wi-Fi | 3×ESP32 DevKit V1 + L298N motors; leader soft-AP "Rolling" (192.168.4.1) |
| **Wireless medium** | IEEE 802.11 Wi-Fi at 2.4 GHz (not 5G NR) |
| **Performance Evaluation** — enc/dec time, throughput, latency, memory, energy | All collected: `tx_events.csv` (enc), `rx_events.csv` (dec), RTT, `device_info.csv` (sketch/ctx bytes) |
| **Attack Analysis** — MitM, Replay, Brute Force | Replay: fully mitigated (session+seq, counters in `rx_events.csv`); MitM: HMAC-SHA256 prevents forgery; Brute-force: 2¹²⁸ key space |
| **Comparative Analysis** — vs AES-128-CTR, ChaCha20, PRESENT, Hummingbird-2 | AES-128-CTR: live hardware measurement; ChaCha20/PRESENT/Hummingbird-2: literature values in `collector/literature_comparison.py` |
| **Deployment** — Smart IoT, real-time applications | RC-car convoy testbed; `firmware/` deployable on any ESP32+L298N |

---

## 2. Corrected Parameter Table

The table below is the authoritative parameter set. Use it verbatim in the thesis.

| Parameter | Value | Location in code |
|-----------|-------|-----------------|
| Cipher name | IoT-SC1 (SROT) | `srot.h` |
| Key size | **128 bits** | `SROT_KEY_BYTES 16`, `ENC_KEY[16]` |
| IV size | **64 bits** | `SROT_IV_BYTES 8`, `make_nonce()` |
| LFSR type | 64-bit Fibonacci | `lfsr_step()` |
| LFSR polynomial | x⁶⁴+x⁶³+x⁶¹+x⁶⁰+1 (primitive) | `srot.c` comments |
| NLFSR type | 64-bit, degree-3 nonlinear feedback | `nlfsr_step()` |
| S-box | 4×4 PRESENT S-box | `SROT_SBOX[16]` |
| S-box DU | 4 | `collector/sbox_analysis.py` |
| S-box NL | 4 | `collector/sbox_analysis.py` |
| Warm-up | 64 clock cycles | `srot_init()` |
| State size | 128 bits / 16 bytes | `sizeof(srot_ctx)` |
| MAC algorithm | HMAC-SHA256 (software) | `hmac_sha256.c` |
| MAC key size | **256 bits** | `MAC_KEY[32]` |
| MAC tag size | **64 bits** | `TAG_BYTES 8` |
| MAC scheme | Encrypt-then-MAC | `convoy_follower.h:handle_frame` |
| Anti-replay | session (32-bit boot counter) + seq | `g_session` via `Preferences` |
| Frame header | 12 bytes | `HDR_BYTES 12` |
| Payload sizes | 16, 32, 64, 128, 256 bytes (rotating) | `PAYLOAD_SIZES[]` |
| TX rate | 10 Hz | `TX_INTERVAL_MS 100` |
| Platform | ESP32 Xtensa LX6, 240 MHz | `device_info.csv cpu_mhz=240` |
| Communication | IEEE 802.11 Wi-Fi, 2.4 GHz | `config.h WIFI_SSID` |
| AES baseline | AES-128-CTR, software (compact) | `aes128.c`, `AES_USE_HARDWARE 0` |

> **Important correction from initial methodology diagram:**
> The diagram showed "28-bit Key" and "32-bit MAC Tag". Both are errors that were corrected
> before hardware experiments began. The implemented and measured values are 128-bit key and
> 64-bit MAC tag as shown above. All CSV data in `data/` reflects the correct parameters.

---

## 3. Required Experiment Runs for Publication

The table below lists the minimum runs needed for a credible conference paper.
One run (20261206T022003, "distance 1 m") has already been collected.

| Run ID | Configuration | Purpose | Status |
|--------|--------------|---------|--------|
| R1 | car2=SROT / car3=AES, 1 m, 1 hour | Primary benchmark | ✅ Collected (20261206T022003) |
| R2 | car2=SROT / car3=AES, 1 m, 1 hour | Repeatability | ⬜ Required |
| R3 | car2=SROT / car3=AES, 1 m, 1 hour | Repeatability | ⬜ Required |
| R4 | **car2=AES / car3=SROT** (swapped), 1 m | Board-swap control | ⬜ Required — see §4 |
| R5 | car2=SROT / car3=AES, 2 m distance | Range sensitivity | ⬜ Recommended |
| R6 | car3=AES, `AES_USE_HARDWARE 1` | Hardware AES comparison | ⬜ Recommended |

For runs R2–R3: re-run `python collector/dashboard.py --note "run R2, 1m"` without
changing any configuration. Each run gets a new `run_id` timestamp.

For run R4: see §4 below.
For run R6: change `AES_USE_HARDWARE 0` → `1` in `config.h`, rebuild and reflash car3,
then run as normal. Report hardware AES as a separate series in the comparison.

Minimum dataset for a statistically valid paper: at least 2 runs per condition, with
bootstrap CI computed by `analyze.py` spanning all runs using `--run R1 R2 R3`.

---

## 4. Board-Swap Experiment (Required for Honest Decrypt Comparison)

**Why it matters.** In the default setup, all SROT decrypt measurements come from car2
and all AES decrypt measurements come from car3. Any board-to-board manufacturing
variation (clock speed, cache, flash read latency) would appear as an algorithm
difference. Run R4 controls for this.

### Procedure for Run R4

1. Reflash **car2** with the AES firmware:
   - In `car2_srot_follower/car2_srot_follower.ino` change:
     ```cpp
     // Before (SROT):
     #define CONVOY_HAS_SROT 1
     #define CONVOY_HAS_AES  0
     #define FOLLOWER_ALGO   ALGO_SROT

     // After (AES for board-swap run):
     #define CONVOY_HAS_SROT 0
     #define CONVOY_HAS_AES  1
     #define FOLLOWER_ALGO   ALGO_AES
     ```
   - Also update `NODE_NAME` to `"car2_swap"` so the data is clearly labelled.

2. Reflash **car3** with the SROT firmware:
   - In `car3_aes_follower/car3_aes_follower.ino` change:
     ```cpp
     // After (SROT for board-swap run):
     #define CONVOY_HAS_SROT 1
     #define CONVOY_HAS_AES  0
     #define FOLLOWER_ALGO   ALGO_SROT
     ```
   - Update `NODE_NAME` to `"car3_swap"`.

3. Run for 1 hour with the same distance and conditions as R1.

4. In `analyze.py`, the `--run R4` flag will process this run. Compare:
   - R1 SROT decrypt (car2, board A) vs R4 SROT decrypt (car3, board B)
   - R1 AES decrypt (car3, board B) vs R4 AES decrypt (car2, board A)
   
   If the medians agree within the bootstrap CI, board differences are not confounding.

5. After R4, reflash car2 and car3 back to their original configurations.

---

## 5. Performance Metrics: What Is Measured vs Estimated

| Metric | Method | Accuracy | Notes |
|--------|--------|----------|-------|
| Encrypt time (µs) | Hardware cycle counter, interrupts masked | ±4 ns (1 cycle @ 240 MHz) | `enc_setup_cyc + enc_crypt_cyc` in `tx_events.csv` |
| Decrypt time (µs) | Same, on follower board | ±4 ns | `dec_setup_cyc + dec_crypt_cyc` in `rx_events.csv` |
| MAC time (µs) | Same, separate timing | ±4 ns | `mac_cyc` in both event files |
| RTT (ms) | Leader clock only, single-clock difference | ±4 ns resolution, includes Wi-Fi queuing | `rtt_us` in `tx_events.csv` |
| One-way latency (ms) | (RTT − follower_proc) / 2 | Estimate (assumes symmetric path) | `ack_proc_us` in `tx_events.csv` |
| Packet loss (%) | Cumulative counter difference | Exact (counter survives telemetry loss) | `lost_gap`, `rx_ok` in `rx_events.csv` |
| Firmware size (bytes) | `ESP.getSketchSize()` at boot | ±4096 bytes (flash page) | `sketch_bytes` in `device_info.csv` |
| RAM context (bytes) | `sizeof(srot_ctx)` / `sizeof(aes128_ctx)` | Exact | `ctx_bytes` in `device_info.csv` |
| Energy (µJ) | **ESTIMATE**: `cpu_ma × volt × (enc_us + mac_us) / 1000` | ±50% (assumed 50 mA, 3.3 V) | `enc_mac_energy_uJ` in analysis output |
| Throughput (Mbit/s) | `payload_bytes × 8 / enc_us` | Derived from measured times | `enc_mbps` in analysis output |

> **Energy measurement note.** The energy figures are theoretical estimates based on
> assumed CPU active current (50 mA default). For a journal paper, replace with direct
> hardware measurement using an INA219 or INA226 power monitor module connected in series
> with the ESP32 power supply. The INA219 provides ±0.4 mA current resolution at 1 kHz
> sample rate, sufficient to resolve per-packet energy over a 100 ms TX interval.
> See `docs/ina219_energy_measurement.md` for the measurement procedure.

---

## 6. Statistical Analysis

`collector/analyze.py` produces:

- **`summary_by_payload.csv`** — median, p95, p99, std for all metrics by (algo, payload_size).
- **`ci_median_diff.csv`** — bootstrap 95% CI (2000 resamples) of SROT−AES median difference.
  A row is `significant=True` when the CI excludes zero.
- **`loss_by_session.csv`** — packet loss breakdown: radio loss vs MAC/replay/plaintext rejection.

For the thesis, report:
1. Median and 95th-percentile encrypt/decrypt time per payload size.
2. The bootstrap CI difference: if the CI excludes zero, SROT is significantly faster/slower than AES.
3. Memory comparison: `sketch_bytes` difference (car2 vs car3), `ctx_bytes` ratio (16 vs 176).
4. Loss rates: `auth_fail` and `replay` should be ~0 in a clean run.
5. Energy estimates with explicit statement that they are estimates, not measurements.

---

## 7. Comparative Analysis: Live vs Literature

The thesis methodology diagram lists comparison with ChaCha20, PRESENT (block cipher),
and Hummingbird-2. Only AES-128-CTR is measured live on hardware. The others are compared
using published benchmark values extracted from their specification papers on ESP32-class hardware.

See `collector/literature_comparison.py` for the extracted data and the comparison table.
The comparison report is generated by `analyze.py` and included in `data/analysis/report.md`.

**When citing literature values:**
- State the source paper, platform (MCU name, clock speed), and compiler flags.
- Do not mix software-AES with hardware-AES results.
- Quote the SROT result at the same payload size as the literature value.
