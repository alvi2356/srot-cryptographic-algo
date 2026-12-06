"""End-to-end test with SIMULATED cars: collector <-UDP- simulator, then analyzer vs known ground truth.
Uses a temp folder; never touches ./data."""
import json, os, subprocess, sys, tempfile, time
import pandas as pd
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); C = os.path.join(ROOT, "collector")
tmp = tempfile.mkdtemp(prefix="srot_sim_"); truth = os.path.join(tmp, "truth.json")
col = subprocess.Popen([sys.executable, os.path.join(C, "collector.py"), "--out", tmp, "--leader-ip", "127.0.0.1",
                        "--leader-port", "5057", "--port", "4261", "--duration", "14", "--note", "pipeline test"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1)
subprocess.run([sys.executable, os.path.join(C, "simulate_cars.py"), "--listen-port", "5057", "--ticks", "2500", "--rate", "500",
                "--loss", "0.04", "--telem-loss", "0.02", "--truth", truth], check=True, stdout=subprocess.DEVNULL)
col.wait()
fails = []
def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond: fails.append(name)

r = subprocess.run([sys.executable, os.path.join(C, "analyze.py"), "--data", tmp], capture_output=True, text=True)
check("analyzer refuses simulated data by default", r.returncode != 0)
r = subprocess.run([sys.executable, os.path.join(C, "analyze.py"), "--data", tmp, "--allow-sim"], capture_output=True, text=True)
check("analyzer runs with --allow-sim", r.returncode == 0, r.stderr[-200:])
report = open(os.path.join(tmp, "analysis", "report.md")).read()
check("report carries SIMULATED warning banner", report.startswith("# !!! INCLUDES SIMULATED"))

tx, rx = pd.read_csv(os.path.join(tmp, "tx_events.csv")), pd.read_csv(os.path.join(tmp, "rx_events.csv"))
check("no empty cells in TX/RX columns (simulator+schema agree)", not tx.drop(columns=[]).isna().any().any() and not rx.isna().any().any())
check("raw jsonl written", len(os.listdir(os.path.join(tmp, "raw"))) == 1)
loss, t = pd.read_csv(os.path.join(tmp, "analysis", "loss_by_session.csv")), json.load(open(truth))
for algo, v in t.items():
    row = loss[loss.algo == algo].iloc[0]
    want = 100 * v["dropped"] / v["sent"]
    check(f"{algo} radio loss equals ground truth", abs(row.radio_loss_pct - want) < 1e-9, f"{row.radio_loss_pct:.3f} vs {want:.3f}")
    check(f"{algo} auth_fail count equals ground truth", int(row.auth_fail) == v["auth_fail"])
m = pd.read_csv(os.path.join(tmp, "analysis", "packets_merged.csv"))
check("merged table has both tx and rx events joined", (m.tx_event & m.rx_event).sum() > 1000)
s = pd.read_csv(os.path.join(tmp, "analysis", "summary_by_payload.csv"))
sr = s[(s.algo == "SROT") & (s.len == 64)].iloc[0]
check("cycles->microseconds conversion (SIM model: 2600+34*64 cycles @240MHz ~ 19.9us)", abs(sr.enc_us_median - (2600 + 34 * 64) / 240) < 0.5, f"{sr.enc_us_median:.2f}")
print("\nRESULT:", "PIPELINE OK" if not fails else f"FAILED: {fails}")
sys.exit(1 if fails else 0)
