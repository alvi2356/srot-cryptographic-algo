# SROT (IoT-SC1) vs AES-128-CTR on ESP32 - analysis report

Runs analysed: ['20261206T022003']
Energy method : ESTIMATE (50.0mA x 3.3V, NOT measured)
Energy column : enc_mac_energy_est_uJ  (column name encodes measurement vs estimate)

* NOTE: Board-swap experiment NOT run yet. Decrypt times come from two different physical boards. Run the swap experiment (docs/experiment_plan.md section 4) and rerun analyze.py with --board-swap-run <run_id> to separate board variance from algorithm variance.

## Per-payload timing (microseconds unless stated)
```
     algo  len  enc_us_n  enc_us_median  enc_us_p95  setup_us_median  mac_us_median  dec_us_median  dec_us_p95  enc_mbps_median  energy_uJ_median
AES128CTR   16      1142         35.342      35.425            0.138        143.412         35.346      35.371            3.622            29.495
AES128CTR   32      1142         70.296      70.438            0.138        138.742         70.300      70.350            3.642            34.494
AES128CTR   64      1143        140.221     140.375            0.138        176.354        140.208     140.291            3.651            52.237
AES128CTR  128      1143        280.021     280.233            0.138        204.629        280.025     280.142            3.657            79.969
AES128CTR  256      1142        559.704     560.021            0.138        261.192        559.667     559.929            3.659           135.448
     SROT   16      1142         23.529      23.529           15.262        141.383         25.575      27.387            5.440            27.211
     SROT   32      1141         31.729      31.733           15.262        136.717         33.775      33.775            8.068            27.794
     SROT   64      1143         48.129      48.138           15.262        174.325         50.175      50.175           10.638            36.705
     SROT  128      1142         80.929      80.946           15.262        202.604         82.975      82.975           12.653            46.784
     SROT  256      1142        146.529     146.554           15.262        259.163        148.575     148.588           13.977            66.940
```

## Latency (RTT measured on the leader's single clock; one-way = (RTT - follower processing)/2, an estimate)
```
     algo  len  rtt_ms_n  rtt_ms_median  rtt_ms_p95  oneway_ms_median
AES128CTR   16       920          9.083      18.812             4.264
AES128CTR   32       921          9.203      20.292             4.290
AES128CTR   64       922          9.267      19.303             4.216
AES128CTR  128       922          9.665      18.775             4.244
AES128CTR  256       922         10.532      19.750             4.327
     SROT   16       903          9.189      21.783             4.327
     SROT   32       903          9.113      19.585             4.285
     SROT   64       902          8.931      20.217             4.137
     SROT  128       902          9.190      19.631             4.200
     SROT  256       901          9.449      21.786             4.210
```

## Reliability
```
         run_id  session      algo follower  leader_sent  follower_received_ok  follower_gap_lost  loss_pct_leader_based  radio_loss_pct  loss_pct_gap_based  auth_fail  replay_drops  bad_plaintext  bad_len  tx_rows_logged  rx_rows_logged  tx_telemetry_coverage_pct  ack_ratio_pct  mean_rssi_dbm
20261206T022003     3388 AES128CTR     car3        10099                  4612                  7                 54.332          54.332               0.152          0             0              0        0            5712            4611                     56.560         80.655        -67.898
20261206T022003     3388      SROT     car2         9642                  4514                 13                 53.184          53.184               0.287          0             0              0        0            5710            4513                     59.220         79.002        -67.839
```

## Goodput
```
         run_id  session      algo follower  duration_s  goodput_Bps  packets_per_s
20261206T022003     3388 AES128CTR     car3     460.803      993.188         10.006
20261206T022003     3388      SROT     car2     451.082      991.962         10.005
```

## Memory / firmware
```
         run_id node     role           algo aes_impl  cpu_mhz  sketch_bytes  ctx_bytes  heap_total  free_heap  min_free_heap  cyc_ovh
20261206T022003 car1   leader SROT+AES128CTR       SW      240       1001936        192      332060     205172         180820        1
20261206T022003 car2 follower           SROT       SW      240        997104         16      334908     221444         215004        1
20261206T022003 car3 follower      AES128CTR       SW      240        997808        176      334732     221660         214964        1
```

## SROT minus AES, bootstrap 95% CI of the median difference
```
                         metric  payload_bytes  median_SROT  median_AES  diff_SROT_minus_AES  ci95_low  ci95_high  significant
encrypt_us (leader, same board)             16       23.529      35.342              -11.812   -11.812    -11.812         True
encrypt_us (leader, same board)             32       31.729      70.296              -38.567   -38.571    -38.567         True
encrypt_us (leader, same board)             64       48.129     140.221              -92.092   -92.100    -92.088         True
encrypt_us (leader, same board)            128       80.929     280.021             -199.092  -199.096   -199.092         True
encrypt_us (leader, same board)            256      146.529     559.704             -413.175  -413.183   -413.167         True
  decrypt_us (different boards)             16       25.575      35.346               -9.771    -9.771     -9.771         True
  decrypt_us (different boards)             32       33.775      70.300              -36.525   -36.525    -36.525         True
  decrypt_us (different boards)             64       50.175     140.208              -90.033   -90.033    -90.033         True
  decrypt_us (different boards)            128       82.975     280.025             -197.050  -197.054   -197.050         True
  decrypt_us (different boards)            256      148.575     559.667             -411.092  -411.092   -411.092         True
                         rtt_ms             16        9.189       9.083                0.106    -0.289      0.529        False
                         rtt_ms             32        9.113       9.203               -0.090    -0.508      0.413        False
                         rtt_ms             64        8.931       9.267               -0.336    -0.758      0.187        False
                         rtt_ms            128        9.190       9.665               -0.476    -0.872     -0.089         True
                         rtt_ms            256        9.449      10.532               -1.083    -1.418     -0.652         True
```

## Board-swap experiment (controls for board-to-board variance)
```
(not yet run -- see docs/experiment_plan.md section 4 and rerun with --board-swap-run <run_id>)
```

## Read before quoting numbers
* radio_loss_pct = frames that never reached the follower. loss_pct_* = frames that never became an ACCEPTED packet (radio loss + MAC/replay/plaintext rejections).
* loss_pct_gap_based ignores tail loss; loss_pct_leader_based assumes the follower was present from the start. Large disagreement => check follower join time.
* tx_telemetry_coverage_pct < 100 means some telemetry datagrams were lost on the way to the PC; counters stay exact, per-packet stats are a sample.
* auth_fail / replay_drops / bad_plaintext should be ~0 in a normal run; if not, investigate before using the run.
* Decrypt times come from two different physical boards. Run the board-swap experiment (docs/experiment_plan.md section 4) to control for board-to-board variation.
* Firmware-size difference between car2 and car3 (sketch_bytes) approximates the algorithm's code cost; both include the same HMAC and Wi-Fi code.
* AES here is the compact software AES unless aes_impl=HW. The ESP32 hardware AES accelerator is far faster; compare both.
* ENERGY: ESTIMATE (50.0mA x 3.3V, NOT measured). The column enc_mac_energy_est_uJ must NOT be presented as a measured result unless --energy-measured was used with an INA219/INA226 power monitor. See docs/ina219_energy_measurement.md.
