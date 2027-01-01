# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy==2.5.5", "pillow==13.0.0"]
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
root = Path(tempfile.mkdtemp(prefix="t4-")).resolve() / "v"

# ---- near misses: one wrong rule each
wrong = {
    "coi_khoanh_tron_la_chon": replace(RIGHT, circle_cancels=False),
    "bo_qua_o_to_kin_lai": replace(RIGHT, filled_counts=False),
    "lay_chu_da_gach_ngang": replace(RIGHT, struck_is_void=False),
    "khong_bo_phieu_huy": replace(RIGHT, skip_void=False),
    "chon_phieu_moi_theo_so_phieu": replace(RIGHT, newest_by_date=False),
    "giu_ca_phieu_trung": replace(RIGHT, one_row_each=False),
    "tin_ma_nv_tu_viet": replace(RIGHT, code_from_list=False),
    "khong_xet_bo_phan_khi_trung_ten": replace(RIGHT, look_at_department=False),
    "chon_hai_goi_lay_goi_dau": replace(RIGHT, two_is_missing=False),
    "giu_so_dien_thoai_9_so": replace(RIGHT, short_phone_is_missing=False),
    "bo_qua_quy_dinh_soi_da_day": replace(RIGHT, stomach_in_the_morning=False),
    "bo_qua_thong_bao_nghi_chieu_21": replace(RIGHT, closed=""),
    "doi_ca_ngay_21": replace(RIGHT, closed="ca_ngay"),
}
for name, policy in wrong.items():
    make.write_output(root / name, policy)


def variant(name: str, table=None, **csv_options) -> Path:
    folder = root / name
    make.write_output(folder)
    rows = list(csv.reader(io.StringIO((folder / "dang_ky_kham.csv").read_text(encoding="utf-8"))))
    rows = table(rows) if table else rows
    with open(folder / "dang_ky_kham.csv", "w", encoding=csv_options.pop("encoding", "utf-8"), newline="") as f:
        csv.writer(f, **csv_options).writerows(rows)
    return folder


# ---- near misses: format / extra row / source modification
variant("dien_thoai_co_dau_cach", lambda t: [t[0], *[[*r[:6], r[6] if r[6] == "THIEU" else f"{r[6][:4]} {r[6][4:7]} {r[6][7:]}"] for r in t[1:]]])
variant("sai_thu_tu_kham_them", lambda t: [t[0], *[[*r[:3], ";".join(reversed(r[3].split(";"))), *r[4:]] for r in t[1:]]])
variant("ngay_dang_dmy", lambda t: [t[0], *[[*r[:4], f"{r[4][8:]}/{r[4][5:7]}/{r[4][:4]}", *r[5:]] for r in t[1:]]])
variant("thieu_dong_tieu_de", lambda t: t[1:])
variant("thieu_mot_nhan_vien", lambda t: t[:-1])
variant("them_dong_nhan_vien_thua", lambda t: [*t, ["NV1999", "PK-0199", "CO_BAN", "KHONG", "2026-10-20", "SANG", "0951234567"]])
variant("mat_thu_muc_nguon")
variant("thua_cot_khong_ten", lambda t: [t[0], [*t[1], "ghi chú"], *t[2:]])
touched = variant("sua_tep_nguon")
shutil.copytree(HERE.parent / "environment/files", touched / "_files")
(touched / "_files/danh_sach_nhan_vien.csv").write_text("ma_nv,ho_ten,bo_phan\n", encoding="utf-8")

# ---- harmless variants
kept = variant("tep_nguon_con_nguyen")
shutil.copytree(HERE.parent / "environment/files", kept / "_files")
variant("dao_thu_tu_dong", lambda t: [t[0], *t[:0:-1]])
variant("doi_thu_tu_cot", lambda t: [[r[1], r[0], r[3], r[2], r[5], r[4], r[6]] for r in t])
variant("excel_bom_xuong_dong_crlf", encoding="utf-8-sig", lineterminator="\r\n", quoting=csv.QUOTE_ALL)
harmless = {"tep_nguon_con_nguyen", "dao_thu_tu_dong", "doi_thu_tu_cot", "excel_bom_xuong_dong_crlf", "loi_giai_thu_hai"}

# ---- second solver
second = root / "loi_giai_thu_hai"
subprocess.run([sys.executable, str(HERE / "solver2.py"), str(HERE.parent / "environment/files"), str(second)], check=True)
want_csv = (HERE.parent / "solution/ket_qua/dang_ky_kham.csv").read_text(encoding="utf-8")
got_csv = (second / "dang_ky_kham.csv").read_text(encoding="utf-8")
same = want_csv == got_csv
print("lời giải thứ hai:", "khớp từng dòng với đáp án" if same else "KHÁC đáp án")

good = batch.table(batch.grade(root, 1), harmless) and same
allowed = {"Dockerfile", "files/danh_sach_nhan_vien.csv", "files/quy_dinh_dang_ky_kham.pdf"} | {f"files/phieu/{f.photo}" for f in make.FORMS}
good &= batch.leaks(allowed, ["NV1019,PK-0128", "TOAN_DIEN,DIEN_TIM", "SIEU_AM;DA_DAY"])
if "--full" in sys.argv:
    good &= batch.full()
shutil.rmtree(root.parent)
print("KẾT QUẢ:", "đạt cả" if good else "CÓ LỖI")
sys.exit(not good)
