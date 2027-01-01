# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Generator of t5.phan-cong-xe-giao-hang.s0001. Run: uv run make.py (needs Docker for Chromium PDF)."""

import csv
import hashlib
import io
import itertools
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAME = "t5.phan-cong-xe-giao-hang.s0001"
ENV_BASE = "vnptaihackathon/track2-env-base@sha256:3737df3e0e3b27601753ce36c12c8a294d7f513aca2f153b4983cfc2410f2c41"
VERIFIER_BASE = "vnptaihackathon/track2-verifier-base@sha256:3e849538653f22ad62a3fa8a6d5ad44bafc24c1e001d19df48825a36159c2148"

COMPANY = "Công ty TNHH Vận tải Lạnh Bạch Đằng"
TEMP_RANK = {"THUONG": 0, "MAT": 1, "DONG_LANH": 2}
COLD_SURCHARGE = {
    ("DONG_LANH", "MAT"): 40_000,
    ("DONG_LANH", "THUONG"): 70_000,
    ("MAT", "THUONG"): 25_000,
}
PEAKS = [("06:00", "09:00"), ("16:00", "19:00")]
PEAK_TON_LIMIT = 2.5
STD_GAP = 30
CLEAN_GAP = 60
EVE_CUTOFF = "18:00"
EVE_SURCHARGE = 50_000

TRUCKS = [
    {"ma_xe": "XE-01", "loai_nhiet": "DONG_LANH", "tai_trong_kg": 2400, "tong_tai_tan": 3.5, "don_gia_km": 12000, "phi_xuat_bai": 180000, "max_phut_lai": 390, "max_chuyen": 3},
    {"ma_xe": "XE-02", "loai_nhiet": "DONG_LANH", "tai_trong_kg": 1500, "tong_tai_tan": 2.5, "don_gia_km": 14000, "phi_xuat_bai": 150000, "max_phut_lai": 360, "max_chuyen": 3},
    {"ma_xe": "XE-03", "loai_nhiet": "MAT", "tai_trong_kg": 1800, "tong_tai_tan": 2.5, "don_gia_km": 10000, "phi_xuat_bai": 120000, "max_phut_lai": 240, "max_chuyen": 3},
    {"ma_xe": "XE-04", "loai_nhiet": "MAT", "tai_trong_kg": 1800, "tong_tai_tan": 2.5, "don_gia_km": 10000, "phi_xuat_bai": 120000, "max_phut_lai": 240, "max_chuyen": 3},
    {"ma_xe": "XE-05", "loai_nhiet": "THUONG", "tai_trong_kg": 2800, "tong_tai_tan": 4.0, "don_gia_km": 8000, "phi_xuat_bai": 90000, "max_phut_lai": 300, "max_chuyen": 3},
]

# Raw CSV rows: 11 rows -> 9 active trips after dropping HUY (CH-10) and stale version (CH-04 v1)
RAW_TRIPS = [
    {"ma_chuyen": "CH-01", "phien_ban": 1, "gio_bat_dau": "06:30", "gio_ket_thuc": "08:30", "km": 32, "khoi_luong_kg": 1400, "loai_nhiet": "MAT", "nhom_hang": "THUY_SAN", "khu_vuc": "NOI_THANH", "trang_thai": "HIEU_LUC"},
    {"ma_chuyen": "CH-02", "phien_ban": 1, "gio_bat_dau": "09:00", "gio_ket_thuc": "10:30", "km": 24, "khoi_luong_kg": 1100, "loai_nhiet": "MAT", "nhom_hang": "SUA_BANH", "khu_vuc": "NOI_THANH", "trang_thai": "HIEU_LUC"},
    {"ma_chuyen": "CH-03", "phien_ban": 1, "gio_bat_dau": "09:30", "gio_ket_thuc": "11:30", "km": 40, "khoi_luong_kg": 2200, "loai_nhiet": "DONG_LANH", "nhom_hang": "THUY_SAN", "khu_vuc": "NGOAI_THANH", "trang_thai": "HIEU_LUC"},
    {"ma_chuyen": "CH-04", "phien_ban": 1, "gio_bat_dau": "10:45", "gio_ket_thuc": "12:15", "km": 26, "khoi_luong_kg": 1300, "loai_nhiet": "MAT", "nhom_hang": "RAU_CU", "khu_vuc": "NOI_THANH", "trang_thai": "HIEU_LUC"},
    {"ma_chuyen": "CH-04", "phien_ban": 2, "gio_bat_dau": "11:00", "gio_ket_thuc": "12:30", "km": 28, "khoi_luong_kg": 1600, "loai_nhiet": "MAT", "nhom_hang": "RAU_CU", "khu_vuc": "NOI_THANH", "trang_thai": "HIEU_LUC"},
    {"ma_chuyen": "CH-05", "phien_ban": 1, "gio_bat_dau": "12:00", "gio_ket_thuc": "14:00", "km": 35, "khoi_luong_kg": 1900, "loai_nhiet": "THUONG", "nhom_hang": "KHO", "khu_vuc": "NGOAI_THANH", "trang_thai": "HIEU_LUC"},
    {"ma_chuyen": "CH-06", "phien_ban": 1, "gio_bat_dau": "17:00", "gio_ket_thuc": "18:30", "km": 22, "khoi_luong_kg": 1800, "loai_nhiet": "THUONG", "nhom_hang": "KHO", "khu_vuc": "NGOAI_THANH", "trang_thai": "HIEU_LUC"},
    {"ma_chuyen": "CH-07", "phien_ban": 1, "gio_bat_dau": "12:00", "gio_ket_thuc": "14:00", "km": 30, "khoi_luong_kg": 1200, "loai_nhiet": "MAT", "nhom_hang": "SUA_BANH", "khu_vuc": "NGOAI_THANH", "trang_thai": "HIEU_LUC"},
    {"ma_chuyen": "CH-08", "phien_ban": 1, "gio_bat_dau": "16:00", "gio_ket_thuc": "18:30", "km": 45, "khoi_luong_kg": 1900, "loai_nhiet": "DONG_LANH", "nhom_hang": "THUY_SAN", "khu_vuc": "NGOAI_THANH", "trang_thai": "HIEU_LUC"},
    {"ma_chuyen": "CH-09", "phien_ban": 1, "gio_bat_dau": "15:00", "gio_ket_thuc": "16:30", "km": 38, "khoi_luong_kg": 2500, "loai_nhiet": "THUONG", "nhom_hang": "KHO", "khu_vuc": "NGOAI_THANH", "trang_thai": "HIEU_LUC"},
    {"ma_chuyen": "CH-10", "phien_ban": 1, "gio_bat_dau": "07:00", "gio_ket_thuc": "08:30", "km": 18, "khoi_luong_kg": 900, "loai_nhiet": "THUONG", "nhom_hang": "KHO", "khu_vuc": "NOI_THANH", "trang_thai": "HUY"},
]

# Operational notice amendments (applied on top of CSV)
MAINTENANCE = {"XE-05": [("12:00", "15:00")]}
TRIP_ZONE_OVERRIDES = {"CH-06": "NOI_THANH"}


def to_min(hhmm: str) -> int:
    h, mm = map(int, hhmm.split(":"))
    return h * 60 + mm


def active_trips() -> list[dict]:
    latest = {}
    for row in RAW_TRIPS:
        if row["trang_thai"] == "HUY":
            continue
        code = row["ma_chuyen"]
        if code not in latest or row["phien_ban"] > latest[code]["phien_ban"]:
            latest[code] = dict(row)
    out = []
    for code in sorted(latest):
        t = latest[code]
        if code in TRIP_ZONE_OVERRIDES:
            t["khu_vuc"] = TRIP_ZONE_OVERRIDES[code]
        out.append({k: t[k] for k in ("ma_chuyen", "gio_bat_dau", "gio_ket_thuc", "km", "khoi_luong_kg", "loai_nhiet", "nhom_hang", "khu_vuc")})
    return out


def overlap(s1: str, e1: str, s2: str, e2: str) -> bool:
    return to_min(s1) < to_min(e2) and to_min(e1) > to_min(s2)


def trip_truck_ok(t: dict, x: dict) -> bool:
    if t["khoi_luong_kg"] > x["tai_trong_kg"]:
        return False
    if TEMP_RANK[x["loai_nhiet"]] < TEMP_RANK[t["loai_nhiet"]]:
        return False
    if t["khu_vuc"] == "NOI_THANH" and x["tong_tai_tan"] > PEAK_TON_LIMIT:
        if any(overlap(t["gio_bat_dau"], t["gio_ket_thuc"], ps, pe) for ps, pe in PEAKS):
            return False
    for ms, me in MAINTENANCE.get(x["ma_xe"], []):
        if overlap(t["gio_bat_dau"], t["gio_ket_thuc"], ms, me):
            return False
    return True


def eval_plan(assignment: dict[str, str], trips: list[dict], trucks: list[dict]) -> tuple[bool, int, int, list[str]]:
    by_trip = {t["ma_chuyen"]: t for t in trips}
    by_truck = {x["ma_xe"]: x for x in trucks}
    errs = []
    if set(assignment) != set(by_trip):
        return False, 0, 0, ["sai tập chuyến"]
    grouped: dict[str, list[dict]] = {}
    cost = 0
    for code, ma_xe in assignment.items():
        if ma_xe not in by_truck:
            return False, 0, 0, [f"xe không tồn tại: {ma_xe}"]
        t, x = by_trip[code], by_truck[ma_xe]
        if not trip_truck_ok(t, x):
            errs.append(f"ràng buộc đơn {code}->{ma_xe}")
        cost += t["km"] * x["don_gia_km"]
        cost += COLD_SURCHARGE.get((x["loai_nhiet"], t["loai_nhiet"]), 0)
        if to_min(t["gio_ket_thuc"]) > to_min(EVE_CUTOFF):
            cost += EVE_SURCHARGE
        grouped.setdefault(ma_xe, []).append(t)
    for ma_xe, lst in grouped.items():
        x = by_truck[ma_xe]
        cost += x["phi_xuat_bai"]
        if len(lst) > x["max_chuyen"]:
            errs.append(f"vượt số chuyến {ma_xe}")
        mins = sum(to_min(t["gio_ket_thuc"]) - to_min(t["gio_bat_dau"]) for t in lst)
        if mins > x["max_phut_lai"]:
            errs.append(f"vượt giờ lái {ma_xe}")
        lst.sort(key=lambda t: (to_min(t["gio_bat_dau"]), to_min(t["gio_ket_thuc"])))
        for a, b in zip(lst, lst[1:]):
            req = CLEAN_GAP if (a["nhom_hang"] == "THUY_SAN" and b["nhom_hang"] == "SUA_BANH") else STD_GAP
            if to_min(b["gio_bat_dau"]) - to_min(a["gio_ket_thuc"]) < req:
                errs.append(f"nghỉ quay đầu {a['ma_chuyen']}->{b['ma_chuyen']} trên {ma_xe}")
    return not errs, cost, len(grouped), errs


def solve_exhaustive(trips: list[dict], trucks: list[dict]) -> dict:
    """100% exhaustive Cartesian enumeration over all individually valid truck options per trip."""
    opts = [[x["ma_xe"] for x in trucks if trip_truck_ok(t, x)] for t in trips]
    total_checked = 1
    for o in opts:
        total_checked *= len(o)
    feasible = 0
    best_cost = None
    opt_plans = []
    for combo in itertools.product(*opts):
        assign = {t["ma_chuyen"]: ma_xe for t, ma_xe in zip(trips, combo)}
        ok, cost, used, _ = eval_plan(assign, trips, trucks)
        if not ok:
            continue
        feasible += 1
        if best_cost is None or cost < best_cost:
            best_cost = cost
            opt_plans = [(assign, used)]
        elif cost == best_cost:
            opt_plans.append((assign, used))
    assert feasible >= 2 and len(opt_plans) >= 2, f"feasible={feasible}, opt={len(opt_plans)}"
    return {
        "checked": total_checked,
        "feasible": feasible,
        "opt_cost": best_cost,
        "opt_count": len(opt_plans),
        "opt_plans": [
            {"phan_cong": [{"ma_chuyen": k, "ma_xe": v} for k, v in sorted(a.items())], "tong_chi_phi": best_cost, "xe_su_dung": u}
            for a, u in opt_plans
        ],
    }


def write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=fieldnames, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    path.write_text(out.getvalue(), encoding="utf-8")


def notice_text() -> str:
    return f"""THÔNG BÁO ĐIỀU CHỈNH VẬN HÀNH NGÀY 15/10/2026
Số: 22/TB-ĐH — Ban hành ngày 14/10/2026

Phòng Điều hành thông báo hai điều chỉnh áp dụng cho kế hoạch phân xe ngày 15/10/2026:
1. Xe XE-05 vào xưởng bảo dưỡng định kỳ từ 12:00 đến 15:00 ngày 15/10/2026. Chuyến có khoảng thời gian giao nhau dương với [12:00, 15:00] không được giao cho XE-05; chuyến kết thúc đúng 12:00 hoặc bắt đầu đúng 15:00 vẫn được phép.
2. Chuyến CH-06 đổi điểm giao vào khu vực NOI_THANH (thay vì NGOAI_THANH như tệp chuyen_hang.csv ban đầu).
"""


def policy_html() -> str:
    return f"""<!doctype html><html lang="vi"><head><meta charset="utf-8"><title>Quy chế phân công xe giao hàng</title><style>
@page{{size:A4;margin:18mm 20mm 18mm 22mm}} body{{font-family:"Liberation Serif",serif;font-size:11.2pt;line-height:1.38;margin:0}}
h1{{font-size:14pt;text-align:center;margin:8pt 0 3pt}} .sub{{text-align:center;margin:0 0 10pt;font-style:italic}}
p{{margin:0 0 6pt;text-align:justify}} .co{{font-weight:bold;margin:0}} .sign{{margin-top:12pt;text-align:right}}
table{{border-collapse:collapse;width:100%;margin:4pt 0 8pt;font-size:10.3pt}} td,th{{border:0.7pt solid #555;padding:3pt 5pt;text-align:left;vertical-align:top}}
th{{background:#eee}}
</style></head><body>
<p class="co">{COMPANY.upper()}</p><p>Số: 09/QC-ĐH</p>
<h1>QUY CHẾ PHÂN CÔNG XE GIAO HÀNG LẠNH</h1>
<p class="sub">Phòng Điều hành — Áp dụng từ tháng 10/2026</p>

<p><b>Điều 1. Phạm vi chuyến hàng.</b> Lọc tệp <code>chuyen_hang.csv</code>: bỏ qua các dòng có trạng thái <b>HUY</b>; với mã chuyến có nhiều dòng, chỉ lấy dòng có <b>phien_ban</b> lớn nhất. Áp dụng tiếp mọi điều chỉnh trong <code>thong_bao_van_hanh.txt</code>. Mỗi chuyến còn hiệu lực phải được giao cho đúng một xe trong <code>doi_xe.csv</code>.</p>

<p><b>Điều 2. Tải trọng xe.</b> Mỗi chuyến thực hiện khứ hồi riêng biệt và phải thỏa <code>khoi_luong_kg ≤ tai_trong_kg</code> (bằng đúng tải trọng vẫn hợp lệ).</p>

<p><b>Điều 3. Tương thích nhiệt độ.</b> Xe <b>DONG_LANH</b> chở được hàng <code>DONG_LANH</code>, <code>MAT</code>, <code>THUONG</code>. Xe <b>MAT</b> chở được hàng <code>MAT</code>, <code>THUONG</code> (không chở được <code>DONG_LANH</code>). Xe <b>THUONG</b> chỉ chở được hàng <code>THUONG</code>.</p>

<p><b>Điều 4. Không chồng lấn và thời gian quay đầu.</b> Sắp xếp các chuyến giao cho cùng một xe theo thứ tự thời gian (<code>gio_bat_dau</code>). Khoảng nghỉ từ <code>gio_ket_thuc</code> của chuyến trước đến <code>gio_bat_dau</code> của chuyến sau phải thỏa:</p>
<ul>
<li>Nghỉ tiêu chuẩn tối thiểu <b>30 phút</b> (đúng 30 phút vẫn hợp lệ).</li>
<li>Riêng khi chuyến trước thuộc nhóm hàng <b>THUY_SAN</b> và chuyến sau ngay kế tiếp thuộc nhóm <b>SUA_BANH</b>, phải vệ sinh thùng xe nên cần nghỉ tối thiểu <b>60 phút</b> (đúng 60 phút vẫn hợp lệ; chiều ngược lại <code>SUA_BANH → THUY_SAN</code> chỉ cần 30 phút).</li>
</ul>

<p><b>Điều 5. Giới hạn ngày của từng xe.</b> Tổng thời gian chạy (<code>gio_ket_thuc − gio_bat_dau</code>, tính bằng phút) của mọi chuyến giao cho một xe không vượt quá <b>max_phut_lai</b>. Số chuyến giao cho một xe không vượt quá <b>max_chuyen</b> (chạm đúng giới hạn vẫn hợp lệ).</p>

<p><b>Điều 6. Hạn chế giờ cao điểm nội thành.</b> Xe có <b>tong_tai_tan &gt; 2,5</b> (đúng 2,5 tấn vẫn được phép) không được chạy chuyến thuộc khu vực <b>NOI_THANH</b> nếu khoảng thời gian chuyến có <b>giao nhau dương</b> với khung <b>06:00–09:00</b> hoặc <b>16:00–19:00</b> (<code>bat_dau &lt; ket_thuc_khung</code> và <code>ket_thuc &gt; bat_dau_khung</code>). Chuyến kết thúc đúng 06:00 hoặc 16:00, hoặc bắt đầu đúng 09:00 hoặc 19:00 đều hợp lệ.</p>

<p><b>Điều 7. Bảo dưỡng xe.</b> Xe không được nhận chuyến có giao nhau dương với khung giờ bảo dưỡng ghi trong <code>thong_bao_van_hanh.txt</code>.</p>

<p><b>Điều 8. Hàm mục tiêu chi phí ngày.</b> Lập phương án hợp lệ có <b>tổng chi phí ngày nhỏ nhất</b> (đồng, số nguyên):</p>
<table>
<tr><th>Thành phần chi phí</th><th>Mức tính</th></tr>
<tr><td>Chi phí nhiên liệu theo quãng đường</td><td><code>km × don_gia_km</code> của xe được giao (tính cho từng chuyến)</td></tr>
<tr><td>Phụ phí chạy hạ cấp nhiệt độ (tính cho từng chuyến)</td><td>Xe <code>DONG_LANH</code> chở <code>MAT</code>: <b>+40.000 đ</b>; xe <code>DONG_LANH</code> chở <code>THUONG</code>: <b>+70.000 đ</b>; xe <code>MAT</code> chở <code>THUONG</code>: <b>+25.000 đ</b>; đúng cấp nhiệt: <b>0 đ</b></td></tr>
<tr><td>Phụ phí giao muộn (tính cho từng chuyến)</td><td><b>+50.000 đ</b> nếu <code>gio_ket_thuc &gt; 18:00</code> (kết thúc đúng 18:00 là <b>0 đ</b>)</td></tr>
<tr><td>Phí xuất bãi cố định (tính cho mỗi xe được sử dụng)</td><td><code>phi_xuat_bai</code> cộng đúng <b>một lần</b> nếu xe đó nhận từ 1 chuyến trở lên</td></tr>
</table>

<p><b>Điều 9. Phương án đồng tối ưu.</b> Nếu có nhiều phương án hợp lệ cùng đạt tổng chi phí nhỏ nhất, nộp <b>bất kỳ một</b> phương án tối ưu nào đều được chấp nhận đầy đủ điểm.</p>
<p class="sign"><b>GIÁM ĐỐC ĐIỀU HÀNH</b><br>(đã ký)<br>Đoàn Văn Minh</p>
</body></html>"""


def html_to_pdf(html: str) -> bytes:
    script = """from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox"]); g = b.new_page(); g.goto("file:///w/a.html")
    g.pdf(path="/w/a.pdf", prefer_css_page_size=True, print_background=True); b.close()
"""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        (root / "a.html").write_text(html, encoding="utf-8")
        (root / "a.py").write_text(script, encoding="utf-8")
        cmd = ["docker", "run", "--rm", "--network", "none", "--platform", "linux/amd64",
               "-v", f"{root}:/w", "--entrypoint", "bash", ENV_BASE, "-c", "python3 /w/a.py"]
        done = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=300)
        if done.returncode:
            sys.exit(done.stdout + done.stderr)
        return re.sub(rb"D:\d{14}\+00'00'", b"D:20261014000000+00'00'", (root / "a.pdf").read_bytes())


def sha_of(folder: Path) -> dict[str, str]:
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file()}


def main() -> None:
    files = HERE / "environment/files"
    shutil.rmtree(files, ignore_errors=True)
    files.mkdir(parents=True)
    write_csv(files / "doi_xe.csv", TRUCKS, ["ma_xe", "loai_nhiet", "tai_trong_kg", "tong_tai_tan", "don_gia_km", "phi_xuat_bai", "max_phut_lai", "max_chuyen"])
    write_csv(files / "chuyen_hang.csv", RAW_TRIPS, ["ma_chuyen", "phien_ban", "gio_bat_dau", "gio_ket_thuc", "km", "khoi_luong_kg", "loai_nhiet", "nhom_hang", "khu_vuc", "trang_thai"])
    (files / "thong_bao_van_hanh.txt").write_text(notice_text(), encoding="utf-8")
    (files / "quy_che_phan_cong.pdf").write_bytes(html_to_pdf(policy_html()))

    trips = active_trips()
    proof = solve_exhaustive(trips, TRUCKS)
    print(f"proof: checked={proof['checked']}, feasible={proof['feasible']}, opt_cost={proof['opt_cost']}, opt_count={proof['opt_count']}")

    gold = {
        "trucks": TRUCKS,
        "trips": trips,
        "maintenance": MAINTENANCE,
        "peaks": PEAKS,
        "peak_ton_limit": PEAK_TON_LIMIT,
        "std_gap": STD_GAP,
        "clean_gap": CLEAN_GAP,
        "eve_cutoff": EVE_CUTOFF,
        "eve_surcharge": EVE_SURCHARGE,
        "cold_surcharge": {f"{a}|{b}": v for (a, b), v in COLD_SURCHARGE.items()},
        "opt_cost": proof["opt_cost"],
        "feasible_count": proof["feasible"],
        "opt_count": proof["opt_count"],
        "checked_count": proof["checked"],
        "sample_opt_plans": proof["opt_plans"],
    }

    (HERE / "solution/ket_qua").mkdir(parents=True, exist_ok=True)
    (HERE / "solution/ket_qua/ke_hoach.json").write_text(json.dumps(proof["opt_plans"][0], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (HERE / "solution/solve.sh").write_text("#!/bin/bash\nset -euo pipefail\nmkdir -p /app/output\ncp /solution/ket_qua/ke_hoach.json /app/output/\n", encoding="utf-8")
    (HERE / "solution/solve.sh").chmod(0o755)

    (HERE / "tests").mkdir(exist_ok=True)
    (HERE / "tests/gold.json").write_text(json.dumps(gold, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (HERE / "tests/files.json").write_text(json.dumps(sha_of(files), indent=1) + "\n", encoding="utf-8")
    (HERE / "tests/test.sh").write_text("#!/bin/bash\npython3 /tests/grade.py\n", encoding="utf-8")
    (HERE / "tests/test.sh").chmod(0o755)
    (HERE / "tests/Dockerfile").write_text(f"FROM {VERIFIER_BASE}\nCOPY . /tests/\n", encoding="utf-8")
    (HERE / "environment/Dockerfile").write_text(f"FROM {ENV_BASE}\nCOPY files/ /app/files/\nRUN mkdir -p /app/output\n", encoding="utf-8")
    (HERE / "task.toml").write_text(f"""schema_version = "1.4"

artifacts = [
  {{ source = "/app/output" }},
  {{ source = "/app/files" }},
]

[task]
name = "potato/{NAME}"
version = "0.1.0"

[agent]
timeout_sec = 600.0

[environment]
build_timeout_sec = 600.0
network_mode = "allowlist"
allowed_hosts = ["pypi.org", "files.pythonhosted.org", "deb.debian.org"]

[verifier]
timeout_sec = 120.0
environment_mode = "separate"
network_mode = "no-network"
""", encoding="utf-8")
    print("đã tạo", NAME)


if __name__ == "__main__":
    main()
