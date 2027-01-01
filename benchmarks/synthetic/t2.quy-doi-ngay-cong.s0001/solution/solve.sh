#!/bin/bash
# Lời giải mẫu: chỉ dùng chuột và bàn phím trên màn hình ảo, như người dùng.
set -euo pipefail
export DISPLAY=:99

press() { xdotool "$@"; sleep 0.12; }
shot() { import -window root -depth 8 "$1"; }
# Số điểm ảnh của vạch chọn dòng trong bảng bên phải. Lưu xong thì phần mềm bỏ chọn, vạch này mất.
selected() { import -window root -crop 2x478+786+52 -depth 8 txt:- | grep -c '#4A6984' || true; }

for _ in $(seq 120); do
  xdotool search --onlyvisible --name . >/dev/null 2>&1 && break
  sleep 0.5
done
for _ in $(seq 40); do  # Đợi cửa sổ vẽ xong: hai ảnh liền nhau giống nhau.
  shot /tmp/a.ppm; sleep 0.4; shot /tmp/b.ppm
  cmp -s /tmp/a.ppm /tmp/b.ppm && break
done
press mousemove 45 12 click 1  # Tab "Bảng công".

save() {  # save <số thứ tự dòng, từ 0> <số công>
  for _ in 1 2 3; do
    press mousemove 706 300 click --repeat 15 --delay 8 4  # Về đầu danh sách.
    press mousemove 706 60 click 1                         # Chọn dòng đầu.
    if [ "$1" -gt 0 ]; then press key --delay 12 --repeat "$1" Down; fi
    press mousemove 749 555 click --repeat 3 --delay 40 1  # Ô "Quy đổi", bôi đen số cũ.
    press type --delay 25 "$2"
    if [ "$(selected)" -gt 0 ]; then
      press key Return
      sleep 0.2
      if [ "$(selected)" -eq 0 ]; then return 0; fi
    fi
  done
  echo "không lưu được dòng $1" >&2
  return 1
}

save 6 1.3  # Phạm Văn Toàn, 30/11/2026, Đ
save 9 1.4  # Phạm Văn Toàn, 03/12/2026, Đ
save 10 1.75  # Phạm Văn Toàn, 04/12/2026, TR
save 25 1.5  # Phạm Văn Toản, 01/12/2026, D
save 26 1.3  # Phạm Văn Toản, 02/12/2026, Đ
save 28 2  # Phạm Văn Toản, 04/12/2026, TR
save 37 1  # Lê Thị Hồng Nhung, 01/12/2026, TC
save 41 1.75  # Lê Thị Hồng Nhung, 05/12/2026, D
save 60 1.2  # Trương Gia Hân, 30/11/2026, TC
save 62 1.75  # Trương Gia Hân, 02/12/2026, TR
save 65 1.65  # Trương Gia Hân, 05/12/2026, Đ

mkdir -p /app/output
cat > /app/output/answer.json <<'JSON'
{"so_dong": 11, "tong_cong": 16.6}
JSON
