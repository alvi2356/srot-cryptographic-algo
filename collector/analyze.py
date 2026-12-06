#!/usr/bin/env python3
"""Turn the raw event CSVs from collector.py into research-ready tables, plots and a report.

    python analyze.py                       # analyses ../data  -> ../data/analysis/
    python analyze.py --run 20260301T101500 # only one run
    python analyze.py --cpu-ma 50 --volt 3.3  # change the power-estimate constants
    python analyze.py --energy-measured     # mark energy column as measured (INA219 run)

Simulated data (src=SIM) is ignored unless --allow-sim is given.

ENERGY WARNING: By default, energy figures are CPU-active-time ESTIMATES using
  assumed current (--cpu-ma, default 50 mA) and voltage (--volt, default 3.3 V).
  These are NOT measurements. The column is named enc_mac_energy_est_uJ in all
  outputs to make this explicit. For a journal claim, measure directly with an
  INA219/INA226 power monitor and pass --energy-measured to label the column as
  enc_mac_energy_meas_uJ. See docs/ina219_energy_measurement.md for procedure.
"""
import argparse, os, sys
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))


def read(path):
    return pd.read_csv(path) if os.path.exists(path) and os.path.getsize(path) > 0 else pd.DataFrame()


def num(df, cols):
    for c in cols:
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def stats_row(s):
    s = pd.to_numeric(s, errors="coerce").dropna()
    if s.empty:
        return dict(n=0)
    return dict(n=int(len(s)), mean=s.mean(), median=s.median(), std=s.std(), p95=s.quantile(.95),
                p99=s.quantile(.99), min=s.min(), max=s.max())


def table(df, by, col):
    rows = []
    for key, g in df.groupby(by):
        key = key if isinstance(key, tuple) else (key,)
        rows.append({**dict(zip(by, key)), **stats_row(g[col])})
    return pd.DataFrame(rows)


def boot_median_diff(x, y, rng, B=2000, cap=4000):
    x = np.asarray(x, float); y = np.asarray(y, float)
    x = x[~np.isnan(x)]; y = y[~np.isnan(y)]
    if len(x) < 10 or len(y) < 10:
        return None
    x = rng.choice(x, min(len(x), cap), replace=False) if len(x) > cap else x
    y = rng.choice(y, min(len(y), cap), replace=False) if len(y) > cap else y
    mx = np.median(rng.choice(x, (B, len(x))), axis=1)
    my = np.median(rng.choice(y, (B, len(y))), axis=1)
    d = mx - my
    return float(np.median(x) - np.median(y)), float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.path.join(HERE, "..", "data"))
    ap.add_argument("--run", nargs="*", help="only these run_id(s)")
    ap.add_argument("--allow-sim", action="store_true")
    ap.add_argument("--cpu-ma", type=float, default=50.0, help="assumed ESP32 CPU-active current (mA) for energy ESTIMATE (ignored if --energy-measured)")
    ap.add_argument("--volt", type=float, default=3.3)
    ap.add_argument("--energy-measured", action="store_true",
                    help="Mark energy column as hardware-measured (INA219 run). "
                         "Without this flag the column is labelled *_est_* (estimate) "
                         "and must NOT be quoted as a measurement result.")
    ap.add_argument("--board-swap-run", nargs="*", metavar="RUN_ID",
                    help="Run IDs of board-swap experiments (car2=AES/car3=SROT). "
                         "When provided, analyze.py also produces board_swap_ci.csv comparing "
                         "each algorithm's decrypt time measured on board A vs board B, "
                         "so board-to-board variance can be separated from algorithm variance. "
                         "See docs/experiment_plan.md section 4 for the swap procedure.")
    a = ap.parse_args()

    out = os.path.join(a.data, "analysis")
    os.makedirs(out, exist_ok=True)
    tx, rx = read(os.path.join(a.data, "tx_events.csv")), read(os.path.join(a.data, "rx_events.csv"))
    st, info = read(os.path.join(a.data, "leader_stats.csv")), read(os.path.join(a.data, "device_info.csv"))
    notes = []
    sim_used = []

    def clean(df, name):
        if df.empty:
            return df
        if "src" in df and not a.allow_sim:
            n = int((df.src == "SIM").sum())
            if n:
                notes.append(f"{name}: ignored {n} simulated (SIM) rows")
            df = df[df.src != "SIM"]
        elif "src" in df and (df.src == "SIM").any():
            sim_used.append(name)
        if a.run:
            df = df[df.run_id.isin(a.run)]
        return df.copy()

    tx, rx, st, info = clean(tx, "tx"), clean(rx, "rx"), clean(st, "stat"), clean(info, "info")
    if tx.empty or rx.empty:
        sys.exit("Not enough real data yet (need both TX rows from the leader and RX rows from a follower).")

    tx = num(tx, ["t", "session", "seq", "len", "wire", "enc_setup_cyc", "enc_crypt_cyc", "mac_cyc", "tx_total", "rtt_us", "ack_proc_us"])
    rx = num(rx, ["t", "session", "seq", "len", "wire", "dec_setup_cyc", "dec_crypt_cyc", "mac_cyc", "proc_us", "rssi", "rx_ok",
                  "rx_bytes", "lost_gap", "first_seq", "auth_fail", "replay", "bad_pt", "bad_len"])
    st = num(st, ["t", "session", "seq", "tx_srot", "tx_aes", "ack_srot", "ack_aes"])
    info = num(info, ["cpu_mhz", "sketch_bytes", "ctx_bytes", "cyc_ovh", "free_heap", "min_free_heap", "heap_total"])

    # ---- cycles -> microseconds, using each node's own reported CPU clock ------------------
    mhz = (info.sort_values("pc_ts").groupby(["run_id", "node"], as_index=False).cpu_mhz.last()
           if not info.empty else pd.DataFrame(columns=["run_id", "node", "cpu_mhz"]))
    tx = tx.merge(mhz, on=["run_id", "node"], how="left"); rx = rx.merge(mhz, on=["run_id", "node"], how="left")
    miss = int(tx.cpu_mhz.isna().sum() + rx.cpu_mhz.isna().sum())
    if miss:
        notes.append(f"{miss} rows had no INFO packet yet: assumed 240 MHz")
    tx["cpu_mhz"] = tx.cpu_mhz.fillna(240.0); rx["cpu_mhz"] = rx.cpu_mhz.fillna(240.0)

    tx["enc_setup_us"] = tx.enc_setup_cyc / tx.cpu_mhz
    tx["enc_crypt_us"] = tx.enc_crypt_cyc / tx.cpu_mhz
    tx["enc_us"] = tx.enc_setup_us + tx.enc_crypt_us
    tx["mac_us"] = tx.mac_cyc / tx.cpu_mhz
    rx["status"] = rx.status.astype(str)
    rxo = rx[rx.status == "OK"].copy()
    rxo["dec_setup_us"] = rxo.dec_setup_cyc / rxo.cpu_mhz
    rxo["dec_crypt_us"] = rxo.dec_crypt_cyc / rxo.cpu_mhz
    rxo["dec_us"] = rxo.dec_setup_us + rxo.dec_crypt_us
    rxo["mac_us"] = rxo.mac_cyc / rxo.cpu_mhz

    # throughput of the cipher itself: bytes*8 / microseconds = Mbit/s
    tx["enc_mbps"] = tx.len * 8 / tx.enc_us.replace(0, np.nan)
    rxo["dec_mbps"] = rxo.len * 8 / rxo.dec_us.replace(0, np.nan)

    # ---- energy ESTIMATE (NOT a measurement) ------------------------------------------------
    # Column names include "_est_" to make explicit these are theoretical estimates.
    # Formula: P_active(mW) * time(us) / 1000 = energy(uJ)
    # Assumes CPU is fully active during enc+MAC (conservative).
    # To replace with real measurements: use an INA219 power monitor (see
    # docs/ina219_energy_measurement.md), then rerun with --energy-measured flag.
    p_mw = a.volt * a.cpu_ma
    energy_col = "enc_mac_energy_meas_uJ" if a.energy_measured else "enc_mac_energy_est_uJ"
    energy_note = "MEASURED (INA219)" if a.energy_measured else f"ESTIMATE ({a.cpu_ma}mA x {a.volt}V, NOT measured)"
    tx[energy_col] = p_mw * (tx.enc_us + tx.mac_us) / 1000
    rxo["dec_mac_energy_est_uJ"] = p_mw * (rxo.dec_us + rxo.mac_us) / 1000
    tx["energy_per_byte_est_nJ"] = tx[energy_col] * 1000 / tx.len

    # ---- merged per-packet table ----------------------------------------------------------
    key = ["run_id", "algo", "session", "seq"]
    m = tx[key + ["len", "wire", "cmd", "enc_setup_us", "enc_crypt_us", "enc_us", "mac_us", "rtt_us", "ack_proc_us", "enc_mbps"]]\
        .merge(rxo[key + ["dec_setup_us", "dec_crypt_us", "dec_us", "rssi", "proc_us", "dec_mbps"]]
               .rename(columns={"mac_us": "rx_mac_us"}), on=key, how="outer")
    m["tx_event"] = m.enc_us.notna(); m["rx_event"] = m.dec_us.notna()
    m.sort_values(["run_id", "session", "seq", "algo"]).to_csv(os.path.join(out, "packets_merged.csv"), index=False)

    # ---- summaries ------------------------------------------------------------------------
    enc_by = table(tx, ["algo", "len"], "enc_us").add_prefix("enc_us_").rename(columns={"enc_us_algo": "algo", "enc_us_len": "len"})
    dec_by = table(rxo, ["algo", "len"], "dec_us").add_prefix("dec_us_").rename(columns={"dec_us_algo": "algo", "dec_us_len": "len"})
    mac_by = table(tx, ["algo", "len"], "mac_us").add_prefix("mac_us_").rename(columns={"mac_us_algo": "algo", "mac_us_len": "len"})
    thr_by = table(tx, ["algo", "len"], "enc_mbps").add_prefix("enc_mbps_").rename(columns={"enc_mbps_algo": "algo", "enc_mbps_len": "len"})
    setup_by = table(tx, ["algo", "len"], "enc_setup_us").add_prefix("setup_us_").rename(columns={"setup_us_algo": "algo", "setup_us_len": "len"})
    en_by = table(tx, ["algo", "len"], energy_col).add_prefix("energy_uJ_").rename(columns={"energy_uJ_algo": "algo", "energy_uJ_len": "len"})
    rtt_ok = tx[tx.rtt_us >= 0].copy()
    rtt_ok["rtt_ms"] = rtt_ok.rtt_us / 1000
    rtt_ok["oneway_est_ms"] = (rtt_ok.rtt_us - rtt_ok.ack_proc_us) / 2000
    rtt_by = table(rtt_ok, ["algo", "len"], "rtt_ms").add_prefix("rtt_ms_").rename(columns={"rtt_ms_algo": "algo", "rtt_ms_len": "len"})
    ow_by = table(rtt_ok, ["algo", "len"], "oneway_est_ms").add_prefix("oneway_ms_").rename(columns={"oneway_ms_algo": "algo", "oneway_ms_len": "len"})
    by_payload = enc_by
    for t in (setup_by, mac_by, thr_by, en_by, dec_by, rtt_by, ow_by):
        by_payload = by_payload.merge(t, on=["algo", "len"], how="outer")
    by_payload.to_csv(os.path.join(out, "summary_by_payload.csv"), index=False)

    # ---- loss (counters, robust to lost telemetry rows) ----------------------------------------
    rows = []
    for (run, sess, algo), g in tx.groupby(["run_id", "session", "algo"]):
        sent = g.tx_total.max()
        sk = "tx_srot" if algo == "SROT" else "tx_aes"
        if sk in st and not st.empty:
            s2 = st[(st.run_id == run) & (st.session == sess)][sk]
            if len(s2):
                sent = max(sent, s2.max())
        r = rx[(rx.run_id == run) & (rx.session == sess) & (rx.algo == algo)]
        if r.empty:
            continue
        ok, gap = r.rx_ok.max(), r.lost_gap.max()
        rows.append(dict(run_id=run, session=int(sess), algo=algo, follower=r.node.iloc[0], leader_sent=int(sent),
                         follower_received_ok=int(ok), follower_gap_lost=int(gap),
                         loss_pct_leader_based=100 * max(0, 1 - ok / sent) if sent else np.nan,
                         radio_loss_pct=100 * max(0, 1 - (ok + r.auth_fail.max() + r.replay.max() + r.bad_pt.max() + r.bad_len.max()) / sent) if sent else np.nan,
                         loss_pct_gap_based=100 * gap / (ok + gap) if (ok + gap) else np.nan,
                         auth_fail=int(r.auth_fail.max()), replay_drops=int(r.replay.max()), bad_plaintext=int(r.bad_pt.max()),
                         bad_len=int(r.bad_len.max()),
                         tx_rows_logged=int(len(g)), rx_rows_logged=int(len(r)),
                         tx_telemetry_coverage_pct=100 * len(g) / sent if sent else np.nan,
                         ack_ratio_pct=100 * (g.rtt_us >= 0).mean(), mean_rssi_dbm=r.rssi.mean()))
    loss = pd.DataFrame(rows)
    loss.to_csv(os.path.join(out, "loss_by_session.csv"), index=False)

    # ---- goodput from cumulative follower counters -------------------------------------------
    gp = []
    for (run, sess, algo, node), g in rxo.groupby(["run_id", "session", "algo", "node"]):
        g = g.sort_values("t")
        if len(g) < 3 or g.t.max() <= g.t.min():
            continue
        secs = (g.t.max() - g.t.min()) / 1000
        gp.append(dict(run_id=run, session=int(sess), algo=algo, follower=node, duration_s=secs,
                       goodput_Bps=(g.rx_bytes.max() - g.rx_bytes.min()) / secs,
                       packets_per_s=(g.rx_ok.max() - g.rx_ok.min()) / secs))
    goodput = pd.DataFrame(gp)
    goodput.to_csv(os.path.join(out, "goodput.csv"), index=False)
    ts = []
    for (run, sess, algo), g in rxo.groupby(["run_id", "session", "algo"]):
        g = g.assign(win=(g.t // 10000).astype(int)).groupby("win").agg(bytes_cum=("rx_bytes", "max"), pk_cum=("rx_ok", "max"))
        g["goodput_Bps"] = g.bytes_cum.diff() / 10.0
        g["packets_per_s"] = g.pk_cum.diff() / 10.0
        g = g.dropna().reset_index(); g["run_id"] = run; g["session"] = sess; g["algo"] = algo
        ts.append(g)
    if ts:
        pd.concat(ts).to_csv(os.path.join(out, "goodput_timeseries_10s.csv"), index=False)

    # ---- memory / firmware size ------------------------------------------------------------------
    if not info.empty:
        mem = info.sort_values("pc_ts").groupby(["run_id", "node"], as_index=False).last()[
            ["run_id", "node", "role", "algo", "aes_impl", "cpu_mhz", "sketch_bytes", "ctx_bytes", "heap_total", "free_heap", "min_free_heap", "cyc_ovh"]]
        mem.to_csv(os.path.join(out, "device_memory.csv"), index=False)
    else:
        mem = pd.DataFrame()

    # ---- statistical comparison SROT vs AES (bootstrap 95% CI of the median difference) -------------
    rng = np.random.default_rng(12345)
    ci = []
    for name, df, col in (("encrypt_us (leader, same board)", tx, "enc_us"), ("decrypt_us (different boards)", rxo, "dec_us"),
                          ("rtt_ms", rtt_ok, "rtt_ms")):
        for ln in sorted(df.len.dropna().unique()):
            xs = df[(df.algo == "SROT") & (df.len == ln)][col]; ys = df[(df.algo == "AES128CTR") & (df.len == ln)][col]
            r = boot_median_diff(xs, ys, rng)
            if r:
                ci.append(dict(metric=name, payload_bytes=int(ln), median_SROT=float(np.median(xs.dropna())),
                               median_AES=float(np.median(ys.dropna())), diff_SROT_minus_AES=r[0], ci95_low=r[1], ci95_high=r[2],
                               significant=not (r[1] <= 0 <= r[2])))
    cidf = pd.DataFrame(ci)
    cidf.to_csv(os.path.join(out, "ci_median_diff.csv"), index=False)

    # ---- board-swap analysis (optional) --------------------------------------------------------
    # When --board-swap-run is supplied, load those run IDs from rx and compare decrypt times for
    # the same algorithm measured on two different physical boards:
    #   Normal run:    SROT→car2(boardA)   AES→car3(boardB)
    #   Swap run:      SROT→car3(boardB)   AES→car2(boardA)   (NODE_NAME updated to *_swap)
    # If the median decrypt times agree within the CI, board differences do not explain the results.
    swap_note = ""
    board_swap_df = pd.DataFrame()
    if a.board_swap_run:
        swap_rx = rx[rx.run_id.isin(a.board_swap_run) & (rx.status == "OK")].copy()
        if swap_rx.empty:
            notes.append("--board-swap-run specified but no OK RX rows found for those run_ids")
        else:
            swap_rx = swap_rx.merge(mhz, on=["run_id", "node"], how="left")
            swap_rx["cpu_mhz"] = swap_rx.cpu_mhz.fillna(240.0)
            swap_rx["dec_us"] = (swap_rx.dec_setup_cyc + swap_rx.dec_crypt_cyc) / swap_rx.cpu_mhz
            swap_ci = []
            for algo in ["SROT", "AES128CTR"]:
                for ln in sorted(rxo.len.dropna().unique()):
                    # Normal run: dec_us for this algo at this payload (original boards)
                    normal = rxo[(rxo.algo == algo) & (rxo.len == ln)]["dec_us"]
                    # Swap run: same algo, same payload, but physically on the other board
                    swapped = swap_rx[(swap_rx.algo == algo) & (swap_rx.len == ln)]["dec_us"]
                    r = boot_median_diff(normal, swapped, rng)
                    if r:
                        swap_ci.append(dict(
                            algo=algo, payload_bytes=int(ln),
                            median_normal_us=float(np.median(normal.dropna())),
                            median_swapped_us=float(np.median(swapped.dropna())),
                            diff_normal_minus_swapped=r[0],
                            ci95_low=r[1], ci95_high=r[2],
                            board_effect_significant=not (r[1] <= 0 <= r[2]),
                            n_normal=int(normal.notna().sum()),
                            n_swapped=int(swapped.notna().sum()),
                        ))
            board_swap_df = pd.DataFrame(swap_ci)
            board_swap_df.to_csv(os.path.join(out, "board_swap_ci.csv"), index=False)
            sig_count = int(board_swap_df.board_effect_significant.sum()) if not board_swap_df.empty else 0
            swap_note = (f"Board-swap CI computed ({len(swap_ci)} rows). "
                         f"{sig_count} payload/algo combinations show significant board effect. "
                         f"See board_swap_ci.csv.")
            notes.append(swap_note)
    else:
        notes.append(
            "Board-swap experiment NOT run yet. Decrypt times come from two different physical boards. "
            "Run the swap experiment (docs/experiment_plan.md section 4) and rerun analyze.py with "
            "--board-swap-run <run_id> to separate board variance from algorithm variance."
        )
    fmt = lambda d, cols=None: (d[cols] if cols else d).to_string(index=False, float_format=lambda v: f"{v:,.3f}") if len(d) else "(none)"
    lines = []
    if sim_used:
        lines += ["# !!! INCLUDES SIMULATED DATA (src=SIM) - THESE ARE NOT REAL RESULTS - DO NOT QUOTE !!!", ""]
    lines += ["# SROT (IoT-SC1) vs AES-128-CTR on ESP32 - analysis report", ""]
    lines += [f"Runs analysed: {sorted(tx.run_id.unique())}",
              f"Energy method : {energy_note}",
              f"Energy column : {energy_col}  (column name encodes measurement vs estimate)", ""]
    for n in notes:
        lines.append(f"* NOTE: {n}")
    lines += ["", "## Per-payload timing (microseconds unless stated)", "```",
              fmt(by_payload, ["algo", "len", "enc_us_n", "enc_us_median", "enc_us_p95", "setup_us_median", "mac_us_median",
                               "dec_us_median", "dec_us_p95", "enc_mbps_median", "energy_uJ_median"]), "```",
              "", "## Latency (RTT measured on the leader's single clock; one-way = (RTT - follower processing)/2, an estimate)", "```",
              fmt(by_payload, ["algo", "len", "rtt_ms_n", "rtt_ms_median", "rtt_ms_p95", "oneway_ms_median"]), "```",
              "", "## Reliability", "```", fmt(loss), "```", "", "## Goodput", "```", fmt(goodput), "```",
              "", "## Memory / firmware", "```", fmt(mem), "```",
              "", "## SROT minus AES, bootstrap 95% CI of the median difference", "```", fmt(cidf), "```", "",
              "## Board-swap experiment (controls for board-to-board variance)",
              "```", fmt(board_swap_df) if not board_swap_df.empty else
              "(not yet run -- see docs/experiment_plan.md section 4 and rerun with --board-swap-run <run_id>)", "```", "",
              "## Read before quoting numbers",
              "* radio_loss_pct = frames that never reached the follower. loss_pct_* = frames that never became an ACCEPTED packet (radio loss + MAC/replay/plaintext rejections).",
              "* loss_pct_gap_based ignores tail loss; loss_pct_leader_based assumes the follower was present from the start. Large disagreement => check follower join time.",
              "* tx_telemetry_coverage_pct < 100 means some telemetry datagrams were lost on the way to the PC; counters stay exact, per-packet stats are a sample.",
              "* auth_fail / replay_drops / bad_plaintext should be ~0 in a normal run; if not, investigate before using the run.",
              "* Decrypt times come from two different physical boards. Run the board-swap experiment (docs/experiment_plan.md section 4) to control for board-to-board variation.",
              "* Firmware-size difference between car2 and car3 (sketch_bytes) approximates the algorithm's code cost; both include the same HMAC and Wi-Fi code.",
              "* AES here is the compact software AES unless aes_impl=HW. The ESP32 hardware AES accelerator is far faster; compare both.",
              f"* ENERGY: {energy_note}. The column {energy_col} must NOT be presented as a measured result unless --energy-measured was used with an INA219/INA226 power monitor. See docs/ina219_energy_measurement.md.", ""]
    open(os.path.join(out, "report.md"), "w").write("\n".join(lines))

    # ---- plots ----------------------------------------------------------------------------------------
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        col = {"SROT": "#185FA5", "AES128CTR": "#E24B4A"}
        def line(df, ycol, title, ylabel, fn, logy=False):
            fig, ax = plt.subplots(figsize=(6, 4))
            for algo, g in df.groupby("algo"):
                g = g.sort_values("len"); ax.plot(g.len, g[ycol], "o-", label=algo, color=col.get(algo))
            ax.set_xlabel("payload (bytes)"); ax.set_ylabel(ylabel); ax.set_title(title); ax.grid(alpha=.3); ax.legend()
            if logy: ax.set_yscale("log")
            fig.tight_layout(); fig.savefig(os.path.join(out, fn), dpi=140); plt.close(fig)
        line(by_payload, "enc_us_median", "Encrypt time per packet (median)", "microseconds", "plot_encrypt_time.png", True)
        if "dec_us_median" in by_payload and by_payload.dec_us_median.notna().any():
            line(by_payload, "dec_us_median", "Decrypt time per packet (median)", "microseconds", "plot_decrypt_time.png", True)
        line(by_payload, "enc_mbps_median", "Cipher throughput", "Mbit/s", "plot_cipher_throughput.png")
        if "rtt_ms_median" in by_payload and by_payload.rtt_ms_median.notna().any():
            line(by_payload, "rtt_ms_median", "Round-trip time (median)", "ms", "plot_rtt.png")
        if ts:
            fig, ax = plt.subplots(figsize=(6, 4))
            for (algo), g in pd.concat(ts).groupby("algo"):
                ax.plot(g.win * 10, g.goodput_Bps, label=algo, color=col.get(algo))
            ax.set_xlabel("follower uptime (s)"); ax.set_ylabel("goodput (B/s)"); ax.set_title("Goodput (10 s windows)")
            ax.grid(alpha=.3); ax.legend(); fig.tight_layout(); fig.savefig(os.path.join(out, "plot_goodput.png"), dpi=140); plt.close(fig)
    except ImportError:
        notes.append("matplotlib missing: plots skipped")

    print(open(os.path.join(out, "report.md")).read())
    print("Files written to", os.path.abspath(out))


if __name__ == "__main__":
    main()
