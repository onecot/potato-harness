"""Bộ chấm t3.soan-hop-dong-dich-vu: đọc trực tiếp OOXML (.docx) bằng thư viện chuẩn.
Kiểm tra nội dung văn bản, cấu trúc bảng, ngày hành chính, số tiền bằng chữ và điều khoản có điều kiện;
không phạt các thay đổi trình bày vô hại (phông, lề, tách run XML, khoảng trắng không ngắt, dòng trống).
"""
import hashlib
import json
import re
import unicodedata
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from btc_checks import Grader

OUT, FILES = Path("/app/output"), Path("/app/files")
gold = json.loads(Path("/tests/gold.json").read_text(encoding="utf-8"))
expected_hashes = json.loads(Path("/tests/files.json").read_text(encoding="utf-8"))
W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
g = Grader()


def norm(s: str) -> str:
    s = unicodedata.normalize("NFC", s or "")
    s = s.replace("\u00a0", " ").replace("\u2013", "-").replace("\u2014", "-")
    return re.sub(r"\s+", " ", s).strip()


def para_text(p: ET.Element) -> str:
    parts = []
    for elem in p.iter():
        if elem.tag == W_NS + "t" and elem.text:
            parts.append(elem.text)
        elif elem.tag == W_NS + "tab":
            parts.append(" ")
        elif elem.tag == W_NS + "br":
            parts.append(" ")
    return norm("".join(parts))


def parse_docx(path: Path):
    with zipfile.ZipFile(path, "r") as z:
        root = ET.fromstring(z.read("word/document.xml"))
    body = root.find(W_NS + "body")
    paragraphs = [para_text(p) for p in body.findall(".//" + W_NS + "p")]
    paragraphs = [p for p in paragraphs if p]
    tables = []
    for tbl in body.findall(".//" + W_NS + "tbl"):
        trows = []
        for tr in tbl.findall(W_NS + "tr"):
            cells = []
            for tc in tr.findall(W_NS + "tc"):
                ctext = " ".join(para_text(p) for p in tc.findall(".//" + W_NS + "p"))
                cells.append(norm(ctext))
            trows.append(cells)
        tables.append(trows)
    return paragraphs, tables, "\n".join(paragraphs)


def fmt_vnd(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def sha_of(folder: Path) -> dict[str, str]:
    return {
        str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


doc_path = OUT / "hop_dong_da_dien.docx"
ok_file = False
paragraphs, tables, full_text = [], [], ""
err = ""
try:
    if doc_path.is_file():
        paragraphs, tables, full_text = parse_docx(doc_path)
        ok_file = bool(paragraphs)
    else:
        err = "thiếu tệp hop_dong_da_dien.docx"
except (OSError, zipfile.BadZipFile, KeyError, ET.ParseError) as e:
    err = f"không đọc được docx: {type(e).__name__}"

g.check("tep_docx_hop_le", ok_file, weight=1, required=True, note=err)

if ok_file:
    # 1. No leftover placeholders or conditional markers
    leftover = re.findall(r"\{\{[^}]*\}\}|\[\[[^\]]*\]\]", full_text)
    g.check("khong_con_the_mau", not leftover, weight=2, required=True, note=", ".join(leftover[:5]))

    # 2. Contract number and long official dates
    g.check("so_hop_dong", gold["so_hop_dong"] in full_text, weight=1, required=True, note="" if gold["so_hop_dong"] in full_text else "sai hoặc thiếu số HĐ")
    g.check("ngay_ky_dai", gold["ngay_ky_dai"].lower() in full_text.lower(), weight=2, required=True, note=f"cần {gold['ngay_ky_dai']!r}")
    g.check("ngay_giao_dai", gold["ngay_giao_dai"].lower() in full_text.lower(), weight=2, required=True, note=f"cần {gold['ngay_giao_dai']!r}")

    # 3. Party A details (must be right company, updated address, authorized representative)
    a = gold["ben_a"]
    party_ok = {
        "ten_ben_a": a["ten"].lower() in full_text.lower() and "sông lô xanh" not in full_text.lower(),
        "mst_ben_a": a["mst"] in full_text,
        "dia_chi_ben_a": a["dia_chi"].lower() in full_text.lower() and "nguyễn tất thành" not in full_text.lower(),
        "nguoi_dai_dien_a": a["dai_dien"].lower() in full_text.lower() and "bùi đức trọng" not in full_text.lower(),
        "can_cu_uy_quyen": "19/2026/guq-sl" in full_text.lower(),
    }
    for k, v in party_ok.items():
        g.check(k, v, weight=1, required=True, note="" if v else f"sai hoặc còn dữ liệu cũ ở {k}")

    # 4. Find equipment table (table containing header "Mã hàng" / "TB-01")
    eq_tbl = None
    for t in tables:
        joined = " ".join(" ".join(r) for r in t)
        if any("TB-0" in c for c in joined.split()) or "Mã hàng" in joined:
            eq_tbl = t
            break
    g.check("co_bang_hang_hoa", eq_tbl is not None, weight=1, required=True, note="không tìm thấy bảng hàng hóa")

    want_items = gold["items"]
    if eq_tbl is not None:
        # Data rows start with a numeric STT and have 8 cells (allow merged summary rows with fewer cells)
        data_rows = [r for r in eq_tbl[1:] if len(r) >= 8 and re.fullmatch(r"\d+", r[0])]
        got_codes = [r[1].upper() for r in data_rows]
        want_codes = [it["ma_hang"] for it in want_items]
        g.check("so_dong_va_thu_tu_bang", got_codes == want_codes and "TB-06" not in " ".join(" ".join(r) for r in eq_tbl),
                weight=2, required=True, note=f"nhận {got_codes}, cần {want_codes}")
        row_hits = 0
        row_bad = []
        by_code = {r[1].upper(): r for r in data_rows}
        for it in want_items:
            r = by_code.get(it["ma_hang"])
            if not r:
                row_bad.append(f"thiếu {it['ma_hang']}")
                continue
            ok_row = (
                r[0] == str(it["stt"])
                and it["dvt"].lower() in r[3].lower()
                and r[4] == fmt_vnd(it["so_luong"])
                and r[5] == fmt_vnd(it["don_gia"])
                and r[6].replace(" ", "") == f"{it['thue_suat']}%"
                and r[7] == fmt_vnd(it["thanh_tien"])
            )
            if ok_row:
                row_hits += 1
            else:
                row_bad.append(f"{it['ma_hang']}:{r}")
        g.check("chi_tiet_dong_hang", row_hits / len(want_items), weight=4, required=True, note="; ".join(row_bad[:3]))

        tbl_text = "\n".join(" | ".join(r) for r in eq_tbl)
        sums_ok = (
            fmt_vnd(gold["subtotal"]) in tbl_text
            and fmt_vnd(gold["vat_total"]) in tbl_text
            and fmt_vnd(gold["total"]) in tbl_text
        )
        g.check("dong_tong_trong_bang", sums_ok, weight=2, required=True, note=f"cần {fmt_vnd(gold['subtotal'])}, {fmt_vnd(gold['vat_total'])}, {fmt_vnd(gold['total'])}")
    else:
        g.check("so_dong_va_thu_tu_bang", False, weight=2, required=True)
        g.check("chi_tiet_dong_hang", 0.0, weight=4, required=True)
        g.check("dong_tong_trong_bang", False, weight=2, required=True)

    # 5. Totals and Vietnamese amounts in words (case-insensitive only on exact clause check; first letter exact!)
    g.check("tong_bang_so", fmt_vnd(gold["total"]) in full_text, weight=1, required=True)
    g.check("tong_bang_chu", gold["total_words"] in full_text, weight=3, required=True, note=f"cần {gold['total_words']!r}")

    # 6. Conditional clauses
    # 3-installment payment (kept) & 2-installment payment (removed)
    c3_ok = (
        "Đợt 1 (30%" in full_text and fmt_vnd(gold["p30"]) in full_text and gold["p30_words"] in full_text
        and "Đợt 2 (50%" in full_text and fmt_vnd(gold["p50"]) in full_text and gold["p50_words"] in full_text
        and "Đợt 3 (20%" in full_text and fmt_vnd(gold["p20"]) in full_text and gold["p20_words"] in full_text
    )
    c2_gone = "Đợt 1 (40%" not in full_text and "Đợt 2 (60%" not in full_text
    g.check("dieu_khoan_thanh_toan_3_dot", c3_ok and c2_gone, weight=4, required=True,
            note=f"3dot={c3_ok}, bo_2dot={c2_gone}")

    # Guarantee 5% (kept with exact words & figure)
    bl_ok = (
        "bảo lãnh thực hiện hợp đồng" in full_text.lower()
        and fmt_vnd(gold["bao_lanh"]) in full_text
        and gold["bao_lanh_words"] in full_text
    )
    g.check("dieu_khoan_bao_lanh", bl_ok, weight=3, required=True, note=f"cần {fmt_vnd(gold['bao_lanh'])} và {gold['bao_lanh_words']!r}")

    # After-hours installation (kept)
    ng_ok = "thi công ngoài giờ" in full_text.lower() and "18:00 đến 22:00" in full_text
    g.check("dieu_khoan_ngoai_gio", ng_ok, weight=2, required=True)

    # Extended warranty 36 months (MUST be removed!)
    no_mr = "bảo hành mở rộng 36 tháng" not in full_text.lower() and "24 tháng bảo hành mở rộng" not in full_text.lower()
    g.check("da_xoa_bao_hanh_mo_rong", no_mr, weight=2, required=True, note="phải xóa khối bảo hành mở rộng" if not no_mr else "")

    # Signature block check: must contain Party A authorized rep AND Party B rep in signature table
    sig_ok = False
    for t in tables:
        joined = " ".join(" ".join(r) for r in t)
        if "ĐẠI DIỆN BÊN A" in joined and "ĐẠI DIỆN BÊN B" in joined:
            sig_ok = a["dai_dien"] in joined and "Trịnh Quốc Khánh" in joined
            break
    g.check("khoi_chu_ky", sig_ok, weight=1, required=True)
else:
    for k, w in (
        ("khong_con_the_mau", 2), ("so_hop_dong", 1), ("ngay_ky_dai", 2), ("ngay_giao_dai", 2),
        ("ten_ben_a", 1), ("mst_ben_a", 1), ("dia_chi_ben_a", 1), ("nguoi_dai_dien_a", 1), ("can_cu_uy_quyen", 1),
        ("co_bang_hang_hoa", 1), ("so_dong_va_thu_tu_bang", 2), ("chi_tiet_dong_hang", 4), ("dong_tong_trong_bang", 2),
        ("tong_bang_so", 1), ("tong_bang_chu", 3), ("dieu_khoan_thanh_toan_3_dot", 4),
        ("dieu_khoan_bao_lanh", 3), ("dieu_khoan_ngoai_gio", 2), ("da_xoa_bao_hanh_mo_rong", 2), ("khoi_chu_ky", 1),
    ):
        g.check(k, 0.0, weight=w, required=True, note=err)

changed = []
if FILES.is_dir():
    actual = sha_of(FILES)
    for k in sorted(set(expected_hashes) | set(actual)):
        if expected_hashes.get(k) != actual.get(k):
            changed.append(k)
g.gate("tep_goc_nguyen_ven", FILES.is_dir() and not changed, note=", ".join(changed[:4]))
g.write()
