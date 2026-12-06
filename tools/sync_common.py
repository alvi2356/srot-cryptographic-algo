"""Copy firmware/common/* into each Arduino sketch folder (Arduino needs files inside the sketch dir).
Run after editing anything in firmware/common/ (e.g. config.h)."""
import os, shutil
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FW = os.path.join(ROOT, "firmware")
COMMON = os.path.join(FW, "common")
SKETCHES = ["car1_leader", "car2_srot_follower", "car3_aes_follower"]
for sk in SKETCHES:
    for f in sorted(os.listdir(COMMON)):
        shutil.copy2(os.path.join(COMMON, f), os.path.join(FW, sk, f))
    print(f"synced {len(os.listdir(COMMON))} files -> firmware/{sk}/")
