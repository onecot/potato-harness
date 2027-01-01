"""Independent second solver for t5.phan-cong-xe-giao-hang.s0001.

Reads ONLY /app/files/ (doi_xe.csv, chuyen_hang.csv, thong_bao_van_hanh.txt) and runs
an independent chronological DFS exhaustive search with zero code shared with make.py.
Prints the exact optimum summary to stdout and writes ke_hoach.json (and optional
all_optimal.json when requested for cross-verification).
"""
import csv
import json
import re
import sys
from pathlib import Path


def mins(s: str) -> int:
    hh, mm = s.split(":")
    return int(hh) * 60 + int(mm)


def solve(files_dir: Path, out_dir: Path) -> dict:
    trucks = []
    with open(files_dir / "doi_xe.csv", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            trucks.append({
                "id": r["ma_xe"].strip(),
                "temp": r["loai_nhiet"].strip(),
                "cap": int(r["tai_trong_kg"]),
                "ton": float(r["tong_tai_tan"]),
                "per_km": int(r["don_gia_km"]),
                "fixed": int(r["phi_xuat_bai"]),
                "max_min": int(r["max_phut_lai"]),
                "max_n": int(r["max_chuyen"]),
            })

    # Parse operational notice
    notice = (files_dir / "thong_bao_van_hanh.txt").read_text(encoding="utf-8")
    maint = {}
    for m in re.finditer(r"Xe (XE-\d+)[^0-9]+(\d{2}:\d{2}) đến (\d{2}:\d{2})", notice):
        maint.setdefault(m.group(1), []).append((mins(m.group(2)), mins(m.group(3))))
    zone_override = {}
    for m in re.finditer(r"Chuyến (CH-\d+) đổi điểm giao vào khu vực ([A-Z_]+)", notice):
        zone_override[m.group(1)] = m.group(2)

    raw = {}
    with open(files_dir / "chuyen_hang.csv", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if r["trang_thai"].strip() == "HUY":
                continue
            code = r["ma_chuyen"].strip()
            ver = int(r["phien_ban"])
            if code not in raw or ver > raw[code]["ver"]:
                raw[code] = {
                    "id": code,
                    "ver": ver,
                    "s": mins(r["gio_bat_dau"].strip()),
                    "e": mins(r["gio_ket_thuc"].strip()),
                    "km": int(r["km"]),
                    "kg": int(r["khoi_luong_kg"]),
                    "temp": r["loai_nhiet"].strip(),
                    "group": r["nhom_hang"].strip(),
                    "zone": zone_override.get(code, r["khu_vuc"].strip()),
                }

    trips = sorted(raw.values(), key=lambda t: (t["s"], t["e"], t["id"]))
    level = {"THUONG": 0, "MAT": 1, "DONG_LANH": 2}
    surcharge = {("DONG_LANH", "MAT"): 40000, ("DONG_LANH", "THUONG"): 70000, ("MAT", "THUONG"): 25000}
    peaks = [(mins("06:00"), mins("09:00")), (mins("16:00"), mins("19:00"))]

    def unit_cost(t, x):
        return t["km"] * x["per_km"] + surcharge.get((x["temp"], t["temp"]), 0) + (50000 if t["e"] > mins("18:00") else 0)

    def allowed(t, x):
        if t["kg"] > x["cap"] or level[x["temp"]] < level[t["temp"]]:
            return False
        if t["zone"] == "NOI_THANH" and x["ton"] > 2.5:
            if any(t["s"] < pe and t["e"] > ps for ps, pe in peaks):
                return False
        if any(t["s"] < me and t["e"] > ms for ms, me in maint.get(x["id"], [])):
            return False
        return True

    assigned = [[] for _ in trucks]
    used_min = [0] * len(trucks)
    feasible = 0
    best = None
    optimal = []

    def dfs(i: int, total: int) -> None:
        nonlocal feasible, best, optimal
        if i == len(trips):
            feasible += 1
            plan = {trips[k]["id"]: trucks[ti]["id"] for ti, lst in enumerate(assigned) for k in lst}
            if best is None or total < best:
                best = total
                optimal = [(plan, sum(1 for lst in assigned if lst))]
            elif total == best:
                optimal.append((plan, sum(1 for lst in assigned if lst)))
            return
        t = trips[i]
        dur = t["e"] - t["s"]
        for ti, x in enumerate(trucks):
            if not allowed(t, x):
                continue
            if len(assigned[ti]) >= x["max_n"] or used_min[ti] + dur > x["max_min"]:
                continue
            if assigned[ti]:
                prev = trips[assigned[ti][-1]]
                gap = 60 if (prev["group"] == "THUY_SAN" and t["group"] == "SUA_BANH") else 30
                if t["s"] - prev["e"] < gap:
                    continue
            extra = x["fixed"] if not assigned[ti] else 0
            assigned[ti].append(i)
            used_min[ti] += dur
            dfs(i + 1, total + unit_cost(t, x) + extra)
            assigned[ti].pop()
            used_min[ti] -= dur

    dfs(0, 0)
    assert optimal, "no feasible plan"
    plan0, used0 = optimal[0]
    out_dir.mkdir(parents=True, exist_ok=True)
    result = {
        "phan_cong": [{"ma_chuyen": k, "ma_xe": v} for k, v in sorted(plan0.items())],
        "tong_chi_phi": best,
        "xe_su_dung": used0,
    }
    (out_dir / "ke_hoach.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"feasible": feasible, "opt_cost": best, "opt_plans": sorted(tuple(sorted(p.items())) for p, _ in optimal)}


if __name__ == "__main__":
    summary = solve(Path(sys.argv[1]), Path(sys.argv[2]))
    print(f"solver2: feasible={summary['feasible']}, opt_cost={summary['opt_cost']}, opt_count={len(summary['opt_plans'])}")
