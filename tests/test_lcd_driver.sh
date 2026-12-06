#!/bin/sh
cd "$(dirname "$0")/.." || exit 1
g++ -O1 -Wall -Wextra -std=gnu++11 -Itests/stubs -Ifirmware/common -o tests/lcd_test tests/test_lcd_driver.cpp 2>&1 | grep -v "defined but not used" ; ./tests/lcd_test
