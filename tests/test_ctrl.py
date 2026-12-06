"""Signed control protocol: Python frames -> the C parser that runs on the leader. Includes attack cases."""
import os, subprocess, sys, hmac, hashlib
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "collector"))
import ctrl
subprocess.run(["gcc", "-O2", "-Wall", "-Wextra", "-o", os.path.join(HERE, "ctrl_cli"), os.path.join(HERE, "ctrl_cli.c"),
                os.path.join(ROOT, "firmware/common/convoy_ctrl.c"), os.path.join(ROOT, "firmware/common/hmac_sha256.c")], check=True)
key = ctrl.load_mac_key()
def c_parse(frame: bytes, last=0, k=key):
    out = subprocess.run([os.path.join(HERE, "ctrl_cli"), k.hex(), str(last), frame.decode()], capture_output=True, text=True).stdout.split()
    return out
fails = []
def check(name, got, want):
    ok = got == want
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  got={got} want={want}"))
    if not ok: fails.append(name)

check("config.h key parsed (32 bytes)", len(key), 32)
for verb, arg in (("MODE", 1), ("MODE", 0), ("DRIVE", 4), ("DRIVE", 0), ("SPEED", 255), ("RATE", 50), ("RATE", 1), ("TX", 0), ("STOP", 0)):
    r = c_parse(ctrl.build(key, 1000, verb, arg))
    check(f"valid {verb} {arg} accepted by C parser", r[:3], ["OK", verb, str(arg)])
check("python verify == C parse (valid)", ctrl.verify(key, ctrl.build(key, 5, "DRIVE", 2))[:3], ("OK", "DRIVE", 2))

good = ctrl.build(key, 2000, "DRIVE", 1).decode()
check("forged tag rejected", c_parse((good[:-1] + ("0" if good[-1] != "0" else "1")).encode())[0], "BAD_TAG")
check("tampered argument rejected (tag no longer matches)", c_parse(good.replace("|DRIVE|1|", "|DRIVE|2|").encode())[0], "BAD_TAG")
check("tampered verb rejected", c_parse(good.replace("DRIVE", "STOP_").encode())[0], "BAD_TAG")
check("wrong key rejected", c_parse(good.encode(), k=bytes(32))[0], "BAD_TAG")
check("replay (same counter) rejected", c_parse(good.encode(), last=2000)[0], "REPLAY")
check("old counter rejected", c_parse(good.encode(), last=99999)[0], "REPLAY")
check("newer counter accepted", c_parse(good.encode(), last=1999)[0], "OK")
check("no tag -> format error", c_parse(b"CTRL|1|DRIVE|1")[0], "BAD_FORMAT")
check("short tag -> format error", c_parse(b"CTRL|1|DRIVE|1|abcd")[0], "BAD_FORMAT")
check("not a CTRL frame", c_parse(b"HELLO")[0], "BAD_FORMAT")
check("garbage", c_parse(b"CTRL|||||||||||||||||||||")[0], "BAD_FORMAT")

def signed(msg):  # properly signed but semantically invalid, built independently of ctrl.build
    return (msg + "|" + hmac.new(key, msg.encode(), hashlib.sha256).digest()[:8].hex()).encode()
check("signed but unknown verb", c_parse(signed("CTRL|5|FLY|1"))[0], "BAD_VERB")
check("signed but DRIVE 9 out of range", c_parse(signed("CTRL|5|DRIVE|9"))[0], "BAD_ARG")
check("signed but SPEED 300 out of range", c_parse(signed("CTRL|5|SPEED|300"))[0], "BAD_ARG")
check("signed but RATE 0 out of range", c_parse(signed("CTRL|5|RATE|0"))[0], "BAD_ARG")
check("signed but non-numeric counter", c_parse(signed("CTRL|abc|DRIVE|1"))[0], "BAD_FORMAT")
for bad in (("DRIVE", 9), ("FLY", 1), ("SPEED", 999)):
    try: ctrl.build(key, 1, *bad); check(f"python builder refuses {bad}", False, True)
    except ValueError: check(f"python builder refuses {bad}", True, True)
src = ctrl.CounterSource(); a = [src.next() for _ in range(2000)]
check("counter source strictly increasing", all(x < y for x, y in zip(a, a[1:])), True)
print("\nRESULT:", "CONTROL PROTOCOL OK" if not fails else f"FAILED: {fails}")
sys.exit(1 if fails else 0)
