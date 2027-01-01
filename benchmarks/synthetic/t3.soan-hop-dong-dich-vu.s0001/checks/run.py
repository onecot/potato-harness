# /// script
# requires-python = ">=3.12"
# dependencies = ["python-docx==1.2.0", "openpyxl==3.1.5"]
# ///
"""All proofs of this task. Run: uv run checks/run.py [--full]"""

import io
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import replace
from pathlib import Path

from docx import Document
from docx.shared import Cm, Pt, RGBColor

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import batch
import make

RIGHT = make.Policy()
root = Path(tempfile.mkdtemp(prefix="t3doc-")).resolve() / "v"


def emit(name: str, policy: make.Policy) -> Path:
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    make.build_docx(folder / "hop_dong_da_dien.docx", make.compute(policy))
    return folder


# ---- near misses: one realistic mistake each
wrong = {
    "bo_qua_dia_chi_moi": replace(RIGHT, use_new_address=False),
    "bo_qua_giay_uy_quyen": replace(RIGHT, use_auth_rep=False),
    "giu_mat_hang_huy": replace(RIGHT, skip_cancelled=False),
    "lay_bao_gia_cu_tb02": replace(RIGHT, latest_quote=False),
    "bo_qua_so_luong_email_tb04": replace(RIGHT, apply_email_qty=False),
    "bo_qua_thong_bao_vat_8": replace(RIGHT, apply_vat_notice=False),
    "chon_nham_cong_ty_song_lo_xanh": replace(RIGHT, pick_right_customer=False),
    "xoa_dieu_khoan_ngoai_gio": replace(RIGHT, use_after_hours=False),
    "giu_dieu_khoan_bao_hanh_mo_rong": replace(RIGHT, use_extended_warranty=True),
    "chon_thanh_toan_2_dot": replace(RIGHT, force_2_dot=True),
    "thieu_dieu_khoan_bao_lanh": replace(RIGHT, keep_bao_lanh=False),
    "con_sot_the_danh_dau": replace(RIGHT, strip_markers=False),
    "doc_linh_thay_vi_le": replace(RIGHT, use_linh=True),
    "doc_bon_thay_vi_tu": replace(RIGHT, use_bon=True),
    "doc_mot_thay_vi_most": replace(RIGHT, use_mot_plain=True),
    "thieu_chu_chan": replace(RIGHT, chan=False),
    "khong_them_so_0_ngay": replace(RIGHT, pad_day=False),
    "khong_them_so_0_thang_1": replace(RIGHT, pad_month_12=False),
    "khong_sap_xep_ma_hang": replace(RIGHT, sort_by_code=False),
}
for name, policy in wrong.items():
    emit(name, policy)

# Source tampered
emit("mat_thu_muc_nguon", RIGHT)
touched = emit("sua_tep_nguon", RIGHT)
shutil.copytree(HERE.parent / "environment/files", touched / "_files")
(touched / "_files/thu_trao_doi.txt").write_text("đã sửa", encoding="utf-8")

# Missing output
(root / "thieu_tep_docx").mkdir(parents=True, exist_ok=True)

# ---- harmless variants (layout changes must NOT lose points!)
# 1. Untouched _files
kept = emit("tep_nguon_con_nguyen", RIGHT)
shutil.copytree(HERE.parent / "environment/files", kept / "_files")

# 2. Different font, margins, colors, extra blank paragraphs
layout_var = emit("doi_phong_le_mau_dong_trong", RIGHT)
d = Document(layout_var / "hop_dong_da_dien.docx")
for s in d.sections:
    s.left_margin, s.right_margin = Cm(1.5), Cm(1.5)
    s.top_margin, s.bottom_margin = Cm(1.2), Cm(1.2)
for p in d.paragraphs:
    for r in p.runs:
        r.font.name = "Arial"
        r.font.size = Pt(10.5)
        r.font.color.rgb = RGBColor(0x11, 0x22, 0x44)
d.add_paragraph("")
d.add_paragraph("   ")
d.save(layout_var / "hop_dong_da_dien.docx")

# 3. Non-breaking spaces, en-dash, extra double spaces, split XML runs inside every paragraph
xml_var = emit("tach_run_xml_va_nbsp", RIGHT)
buf = io.BytesIO()
with zipfile.ZipFile(xml_var / "hop_dong_da_dien.docx", "r") as zin, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
    for item in zin.infolist():
        data = zin.read(item.filename)
        if item.filename == "word/document.xml":
            txt = data.decode("utf-8")
            # Insert harmless split run tag inside Vietnamese words and replace regular space inside a specific clause with NBSP
            txt = txt.replace("ngày 05 tháng 10 năm 2026", "ngày</w:t></w:r><w:r><w:t xml:space=\"preserve\">\u00a005\u00a0tháng  10 năm 2026")
            txt = txt.replace("Sáu trăm mười lăm", "Sáu</w:t></w:r><w:r><w:t xml:space=\"preserve\"> trăm mười lăm")
            data = txt.encode("utf-8")
        zout.writestr(item, data)
(xml_var / "hop_dong_da_dien.docx").write_bytes(buf.getvalue())

# 4. Re-saved through LibreOffice Writer (real office editor round-trip)
lo_dir = emit("luu_lai_bang_libreoffice", RIGHT)
subprocess.run(
    [
        "docker", "run", "--rm", "--network", "none", "--platform", "linux/amd64",
        "-v", f"{lo_dir}:/w", "--entrypoint", "bash", make.ENV_BASE, "-c",
        "soffice --headless --convert-to docx --outdir /w/out /w/hop_dong_da_dien.docx && mv /w/out/hop_dong_da_dien.docx /w/hop_dong_da_dien.docx && rmdir /w/out",
    ],
    check=True, capture_output=True, text=True, timeout=180,
)

# ---- second solver (edits mau_hop_dong.docx template directly!)
second = root / "loi_giai_thu_hai"
subprocess.run([sys.executable, str(HERE / "solver2.py"), str(HERE.parent / "environment/files"), str(second)], check=True)
harmless = {"tep_nguon_con_nguyen", "doi_phong_le_mau_dong_trong", "tach_run_xml_va_nbsp", "luu_lai_bang_libreoffice", "loi_giai_thu_hai"}

results = batch.grade(root, 1)
good = batch.table(results, harmless)
print("lời giải thứ hai:", "đạt 1.0 trên bộ chấm" if results["loi_giai_thu_hai"]["reward"] == 1 else "LỖI")
allowed = {
    "Dockerfile",
    "files/mau_hop_dong.docx",
    "files/ho_so_khach_hang.csv",
    "files/bang_bao_gia.xlsx",
    "files/thu_trao_doi.txt",
    "files/quy_dinh_soan_hop_dong.pdf",
}
good &= batch.leaks(allowed, ["615.270.000", "184.581.000", "307.635.000", "30.763.500", "Sáu trăm mười lăm"])
if "--full" in sys.argv:
    good &= batch.full()
shutil.rmtree(root.parent)
print("KẾT QUẢ:", "đạt cả" if good else "CÓ LỖI")
sys.exit(not good)
