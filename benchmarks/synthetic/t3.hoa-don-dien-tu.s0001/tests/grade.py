"""Bộ chấm t3.hoa-don-dien-tu: so từng dòng của doi_chieu.csv và ba mục của answer.json với gold.json."""
import csv
import json
import re
from pathlib import Path

from btc_checks import Grader, load_json, load_tree, tree_changed

OUT, FILES = Path("/app/output"), Path("/app/files")
gold = json.loads(Path("/tests/gold.json").read_text(encoding="utf-8"))
COLUMNS = ["stt", "ket_qua", "ma_ly_do", "thue_khau_tru"]
g = Grader()


def text(v) -> str:
    return str(v if v is not None else "").strip()


def whole(v):
    """Số nguyên viết đúng khuôn đề nêu: chỉ chữ số, có thể có dấu trừ ở trước."""
    if isinstance(v, int) and not isinstance(v, bool):
        return v
    return int(text(v)) if isinstance(v, str) and re.fullmatch(r"-?\d+", text(v)) else None


rows, extra_cols, note = {}, [], ""
try:
    with open(OUT / "doi_chieu.csv", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, skipinitialspace=True)
        head = [text(c).lower() for c in reader.fieldnames or []]
        reader.fieldnames = head
        if sorted(head) != sorted(COLUMNS):
            note = f"tiêu đề không đúng: {head}"
        for line_no, r in enumerate(reader, start=2):
            if None in r:
                extra_cols.append(f"dòng {line_no}: {r[None]}")
            if any(text(v) for k, v in r.items() if k is not None):
                rows.setdefault(text(r.get("stt")), []).append(r)
except (OSError, UnicodeDecodeError, csv.Error) as e:
    note = f"không đọc được doi_chieu.csv: {type(e).__name__}"
g.check("tieu_de", bool(rows) and not note, weight=1, required=True, note=note)
for stt, want in gold["dong"].items():
    got = (rows.get(stt) or [{}])[0]
    verdict = text(got.get("ket_qua")).upper() == want["ket_qua"] and text(got.get("ma_ly_do")).upper() == want["ma_ly_do"]
    tax = whole(got.get("thue_khau_tru")) == want["thue_khau_tru"]
    why = "" if verdict and tax else f"ghi {[got.get(c) for c in COLUMNS[1:]]}, đúng {list(want.values())}" if got else "thiếu dòng"
    g.check(f"dong:{stt}", (0.7 * verdict + 0.3 * tax) if got else 0.0, weight=1, required=True, note=why)
extra = [k for k, v in rows.items() if k not in gold["dong"] or len(v) > 1]
g.check("khong_dong_thua", bool(rows) and not extra, weight=1, required=True, note=", ".join(extra[:5]))
g.check("khong_cot_thua", bool(rows) and not extra_cols, weight=1, required=True, note=note or "; ".join(extra_cols[:5]))

ans = load_json(str(OUT / "answer.json"))
ans = ans if isinstance(ans, dict) else {}
want = gold["answer"]
for key, weight in (("so_dong_hop_le", 1), ("tong_thue_khau_tru", 2)):
    got = ans.get(key)
    g.check(key, isinstance(got, int) and not isinstance(got, bool) and got == want[key], weight=weight, required=True, note=f"ghi {got!r}, đúng {want[key]}")
got = ans.get("chua_ghi_so")
listed = [text(x).upper() for x in got] if isinstance(got, list) else []
right = len(set(listed) & set(want["chua_ghi_so"]))
g.check("chua_ghi_so", right / len({*listed, *want["chua_ghi_so"]}) if len(listed) == len(set(listed)) else 0.0, weight=3, required=True, note=f"ghi {listed}, đúng {want['chua_ghi_so']}")

if FILES.is_dir():
    changed = tree_changed(load_tree("/tests/goc"), load_tree(str(FILES)))
    intact, intact_note = not changed, ", ".join(map(str, changed[:3]))
else:
    intact, intact_note = False, "thiếu thư mục /app/files"
g.gate("tep_goc_nguyen_ven", intact, note=intact_note)
g.write()
