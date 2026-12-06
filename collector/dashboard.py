#!/usr/bin/env python3
"""SROT convoy control panel + live benchmark dashboard (also records the full CSV dataset).

    python collector/dashboard.py --note "SROT vs AES, 1 m"      then open  http://localhost:8000

Connect the PC to the leader's Wi-Fi ("Rolling") first. This replaces collector.py (it runs the same collector inside).
  * Control: signed (HMAC) commands to the leader - mode, drive, speed, send rate, traffic on/off, emergency stop.
  * Live benchmark: SROT vs AES-128-CTR over a rolling window of the last --window packets, for all three cars.
The UI is plain HTML/JS served from this process: no internet and no extra Python packages needed.
"""
import argparse, json, os, socket, statistics, sys, threading, time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import collector as col
import ctrl

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, "web")
ALGOS = ("SROT", "AES128CTR")
CMD_NAMES = ["STOP", "FWD", "BACK", "LEFT", "RIGHT"]


def med(v):
    return statistics.median(v) if v else None


def pct(v, q):
    if not v:
        return None
    s = sorted(v)
    return s[min(len(s) - 1, int(q * (len(s) - 1) + 0.5))]


def stat3(v):
    return {"med": med(v), "p95": pct(v, 0.95), "n": len(v)}


class Live:
    """Rolling in-memory statistics fed by the collector (the CSV files remain the authoritative dataset)."""

    def __init__(self, window, cpu_ma, volt, run_id, note):
        self.lock = threading.Lock()
        self.window, self.p_mw = window, cpu_ma * volt
        self.run_id, self.note = run_id, note
        self.tx = {a: deque(maxlen=window) for a in ALGOS}
        self.rx = {a: deque(maxlen=window) for a in ALGOS}
        self.info, self.seen, self.rxlast = {}, {}, {}
        self.ctl, self.stat = {}, {}
        self.counts = defaultdict(int)
        self.sim = False
        self.series = deque(maxlen=240)
        self.started = time.time()

    def mhz(self, node):
        return float(self.info.get(node, {}).get("cpu_mhz") or 240.0)

    def on_event(self, ev, msg, pc_ts):
        node = msg.get("node", "?")
        with self.lock:
            self.seen[node] = pc_ts
            self.counts[ev] += 1
            if msg.get("src") == "SIM":
                self.sim = True
            if ev == "INFO":
                self.info[node] = dict(msg, pc_ts=pc_ts)
            elif ev == "CTL":
                self.ctl = dict(msg, pc_ts=pc_ts)
            elif ev == "STAT":
                self.stat = dict(msg, pc_ts=pc_ts)
            elif ev == "TX" and msg.get("algo") in self.tx:
                f = self.mhz(node)
                su, cu, mu = (float(msg.get(k, 0)) / f for k in ("enc_setup_cyc", "enc_crypt_cyc", "mac_cyc"))
                self.tx[msg["algo"]].append(dict(
                    pc_ts=pc_ts, len=int(msg.get("len", 0)), setup_us=su, enc_us=su + cu, mac_us=mu,
                    rtt_us=float(msg.get("rtt_us", -1)), proc_us=float(msg.get("ack_proc_us", 0))))
            elif ev == "RX" and msg.get("algo") in self.rx:
                f = self.mhz(node)
                dec = (float(msg.get("dec_setup_cyc", 0)) + float(msg.get("dec_crypt_cyc", 0))) / f
                self.rxlast[node] = dict(msg, pc_ts=pc_ts)
                self.rx[msg["algo"]].append(dict(
                    pc_ts=pc_ts, t=float(msg.get("t", 0)), len=int(msg.get("len", 0)), status=msg.get("status", ""),
                    dec_us=dec, mac_us=float(msg.get("mac_cyc", 0)) / f, rx_bytes=float(msg.get("rx_bytes", 0)),
                    rx_ok=float(msg.get("rx_ok", 0))))

    # ---------------- per-algorithm metrics over the rolling window ----------------
    def bench(self, algo, now):
        tx, rx = list(self.tx[algo]), list(self.rx[algo])
        ok = [r for r in rx if r["status"] == "OK"]
        rtt = [r for r in tx if r["rtt_us"] >= 0]
        recent = [r for r in ok if now - r["pc_ts"] <= 10]
        goodput = pps = None
        if len(recent) >= 2 and recent[-1]["t"] > recent[0]["t"]:
            dt = (recent[-1]["t"] - recent[0]["t"]) / 1000.0
            goodput = (recent[-1]["rx_bytes"] - recent[0]["rx_bytes"]) / dt
            pps = (recent[-1]["rx_ok"] - recent[0]["rx_ok"]) / dt
        fol = next((m for m in self.rxlast.values() if m.get("algo") == algo), {})
        ninfo = next((i for i in self.info.values() if i.get("algo") == algo and i.get("role") == "follower"), {})
        okc, gap = float(fol.get("rx_ok", 0) or 0), float(fol.get("lost_gap", 0) or 0)
        return {
            "n_tx": len(tx), "n_rx": len(rx),
            "enc_us": stat3([r["enc_us"] for r in tx]), "setup_us": stat3([r["setup_us"] for r in tx]),
            "mac_us": stat3([r["mac_us"] for r in tx]), "dec_us": stat3([r["dec_us"] for r in ok]),
            "enc_mbps": stat3([r["len"] * 8 / r["enc_us"] for r in tx if r["enc_us"] > 0]),
            "rtt_ms": stat3([r["rtt_us"] / 1000 for r in rtt]),
            "oneway_ms": stat3([(r["rtt_us"] - r["proc_us"]) / 2000 for r in rtt]),
            "ack_pct": 100.0 * len(rtt) / len(tx) if tx else None,
            "loss_pct": 100.0 * gap / (okc + gap) if (okc + gap) > 0 else None,
            "goodput_Bps": goodput, "pkts_per_s": pps,
            "energy_uJ": stat3([self.p_mw * (r["enc_us"] + r["mac_us"]) / 1000 for r in tx]),
            "rejected": int(sum(float(fol.get(k, 0) or 0) for k in ("auth_fail", "replay", "bad_pt", "bad_len"))),
            "sketch_bytes": ninfo.get("sketch_bytes"), "ctx_bytes": ninfo.get("ctx_bytes"),
            "free_heap": ninfo.get("free_heap"), "min_free_heap": ninfo.get("min_free_heap"), "aes_impl": ninfo.get("aes_impl"),
            "follower": fol.get("node"),
        }

    def payload_table(self):
        out = {}
        for a in ALGOS:
            rows = defaultdict(lambda: {"enc": [], "dec": []})
            for r in self.tx[a]:
                rows[r["len"]]["enc"].append(r["enc_us"])
            for r in self.rx[a]:
                if r["status"] == "OK":
                    rows[r["len"]]["dec"].append(r["dec_us"])
            out[a] = {str(k): {"enc_us": med(v["enc"]), "dec_us": med(v["dec"])} for k, v in sorted(rows.items())}
        return out

    def cars(self, now):
        names = sorted(set(self.seen) | {"car1", "car2", "car3"})
        out = []
        for n in names:
            if n == "?":
                continue
            inf, rl = self.info.get(n, {}), self.rxlast.get(n, {})
            leader = (inf.get("role") == "leader") or n == "car1"
            seen = self.seen.get(n)
            cmd = None
            if leader:
                cmd = self.ctl.get("cmd")
            elif rl:
                c = rl.get("cmd")
                cmd = CMD_NAMES[int(c)] if isinstance(c, (int, float)) and 0 <= int(c) < 5 else None
            out.append({
                "node": n, "role": "leader" if leader else "follower",
                "algo": "SROT+AES128CTR" if leader else (inf.get("algo") or rl.get("algo")),
                "online": seen is not None and now - seen < 5, "age": None if seen is None else now - seen,
                "cmd": cmd, "rssi": rl.get("rssi") if not leader else None,
                "rx_ok": rl.get("rx_ok"), "lost_gap": rl.get("lost_gap"), "auth_fail": rl.get("auth_fail"),
                "replay": rl.get("replay"), "bad_pt": rl.get("bad_pt"),
                "tx_srot": self.stat.get("tx_srot") if leader else None, "tx_aes": self.stat.get("tx_aes") if leader else None,
                "ack_srot": self.stat.get("ack_srot") if leader else None, "ack_aes": self.stat.get("ack_aes") if leader else None,
                "stations": self.stat.get("stations") if leader else None,
                "cpu_mhz": inf.get("cpu_mhz"), "sketch_bytes": inf.get("sketch_bytes"), "ctx_bytes": inf.get("ctx_bytes"),
                "free_heap": inf.get("free_heap"), "min_free_heap": inf.get("min_free_heap"), "aes_impl": inf.get("aes_impl"),
                "fw": inf.get("fw"),
            })
        return out

    def sample(self):
        """Called once per second: one point for the time-series charts."""
        now = time.time()
        with self.lock:
            pt = {"t": now}
            for a, k in (("SROT", "srot"), ("AES128CTR", "aes")):
                tx = list(self.tx[a])[-40:]
                ok = [r for r in list(self.rx[a])[-40:] if r["status"] == "OK"]
                rtt = [r["rtt_us"] / 1000 for r in tx if r["rtt_us"] >= 0]
                b = self.bench(a, now)
                pt[f"enc_{k}"], pt[f"dec_{k}"] = med([r["enc_us"] for r in tx]), med([r["dec_us"] for r in ok])
                pt[f"rtt_{k}"], pt[f"gp_{k}"] = med(rtt), b["goodput_Bps"]
            self.series.append(pt)

    def snapshot(self, ctl_age_limit=6.0):
        now = time.time()
        with self.lock:
            ctl = dict(self.ctl)
            if ctl:
                ctl["age"] = now - ctl.get("pc_ts", now)
            return {
                "now": now, "run_id": self.run_id, "note": self.note, "sim": self.sim, "window": self.window,
                "uptime_s": now - self.started, "counts": dict(self.counts), "energy_mw": self.p_mw,
                "leader_ctl": ctl, "cars": self.cars(now),
                "bench": {a: self.bench(a, now) for a in ALGOS}, "payload": self.payload_table(),
                "series": list(self.series),
            }


class Controller:
    def __init__(self, key, leader_ip, leader_port):
        self.key, self.dest, self.counter = key, (leader_ip, leader_port), ctrl.CounterSource()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def send(self, verb, arg):
        frame = ctrl.build(self.key, self.counter.next(), verb, arg)
        self.sock.sendto(frame, self.dest)
        return frame.decode()


def make_handler(live, controller):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json"):
            if isinstance(body, (dict, list)):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path in ("/", "/index.html"):
                self._send(200, open(os.path.join(WEB, "index.html"), "rb").read(), "text/html; charset=utf-8")
            elif path == "/api/state":
                self._send(200, live.snapshot())
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            if self.path != "/api/control":
                return self._send(404, {"error": "not found"})
            # CSRF guard: a web page on another site cannot set this header without a CORS pre-flight, which we never grant
            if self.headers.get("X-Requested-With") != "srot-ui":
                return self._send(403, {"ok": False, "error": "missing X-Requested-With"})
            try:
                n = int(self.headers.get("Content-Length", "0"))
                req = json.loads(self.rfile.read(min(n, 1024)) or b"{}")
                sent = controller.send(str(req.get("verb", "")), int(req.get("arg", 0)))
            except (ValueError, TypeError) as e:
                return self._send(400, {"ok": False, "error": str(e)})
            self._send(200, {"ok": True, "sent": sent.rsplit("|", 1)[0]})
    return H


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(HERE, "..", "data"))
    ap.add_argument("--leader-ip", default="192.168.4.1")
    ap.add_argument("--port", type=int, default=4211, help="UDP port to listen on (firmware sends telemetry to 4211)")
    ap.add_argument("--leader-port", type=int, default=0, help="port HELLO/CTRL go to (default: same as --port)")
    ap.add_argument("--note", default="")
    ap.add_argument("--duration", type=float, default=0)
    ap.add_argument("--serial", nargs="*")
    ap.add_argument("--http-port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 to open the panel from a phone on the same Wi-Fi")
    ap.add_argument("--window", type=int, default=600, help="packets per algorithm in the live statistics")
    ap.add_argument("--cpu-ma", type=float, default=50.0)
    ap.add_argument("--volt", type=float, default=3.3)
    ap.add_argument("--key-file", default=ctrl.DEFAULT_CONFIG, help="config.h that holds MAC_KEY")
    args = ap.parse_args()

    try:
        key = ctrl.load_mac_key(args.key_file)
    except (OSError, ValueError) as e:
        sys.exit(f"Cannot read MAC_KEY ({e}). Control commands need the same key as the firmware.")
    collector = col.Collector(args)
    live = Live(args.window, args.cpu_ma, args.volt, collector.run_id, args.note)
    collector.listeners.append(live.on_event)
    controller = Controller(key, args.leader_ip, args.leader_port or args.port)
    collector.start_threads()

    def sampler():
        while not collector.stop.is_set():
            live.sample()
            collector.stop.wait(1.0)
    threading.Thread(target=sampler, daemon=True).start()

    srv = ThreadingHTTPServer((args.host, args.http_port), make_handler(live, controller))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"[dashboard] open  http://{'localhost' if args.host == '127.0.0.1' else args.host}:{args.http_port}")
    if args.host != "127.0.0.1":
        print("[dashboard] WARNING: bound beyond localhost - anyone who can reach this port can drive the cars")
    try:
        collector.housekeeping()
    finally:
        srv.shutdown()


if __name__ == "__main__":
    main()
