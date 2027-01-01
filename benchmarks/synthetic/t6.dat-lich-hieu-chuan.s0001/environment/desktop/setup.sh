#!/bin/sh
set -eu
python3 /task/lich.py >/tmp/lich.log 2>&1 &
tries=0
until [ -f /tmp/lich.json ]; do
    tries=$((tries + 1))
    [ "$tries" -le 50 ] || exit 1
    sleep 0.1
done
chromium --no-sandbox "http://erp.local:8080/auth?token=erp-hieu-chuan-sess&next=/erp" "http://127.0.0.1:8972/" >/tmp/chromium.log 2>&1 &
tries=0
until xdotool search --onlyvisible --class chromium >/dev/null 2>&1; do
    tries=$((tries + 1))
    [ "$tries" -le 100 ] || exit 1
    sleep 0.2
done
sleep 2
