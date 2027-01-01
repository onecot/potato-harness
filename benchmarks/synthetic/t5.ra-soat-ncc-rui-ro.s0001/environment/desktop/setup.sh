#!/bin/sh
# Mở sẵn Chromium đã đăng nhập vào phần mềm.
set -eu
chromium --no-sandbox "http://erp.local:8080/auth?token=erp-ra-soat-ncc-sess&next=/erp" >/tmp/chromium.log 2>&1 &
tries=0
until xdotool search --onlyvisible --class chromium >/dev/null 2>&1; do
    tries=$((tries + 1))
    [ "$tries" -le 100 ] || exit 1
    sleep 0.2
done
sleep 2
