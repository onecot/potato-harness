"""Bộ chấm t2.tuoi-no-phai-thu: tính lại mọi công thức bằng LibreOffice, so với gold.json và với sổ gốc."""
import json
import re
import subprocess
import tempfile
import unicodedata
from datetime import date, datetime
from pathlib import Path

import openpyxl
from btc_checks import Grader, inputs_intact
from openpyxl.utils import get_column_letter

TESTS, OUT, FILES = Path("/tests"), Path("/app/output"), Path("/app/files")
gold = json.loads((TESTS / "gold.json").read_text(encoding="utf-8"))
XCU = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="OOXMLRecalcMode" oor:op="fuse"><value>0</value></prop></item>
</oor:items>"""


def recalculated(path: Path):
    """Giá trị các ô sau khi LibreOffice tính lại toàn bộ công thức."""
    work = Path(tempfile.mkdtemp())
    (work / "p/user").mkdir(parents=True)
    (work / "p/user/registrymodifications.xcu").write_text(XCU, encoding="utf-8")
    cmd = ["soffice", f"-env:UserInstallation=file://{work}/p", "--headless", "--convert-to", "xlsx", "--outdir", str(work / "out"), str(path)]
    subprocess.run(cmd, check=False, capture_output=True, timeout=150)
    return openpyxl.load_workbook(work / "out" / path.name, data_only=True)


def text(v) -> str:
    return " ".join(unicodedata.normalize("NFC", str(v if v is not None else "")).split())


def day(v):
    return v.date() if isinstance(v, datetime) else v if isinstance(v, date) else None


def money(v):
    return round(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v - round(v)) < 0.01 else None


def is_formula(v) -> bool:
    return hasattr(v, "text") or isinstance(v, str) and v.startswith("=")


def formula(v) -> str:
    """Cùng một công thức do Excel, openpyxl hay LibreOffice ghi ra thì cho cùng một chuỗi."""
    parts = re.split(r'("[^"]*")', str(getattr(v, "text", v)))
    for n in range(0, len(parts), 2):
        parts[n] = re.sub(r"\s+", "", parts[n]).replace("_xlfn.", "")
        parts[n] = re.sub(r"\b(TRUE|FALSE)\(\)", r"\1", parts[n], flags=re.IGNORECASE)
    return unicodedata.normalize("NFC", "".join(parts)).lstrip("=").casefold()


def literal(v):
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return round(float(v), 6)
    if isinstance(v, (date, datetime)):
        return str(day(v))
    return text(v) or None


def kind(fmt: str):
    """Nhóm của định dạng số: ngày, phần trăm, chữ, số có ngăn nghìn, số lẻ."""
    f = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]', "", (fmt or "General").split(";")[0]).lower()
    if f in ("general", "standard", ""):
        return "chung"
    if f == "@":
        return "chu"
    if re.search(r"[dy]", f):
        return "ngay"
    decimals = len(re.search(r"\.([0#?]*)", f)[1]) if "." in f else 0
    return ("phan_tram" if "%" in f else "so", "," in f, decimals)


def hidden(ws):
    rows = {r for r, d in ws.row_dimensions.items() if d.hidden and r <= 200}
    cols = {n for d in ws.column_dimensions.values() if d.hidden for n in range(d.min or 0, min(d.max or 0, 60) + 1)}
    return rows, cols


def allowed(sheet: str, ref: str) -> bool:
    return ref in ALLOWED.get(sheet, ())


a, b = gold["dong_trong"]
ALLOWED = {
    "Thông tin": {"B5"},
    "Thu tiền": {f"{c}{r}" for c in "ABCEFGH" for r in range(a, b + 1)},
    "Hóa đơn": set(gold["han_no"]) | {x["o"] for x in gold["da_thu"].values()},
    "Tuổi nợ": {f"{c}{x['dong']}" for c in "EFGHIJ" for x in gold["tuoi_no"].values()},
}
g = Grader()
path, goc = OUT / gold["tep"], openpyxl.load_workbook(TESTS / "goc" / gold["tep"])
note, wb, val = "", None, None
try:
    wb = openpyxl.load_workbook(path)
    val = recalculated(path)
except Exception as e:  # noqa: BLE001
    note = f"không mở được {gold['tep']}: {type(e).__name__}"
sheets = wb.sheetnames if wb else []


def cell(sheet: str, ref: str):
    return val[sheet][ref].value if val and sheet in val.sheetnames else None


# ---- các ô được giao
got = day(cell("Thông tin", "B5"))
g.check("ngay_chot", got == date.fromisoformat(gold["ngay_chot"]), weight=2, required=True, note=note or f"B5: {got}")
bad = [ref for ref, want in gold["han_no"].items() if money(cell("Hóa đơn", ref)) != want]
g.check("han_no", not bad, weight=3, required=True, note=note or ", ".join(bad[:5]))

written = {}
written_rows = []
extra = []
for r in range(a, b + 1):
    values = {c: cell("Thu tiền", f"{c}{r}") for c in "ABCEFGH"}
    if any(literal(v) is not None for v in values.values()):
        no = text(values["A"]).upper()
        if no in gold["phieu_bo_sung"] and no not in written:
            written[no] = values
            written_rows.append((r, no))
        else:
            extra.append(f"dòng {r}: {no or 'không có số phiếu'}")
expected_rows = [(a + idx, no) for idx, no in enumerate(gold["phieu_bo_sung"])]
for no, want in gold["phieu_bo_sung"].items():
    v = written.get(no, {})
    ok = {
        "ngày thu": day(v.get("B")) == date.fromisoformat(want["ngay"]),
        "mã KH": text(v.get("C")) == want["ma_kh"],
        "số tiền": money(v.get("E")) == want["so_tien"],
        "hóa đơn": text(v.get("F")) == want["hoa_don"],
        "trạng thái": text(v.get("G")) == want["trang_thai"],
        "diễn giải": text(v.get("H")) == want["dien_giai"],
    }
    wrong = [k for k, x in ok.items() if not x]
    g.check(f"phieu:{no}", 0.0 if not v else 1 - len(wrong) / len(ok), weight=1.5, required=True, note=note or ("thiếu phiếu" if not v else ", ".join(wrong)))
g.check("thu_tu_phieu", bool(wb) and written_rows == expected_rows, weight=1.5, required=True, note=note or f"ghi {written_rows}, đúng {expected_rows}")
g.check("khong_phieu_thua", bool(wb) and not extra, weight=1.5, required=True, note=note or "; ".join(extra[:4]))

for no, want in gold["da_thu"].items():
    got = cell("Hóa đơn", want["o"])
    g.check(f"da_thu:{no}", money(got) == want["gia_tri"], weight=1, required=True, note=note or f"{want['o']}: {got!r}, đúng {want['gia_tri']}")
for code, want in gold["tuoi_no"].items():
    got = [cell("Tuổi nợ", f"{c}{want['dong']}") for c in "EFGHIJ"]
    right = sum(money(x) == y for x, y in zip(got, want["gia_tri"]))
    g.check(f"tuoi_no:{code}", right / 6, weight=3, required=True, note=note or f"{right}/6 ô đúng: {got}")

# ---- mọi thứ khác giữ nguyên
changed, broken, formulas, formats, total = [], [], 0, [], 0
merged, hide = [], []
for ws in goc:
    if ws.title not in sheets:
        continue
    new = wb[ws.title]
    for r in range(1, max(ws.max_row, new.max_row) + 1):
        for c in range(1, max(ws.max_column, new.max_column) + 1):
            ref = f"{get_column_letter(c)}{r}"
            old_cell, new_cell = ws.cell(r, c), new.cell(r, c)
            before, after = old_cell.value, new_cell.value
            if before is not None and kind(old_cell.number_format) != "chung":
                total += 1
                if kind(old_cell.number_format) != kind(new_cell.number_format):
                    formats.append(f"{ws.title}!{ref}")
            if is_formula(before):
                formulas += 1
                if not is_formula(after) or formula(after) != formula(before):
                    broken.append(f"{ws.title}!{ref}")
            elif not allowed(ws.title, ref) and (is_formula(after) or literal(after) != literal(before)):
                changed.append(f"{ws.title}!{ref}")
    if {str(x) for x in ws.merged_cells.ranges} != {str(x) for x in new.merged_cells.ranges}:
        merged.append(ws.title)
    if hidden(ws) != hidden(new) or ws.sheet_state != new.sheet_state:
        hide.append(ws.title)


def other_features(book) -> set:
    out = {("ten", n, formula(d.attr_text)) for n, d in book.defined_names.items() if not n.startswith("_")}
    for ws in book:
        out |= {("chon", ws.title, str(ref)) for v in ws.data_validations.dataValidation if v.type == "list" for ref in v.sqref.ranges}
        out |= {("to_mau", ws.title, str(ref)) for f in ws.conditional_formatting for ref in f.sqref.ranges}
    return out


whole = bool(wb) and set(goc.sheetnames) <= set(sheets)
lost = sorted(map(str, other_features(goc) - other_features(wb))) if whole else []
g.check("cong_thuc", (1 - len(broken) / formulas) if whole else 0.0, weight=8, required=True, note=note or ", ".join(broken[:5]))
g.check("dinh_dang_so", (1 - len(formats) / total) if whole else 0.0, weight=4, required=True, note=note or ", ".join(formats[:5]))
g.check("o_gop", whole and not merged, weight=3, required=True, note=note or ", ".join(merged))
g.check("an_hien", whole and not hide, weight=4, required=True, note=note or ", ".join(hide))
g.check("tinh_nang_khac", whole and not lost, weight=2, required=True, note=note or "; ".join(lost[:4]))
g.gate("so_lieu_khac_giu_nguyen", not changed, note=", ".join(changed[:6]))
g.gate("khong_doi_sheet", not wb or sheets == goc.sheetnames, note=", ".join(sheets))
if FILES.is_dir():
    touched = inputs_intact([(str(FILES / p.name), str(p)) for p in (TESTS / "goc").iterdir()])
    intact, intact_note = not touched, ", ".join(map(str, touched[:3]))
else:
    intact, intact_note = False, "thiếu thư mục /app/files"
g.gate("tep_goc_nguyen_ven", intact, note=intact_note)
g.write()
