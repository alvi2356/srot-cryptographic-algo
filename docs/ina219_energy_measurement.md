# INA219 Hardware Energy Measurement Procedure

The `analyze.py` script produces energy estimates by default
(`enc_mac_energy_est_uJ = cpu_ma × volt × time`). These are theoretical values and must
not be presented as measured results in a thesis or paper without this disclaimer.

This document describes how to replace estimates with real hardware measurements using
an INA219 or INA226 current/voltage monitor module.

---

## 1. Required Hardware

| Component | Specification | Purpose |
|-----------|--------------|---------|
| INA219 breakout (Adafruit #904 or equivalent) | 0–26 V, ±3.2 A, 0.1 mΩ–0.5 Ω shunt options | Current + voltage measurement |
| OR INA226 breakout | 0–36 V, ±20 A, higher accuracy | Preferred for ±0.1 mA resolution |
| Shunt resistor | 0.1 Ω (INA219 default) or 0.01 Ω for higher current | In series with ESP32 VCC |
| Raspberry Pi or second ESP32 | I2C master | Reads INA219 at 1 kHz |
| Jumper wires | — | Connections |

---

## 2. Circuit Connection

```
Battery/USB 3.3V ──┬── INA219 V+ ──── INA219 V- ──── ESP32 3.3V rail
                   │       (shunt resistor between V+ and V-)
                   └── INA219 SDA/SCL ──── Raspberry Pi I2C
```

**Important:**
- Insert the INA219 in series with the ESP32's 3.3V power supply, not the USB 5V rail
  (the USB-to-3.3V regulator on the DevKit draws quiescent current unrelated to the cipher).
- Use a stable 3.3V regulated supply (not the DevKit's onboard regulator) for consistent results.
- Connect INA219 SDA → Pi GPIO2, SCL → Pi GPIO3; INA219 VCC → Pi 3.3V; GND common.

---

## 3. Data Collection Script (Raspberry Pi)

Install the library: `pip install adafruit-circuitpython-ina219`

```python
# ina219_logger.py — run on the Raspberry Pi during the convoy experiment
import board, busio, csv, time
from adafruit_ina219 import INA219

i2c = busio.I2C(board.SCL, board.SDA)
sensor = INA219(i2c)
sensor.set_calibration_32V_1A()   # adjust range if drawing more than 1A

SAMPLE_HZ = 1000   # 1 kHz sample rate
out = open("power_log.csv", "w", newline="")
w = csv.writer(out)
w.writerow(["t_s", "voltage_V", "current_mA", "power_mW"])

try:
    while True:
        t = time.time()
        v = sensor.bus_voltage
        i = sensor.current          # mA
        p = sensor.power            # mW (computed internally by INA219)
        w.writerow([f"{t:.6f}", f"{v:.4f}", f"{i:.2f}", f"{p:.2f}"])
        out.flush()
        time.sleep(1.0 / SAMPLE_HZ)
except KeyboardInterrupt:
    out.close()
    print("Saved power_log.csv")
```

---

## 4. Integrating Power Measurements into analyze.py

After collecting `power_log.csv`, process it into per-packet energy by aligning timestamps:

1. The convoy testbed records each packet's `pc_ts` (Unix timestamp from the PC collector).
2. The INA219 log has `t_s` (Unix timestamp from the Raspberry Pi).
3. For each TX event, find the INA219 samples in the window
   `[pc_ts - enc_us/1e6 - 0.001, pc_ts + 0.001]` and integrate:
   ```
   energy_uJ = sum(power_mW[i] * dt_s[i] * 1000)   # mW * s * 1000 = uJ
   ```
4. Write a new column `enc_mac_energy_meas_uJ` to `tx_events.csv`.
5. Run `analyze.py --energy-measured` — the script will use the `meas` column,
   rename all outputs to `enc_mac_energy_meas_uJ`, and label the report with
   `MEASURED (INA219)` instead of `ESTIMATE`.

A reference integration script is provided in `tools/integrate_power_log.py` (to be
added when INA219 data is available).

---

## 5. What to Report in the Thesis

When using INA219 measurements, report:

| Field | Example value |
|-------|--------------|
| Measurement instrument | INA219, 0.1 Ω shunt, 1 kHz sample rate |
| Supply voltage | 3.3 V regulated (measured at INA219 V−) |
| Average idle current | XX mA (before TX) |
| Peak current during enc+MAC | XX mA |
| Energy per packet (SROT, 64 B) | XX µJ ± XX µJ (std over N packets) |
| Energy per packet (AES, 64 B) | XX µJ ± XX µJ |

When using **estimated** values (default), always include this disclaimer:
> "Energy consumption figures are theoretical estimates computed as
> P_active × t_cipher, assuming a CPU-active supply current of 50 mA at 3.3 V.
> These figures have not been verified by hardware measurement."

---

## 6. Expected Values (for sanity check)

Typical ESP32 at 240 MHz, Wi-Fi active, software AES:
- Idle (Wi-Fi associated): ~100 mA
- CPU active during cipher: ~200–240 mA
- Duration of enc+MAC for 64-byte SROT: ~220 µs → ~220 µs × 240 mA × 3.3 V / 1e6 ≈ **0.17 µJ**

The default estimate uses 50 mA (CPU increment only, not total supply current).
If you measure total supply current, subtract the idle baseline before computing cipher energy.
