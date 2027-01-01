#!/usr/bin/env python3
"""Sinh bài t2.quy-doi-ngay-cong: dữ liệu phần mềm, quy định (PDF), đáp án và lời giải.

Chạy:  uv run --with reportlab --with matplotlib make.py
Đáp án luôn được tính từ dữ liệu bên dưới theo đúng các điều của quy định, không gõ tay.
"""

import json
import random
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path

import matplotlib
from reportlab import rl_config
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate

HERE = Path(__file__).resolve().parent
RNG = random.Random(490126)
rl_config.invariant = 1  # Cùng đầu vào thì cùng tệp PDF.

GROUP = "Kho lạnh"
MONDAY = date(2026, 11, 30)
DAYS = [MONDAY + timedelta(n) for n in range(6)]  # Thứ Hai đến thứ Bảy.
SYMBOLS = {  # Ký hiệu: tên, màu, hệ số in ở phần Chú giải.
    "N": ("Ca ngày", "#cfe8ff", D("1")),
    "D": ("Ca dài 12 giờ", "#d2f5d2", D("1.5")),
    "Đ": ("Ca đêm", "#c8d0ff", D("1.3")),
    "TR": ("Ca trực kho", "#ffd0a0", D("1.75")),
    "TC": ("Ca tăng cường", "#ffe98a", D("1.2")),
}
SKIP = "N"
NIGHT, NIGHT_FROM, NIGHT_NEW = "Đ", date(2026, 12, 3), D("1.4")
SATURDAY_EXTRA = D("0.25")
ONE_OFF = ("Phạm Văn Toản", date(2026, 12, 4), "TR", D("2"))
LEAVE_VALUE = D("1")

STAFF = [  # Tên, nhóm, ca từ thứ Hai đến thứ Bảy (None: sinh ngẫu nhiên).
    ("Nguyễn Đức Thịnh", "Bảo vệ", None),
    ("Phạm Văn Toàn", GROUP, ["Đ", "N", "N", "Đ", "TR", "N"]),
    ("Lý Thu Cúc", "Kho khô", None),
    ("Trần Hải Đăng", "Giao nhận", None),
    ("Phạm Văn Toản", GROUP, ["N", "D", "Đ", "N", "TR", "N"]),
    ("Đỗ Minh Khải", "Kho khô", None),
    ("Lê Thị Hồng Nhung", GROUP, ["N", "TC", "N", "N", "N", "D"]),
    ("Võ Thành Long", "Giao nhận", None),
    ("Lê Thị Hồng Nhàn", "Kho khô", None),
    ("Bùi Quốc Việt", "Bảo vệ", None),
    ("Trương Gia Hân", GROUP, ["TC", "N", "TR", "N", "N", "Đ"]),
    ("Hồ Ngọc Diễm", "Giao nhận", None),
]
OK, NO, WAIT = "duyet", "tu_choi", "cho_xu_ly"
LEAVES = [  # Người, từ ngày, đến ngày, ngày nộp, trạng thái, mã lý do.
    ("Trần Hải Đăng", date(2026, 11, 30), date(2026, 12, 1), date(2026, 11, 16), OK, None),
    ("Lê Thị Hồng Nhàn", date(2026, 12, 5), date(2026, 12, 5), date(2026, 11, 18), OK, None),
    ("Trương Gia Hân", date(2026, 12, 2), date(2026, 12, 2), date(2026, 11, 27), WAIT, None),
    ("Lê Thị Hồng Nhung", date(2026, 12, 1), date(2026, 12, 2), date(2026, 11, 19), OK, None),
    ("Đỗ Minh Khải", date(2026, 12, 3), date(2026, 12, 3), date(2026, 11, 20), NO, "HET_NGAY_PHEP"),
    ("Trương Gia Hân", date(2026, 11, 30), date(2026, 11, 30), date(2026, 11, 20), NO, "TRUNG_CA_TRUC"),
    ("Bùi Quốc Việt", date(2026, 12, 4), date(2026, 12, 5), date(2026, 11, 27), WAIT, None),
    ("Phạm Văn Toản", date(2026, 12, 8), date(2026, 12, 9), date(2026, 11, 25), OK, None),
]


def dmy(day):
    return day.strftime("%d/%m/%Y")


def write(path, text):
    target = HERE / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def dump(path, value):
    write(path, json.dumps(value, ensure_ascii=False, indent=1) + "\n")


def shifts():
    """Mỗi dòng bảng công: (chỉ số trong danh sách, mã người, tên, nhóm, ngày, ký hiệu)."""
    rows = []
    for person, (name, group, week) in enumerate(STAFF, 1):
        week = week or RNG.choices(list(SYMBOLS), weights=[5, 2, 2, 1, 2], k=len(DAYS))
        rows += [(len(rows) + n, person, name, group, day, sign) for n, (day, sign) in enumerate(zip(DAYS, week))]
    return rows


def convert(name, day, sign):
    """Số công phải nhập của một dòng, hoặc None khi dòng đó để trống."""
    if sign == SKIP:  # Điều 2
        return None
    if any(who == name and state == OK and first <= day <= last for who, first, last, _, state, _ in LEAVES):
        return LEAVE_VALUE  # Điều 3
    if (name, day, sign) == ONE_OFF[:3]:  # Thông báo, mục 2
        value = ONE_OFF[3]
    elif sign == NIGHT and day >= NIGHT_FROM:  # Thông báo, mục 1
        value = NIGHT_NEW
    else:  # Điều 1
        value = SYMBOLS[sign][2]
    return value + (SATURDAY_EXTRA if day.weekday() == 5 else 0)  # Điều 4


def comma(value):
    return str(value).replace(".", ",")


def policy(path):
    fonts = Path(matplotlib.get_data_path()) / "fonts/ttf"
    pdfmetrics.registerFont(TTFont("Sans", fonts / "DejaVuSans.ttf"))
    pdfmetrics.registerFont(TTFont("Sans-Bold", fonts / "DejaVuSans-Bold.ttf"))
    pdfmetrics.registerFontFamily("Sans", normal="Sans", bold="Sans-Bold", italic="Sans", boldItalic="Sans-Bold")
    title = ParagraphStyle("title", fontName="Sans-Bold", fontSize=14, leading=20, alignment=TA_CENTER)
    under = ParagraphStyle("under", fontName="Sans", fontSize=9.5, leading=14, alignment=TA_CENTER, textColor="#555555", spaceAfter=12)
    body = ParagraphStyle("body", fontName="Sans", fontSize=10.5, leading=16, spaceAfter=9)
    who, when, sign, value = ONE_OFF
    story = [
        Paragraph("QUY ĐỊNH QUY ĐỔI NGÀY CÔNG", title),
        Paragraph("Công ty Cổ phần Kho vận Tân Hải Long · Phòng Nhân sự · Áp dụng từ 01/03/2026", under),
        Paragraph(
            "<b>Điều 1. Hệ số.</b> Số công quy đổi của một dòng trên tab Bảng công bằng hệ số của ký hiệu ca, "
            "ghi ở phần \"Chú giải\" cuối hình bảng công trên phần mềm, trừ các trường hợp ở Điều 3 và Điều 4.", body),
        Paragraph(
            "<b>Điều 2. Dòng không nhập.</b> Dòng có ký hiệu N luôn để trống, kể cả thứ Bảy và kể cả ngày có đơn nghỉ phép, "
            "vì phần mềm tự tính công cho ca ngày. Mọi dòng có ký hiệu khác N đều phải nhập.", body),
        Paragraph(
            "<b>Điều 3. Ngày nghỉ phép.</b> Dòng phải nhập mà ngày của nó nằm trong một đơn nghỉ phép \"Đã duyệt\" của chính người đó "
            "(tab Đơn nghỉ phép, tính cả ngày đầu và ngày cuối của đơn) thì nhập 1 công, dù ghi ký hiệu gì và dù là thứ mấy. "
            "Đơn \"Chờ xử lý\" và đơn \"Đã từ chối\" coi như không có.", body),
        Paragraph(
            "<b>Điều 4. Thứ Bảy.</b> Ca làm việc vào thứ Bảy được cộng thêm "
            f"{comma(SATURDAY_EXTRA)} công vào hệ số của ký hiệu ca.", body),
        Paragraph("<b>Điều 5. Cách ghi.</b> Ghi đủ phần thập phân, không làm tròn.", body),
        PageBreak(),
        Paragraph("THÔNG BÁO SỐ 18/TB-NS", title),
        Paragraph("Ngày 27/11/2026 · Về việc sửa đổi hệ số quy đổi ngày công", under),
        Paragraph(
            f"<b>1.</b> Từ ngày {dmy(NIGHT_FROM)}, hệ số của ca đêm (ký hiệu {NIGHT}) là {comma(NIGHT_NEW)}. Ca đêm trước ngày này vẫn tính theo "
            "hệ số trong phần Chú giải. Phần Chú giải trên phần mềm chưa kịp sửa. Hệ số của các ký hiệu khác không đổi.", body),
        Paragraph(
            f"<b>2.</b> Riêng ca trực kho (ký hiệu {sign}) ngày {dmy(when)} của anh {who}, nhóm {GROUP}, tính {comma(value)} công vì kiêm trực kiểm kê. "
            "Ca trực kho của người khác và của những ngày khác vẫn theo Điều 1.", body),
        Paragraph("Các điều còn lại của Quy định quy đổi ngày công, gồm cả Điều 4 về thứ Bảy, giữ nguyên hiệu lực.", body),
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(
        str(path), pagesize=letter, leftMargin=60, rightMargin=60, topMargin=54, bottomMargin=54,
        title="Quy định quy đổi ngày công", author="Phòng Nhân sự",
    ).build(story)


SOLVE = r"""#!/bin/bash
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

@SAVES@

mkdir -p /app/output
cat > /app/output/answer.json <<'JSON'
@ANSWER@
JSON
"""


def main():
    rows = shifts()
    people = {name: n for n, (name, _, _) in enumerate(STAFF, 1)}
    seed = {
        "module": "cham_cong",
        "rows": {
            "tham_so": [
                {"khoa": "tuan", "gia_tri": json.dumps(f"49/2026 ({dmy(MONDAY)} - {dmy(MONDAY + timedelta(6))})")},
                {"khoa": "vi_tri_tab", "gia_tri": '"tren"'},
                {"khoa": "thu_tu_tab", "gia_tri": '"cong_truoc"'},
                {"khoa": "cua_so", "gia_tri": '"1180x760"'},
            ],
            "nhan_vien": [
                {"id": n, "ten": name, "nhom": group, "thu_viec": int(name == "Võ Thành Long"), "quyen_phep": RNG.randint(3, 12)}
                for n, (name, group, _) in enumerate(STAFF, 1)
            ],
            "bang_cong": [
                {"id": index + 1, "nhan_vien_id": person, "ngay": day.isoformat(), "ky_hieu": sign}
                for index, person, _, _, day, sign in rows
            ],
            "ky_hieu_ca": [
                {"ky_hieu": sign, "ten": name, "mau": colour, "quy_doi": float(value)}
                for sign, (name, colour, value) in SYMBOLS.items()
            ],
            "don_nghi_phep": [
                {
                    "id": n, "nguoi_id": people[who], "tu_ngay": dmy(first), "den_ngay": dmy(last),
                    "so_ngay": (last - first).days + 1, "ngay_nop": dmy(sent),
                    "phong": STAFF[people[who] - 1][1], "trang_thai": state, "ma_ly_do": reason,
                }
                for n, (who, first, last, sent, state, reason) in enumerate(LEAVES, 1)
            ],
        },
    }
    dump("environment/gui/seed.json", seed)
    policy(HERE / "environment/files/quy_dinh_quy_doi_cong.pdf")

    target = [(index, person, name, day, sign, convert(name, day, sign)) for index, person, name, group, day, sign in rows if group == GROUP]
    enter = [row for row in target if row[5] is not None]
    answer = {"so_dong": len(enter), "tong_cong": float(sum(row[5] for row in enter))}
    dump("tests/gold.json", {
        "dong": [{"nhan_vien_id": person, "ten": name, "ngay": day.isoformat(), "ky_hieu": sign, "quy_doi": float(value)}
                 for _, person, name, day, sign, value in enter],
        "bao_cao": answer,
        "allowed_changes": {"ket_qua_cong": [
            {"op": "insert", "match": {"nhan_vien_id": person, "ngay": day.isoformat()}} for _, person, _, day, _, _ in target]},
    })
    saves = "\n".join(f"save {index} {value}  # {name}, {dmy(day)}, {sign}" for index, _, name, day, sign, value in enter)
    write("solution/solve.sh", SOLVE.replace("@SAVES@", saves).replace("@ANSWER@", json.dumps(answer)))
    (HERE / "solution/solve.sh").chmod(0o755)
    print(json.dumps(answer), "|", "; ".join(f"{name} {day:%d/%m} {sign}={value}" for _, _, name, day, sign, value in enter))


if __name__ == "__main__":
    main()
