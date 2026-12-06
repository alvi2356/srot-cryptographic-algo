#!/bin/sh
# Guard against link-time name clashes with ESP-IDF (e.g. its own hmac_sha256).
# Every non-static function/variable defined by our C files must start with convoy_ or srot_.
cd "$(dirname "$0")/.." || exit 1
rc=0
for f in firmware/common/srot.c firmware/common/aes128.c firmware/common/hmac_sha256.c firmware/common/convoy_ctrl.c; do
  gcc -c -O1 -Ifirmware/common -o /tmp/sym_check.o "$f" || exit 1
  bad=$(nm /tmp/sym_check.o | awk '$2 ~ /^[TDBRCSG]$/ {print $3}' | grep -v -E '^(convoy_|srot_)')
  if [ -n "$bad" ]; then echo "FAIL $f exports un-prefixed symbols: $bad"; rc=1; else echo "ok   $f: all exported symbols are prefixed"; fi
done
exit $rc
