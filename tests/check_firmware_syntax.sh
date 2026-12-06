#!/bin/sh
# Type/syntax check of the three sketches against host stubs of the Arduino/ESP32 APIs.
# This does NOT replace compiling for the real ESP32 (arduino-cli / Arduino IDE) - it only catches typos and type errors.
cd "$(dirname "$0")/.." || exit 1
rc=0
for hw in 0 1; do
  lcdflag=""; [ $hw -eq 1 ] && lcdflag="-DLCD_ENABLED=0"
  for sk in car1_leader car2_srot_follower car3_aes_follower; do
    out=$(g++ -fsyntax-only -Wall -Wextra -std=gnu++11 -DAES_USE_HARDWARE=$hw $lcdflag -Itests/stubs -Ifirmware/$sk -x c++ firmware/$sk/$sk.ino 2>&1)
    if [ -n "$out" ]; then echo "== $sk (HW_AES_test=$hw) =="; echo "$out"; rc=1; fi
  done
done
[ $rc -eq 0 ] && echo "firmware syntax/type check: OK (3 sketches)"
exit $rc
