"""Bộ chấm t5.phan-cong-xe-giao-hang: kiểm tra độc lập TẤT CẢ các ràng buộc cứng,
tính lại chi phí thực tế từ phương án nộp, và so với giá trị tối ưu đã chứng minh vét cạn.
Chấp nhận mọi phương án đồng tối ưu.
"""
import hashlib
import json
from pathlib import Path

from btc_checks import Grader

OUT, FILES = Path("/app/output"), Path("/app/files")
gold = json.loads(Path("/tests/gold.json").read_text(encoding="utf-8"))
expected_hashes = json.loads(Path("/tests/files.json").read_text(encoding="utf-8"))
g = Grader()

TEMP_RANK = {"THUONG": 0, "MAT": 1, "DONG_LANH": 2}
COLD_SUR = {tuple(k.split("|")): v for k, v in gold["cold_surcharge"].items()}
TRUCKS = {x["ma_xe"]: x for x in gold["trucks"]}
TRIPS = {t["ma_chuyen"]: t for t in gold["trips"]}
MAINT = gold["maintenance"]
PEAKS = gold["peaks"]
TON_LIMIT = gold["peak_ton_limit"]
STD_GAP = gold["std_gap"]
CLEAN_GAP = gold["clean_gap"]
EVE_CUT = gold["eve_cutoff"]
EVE_SUR = gold["eve_surcharge"]
OPT_COST = gold["opt_cost"]


def to_min(hhmm: str) -> int:
    h, m = map(int, hhmm.split(":"))
    return h * 60 + m


def overlap(s1: str, e1: str, s2: str, e2: str) -> bool:
    return to_min(s1) < to_min(e2) and to_min(e1) > to_min(s2)


def sha_of(folder: Path) -> dict[str, str]:
    return {
        str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


path = OUT / "ke_hoach.json"
data = None
err = ""
try:
    if path.is_file():
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    else:
        err = "thiếu tệp ke_hoach.json"
except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
    err = f"JSON không hợp lệ: {type(e).__name__}"

ok_schema = isinstance(data, dict) and isinstance(data.get("phan_cong"), list)
g.check("dinh_dang_json", ok_schema, weight=1, required=True, note=err)

if ok_schema:
    raw_list = data["phan_cong"]
    seen_codes: list[str] = []
    assign: dict[str, str] = {}
    bad_entries = []
    for item in raw_list:
        if not isinstance(item, dict):
            bad_entries.append(repr(item))
            continue
        c = str(item.get("ma_chuyen") or "").strip().upper()
        x = str(item.get("ma_xe") or "").strip().upper()
        if not c or not x or x not in TRUCKS:
            bad_entries.append(f"{c}->{x}")
            continue
        seen_codes.append(c)
        assign[c] = x

    no_dup = len(seen_codes) == len(set(seen_codes))
    exact_set = set(assign) == set(TRIPS) and not bad_entries and no_dup
    g.check(
        "du_chuyen_va_xe_hop_le",
        exact_set,
        weight=2,
        required=True,
        note="" if exact_set else f"dup={not no_dup}, bad={bad_entries[:3]}, thieu={sorted(set(TRIPS) - set(assign))}, thua={sorted(set(assign) - set(TRIPS))}",
    )

    cap_bad, temp_bad, peak_bad, maint_bad = [], [], [], []
    gap_bad, max_m_bad, max_c_bad = [], [], []
    grouped: dict[str, list[dict]] = {}
    true_cost = 0

    for c, ma_xe in assign.items():
        if c not in TRIPS:
            continue
        t, x = TRIPS[c], TRUCKS[ma_xe]
        if t["khoi_luong_kg"] > x["tai_trong_kg"]:
            cap_bad.append(f"{c}->{ma_xe}")
        if TEMP_RANK[x["loai_nhiet"]] < TEMP_RANK[t["loai_nhiet"]]:
            temp_bad.append(f"{c}->{ma_xe}")
        if t["khu_vuc"] == "NOI_THANH" and x["tong_tai_tan"] > TON_LIMIT:
            if any(overlap(t["gio_bat_dau"], t["gio_ket_thuc"], ps, pe) for ps, pe in PEAKS):
                peak_bad.append(f"{c}->{ma_xe}")
        for ms, me in MAINT.get(ma_xe, []):
            if overlap(t["gio_bat_dau"], t["gio_ket_thuc"], ms, me):
                maint_bad.append(f"{c}->{ma_xe}")
        true_cost += t["km"] * x["don_gia_km"]
        true_cost += COLD_SUR.get((x["loai_nhiet"], t["loai_nhiet"]), 0)
        if to_min(t["gio_ket_thuc"]) > to_min(EVE_CUT):
            true_cost += EVE_SUR
        grouped.setdefault(ma_xe, []).append(t)

    for ma_xe, lst in grouped.items():
        x = TRUCKS[ma_xe]
        true_cost += x["phi_xuat_bai"]
        if len(lst) > x["max_chuyen"]:
            max_c_bad.append(f"{ma_xe}:{len(lst)}>{x['max_chuyen']}")
        mins = sum(to_min(t["gio_ket_thuc"]) - to_min(t["gio_bat_dau"]) for t in lst)
        if mins > x["max_phut_lai"]:
            max_m_bad.append(f"{ma_xe}:{mins}>{x['max_phut_lai']}")
        lst.sort(key=lambda t: (to_min(t["gio_bat_dau"]), to_min(t["gio_ket_thuc"])))
        for a, b in zip(lst, lst[1:]):
            req = CLEAN_GAP if (a["nhom_hang"] == "THUY_SAN" and b["nhom_hang"] == "SUA_BANH") else STD_GAP
            if to_min(b["gio_bat_dau"]) - to_min(a["gio_ket_thuc"]) < req:
                gap_bad.append(f"{a['ma_chuyen']}->{b['ma_chuyen']}({ma_xe})")

    g.check("rang_buoc_tai_trong", exact_set and not cap_bad, weight=2, required=True, note=", ".join(cap_bad))
    g.check("rang_buoc_nhiet_do", exact_set and not temp_bad, weight=2, required=True, note=", ".join(temp_bad))
    g.check("rang_buoc_cam_tai_noi_thanh", exact_set and not peak_bad, weight=2, required=True, note=", ".join(peak_bad))
    g.check("rang_buoc_bao_duong", exact_set and not maint_bad, weight=2, required=True, note=", ".join(maint_bad))
    g.check("rang_buoc_quay_dau_ve_sinh", exact_set and not gap_bad, weight=2, required=True, note=", ".join(gap_bad))
    g.check("rang_buoc_gio_lai", exact_set and not max_m_bad, weight=2, required=True, note=", ".join(max_m_bad))
    g.check("rang_buoc_so_chuyen", exact_set and not max_c_bad, weight=2, required=True, note=", ".join(max_c_bad))

    all_feasible = exact_set and not any((cap_bad, temp_bad, peak_bad, maint_bad, gap_bad, max_m_bad, max_c_bad))
    if all_feasible and true_cost == OPT_COST:
        opt_score = 1.0
    elif all_feasible and true_cost > OPT_COST:
        # Partial credit for feasible suboptimal plans, strictly below 1.0
        opt_score = max(0.0, min(0.85, 1.0 - (true_cost - OPT_COST) / OPT_COST * 5.0))
    else:
        opt_score = 0.0
    g.check("gia_tri_toi_uu", opt_score, weight=5, required=True, note=f"thực={true_cost}, tối ưu={OPT_COST}, hợp lệ={all_feasible}")

    rep_cost = data.get("tong_chi_phi")
    rep_used = data.get("xe_su_dung")
    cost_ok = isinstance(rep_cost, int) and not isinstance(rep_cost, bool) and rep_cost == true_cost
    used_ok = isinstance(rep_used, int) and not isinstance(rep_used, bool) and rep_used == len(grouped)
    g.check("bao_cao_chi_phi", (0.7 * cost_ok + 0.3 * used_ok) if exact_set else 0.0, weight=2, required=True,
            note=f"báo ({rep_cost}, {rep_used}), thực ({true_cost}, {len(grouped)})")
else:
    for k, w in (
        ("du_chuyen_va_xe_hop_le", 2), ("rang_buoc_tai_trong", 2), ("rang_buoc_nhiet_do", 2),
        ("rang_buoc_cam_tai_noi_thanh", 2), ("rang_buoc_bao_duong", 2), ("rang_buoc_quay_dau_ve_sinh", 2),
        ("rang_buoc_gio_lai", 2), ("rang_buoc_so_chuyen", 2), ("gia_tri_toi_uu", 5), ("bao_cao_chi_phi", 2),
    ):
        g.check(k, 0.0, weight=w, required=True, note=err)

changed = []
if FILES.is_dir():
    actual = sha_of(FILES)
    for k in sorted(set(expected_hashes) | set(actual)):
        if expected_hashes.get(k) != actual.get(k):
            changed.append(k)
g.gate("tep_goc_nguyen_ven", FILES.is_dir() and not changed, note=", ".join(changed[:4]))
g.write()
