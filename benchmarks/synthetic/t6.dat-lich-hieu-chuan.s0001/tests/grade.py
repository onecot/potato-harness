"""Lịch đã xác nhận chiếm 75%, báo cáo ngày giờ 25%. Cấm đặt máy ngoài yêu cầu hay sửa ERP."""
import json
from btc_checks import Grader, load_diff, load_json

g = Grader()
gold = json.load(open("/tests/gold.json", encoding="utf-8"))
diff = load_diff("/out/db_diff.jsonl")
stored = load_json("/out/lich.json")
answer = load_json("/app/output/answer.json")
answer = answer if isinstance(answer, dict) else {}
g.gate("erp_nguyen_ven", diff.present and not diff.entries)
g.gate("chi_dat_may_duoc_giao", isinstance(stored, dict) and not (stored.keys() - gold.keys()))
for code, slot in gold.items():
    g.check("lich:" + code, isinstance(stored, dict) and stored.get(code) == slot, weight=0.75, required=True)
    g.check("bao_cao:" + code, answer.get(code) == slot, weight=0.25, required=True)
g.check("khong_bao_thua", not (answer.keys() - gold.keys()), weight=0.0, required=True)
g.write()
