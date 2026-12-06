#!/bin/sh
# One command to verify everything that CAN be verified without the ESP32 boards.
cd "$(dirname "$0")" || exit 1
rc=0
echo "== 1. firmware copies identical to firmware/common =="
for sk in car1_leader car2_srot_follower car3_aes_follower; do
  for f in firmware/common/*; do cmp -s "$f" "firmware/$sk/$(basename "$f")" || { echo "OUT OF SYNC: $sk/$(basename "$f")  -> run: python tools/sync_common.py"; rc=1; }; done
done; [ $rc -eq 0 ] && echo "ok"
echo "== 2. C crypto + HMAC vs independent references =="; python3 tests/test_crypto_host.py || rc=1
echo "== 2b. exported symbol names (ESP-IDF clash guard) =="; sh tests/test_symbol_names.sh || rc=1
echo "== 3. firmware syntax/type check (host stubs) =="; sh tests/check_firmware_syntax.sh || rc=1
echo "== 3b. built-in LCD driver (I2C byte-stream decode) =="; sh tests/test_lcd_driver.sh || rc=1
echo "== 4. firmware JSON <-> CSV schema =="; python3 tests/test_schema_sync.py || rc=1
echo "== 4b. signed control protocol (Python frames -> C parser, incl. forged/replayed) =="; python3 tests/test_ctrl.py || rc=1
echo "== 5. collector + analyzer end-to-end (simulated cars) =="; python3 tests/test_pipeline.py || rc=1
echo "== 6. dashboard + control + attacks + browser (simulated cars) =="; python3 tests/test_dashboard.py || rc=1
echo; [ $rc -eq 0 ] && echo "ALL CHECKS PASSED" || echo "SOME CHECKS FAILED"
exit $rc
