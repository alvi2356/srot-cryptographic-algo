#!/usr/bin/env python3
"""FAKE convoy generator - for testing the collector/dashboard WITHOUT hardware.

!! Every number this script produces is INVENTED (cycle counts, RTTs, firmware sizes).
!! All events carry src="SIM". analyze.py ignores them unless you pass --allow-sim, and the dashboard shows a banner,
!! so they can never contaminate a real dataset by accident. Never quote results computed from this data.

It also behaves like the real leader for control: it accepts the dashboard's signed CTRL commands, rejects forged or
replayed ones, and reports its state (CTL events), so the control panel can be tried and tested without cars.

Two terminals:
    python simulate_cars.py --listen-port 5000 --ticks 0 --rate 10         (ticks 0 = run until Ctrl+C)
    python dashboard.py --out /tmp/simdata --leader-ip 127.0.0.1 --leader-port 5000 --port 4211
"""
import argparse, json, math, random, select, socket, time
import ctrl

SIZES = [16, 32, 64, 128, 256]
ALGO_NAME = {1: "SROT", 2: "AES128CTR"}
PLAN = [1, 3, 1, 4, 2, 0]          # FWD, LEFT, FWD, RIGHT, BACK, STOP  (same as the firmware)
CMD = ["STOP", "FWD", "BACK", "LEFT", "RIGHT"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--listen-port", type=int, default=5000)
    ap.add_argument("--ticks", type=int, default=3000, help="0 = run until Ctrl+C")
    ap.add_argument("--rate", type=float, default=200, help="real ticks/second at 10 Hz tx rate (use 10 for real time)")
    ap.add_argument("--loss", type=float, default=0.03)
    ap.add_argument("--telem-loss", type=float, default=0.02)
    ap.add_argument("--auth-fail", type=float, default=0.002)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--truth", default="")
    ap.add_argument("--key-file", default=ctrl.DEFAULT_CONFIG)
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    key = ctrl.load_mac_key(a.key_file)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("", a.listen_port))
    print(f"[sim] waiting for collector HELLO on UDP :{a.listen_port} ...")
    dest = None
    while dest is None:
        r, _, _ = select.select([sock], [], [], 1.0)
        if r:
            data, addr = sock.recvfrom(512)
            if data.startswith(b"HELLO"):
                dest = addr
    print(f"[sim] collector at {dest}, streaming" + (f" {a.ticks} ticks" if a.ticks else " until Ctrl+C"))

    def emit(msg, lossy=True):
        msg["src"] = "SIM"
        if lossy and rnd.random() < a.telem_loss:
            return
        sock.sendto(json.dumps(msg, separators=(",", ":")).encode(), dest)

    # ---- simulated leader control state (mirrors convoy_leader.h) ----
    S = dict(mode="AUTO", cmd=1, speed=180, tx_hz=10, tx_on=True, last="BOOT", ok=0, rej=0, ctr=0,
             plan_i=0, last_move=time.time(), last_drive=time.time())

    def emit_ctl():
        emit(dict(ev="CTL", node="car1", t=int(time.time() * 1000) % 10**9, mode=S["mode"], cmd=CMD[S["cmd"]], speed=S["speed"],
                  tx_hz=S["tx_hz"], tx_on=1 if S["tx_on"] else 0, last=S["last"], ok=S["ok"], rej=S["rej"]), lossy=False)

    def handle_ctrl(frame):
        status, verb, arg, counter = ctrl.verify(key, frame, S["ctr"])
        if status != "OK":
            S["rej"] += 1; S["last"] = status; emit_ctl(); return
        S["ctr"] = counter; S["ok"] += 1; S["last"] = "OK"
        if verb == "MODE":
            S["mode"] = "MANUAL" if arg else "AUTO"
            if not arg:
                S["cmd"] = PLAN[S["plan_i"]]; S["last_move"] = time.time()
            else:
                S["cmd"] = 0; S["last_drive"] = time.time()            # entering MANUAL: stop first
        elif verb == "DRIVE":
            S["mode"] = "MANUAL"; S["cmd"] = arg; S["last_drive"] = time.time()
        elif verb == "SPEED": S["speed"] = arg
        elif verb == "RATE": S["tx_hz"] = arg
        elif verb == "TX": S["tx_on"] = bool(arg)
        elif verb == "STOP": S["mode"] = "MANUAL"; S["cmd"] = 0
        emit_ctl()

    session = 1
    tx_total = {1: 0, 2: 0}; ack_total = {1: 0, 2: 0}
    st = {k: dict(rx_ok=0, rx_bytes=0, lost_gap=0, first=None, last=None, auth=0) for k in (1, 2)}
    truth = {k: dict(sent=0, delivered=0, dropped=0, auth_fail=0) for k in (1, 2)}
    nodes = {1: "car2", 2: "car3"}
    fake_sketch = {"car1": 1_050_000, "car2": 1_020_000, "car3": 1_030_000}

    def info(node, role, algo):
        emit(dict(ev="INFO", node=node, role=role, algo=algo, fw="SIM", cpu_mhz=240, sketch_bytes=fake_sketch[node],
                  flash_bytes=4194304, heap_total=320000, free_heap=200000, min_free_heap=190000,
                  ctx_bytes=16 if algo == "SROT" else 176, cyc_ovh=6, aes_impl="SW", up_ms=0))

    def cycles(algo, n):                       # INVENTED cost model, only to exercise the pipeline
        if algo == 1:
            return int(rnd.gauss(2600, 40)), int(rnd.gauss(34 * n, 6))
        return int(rnd.gauss(40, 3)), int(rnd.gauss(math.ceil(n / 16) * 3000, 60))

    def announce():
        info("car1", "leader", "SROT+AES128CTR"); info("car2", "follower", "SROT"); info("car3", "follower", "AES128CTR")
        for n, al in (("car2", "SROT"), ("car3", "AES128CTR")):
            emit(dict(ev="JOIN", node=n, algo=al, t=0))

    announce(); emit_ctl()
    tick, sim_ms, last_ctl_t = 0, 0.0, time.time()
    try:
        while a.ticks == 0 or tick < a.ticks:
            now = time.time()
            while select.select([sock], [], [], 0)[0]:           # non-blocking: handle any pending control frames
                data, _ = sock.recvfrom(512)
                if data.startswith(b"CTRL|"):
                    handle_ctrl(data)
            if S["mode"] == "AUTO" and now - S["last_move"] >= 5:
                S["plan_i"] = (S["plan_i"] + 1) % len(PLAN); S["cmd"] = PLAN[S["plan_i"]]; S["last_move"] = now
            if S["mode"] == "MANUAL" and S["cmd"] != 0 and now - S["last_drive"] > 1.5:
                S["cmd"] = 0; S["last"] = "FAILSAFE"; emit_ctl()                # dashboard went silent
            if now - last_ctl_t >= 2:
                last_ctl_t = now; emit_ctl()
            if not S["tx_on"]:
                time.sleep(0.05); continue

            tick += 1; seq = tick; n = SIZES[seq % len(SIZES)]
            sim_ms += 1000.0 / S["tx_hz"]; t_ms = int(sim_ms)
            cmd = S["cmd"]
            for algo in ((2, 1) if seq & 1 else (1, 2)):
                s = st[algo]
                tx_total[algo] += 1; truth[algo]["sent"] += 1
                es, ec = cycles(algo, n); mac = int(rnd.gauss(9000 + 45 * n, 120))
                dropped = rnd.random() < a.loss
                bad = (not dropped) and rnd.random() < a.auth_fail
                rtt, proc = -1, 0
                rx_common = dict(ev="RX", node=nodes[algo], t=t_ms + 5, algo=ALGO_NAME[algo], session=session, seq=seq, len=n,
                                 wire=12 + n + 8, mac_cyc=mac, rssi=rnd.randint(-62, -50), cmd=cmd, heap=200000)
                if dropped:
                    truth[algo]["dropped"] += 1
                elif bad:
                    truth[algo]["auth_fail"] += 1; s["auth"] += 1
                    emit(dict(rx_common, status="AUTH_FAIL", dec_setup_cyc=0, dec_crypt_cyc=0, proc_us=0, rx_ok=s["rx_ok"],
                              rx_bytes=s["rx_bytes"], lost_gap=s["lost_gap"], first_seq=s["first"] or 0, auth_fail=s["auth"],
                              replay=0, bad_pt=0, bad_len=0))
                else:
                    truth[algo]["delivered"] += 1
                    if s["first"] is None: s["first"] = seq
                    elif seq > s["last"] + 1: s["lost_gap"] += seq - s["last"] - 1
                    s["last"] = seq; s["rx_ok"] += 1; s["rx_bytes"] += n
                    ds, dc = cycles(algo, n)
                    proc = int((ds + dc + mac) / 240) + rnd.randint(40, 90)
                    rtt = proc + rnd.randint(2500, 9000); ack_total[algo] += 1
                    emit(dict(rx_common, status="OK", dec_setup_cyc=ds, dec_crypt_cyc=dc, proc_us=proc, rx_ok=s["rx_ok"],
                              rx_bytes=s["rx_bytes"], lost_gap=s["lost_gap"], first_seq=s["first"], auth_fail=s["auth"],
                              replay=0, bad_pt=0, bad_len=0))
                emit(dict(ev="TX", node="car1", t=t_ms, algo=ALGO_NAME[algo], session=session, seq=seq, len=n, wire=12 + n + 8,
                          enc_setup_cyc=es, enc_crypt_cyc=ec, mac_cyc=mac, tx_total=tx_total[algo], cmd=cmd,
                          rtt_us=rtt, ack_proc_us=proc, heap=200000))
            if tick % (5 * S["tx_hz"]) == 0:
                emit(dict(ev="STAT", node="car1", t=t_ms, session=session, seq=seq, tx_srot=tx_total[1], tx_aes=tx_total[2],
                          ack_srot=ack_total[1], ack_aes=ack_total[2], stations=2, heap=200000, min_heap=190000))
            if tick % (10 * S["tx_hz"]) == 0:
                announce()
            time.sleep(1.0 / (a.rate * S["tx_hz"] / 10.0))
    except KeyboardInterrupt:
        pass
    if a.truth:
        json.dump({ALGO_NAME[k]: v for k, v in truth.items()}, open(a.truth, "w"), indent=1)
    print("[sim] done. truth:", {ALGO_NAME[k]: v for k, v in truth.items()})


main()
