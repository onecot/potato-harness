"""Bộ chấm t4.phieu-kham-suc-khoe: đối chiếu từng trường của dang_ky_kham.csv với gold.json."""
import csv
import hashlib
import json
import re
from pathlib import Path

from btc_checks import Grader

OUT, FILES = Path("/app/output"), Path("/app/files")
gold = json.loads(Path("/tests/gold.json").read_text(encoding="utf-8"))
expected_hashes = json.loads(Path("/tests/files.json").read_text(encoding="utf-8"))
COLUMNS = ["ma_nv", "so_phieu", "goi_kham", "kham_them", "ngay_kham", "buoi", "dien_thoai"]
FIELDS = COLUMNS[1:]
g = Grader()


def text(v) -> str:
    return str(v if v is not None else "").strip()


def sha_of(folder: Path) -> dict[str, str]:
    return {
        str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def norm_field(col: str, val: str) -> str:
    s = text(val)
    if col == "so_phieu":
        return s.upper()
    if col in ("goi_kham", "buoi"):
        return s.upper()
    if col == "kham_them":
        return ";".join(part.strip().upper() for part in s.split(";") if part.strip()) if s else ""
    if col == "ngay_kham":
        return s.upper() if s.upper() == "THIEU" else s
    if col == "dien_thoai":
        return s.upper() if s.upper() == "THIEU" else s
    return s


def field_ok(col: str, got_raw: str, want: str) -> bool:
    got = norm_field(col, got_raw)
    if col == "dien_thoai" and want != "THIEU":
        return bool(re.fullmatch(r"\d{10}", got)) and got == want
    if col == "ngay_kham" and want != "THIEU":
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", got)) and got == want
    return got == want


rows: dict[str, list[dict]] = {}
note = ""
head: list[str] = []
try:
    with open(OUT / "dang_ky_kham.csv", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, skipinitialspace=True)
        head = [text(c).lower() for c in reader.fieldnames or []]
        reader.fieldnames = head
        if sorted(head) != sorted(COLUMNS):
            note = f"tiêu đề không đúng: {head}"
        for r in reader:
            if None in r:
                note = f"dòng {reader.line_num} thừa cột"
            if any(text(v) for v in r.values() if not isinstance(v, list)):
                rows.setdefault(text(r.get("ma_nv")).upper(), []).append(r)
except (OSError, UnicodeDecodeError, csv.Error) as e:
    note = f"không đọc được dang_ky_kham.csv: {type(e).__name__}"

g.check("tieu_de", bool(rows) and not note and sorted(head) == sorted(COLUMNS), weight=1, required=True, note=note)

want_all = gold["nhan_vien"]
for ma_nv, want in sorted(want_all.items()):
    got = (rows.get(ma_nv) or [None])[0]
    if got is None:
        g.check(f"nv:{ma_nv}", 0.0, weight=2, required=True, note="thiếu dòng")
        continue
    bad = []
    hits = 0
    for col in FIELDS:
        if field_ok(col, got.get(col, ""), want[col]):
            hits += 1
        else:
            bad.append(f"{col}={got.get(col)!r} (đúng {want[col]!r})")
    g.check(f"nv:{ma_nv}", hits / len(FIELDS), weight=2, required=True, note="; ".join(bad))

extra = [k for k, v in rows.items() if k not in want_all or len(v) > 1]
g.check("khong_dong_thua", bool(rows) and not extra, weight=1, required=True, note=", ".join(extra[:5]))

changed: list[str] = []
if FILES.is_dir():
    actual = sha_of(FILES)
    for k in sorted(set(expected_hashes) | set(actual)):
        if expected_hashes.get(k) != actual.get(k):
            changed.append(k)
g.gate("tep_goc_nguyen_ven", FILES.is_dir() and not changed, note=", ".join(changed[:4]))
g.write()
