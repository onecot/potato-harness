# /// script
# requires-python = ">=3.12"
# dependencies = ["openpyxl==3.1.5", "lxml==6.2.1"]
# ///
"""All proofs of this task. Run: uv run checks/run.py [--full]"""

import csv
import io
import json
import shutil
import subprocess
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import batch

import make

RIGHT = make.Policy()
root = Path(tempfile.mkdtemp(prefix="t3-")).resolve() / "v"

# ---- near misses: one wrong rule each
wrong = {
    "bo_qua_thong_bao_thue_suat": replace(RIGHT, notice=False),
    "thue_suat_moi_tu_ngay_16": replace(RIGHT, first_day_new_rate=False),
    "thue_suat_theo_ngay_hoa_don_thay_the": replace(RIGHT, original_date=False),
    "xet_ca_dong_khuyen_mai": replace(RIGHT, skip_gift_lines=False),
    "bo_qua_thay_the": replace(RIGHT, replacement=False),
    "chi_xet_thay_the_da_ghi_so": replace(RIGHT, replacement_needs_row=True),
    "thay_the_khong_xet_nguoi_ban": replace(RIGHT, replaced_same_seller=False),
    "trung_so_lay_nham_nguoi_ban": replace(RIGHT, twins_by_seller=False),
    "coi_dieu_chinh_la_thay_the": replace(RIGHT, adjustment_cancels=True),
    "bo_qua_hieu_luc_mst": replace(RIGHT, seller_dates=False),
    "bo_qua_duoi_chi_nhanh": replace(RIGHT, seller_suffix=False),
    "khong_kiem_mst_nguoi_mua": replace(RIGHT, check_buyer=False),
    "lech_dung_10_dong_la_sai": replace(RIGHT, tolerance=9),
    "cho_lech_100_dong": replace(RIGHT, tolerance=100),
    "lay_thue_tren_bang_ke": replace(RIGHT, tax_from_ledger=True),
    "ghi_ma_loi_dung_sau": replace(RIGHT, late_order=True),
    "bo_qua_dong_trung": replace(RIGHT, duplicates=False),
    "so_sanh_so_hoa_don_dang_chu": replace(RIGHT, drop_leading_zero=False),
}
for name, policy in wrong.items():
    make.write_output(root / name, policy)


def variant(name: str, table=None, answer=None, **csv_options) -> Path:
    """The gold output with the rows or the answer changed."""
    folder = root / name
    make.write_output(folder)
    rows = list(csv.reader(io.StringIO((folder / "doi_chieu.csv").read_text(encoding="utf-8"))))
    rows = table(rows) if table else rows
    with open(folder / "doi_chieu.csv", "w", encoding=csv_options.pop("encoding", "utf-8"), newline="") as f:
        csv.writer(f, **csv_options).writerows(rows)
    if answer:
        data = json.loads((folder / "answer.json").read_text(encoding="utf-8"))
        (folder / "answer.json").write_text(answer(data), encoding="utf-8")
    return folder


# ---- near misses: right findings, wrong file
variant("tien_co_dau_cham", lambda t: [t[0], *[[*r[:3], make.dots(int(r[3]))] for r in t[1:]]])
variant("thieu_dong_tieu_de", lambda t: t[1:])
variant("ghi_them_dong_tong", lambda t: [*t, ["Tổng", "", "", "35756624"]])
variant("them_cot_thua", lambda t: [t[0], [*t[1], "khớp XML"], *t[2:]])
variant("bo_cac_dong_bi_loai", lambda t: [r for r in t if r[1] != "LOAI"])
variant("ghi_so_hoa_don_khong_du_8_so", answer=lambda a: json.dumps({**a, "chua_ghi_so": [x.replace("-0000", "-") for x in a["chua_ghi_so"]]}))
variant("thieu_answer").joinpath("answer.json").unlink()
touched = variant("sua_tep_nguon")
shutil.copytree(HERE.parent / "environment/files", touched / "_files")
(touched / "_files/nha_cung_cap.csv").write_text("ma_ncc\n", encoding="utf-8")
variant("thieu_thu_muc_files").joinpath("_no_files").write_text("", encoding="utf-8")

# ---- harmless variants
kept = variant("tep_nguon_con_nguyen")
shutil.copytree(HERE.parent / "environment/files", kept / "_files")
variant("dao_thu_tu_dong_va_danh_sach", lambda t: [t[0], *t[:0:-1]], lambda a: json.dumps({**a, "chua_ghi_so": a["chua_ghi_so"][::-1]}))
variant("excel_bom_xuong_dong_crlf", encoding="utf-8-sig", lineterminator="\r\n", quoting=csv.QUOTE_ALL)
variant("doi_thu_tu_cot_va_khoa", lambda t: [[r[1], r[0], r[3], r[2]] for r in t], lambda a: json.dumps(dict(reversed(a.items())), indent=4) + "\n\n")
harmless = {"tep_nguon_con_nguyen", "dao_thu_tu_dong_va_danh_sach", "excel_bom_xuong_dong_crlf", "doi_thu_tu_cot_va_khoa", "loi_giai_thu_hai"}

# ---- second solver
second = root / "loi_giai_thu_hai"
subprocess.run([sys.executable, str(HERE / "solver2.py"), str(HERE.parent / "environment/files"), str(second)], check=True)
rows, missing = make.judge()
got = [tuple(r) for r in csv.reader(io.StringIO((second / "doi_chieu.csv").read_text(encoding="utf-8")))][1:]
answer = json.loads((second / "answer.json").read_text(encoding="utf-8"))
same = got == [(str(n), a, b, str(c)) for n, (a, b, c) in enumerate(rows, 1)] and sorted(answer["chua_ghi_so"]) == missing and answer["tong_thue_khau_tru"] == sum(r[2] for r in rows)
print("lời giải thứ hai:", "khớp từng dòng với đáp án" if same else "KHÁC đáp án")

good = batch.table(batch.grade(root, 1), harmless) and same
names = {"Dockerfile", "files/bang_ke_mua_vao.xlsx", "files/nha_cung_cap.csv", "files/quy_dinh_kiem_tra.pdf"} | {f"files/hoa_don/{n}" for n in make.xml_files()}
good &= batch.leaks(names, [str(answer["tong_thue_khau_tru"])])
if "--full" in sys.argv:
    good &= batch.full()
shutil.rmtree(root.parent)
print("KẾT QUẢ:", "đạt cả" if good else "CÓ LỖI")
sys.exit(not good)
