#!/usr/bin/env python3
"""SROT convoy dataset collector.

Connect this PC to the leader's Wi-Fi ("Rolling"), then run:
    python collector.py --note "SROT vs AES, 1 m, clear line of sight"

How it works
  * The PC sends "HELLO" to the leader (192.168.4.1:4211) every 2 s, so the leader learns the PC's address.
  * The leader relays all telemetry (its own + both followers') to this PC on UDP port 4211.
  * Every datagram is stored raw (jsonl) AND parsed into append-only CSV files in --out (default ./data).
  * Re-running keeps appending to the same CSVs; the run_id column separates runs. Nothing is ever overwritten.
Optional: --serial COM5 COM6 reads the same JSON lines from USB serial (needs TELEMETRY_SERIAL=1 and pyserial).
"""
import argparse, csv, json, os, socket, sys, threading, time
from datetime import datetime
from schema import EVENTS, FILES, columns


class CsvSink:
    def __init__(self, path, cols):
        self.path, self.cols = path, cols
        exists = os.path.exists(path) and os.path.getsize(path) > 0
        if exists:
            with open(path, newline="") as f:
                header = next(csv.reader(f), None)
            if header != cols:
                sys.exit(f"ERROR: {path} has a different header than this version expects.\n"
                         f"Move/rename the old file (or use a new --out folder) and run again.")
        self.f = open(path, "a", newline="")
        self.w = csv.writer(self.f)
        if not exists:
            self.w.writerow(cols)
        self.n = 0

    def write(self, row):
        self.w.writerow(row); self.n += 1

    def flush(self):
        self.f.flush()


class Collector:
    def __init__(self, args):
        self.args = args
        self.run_id = datetime.now().strftime("%Y%m%dT%H%M%S")
        os.makedirs(os.path.join(args.out, "raw"), exist_ok=True)
        self.sinks = {ev: CsvSink(os.path.join(args.out, FILES[ev]), columns(ev)) for ev in EVENTS}
        self.raw = open(os.path.join(args.out, "raw", f"telemetry_{self.run_id}.jsonl"), "a")
        self.lock = threading.Lock()
        self.counts = {ev: 0 for ev in EVENTS}
        self.other = 0
        self.bad = 0
        self.last_rx = None
        self.stop = threading.Event()
        self.listeners = []                          # callables fn(ev, msg, pc_ts): used by the dashboard
        runs = os.path.join(args.out, "runs.csv")
        new = not os.path.exists(runs)
        with open(runs, "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["run_id", "start_iso", "note", "leader_ip", "port"])
            w.writerow([self.run_id, datetime.now().isoformat(timespec="seconds"), args.note, args.leader_ip, args.port])

    def handle_text(self, text, pc_ts):
        try:
            msg = json.loads(text)
            ev = msg["ev"]
        except Exception:
            with self.lock:
                self.bad += 1
            return
        with self.lock:
            self.last_rx = time.time()
            self.raw.write(json.dumps({"pc_ts": pc_ts, "msg": msg}) + "\n")
            if ev in EVENTS:
                row = [self.run_id, f"{pc_ts:.6f}", msg.get("src", ""), msg.get("node", "")]
                row += [msg.get(k, "") for k in EVENTS[ev]]
                self.sinks[ev].write(row)
                self.counts[ev] += 1
            else:
                self.other += 1                      # e.g. JOIN heartbeats, CTL reports: kept in raw only
        for fn in self.listeners:                    # outside the lock so a slow listener can never block writing
            try:
                fn(ev, msg, pc_ts)
            except Exception as e:                   # a UI bug must never stop data collection
                print("[collector] listener error:", e)

    def udp_loop(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("", self.args.port))
        sock.settimeout(0.5)
        threading.Thread(target=self.hello_loop, args=(sock,), daemon=True).start()
        while not self.stop.is_set():
            try:
                data, _ = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            self.handle_text(data.decode("utf-8", "replace").strip(), time.time())

    def hello_loop(self, sock):
        dest = (self.args.leader_ip, self.args.leader_port or self.args.port)
        while not self.stop.is_set():
            try:
                sock.sendto(b"HELLO", dest)
            except OSError:
                pass
            self.stop.wait(2.0)

    def serial_loop(self, spec):
        try:
            import serial
        except ImportError:
            sys.exit("--serial needs pyserial:  pip install pyserial")
        port, _, baud = spec.partition(":")
        ser = serial.Serial(port, int(baud or 115200), timeout=1)
        while not self.stop.is_set():
            line = ser.readline().decode("utf-8", "replace").strip()
            if line.startswith("{"):
                self.handle_text(line, time.time())

    def start_threads(self):
        threads = [threading.Thread(target=self.udp_loop, daemon=True)]
        for s in self.args.serial or []:
            threads.append(threading.Thread(target=self.serial_loop, args=(s,), daemon=True))
        for t in threads:
            t.start()
        print(f"[collector] run_id={self.run_id}  out={os.path.abspath(self.args.out)}  note={self.args.note!r}")
        print(f"[collector] listening on UDP :{self.args.port}, HELLO -> {self.args.leader_ip}  (Ctrl+C to stop)")

    def run(self):
        self.start_threads()
        self.housekeeping()

    def housekeeping(self):
        t0 = last_flush = last_print = time.time()
        try:
            while True:
                time.sleep(0.5)
                now = time.time()
                if now - last_flush >= 1.0:
                    with self.lock:
                        for s in self.sinks.values():
                            s.flush()
                        self.raw.flush()
                    last_flush = now
                if now - last_print >= 5.0:
                    last_print = now
                    with self.lock:
                        c = dict(self.counts)
                        age = None if self.last_rx is None else now - self.last_rx
                        bad = self.bad
                    msg = " ".join(f"{k}={v}" for k, v in c.items())
                    print(f"[collector] {msg} bad_json={bad} last_msg_age={'n/a' if age is None else f'{age:.1f}s'}")
                    if age is None and now - t0 > 15:
                        print("[collector] WARNING: nothing received. Is the PC connected to Wi-Fi 'Rolling'? "
                              "Can you ping 192.168.4.1? Is the leader powered?")
                if self.args.duration and now - t0 >= self.args.duration:
                    break
        except KeyboardInterrupt:
            pass
        finally:
            self.stop.set()
            time.sleep(0.6)
            with self.lock:
                for s in self.sinks.values():
                    s.flush()
                self.raw.flush()
            print("[collector] stopped. rows written:", {k: s.n for k, s in self.sinks.items()})


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data"))
    ap.add_argument("--leader-ip", default="192.168.4.1")
    ap.add_argument("--port", type=int, default=4211, help="UDP port to listen on (firmware sends to 4211)")
    ap.add_argument("--leader-port", type=int, default=0, help="port HELLO is sent to (default: same as --port)")
    ap.add_argument("--note", default="", help="free text describing the conditions of this run (distance, battery, ...)")
    ap.add_argument("--duration", type=float, default=0, help="stop after N seconds (default: run until Ctrl+C)")
    ap.add_argument("--serial", nargs="*", help="also read telemetry from USB serial ports, e.g. COM5 COM6:115200")
    Collector(ap.parse_args()).run()
