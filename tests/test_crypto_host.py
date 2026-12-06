"""Cross-verify the C crypto used in the ESP32 firmware against independent references.
  SROT (C)        vs  reference/srot_ref.py
  AES-128-CTR (C) vs  pycryptodome  (independent, widely-used implementation)
Run:  python tests/test_crypto_host.py   (builds tests/crypto_cli with gcc first)"""
import os, subprocess, sys, random
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "reference"))
from srot_ref import Srot

def build():
    cmd = ["gcc", "-O2", "-Wall", "-Wextra", "-o", os.path.join(HERE, "crypto_cli"),
           os.path.join(HERE, "crypto_cli.c"),
           os.path.join(ROOT, "firmware/common/srot.c"), os.path.join(ROOT, "firmware/common/aes128.c")]
    subprocess.run(cmd, check=True)

def build_hmac():
    subprocess.run(["gcc", "-O2", "-Wall", "-Wextra", "-o", os.path.join(HERE, "hmac_cli"), os.path.join(HERE, "hmac_cli.c"),
                    os.path.join(ROOT, "firmware/common/hmac_sha256.c")], check=True)

def hmac_cli(key, data):
    return subprocess.run([os.path.join(HERE, "hmac_cli"), key.hex(), data.hex()], capture_output=True, text=True, check=True).stdout.strip()

def cli(mode, key, iv, data):
    return subprocess.run([os.path.join(HERE, "crypto_cli"), mode, key.hex(), iv.hex(), data.hex()],
                          capture_output=True, text=True, check=True).stdout.strip()

def main():
    build()
    rnd = random.Random(12345)
    sizes = [0 + 1, 15, 16, 17, 32, 64, 100, 128, 256, 1000, 4096]
    cases = [(bytes(16), bytes(8)), (b"\xff" * 16, b"\xff" * 8)]
    cases += [(rnd.randbytes(16), rnd.randbytes(8)) for _ in range(30)]
    ok_s = ok_a = total = 0
    aes_ref = None
    try:
        from Crypto.Cipher import AES
        aes_ref = AES
    except ImportError:
        print("pycryptodome not installed: AES check SKIPPED (pip install pycryptodome)")
    for key, iv in cases:
        for n in sizes:
            data = rnd.randbytes(n); total += 1
            ok_s += cli("srot", key, iv, data) == Srot(key, iv).crypt(data).hex()
            if aes_ref:
                ref = aes_ref.new(key, AES.MODE_CTR, nonce=iv, initial_value=0).encrypt(data).hex()
                ok_a += cli("aes", key, iv, data) == ref
    import hmac, hashlib
    build_hmac()
    ok_h = tot_h = 0
    for klen in (16, 32, 63, 64, 65, 100):                  # includes keys longer than the 64-byte block
        for dlen in (0, 1, 55, 56, 63, 64, 65, 119, 120, 128, 276, 1000):   # padding edge cases around block boundaries
            key, data = rnd.randbytes(klen), rnd.randbytes(dlen); tot_h += 1
            ok_h += hmac_cli(key, data) == hmac.new(key, data, hashlib.sha256).hexdigest()
    print(f"HMAC-SHA256 C vs Python hmac : {ok_h}/{tot_h} match")
    print(f"SROT  C vs Python reference : {ok_s}/{total} match")
    if aes_ref: print(f"AES-128-CTR C vs pycryptodome: {ok_a}/{total} match")
    good = ok_s == total and ok_h == tot_h and (aes_ref is None or ok_a == total)
    print("RESULT:", "ALL CRYPTO VERIFIED" if good else "MISMATCH - DO NOT FLASH")
    sys.exit(0 if good else 1)
main()
