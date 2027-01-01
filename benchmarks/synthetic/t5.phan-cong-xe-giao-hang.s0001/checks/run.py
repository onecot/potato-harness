# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""All proofs of this task. Run: uv run checks/run.py [--full]"""

import itertools
import json
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import batch
import make
import solver2

root = Path(tempfile.mkdtemp(prefix="t5-")).resolve() / "v"
trips = make.active_trips()
trucks = make.TRUCKS
proof = make.solve_exhaustive(trips, trucks)
opt_cost = proof["opt_cost"]
opt0 = {r["ma_chuyen"]: r["ma_xe"] for r in proof["opt_plans"][0]["phan_cong"]}


def dump(name: str, assign: dict[str, str], cost: int | None = None, used: int | None = None, reverse: bool = False, indent: int = 2) -> Path:
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    _, true_cost, true_used, _ = make.eval_plan(assign, trips, trucks)
    items = [{"ma_chuyen": k, "ma_xe": v} for k, v in (sorted(assign.items(), reverse=True) if reverse else sorted(assign.items()))]
    obj = {
        "phan_cong": items,
        "tong_chi_phi": true_cost if cost is None else cost,
        "xe_su_dung": true_used if used is None else used,
    }
    (folder / "ke_hoach.json").write_text(json.dumps(obj, ensure_ascii=False, indent=indent) + "\n", encoding="utf-8")
    return folder


def find_cheaper_without(skip_rule: str) -> dict[str, str]:
    """Find a real plan that breaks ONLY (or mainly) skip_rule, using exact exhaustive search."""
    best = None
    best_plan = None
    by_truck = {x["ma_xe"]: x for x in trucks}
    by_trip = {t["ma_chuyen"]: t for t in trips}
    opts = []
    for t in trips:
        row_opts = []
        for x in trucks:
            mx = x["ma_xe"]
            if skip_rule != "cap" and t["khoi_luong_kg"] > x["tai_trong_kg"]:
                continue
            if skip_rule != "temp" and make.TEMP_RANK[x["loai_nhiet"]] < make.TEMP_RANK[t["loai_nhiet"]]:
                continue
            if skip_rule != "peak" and t["khu_vuc"] == "NOI_THANH" and x["tong_tai_tan"] > make.PEAK_TON_LIMIT:
                if any(make.overlap(t["gio_bat_dau"], t["gio_ket_thuc"], ps, pe) for ps, pe in make.PEAKS):
                    continue
            if skip_rule != "maint" and any(make.overlap(t["gio_bat_dau"], t["gio_ket_thuc"], ms, me) for ms, me in make.MAINTENANCE.get(mx, [])):
                continue
            row_opts.append(mx)
        opts.append(row_opts)
    for combo in itertools.product(*opts):
        assign = {t["ma_chuyen"]: mx for t, mx in zip(trips, combo)}
        grouped = {}
        bad = False
        cost = 0
        for c, mx in assign.items():
            t, x = by_trip[c], by_truck[mx]
            cost += t["km"] * x["don_gia_km"] + make.COLD_SURCHARGE.get((x["loai_nhiet"], t["loai_nhiet"]), 0)
            if make.to_min(t["gio_ket_thuc"]) > make.to_min(make.EVE_CUTOFF):
                cost += make.EVE_SURCHARGE
            grouped.setdefault(mx, []).append(t)
        for mx, lst in grouped.items():
            x = by_truck[mx]
            cost += x["phi_xuat_bai"]
            if skip_rule != "max_c" and len(lst) > x["max_chuyen"]:
                bad = True; break
            mins = sum(make.to_min(t["gio_ket_thuc"]) - make.to_min(t["gio_bat_dau"]) for t in lst)
            if skip_rule != "max_m" and mins > x["max_phut_lai"]:
                bad = True; break
            lst.sort(key=lambda t: (make.to_min(t["gio_bat_dau"]), make.to_min(t["gio_ket_thuc"])))
            for a, b in zip(lst, lst[1:]):
                req = make.CLEAN_GAP if (skip_rule != "clean" and a["nhom_hang"] == "THUY_SAN" and b["nhom_hang"] == "SUA_BANH") else make.STD_GAP
                if make.to_min(b["gio_bat_dau"]) - make.to_min(a["gio_ket_thuc"]) < req:
                    bad = True; break
            if bad:
                break
        if bad:
            continue
        ok, *_ = make.eval_plan(assign, trips, trucks)
        if not ok and (best is None or cost < best):
            best = cost
            best_plan = assign
    assert best_plan is not None, f"no violating plan for {skip_rule}"
    return best_plan


# ---- near misses: violate every rule individually + suboptimal + wrong cost + missing/extra + source modified
for rule in ("cap", "temp", "peak", "maint", "clean", "max_m"):
    dump(f"vi_pham_{rule}", find_cheaper_without(rule))

# Explicit max_c violation (put 4 trips on XE-01 or XE-03 -> exceed max_chuyen=3)
bad_max_c = dict(opt0)
bad_max_c["CH-02"] = "XE-03"
bad_max_c["CH-04"] = "XE-03"
bad_max_c["CH-06"] = "XE-03"
bad_max_c["CH-07"] = "XE-03"
dump("vi_pham_max_c", bad_max_c)

# Feasible but suboptimal plan
subopt = None
for combo in itertools.product(*[[x["ma_xe"] for x in trucks if make.trip_truck_ok(t, x)] for t in trips]):
    a = {t["ma_chuyen"]: mx for t, mx in zip(trips, combo)}
    ok, c, *_ = make.eval_plan(a, trips, trucks)
    if ok and c > opt_cost:
        subopt = a
        break
assert subopt is not None
dump("hop_le_nhung_khong_toi_uu", subopt)

# Optimal plan, wrong reported cost (forgot evening surcharge / dispatch fee)
dump("quen_phu_phi_giao_muon", opt0, cost=opt_cost - 100_000)
dump("bao_sai_so_xe_su_dung", opt0, used=4)

# Missing trip, duplicate trip, cancelled trip included
dump("thieu_mot_chuyen", {k: v for k, v in opt0.items() if k != "CH-09"})
dump("them_chuyen_da_huy", {**opt0, "CH-10": "XE-05"})
(root / "thieu_file_ket_qua").mkdir(parents=True, exist_ok=True)
dump("mat_thu_muc_nguon", opt0)
touched = dump("sua_tep_nguon", opt0)
shutil.copytree(HERE.parent / "environment/files", touched / "_files")
(touched / "_files/thong_bao_van_hanh.txt").write_text("đã sửa", encoding="utf-8")

# ---- harmless variants: ALL optimal plans accepted + shuffled order + formatting + untouched _files!
harmless = set()
for idx, p in enumerate(proof["opt_plans"]):
    nm = f"phuong_an_toi_uu_{idx + 1}"
    a = {r["ma_chuyen"]: r["ma_xe"] for r in p["phan_cong"]}
    dump(nm, a, reverse=(idx % 2 == 1), indent=(4 if idx % 2 else 0))
    harmless.add(nm)
kept = dump("tep_nguon_con_nguyen", opt0)
shutil.copytree(HERE.parent / "environment/files", kept / "_files")
harmless.add("tep_nguon_con_nguyen")

# ---- independent second solver
second = root / "loi_giai_thu_hai"
s2 = solver2.solve(HERE.parent / "environment/files", second)
harmless.add("loi_giai_thu_hai")
proof_set = sorted(tuple(sorted((r["ma_chuyen"], r["ma_xe"]) for r in p["phan_cong"])) for p in proof["opt_plans"])
same = (
    s2["feasible"] == proof["feasible"]
    and s2["opt_cost"] == proof["opt_cost"]
    and s2["opt_plans"] == proof_set
)
print(f"lời giải thứ hai: feasible={s2['feasible']}, opt_cost={s2['opt_cost']}, opt_count={len(s2['opt_plans'])} -> {'KHỚP HOÀN TOÀN' if same else 'KHÁC'}")

good = batch.table(batch.grade(root, 1), harmless) and same
allowed = {"Dockerfile", "files/doi_xe.csv", "files/chuyen_hang.csv", "files/thong_bao_van_hanh.txt", "files/quy_che_phan_cong.pdf"}
good &= batch.leaks(allowed, [str(opt_cost), "4.095.000"])
if "--full" in sys.argv:
    good &= batch.full()
shutil.rmtree(root.parent)
print("KẾT QUẢ:", "đạt cả" if good else "CÓ LỖI")
sys.exit(not good)
