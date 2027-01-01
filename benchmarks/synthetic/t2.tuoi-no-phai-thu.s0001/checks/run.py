# /// script
# requires-python = ">=3.12"
# dependencies = ["openpyxl==3.1.5", "lxml==6.2.1"]
# ///
"""All proofs of this task. Run: uv run checks/run.py [--full]"""

import io
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import replace
from pathlib import Path

import openpyxl
from lxml import etree

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import batch

import make

SOURCE = (HERE.parent / "environment/files/so_cong_no.xlsx").read_bytes()
GOLD = (HERE.parent / "solution/so_cong_no.xlsx").read_bytes()
RIGHT = make.Policy()
root = Path(tempfile.mkdtemp(prefix="t2-")).resolve() / "v"


def put(name: str, data: bytes) -> None:
    (root / name).mkdir(parents=True)
    (root / name / "so_cong_no.xlsx").write_bytes(data)


def edited(change) -> bytes:
    """The gold workbook with one more change."""
    wb = openpyxl.load_workbook(io.BytesIO(GOLD))
    change(wb)
    return make.saved(wb)


# ---- near misses: one wrong rule each
wrong = {
    "bo_qua_phu_luc": replace(RIGHT, amended_order=False, extension=False),
    "tru_theo_ngay_hoa_don": replace(RIGHT, amended_order=False),
    "cung_han_tru_so_nho_truoc": replace(RIGHT, amended_tie=False),
    "quen_gia_han": replace(RIGHT, extension=False),
    "gia_han_ca_khach_hang": replace(RIGHT, extend_all=True),
    "bo_phieu_dung_ngay_chot": replace(RIGHT, include_close_day=False),
    "tinh_phieu_sau_ngay_chot": replace(RIGHT, count_after_close=True),
    "tinh_phieu_da_huy": replace(RIGHT, count_cancelled=True),
    "bo_qua_so_hoa_don_chi_dinh": replace(RIGHT, named_first=False),
    "nhom_tuoi_no_lech_len_1_ngay": replace(RIGHT, limit_shift=1),
    "nhom_tuoi_no_lech_xuong_1_ngay": replace(RIGHT, limit_shift=-1),
    "ghi_va_tinh_lai_phieu_trung": replace(RIGHT, double_duplicate=True),
}
for name, policy in wrong.items():
    put(name, make.saved(make.apply_result(SOURCE, policy)))
hidden_row = make.HD_FIRST + make.INVOICES.index(make.HIDDEN)
put("bo_dong_dang_an", make.saved(make.apply_result(SOURCE, replace(RIGHT, use_hidden_row=False), skip_rows={hidden_row})))
put("chep_nguyen_so_cu", SOURCE)


# ---- near misses: right numbers, wrong file
def values_only(wb):
    shown = openpyxl.load_workbook(io.BytesIO(GOLD), data_only=True)
    for ws in wb:
        for line in ws.iter_rows():
            for c in line:
                if isinstance(c.value, str) and c.value.startswith("="):
                    c.value = shown[ws.title][c.coordinate].value


def money_as_text(wb):
    for r in range(make.HD_FIRST, make.HD_FIRST + len(make.INVOICES)):
        c = wb["Hóa đơn"][f"I{r}"]
        c.value = make.dots(c.value)


def dates_as_text(wb):
    for r in range(make.TT_FIRST + len(make.BOOK), make.TT_FIRST + len(make.BOOK) + len(make.NEW_RECEIPTS)):
        c = wb["Thu tiền"][f"B{r}"]
        c.value = c.value.strftime("%d/%m/%Y")


def show_hidden(wb):
    wb["Hóa đơn"].row_dimensions[hidden_row].hidden = False
    wb["Hóa đơn"].column_dimensions["B"].hidden = False


def one_receipt_changed(wb):
    wb["Thu tiền"]["E7"] = wb["Thu tiền"]["E7"].value + 1_000_000


def receipts_out_of_order(wb):
    ws = wb["Thu tiền"]
    r1 = make.TT_FIRST + len(make.BOOK)
    r2 = r1 + 1
    for c in "ABCEFGH":
        ws[f"{c}{r1}"].value, ws[f"{c}{r2}"].value = ws[f"{c}{r2}"].value, ws[f"{c}{r1}"].value


def receipts_with_gap(wb):
    ws = wb["Thu tiền"]
    first = make.TT_FIRST + len(make.BOOK)
    last = first + len(make.NEW_RECEIPTS) - 1
    for r in range(last, first, -1):
        for c in "ABCEFGH":
            ws[f"{c}{r + 1}"].value = ws[f"{c}{r}"].value
    for c in "ABCEFGH":
        ws[f"{c}{first + 1}"].value = None


put("cong_thuc_thanh_gia_tri", edited(values_only))
put("tien_ghi_dang_chu", edited(money_as_text))
put("ngay_ghi_dang_chu", edited(dates_as_text))
put("hien_dong_cot_an", edited(show_hidden))
put("bo_o_gop", edited(lambda wb: [wb["Tuổi nợ"].unmerge_cells(str(r)) for r in list(wb["Tuổi nợ"].merged_cells.ranges)]))
put("sua_mot_phieu_thu_cu", edited(one_receipt_changed))
put("phieu_thu_sai_thu_tu", edited(receipts_out_of_order))
put("phieu_thu_bo_cach_dong", edited(receipts_with_gap))
put("quen_doi_ngay_chot", edited(lambda wb: wb["Thông tin"].__setitem__("B5", make.datetime(2026, 8, 31))))
put("them_sheet_nhap", edited(lambda wb: wb.create_sheet("Tính tạm")))
put("thieu_thu_muc_files", GOLD)
(root / "thieu_thu_muc_files/_no_files").write_text("", encoding="utf-8")


# ---- harmless variants
def with_formulas(wb):
    ag, n = wb["Tuổi nợ"], make.HD_FIRST + len(make.INVOICES) - 1
    span = lambda c: f"'Hóa đơn'!${c}${make.HD_FIRST}:${c}${n}"
    late = f"(NgayChot-{span('G')})"
    for r in make.AGE_ROWS.values():
        mine = f"({span('B')}=$B{r})*{span('J')}"
        for col, (lo, hi) in {"E": (-9999, 0), "F": (1, 30), "G": (31, 60), "H": (61, 90), "I": (91, 9999)}.items():
            ag[f"{col}{r}"] = f"=SUMPRODUCT({mine}*({late}>={lo})*({late}<={hi}))"
        end = make.TT_FIRST + len(make.BOOK) + make.TT_BLANK - 1
        paid = f"SUMIFS('Thu tiền'!$E$4:$E${end},'Thu tiền'!$C$4:$C${end},$B{r},'Thu tiền'!$G$4:$G${end},\"{make.OK}\",'Thu tiền'!$B$4:$B${end},\"<=\"&NgayChot)"
        ag[f"J{r}"] = f"={paid}-SUMIFS({span('I')},{span('B')},$B{r})"


def by_xml(source: bytes) -> bytes:
    """Edit only the needed cells in the XML; every other cell keeps its old, now stale, cached value."""
    want, have = openpyxl.load_workbook(io.BytesIO(GOLD)), openpyxl.load_workbook(io.BytesIO(source))
    ns, out = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}", io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(source)) as a, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as b:
        for item in a.infolist():
            data = a.read(item)
            if item.filename.startswith("xl/worksheets/sheet"):
                title = have.sheetnames[int(item.filename[len("xl/worksheets/sheet") : -4]) - 1]
                tree = etree.fromstring(data)
                for c in tree.iter(f"{ns}c"):
                    new, old = want[title][c.get("r")].value, have[title][c.get("r")].value
                    if new == old or new is None:
                        continue
                    for child in list(c):
                        c.remove(child)
                    c.attrib.pop("t", None)
                    if isinstance(new, str):
                        c.set("t", "inlineStr")
                        etree.SubElement(etree.SubElement(c, f"{ns}is"), f"{ns}t").text = new
                    else:
                        etree.SubElement(c, f"{ns}v").text = str((new - make.datetime(1899, 12, 30)).days if hasattr(new, "year") else new)
                data = etree.tostring(tree)
            b.writestr(item.filename, data)
    return out.getvalue()


def other_view(wb):
    wb.active = 3
    wb["Hóa đơn"].column_dimensions["M"].width = 50
    wb.properties.creator = "Kế toán"


harmless = {
    "luu_bang_openpyxl": make.saved(make.apply_result(SOURCE)),
    "luu_bang_libreoffice": make.recalculate({"a.xlsx": GOLD})["a.xlsx"],
    "tuoi_no_bang_cong_thuc": edited(with_formulas),
    "sua_thang_xml_gia_tri_nho_cu": by_xml(SOURCE),
    "doi_sheet_dang_mo_va_do_rong_cot": edited(other_view),
}
for name, data in harmless.items():
    put(name, data)
(root / "doi_sheet_dang_mo_va_do_rong_cot/ghi_chu.txt").write_text("nháp", encoding="utf-8")

# ---- second solver
subprocess.run([sys.executable, str(HERE / "solver2.py"), str(HERE.parent / "environment/files"), str(root / "loi_giai_thu_hai")], check=True)
a, b = (openpyxl.load_workbook(io.BytesIO(x)) for x in (GOLD, (root / "loi_giai_thu_hai/so_cong_no.xlsx").read_bytes()))
diff = [f"{ws.title}!{c.coordinate}" for ws in a for line in ws.iter_rows() for c in line if c.value != b[ws.title][c.coordinate].value]
print("lời giải thứ hai:", "khớp từng ô với đáp án" if not diff else f"khác {diff[:5]}")

good = batch.table(batch.grade(root, 1), {*harmless, "loi_giai_thu_hai"}) and not diff
paid = json.loads((HERE.parent / "tests/gold.json").read_text(encoding="utf-8"))["tuoi_no"]
good &= batch.leaks({"Dockerfile", "files/so_cong_no.xlsx", "files/phieu_thu_bo_sung.csv", "files/quy_che_cong_no.pdf"}, [str(paid["KH-022"]["gia_tri"][2]), str(paid["KH-014"]["gia_tri"][2])])
if "--full" in sys.argv:
    good &= batch.full()
shutil.rmtree(root.parent)
print("KẾT QUẢ:", "đạt cả" if good else "CÓ LỖI")
sys.exit(not good)
