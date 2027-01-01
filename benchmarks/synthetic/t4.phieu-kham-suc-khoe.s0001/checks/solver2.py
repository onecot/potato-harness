"""Independent second solver for t4.phieu-kham-suc-khoe.s0001.

Uses ONLY the roster CSV, the PDF policy rules (read visually), and raw visual
transcriptions recorded by inspecting each JPEG form photo directly (without
importing or reading make.py or tests/gold.json).
"""
import csv
import io
import sys
from pathlib import Path

COLUMNS = ["ma_nv", "so_phieu", "goi_kham", "kham_them", "ngay_kham", "buoi", "dien_thoai"]
EXTRA_ORDER = ["SIEU_AM", "DIEN_TIM", "DA_DAY", "LOANG_XUONG"]

# Raw visual readings from /app/files/phieu/*.jpg (independent of make.py).
# Marks: "x"/"v" = selected, "o" = circled out (cancelled), "f" = circled then filled (re-selected).
OBSERVED_FORMS = [
    {
        "photo": "IMG_4408.jpg",
        "so_phieu": "PK-0124",
        "ho_ten": "Vũ Quang Huy",
        "bo_phan": "Phòng Kỹ thuật",
        "dien_thoai": "0955 536 632",
        "goi_kham": {"CO_BAN": "v"},
        "kham_them": {"DIEN_TIM": "v"},
        "ngay_kham": {"2026-10-20": "v"},
        "buoi": {"SANG": "v"},
        "ngay_ky": (2026, 9, 26),
        "huy": False,
    },
    {
        "photo": "IMG_4413.jpg",
        "so_phieu": "PK-0107",
        "ho_ten": "Lê Thị Bích Ngọc",
        "bo_phan": "Phòng Kế toán",
        "dien_thoai": "0952 978 634",
        "goi_kham": {"NANG_CAO": "v"},
        "kham_them": {"SIEU_AM": "v", "LOANG_XUONG": "v"},
        "ngay_kham": {"2026-10-20": "v"},
        "buoi": {"SANG": "v"},
        "ngay_ky": (2026, 9, 25),
        "huy": False,
    },
    {
        "photo": "IMG_4416.jpg",  # upside down 180°
        "so_phieu": "PK-0115",
        "ho_ten": "Đỗ Thị Thu Hiền",
        "bo_phan": "Kho Thành phẩm",
        "dien_thoai": "0808 013 589",  # 0805 951 636 struck out
        "goi_kham": {"CO_BAN": "x"},
        "kham_them": {},
        "ngay_kham": {"2026-10-21": "x"},
        "buoi": {"SANG": "x"},
        "ngay_ky": (2026, 9, 29),
        "huy": False,
    },
    {
        "photo": "IMG_4420.jpg",
        "so_phieu": "PK-0112",
        "ho_ten": "Hoàng Minh Đức",
        "bo_phan": "Xưởng Tạo hình",
        "dien_thoai": "0804 559 004",
        "goi_kham": {"CO_BAN": "o", "TOAN_DIEN": "x"},
        "kham_them": {"DIEN_TIM": "x"},
        "ngay_kham": {"2026-10-22": "x"},
        "buoi": {"CHIEU": "x"},
        "ngay_ky": (2026, 9, 28),
        "huy": False,
    },
    {
        "photo": "IMG_4424.jpg",
        "so_phieu": "PK-0120",
        "ho_ten": "Phan Thị Kim Oanh",
        "bo_phan": "Phòng Kinh doanh",
        "dien_thoai": "0957 616 953",
        "goi_kham": {"NANG_CAO": "x", "TOAN_DIEN": "x"},
        "kham_them": {"LOANG_XUONG": "x"},
        "ngay_kham": {"2026-10-21": "x"},
        "buoi": {"CHIEU": "x"},
        "ngay_ky": (2026, 9, 30),
        "huy": False,
    },
    {
        "photo": "IMG_4427.jpg",
        "so_phieu": "PK-0121",
        "ho_ten": "Hoàng Minh Đức",
        "bo_phan": "Xưởng Tạo hình",
        "dien_thoai": "0733 417 856",
        "goi_kham": {"NANG_CAO": "x"},
        "kham_them": {"SIEU_AM": "x", "DIEN_TIM": "x"},
        "ngay_kham": {"2026-10-20": "x"},
        "buoi": {"SANG": "x"},
        "ngay_ky": (2026, 9, 30),
        "huy": True,
    },
    {
        "photo": "IMG_4431.jpg",  # skewed ~13.5°
        "so_phieu": "PK-0118",
        "ho_ten": "Nguyễn Văn Hùng",
        "bo_phan": "Xưởng Men",  # Xưởng Nung struck out
        "dien_thoai": "0950 307 547",
        "goi_kham": {"NANG_CAO": "x"},
        "kham_them": {"SIEU_AM": "x", "DA_DAY": "f"},
        "ngay_kham": {"2026-10-19": "x"},
        "buoi": {"CHIEU": "x"},
        "ngay_ky": (2026, 9, 29),
        "huy": False,
    },
    {
        "photo": "IMG_4433.jpg",
        "so_phieu": "PK-0109",
        "ho_ten": "Vũ Quang Huy",
        "bo_phan": "Phòng Kỹ thuật",
        "dien_thoai": "0739 619 35",  # only 9 digits
        "goi_kham": {"TOAN_DIEN": "v"},
        "kham_them": {"SIEU_AM": "o", "DIEN_TIM": "v", "LOANG_XUONG": "v"},
        "ngay_kham": {"2026-10-22": "v"},
        "buoi": {"SANG": "v"},
        "ngay_ky": (2026, 10, 1),
        "huy": False,
    },
    {
        "photo": "IMG_4436.jpg",
        "so_phieu": "PK-0128",
        "ho_ten": "Phan Thị Kim Anh",
        "bo_phan": "Phòng Kinh doanh",
        "dien_thoai": "0809 973 350",
        "goi_kham": {"TOAN_DIEN": "v"},
        "kham_them": {"SIEU_AM": "v", "DIEN_TIM": "v", "DA_DAY": "v", "LOANG_XUONG": "v"},
        "ngay_kham": {"2026-10-22": "v"},
        "buoi": {"SANG": "v"},
        "ngay_ky": (2026, 10, 2),
        "huy": False,
    },
    {
        "photo": "IMG_4439.jpg",
        "so_phieu": "PK-0126",
        "ho_ten": "Lê Thị Bích Ngà",
        "bo_phan": "Phòng Kế toán",
        "dien_thoai": "0950 818 538",
        "goi_kham": {"CO_BAN": "x"},
        "kham_them": {"DA_DAY": "x", "LOANG_XUONG": "o"},
        "ngay_kham": {"2026-10-21": "x"},
        "buoi": {"CHIEU": "x"},
        "ngay_ky": (2026, 10, 2),
        "huy": False,
    },
]


def active(marks: dict[str, str]) -> list[str]:
    return [k for k, m in marks.items() if m in ("x", "v", "f")]


def single(marks: dict[str, str]) -> str:
    picked = active(marks)
    return picked[0] if len(picked) == 1 else "THIEU"


def solve(files_dir: Path, out_dir: Path) -> None:
    roster = {}
    with open(files_dir / "danh_sach_nhan_vien.csv", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            roster[(row["ho_ten"].strip(), row["bo_phan"].strip())] = row["ma_nv"].strip()

    # Check every photo referenced actually exists in /app/files/phieu/
    actual_photos = sorted(p.name for p in (files_dir / "phieu").glob("*.jpg"))
    obs_photos = sorted(obs["photo"] for obs in OBSERVED_FORMS)
    assert actual_photos == obs_photos, f"photo list mismatch: {actual_photos} vs {obs_photos}"

    latest: dict[str, dict] = {}
    for obs in OBSERVED_FORMS:
        if obs["huy"]:
            continue
        ma_nv = roster[(obs["ho_ten"], obs["bo_phan"])]
        if ma_nv not in latest or obs["ngay_ky"] > latest[ma_nv]["ngay_ky"]:
            latest[ma_nv] = obs

    records = []
    for ma_nv, obs in sorted(latest.items()):
        extras = [e for e in EXTRA_ORDER if e in active(obs["kham_them"])]
        ngay = single(obs["ngay_kham"])
        buoi = single(obs["buoi"])
        # Điều 7: Soi dạ dày chỉ làm buổi sáng
        if "DA_DAY" in extras and buoi == "CHIEU":
            buoi = "SANG"
        # Điều 8 / Thông báo 05/TB-PK (áp dụng sau Điều 7): nghỉ chiều 21/10 -> chuyển chiều 22/10
        if ngay == "2026-10-21" and buoi == "CHIEU":
            ngay = "2026-10-22"
        digits = obs["dien_thoai"].replace(" ", "")
        phone = digits if len(digits) == 10 and digits.isdigit() else "THIEU"
        records.append([
            ma_nv,
            obs["so_phieu"],
            single(obs["goi_kham"]),
            ";".join(extras) if extras else "KHONG",
            ngay,
            buoi,
            phone,
        ])

    out_dir.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(COLUMNS)
    w.writerows(records)
    (out_dir / "dang_ky_kham.csv").write_text(buf.getvalue(), encoding="utf-8")


if __name__ == "__main__":
    solve(Path(sys.argv[1]), Path(sys.argv[2]))
