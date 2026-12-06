"""Append the compiler's size report to data/firmware_sizes.csv.
Arduino IDE / arduino-cli print e.g.:
   Sketch uses 1052281 bytes (80%) of program storage space. Maximum is 1310720 bytes.
   Global variables use 45112 bytes (13%) of dynamic memory ...
Usage:  python tools/record_build_size.py car2_srot_follower  "<paste or pipe the output>"
        arduino-cli compile ... | python tools/record_build_size.py car2_srot_follower"""
import csv, os, re, sys, datetime
label = sys.argv[1] if len(sys.argv) > 1 else "unknown"
text = sys.argv[2] if len(sys.argv) > 2 else sys.stdin.read()
a = re.search(r"Sketch uses (\d+) bytes", text); b = re.search(r"Global variables use (\d+) bytes", text)
if not (a and b):
    sys.exit("Could not find the 'Sketch uses ... / Global variables use ...' lines in the input")
path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "firmware_sizes.csv")
new = not os.path.exists(path)
with open(path, "a", newline="") as f:
    w = csv.writer(f)
    if new: w.writerow(["timestamp", "sketch", "flash_bytes", "static_ram_bytes"])
    w.writerow([datetime.datetime.now().isoformat(timespec="seconds"), label, a.group(1), b.group(1)])
print(f"recorded {label}: flash={a.group(1)} static_ram={b.group(1)} -> {path}")
