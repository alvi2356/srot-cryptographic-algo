"""Dashboard + control path, end to end, with SIMULATED cars (the simulator behaves like the real leader for control).
Checks live statistics, every control verb, anti-replay / forged-frame rejection, the manual failsafe, CSRF guard,
CSV recording, and (if a headless browser is available) that the page loads and works with no JavaScript errors."""
import json, os, socket, subprocess, sys, tempfile, time, urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); C = os.path.join(ROOT, "collector")
sys.path.insert(0, C)
import ctrl
HTTP, UDP, SIMP = 8091, 4291, 5091
tmp = tempfile.mkdtemp(prefix="srot_dash_")
key = ctrl.load_mac_key()
procs = []
fails = []
def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond: fails.append(name)
def get():
    return json.load(urllib.request.urlopen(f"http://127.0.0.1:{HTTP}/api/state", timeout=3))
def post(verb, arg=0, header=True):
    req = urllib.request.Request(f"http://127.0.0.1:{HTTP}/api/control", data=json.dumps({"verb": verb, "arg": arg}).encode(),
                                 headers={"Content-Type": "application/json", **({"X-Requested-With": "srot-ui"} if header else {})})
    try:
        return json.load(urllib.request.urlopen(req, timeout=3)), 200
    except urllib.error.HTTPError as e:
        return json.load(e), e.code
def wait(pred, timeout=4.0):
    t = time.time()
    while time.time() - t < timeout:
        try:
            s = get()
            if pred(s): return s
        except Exception: pass
        time.sleep(0.15)
    return get()
try:
    procs.append(subprocess.Popen([sys.executable, os.path.join(C, "dashboard.py"), "--out", tmp, "--leader-ip", "127.0.0.1", "--leader-port", str(SIMP),
        "--port", str(UDP), "--http-port", str(HTTP), "--note", "dashboard test"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    time.sleep(1.5)
    procs.append(subprocess.Popen([sys.executable, os.path.join(C, "simulate_cars.py"), "--listen-port", str(SIMP), "--ticks", "0", "--rate", "40"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    s = wait(lambda s: s["counts"].get("TX", 0) > 300 and len(s["series"]) > 6, 25)

    print("-- live statistics --")
    check("simulated data flagged so the UI shows its warning banner", s["sim"] is True)
    check("all three cars online", [c["online"] for c in s["cars"] if c["node"] in ("car1", "car2", "car3")] == [True, True, True])
    b1, b2 = s["bench"]["SROT"], s["bench"]["AES128CTR"]
    check("benchmarks populated for both algorithms", all(x["enc_us"]["med"] and x["dec_us"]["med"] and x["rtt_ms"]["med"] for x in (b1, b2)))
    check("SIM cost model recovered (SROT 64B ~19.9us, via cycles/MHz)", abs(s["payload"]["SROT"]["64"]["enc_us"] - (2600 + 34 * 64) / 240) < 1.0, str(s["payload"]["SROT"]["64"]))
    check("memory info present (ctx bytes SROT 16 / AES 176)", (b1["ctx_bytes"], b2["ctx_bytes"]) == (16, 176))
    check("leader reports control state", s["leader_ctl"].get("mode") in ("AUTO", "MANUAL"))

    print("-- control verbs reach the leader (signed) --")
    check("CSRF guard: POST without header refused", post("DRIVE", 1, header=False)[1] == 403)
    check("invalid verb refused by dashboard", post("FLY", 1)[1] == 400)
    check("out-of-range argument refused by dashboard", post("DRIVE", 9)[1] == 400)
    post("MODE", 1); s = wait(lambda s: s["leader_ctl"].get("mode") == "MANUAL")
    check("MODE manual -> leader MANUAL and STOPPED", s["leader_ctl"]["mode"] == "MANUAL" and s["leader_ctl"]["cmd"] == "STOP", str(s["leader_ctl"]))
    post("DRIVE", 1); s = wait(lambda s: s["leader_ctl"].get("cmd") == "FWD")
    check("DRIVE forward", s["leader_ctl"]["cmd"] == "FWD")
    check("follower cards follow the command", wait(lambda s: any(c["node"] == "car2" and c["cmd"] == "FWD" for c in s["cars"]), 4) is not None
          and any(c["node"] == "car2" and c["cmd"] == "FWD" for c in get()["cars"]))
    post("SPEED", 90); s = wait(lambda s: s["leader_ctl"].get("speed") == 90); check("SPEED 90", s["leader_ctl"]["speed"] == 90)
    post("RATE", 20); s = wait(lambda s: s["leader_ctl"].get("tx_hz") == 20); check("RATE 20 Hz", s["leader_ctl"]["tx_hz"] == 20)
    post("RATE", 10)
    post("TX", 0); s = wait(lambda s: s["leader_ctl"].get("tx_on") == 0); n0 = get()["counts"]["TX"]; time.sleep(1.5); n1 = get()["counts"]["TX"]
    check("TX off stops benchmark traffic", s["leader_ctl"]["tx_on"] == 0 and n1 - n0 <= 2, f"{n1 - n0} extra TX events")
    post("TX", 1); time.sleep(1.5); n2 = get()["counts"]["TX"]
    check("TX on resumes traffic", n2 - n1 > 20, f"{n2 - n1} new TX events")
    post("DRIVE", 4); wait(lambda s: s["leader_ctl"].get("cmd") == "RIGHT"); post("STOP", 0)
    s = wait(lambda s: s["leader_ctl"].get("cmd") == "STOP"); check("STOP", s["leader_ctl"]["cmd"] == "STOP")
    post("MODE", 0); s = wait(lambda s: s["leader_ctl"].get("mode") == "AUTO"); check("MODE auto", s["leader_ctl"]["mode"] == "AUTO")

    print("-- failsafe + attacks on the control channel --")
    post("DRIVE", 2); wait(lambda s: s["leader_ctl"].get("cmd") == "BACK")
    s = wait(lambda s: s["leader_ctl"].get("last") == "FAILSAFE", 5)       # no keep-alives -> leader stops itself
    check("manual failsafe: leader stops when keep-alives stop", s["leader_ctl"]["last"] == "FAILSAFE" and s["leader_ctl"]["cmd"] == "STOP", str(s["leader_ctl"]))
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rej0 = get()["leader_ctl"]["rej"]
    frame = ctrl.build(key, int(time.time() * 1000) + 10_000_000, "DRIVE", 1).decode()
    sock.sendto((frame[:-1] + ("0" if frame[-1] != "0" else "1")).encode(), ("127.0.0.1", SIMP))
    s = wait(lambda s: s["leader_ctl"].get("last") == "BAD_TAG")
    check("forged control frame rejected (BAD_TAG) and car did not move", s["leader_ctl"]["last"] == "BAD_TAG" and s["leader_ctl"]["cmd"] == "STOP" and s["leader_ctl"]["rej"] == rej0 + 1, str(s["leader_ctl"]))
    old = ctrl.build(key, 5, "DRIVE", 1)                                     # properly signed but ancient counter == replayed capture
    sock.sendto(old, ("127.0.0.1", SIMP))
    s = wait(lambda s: s["leader_ctl"].get("last") == "REPLAY")
    check("replayed (stale-counter) frame rejected (REPLAY)", s["leader_ctl"]["last"] == "REPLAY" and s["leader_ctl"]["cmd"] == "STOP")
    sock.sendto(ctrl.build(bytes(32), int(time.time() * 1000) + 20_000_000, "DRIVE", 1), ("127.0.0.1", SIMP))
    s = wait(lambda s: s["leader_ctl"]["rej"] >= rej0 + 3)
    check("frame signed with a wrong key rejected", s["leader_ctl"]["last"] == "BAD_TAG" and s["leader_ctl"]["cmd"] == "STOP")

    print("-- recording --")
    rows = {f: sum(1 for _ in open(os.path.join(tmp, f))) - 1 for f in ("tx_events.csv", "rx_events.csv", "leader_stats.csv", "device_info.csv")}
    check("CSV dataset still written while the dashboard runs", rows["tx_events.csv"] > 100 and rows["rx_events.csv"] > 100 and rows["device_info.csv"] >= 3 and rows["leader_stats.csv"] >= 1, str(rows))

    print("-- page in a real (headless) browser --")
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            br = p.chromium.launch(); pg = br.new_page(viewport={"width": 1280, "height": 1400}); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
            pg.goto(f"http://127.0.0.1:{HTTP}/"); pg.wait_for_timeout(2500)
            check("page renders 3 car cards", pg.locator("#cars .car").count() == 3)
            check("comparison table has rows", pg.locator("#cmp tr").count() >= 15)
            check("SIM banner visible", pg.locator("#simBanner").is_visible())
            pg.click("#modeSeg button[data-m='1']"); pg.wait_for_timeout(800)
            b = pg.locator("#pad button[data-c='3']").bounding_box(); pg.mouse.move(b["x"] + 8, b["y"] + 8); pg.mouse.down(); pg.wait_for_timeout(1000)
            held = pg.inner_text("#state"); pg.mouse.up(); pg.wait_for_timeout(800)
            check("holding the on-screen LEFT button drives LEFT", "LEFT" in held, held.replace("\n", " "))
            check("releasing the button stops", "STOP" in pg.inner_text("#state"))
            check("no JavaScript errors", not errs, "; ".join(errs[:3]))
            br.close()
    except Exception as e:
        print("skip  browser test not available:", str(e).splitlines()[0][:100])
finally:
    for p in procs:
        p.kill()
print("\nRESULT:", "DASHBOARD OK" if not fails else f"FAILED: {fails}")
sys.exit(1 if fails else 0)
