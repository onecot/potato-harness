# /// script
# requires-python = ">=3.12"
# dependencies = ["python-docx==1.2.0", "openpyxl==3.1.5"]
# ///
"""Generator of t3.soan-hop-dong-dich-vu.s0001. Run: uv run make.py (needs Docker for Chromium PDF)."""

import csv
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

HERE = Path(__file__).resolve().parent
NAME = "t3.soan-hop-dong-dich-vu.s0001"
ENV_BASE = "vnptaihackathon/track2-env-base@sha256:3737df3e0e3b27601753ce36c12c8a294d7f513aca2f153b4983cfc2410f2c41"
VERIFIER_BASE = "vnptaihackathon/track2-verifier-base@sha256:3e849538653f22ad62a3fa8a6d5ad44bafc24c1e001d19df48825a36159c2148"

# ---------------------------------------------------------------- invented data
CONTRACT_NO = "14/2026/HĐCC-LG-SL"
PLACE = "Đà Nẵng"
SIGN_DATE = date(2026, 10, 5)
DELIVERY_DATE = date(2027, 1, 9)
THRESHOLD = 500_000_000

SELLER = {
    "ten": "Công ty TNHH Thiết bị Lạnh và Thông gió Lam Giang",
    "mst": "0409981234",  # invalid check digit -> invented
    "dia_chi": "Số 18 đường Tố Hữu, phường Hòa Xuân, quận Cẩm Lệ, thành phố Đà Nẵng",
    "dai_dien": "Ông Trịnh Quốc Khánh",
    "chuc_vu": "Giám đốc",
}

CUSTOMERS = [
    {
        "ma_kh": "KH-01",
        "ten": "Công ty TNHH Thực phẩm Đông lạnh Hải Âu",
        "mst": "0109912345",
        "dia_chi": "Số 25 đường Giải Phóng, quận Hai Bà Trưng, thành phố Hà Nội",
        "dai_dien": "Ông Đặng Văn Lâm",
        "chuc_vu": "Giám đốc",
        "email": "lam.dv@haiaufood.example",
    },
    {
        "ma_kh": "KH-02",
        "ten": "Công ty Cổ phần Chế biến Nông sản Sông Lô",
        "mst": "2508876543",  # invalid check digit -> invented
        "dia_chi": "Số 42 đường Nguyễn Tất Thành, thành phố Việt Trì, tỉnh Phú Thọ",
        "dai_dien": "Ông Bùi Đức Trọng",
        "chuc_vu": "Giám đốc",
        "email": "muahang@nongsansonglo.example",
    },
    {
        "ma_kh": "KH-03",
        "ten": "Công ty TNHH Nông sản Sông Lô Xanh",
        "mst": "2508876549",  # invalid check digit -> invented
        "dia_chi": "Số 88 đường Quang Trung, thị xã Phú Thọ, tỉnh Phú Thọ",
        "dai_dien": "Bà Mai Thị Lan",
        "chuc_vu": "Giám đốc",
        "email": "lienhe@songloxanh.example",
    },
    {
        "ma_kh": "KH-04",
        "ten": "Công ty Cổ phần Thủy sản Bến Tre Mới",
        "mst": "1309923456",
        "dia_chi": "Lô C4 Khu công nghiệp Giao Long, tỉnh Bến Tre",
        "dai_dien": "Ông Nguyễn Hoàng Nam",
        "chuc_vu": "Phó Giám đốc",
        "email": "nam.nh@btmoi.example",
    },
]

NEW_ADDRESS = "Số 105 đường Hùng Vương, phường Gia Cẩm, thành phố Việt Trì, tỉnh Phú Thọ"
AUTH_REP = "Bà Ngô Thị Thanh Hằng"
AUTH_TITLE = "Phó Giám đốc"
AUTH_DOC = "Giấy ủy quyền số 19/2026/GUQ-SL ngày 02/10/2026"

# Quote rows (mixed order, 1 superseded duplicate, 1 cancelled, 1 qty revised by email, 3 VAT rates lowered by notice)
QUOTES = [
    ("TB-04", "Ống đồng bảo ôn phi 22", "Mét", 120, 185_000, 10, "2026-09-25", "HIEU_LUC"),
    ("TB-02", "Dàn lạnh trần hai quạt DL-120", "Bộ", 4, 43_000_000, 10, "2026-09-20", "HIEU_LUC"),
    ("TB-01", "Cụm máy nén lạnh công nghiệp LG-400", "Bộ", 2, 145_000_000, 10, "2026-09-22", "HIEU_LUC"),
    ("TB-06", "Cảm biến độ ẩm phòng lạnh CB-09", "Cái", 6, 3_500_000, 10, "2026-09-24", "HUY"),
    ("TB-03", "Tủ điều khiển nhiệt độ PLC-K2", "Cái", 3, 18_500_000, 10, "2026-09-26", "HIEU_LUC"),
    ("TB-02", "Dàn lạnh trần hai quạt DL-120", "Bộ", 4, 41_500_000, 10, "2026-09-28", "HIEU_LUC"),
    ("TB-05", "Nhân công lắp đặt và chạy thử trọn gói", "Gói", 1, 22_000_000, 10, "2026-09-27", "HIEU_LUC"),
]
EMAIL_QTY_UPDATES = {"TB-04": 150}
VAT_NOTICE_8 = {"TB-03", "TB-04", "TB-05"}
AFTER_HOURS = True
EXTENDED_WARRANTY = False


# ---------------------------------------------------------------- formatting rules
def fmt_vnd(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def fmt_long_date(d: date, pad_day: bool = True, pad_month_12: bool = True) -> str:
    day = f"{d.day:02d}" if (pad_day and d.day < 10) else str(d.day)
    month = f"{d.month:02d}" if (pad_month_12 and d.month in (1, 2)) else str(d.month)
    return f"ngày {day} tháng {month} năm {d.year}"


def _vi_triple(n: int, show_zero_hundred: bool, use_linh: bool = False, use_bon: bool = False, use_mot_plain: bool = False) -> str:
    digits = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]
    h, r = divmod(n, 100)
    t, u = divmod(r, 10)
    parts = []
    if h > 0 or show_zero_hundred:
        parts.append(f"{digits[h]} trăm")
    if t == 0:
        if u > 0:
            if h > 0 or show_zero_hundred:
                parts.append("linh" if use_linh else "lẻ")
            parts.append(digits[u])
    elif t == 1:
        parts.append("mười")
        if u == 5:
            parts.append("lăm")
        elif u > 0:
            parts.append(digits[u])
    else:
        parts.append(f"{digits[t]} mươi")
        if u == 1:
            parts.append("một" if use_mot_plain else "mốt")
        elif u == 4:
            parts.append("bốn" if use_bon else "tư")
        elif u == 5:
            parts.append("lăm")
        elif u > 0:
            parts.append(digits[u])
    return " ".join(parts)


def vi_money(n: int, use_linh: bool = False, use_bon: bool = False, use_mot_plain: bool = False, chan: bool = True) -> str:
    if n == 0:
        return "Không đồng."
    units = ["", "nghìn", "triệu", "tỷ"]
    groups = []
    cur = n
    while cur > 0:
        groups.append(cur % 1000)
        cur //= 1000
    top = len(groups) - 1
    parts = []
    for i in range(top, -1, -1):
        g = groups[i]
        if g == 0:
            continue
        txt = _vi_triple(g, i < top, use_linh=use_linh, use_bon=use_bon, use_mot_plain=use_mot_plain)
        parts.append(f"{txt} {units[i]}" if units[i] else txt)
    tail = " đồng chẵn." if chan else " đồng."
    out = " ".join(parts) + tail
    return out[0].upper() + out[1:]


@dataclass(frozen=True)
class Policy:
    use_new_address: bool = True
    use_auth_rep: bool = True
    skip_cancelled: bool = True
    latest_quote: bool = True
    apply_email_qty: bool = True
    apply_vat_notice: bool = True
    sort_by_code: bool = True
    pick_right_customer: bool = True
    use_after_hours: bool = True
    use_extended_warranty: bool = False
    use_linh: bool = False
    use_bon: bool = False
    use_mot_plain: bool = False
    chan: bool = True
    pad_day: bool = True
    pad_month_12: bool = True
    force_2_dot: bool = False
    keep_bao_lanh: bool = True
    strip_markers: bool = True


def compute(policy: Policy = Policy()) -> dict:
    cust_name = "Công ty Cổ phần Chế biến Nông sản Sông Lô" if policy.pick_right_customer else "Công ty TNHH Nông sản Sông Lô Xanh"
    cust = next(c for c in CUSTOMERS if c["ten"] == cust_name)
    dia_chi_a = NEW_ADDRESS if (policy.use_new_address and policy.pick_right_customer) else cust["dia_chi"]
    if policy.use_auth_rep and policy.pick_right_customer:
        dai_dien_a, chuc_vu_a = AUTH_REP, AUTH_TITLE
        can_cu_a = AUTH_DOC
    else:
        dai_dien_a, chuc_vu_a = cust["dai_dien"], cust["chuc_vu"]
        can_cu_a = "Điều lệ Công ty"

    chosen: dict[str, tuple] = {}
    for row in QUOTES:
        code, ten, dvt, qty, price, vat_rate, ngay, st = row
        if st == "HUY" and policy.skip_cancelled:
            continue
        if code not in chosen:
            chosen[code] = row
        else:
            newer = ngay > chosen[code][6]
            if (newer and policy.latest_quote) or (not newer and not policy.latest_quote):
                chosen[code] = row

    rows = []
    for code, ten, dvt, qty, price, vat_rate, ngay, st in chosen.values():
        if policy.apply_email_qty and code in EMAIL_QTY_UPDATES:
            qty = EMAIL_QTY_UPDATES[code]
        if policy.apply_vat_notice and code in VAT_NOTICE_8:
            vat_rate = 8
        thanh_tien = qty * price
        tien_vat = (thanh_tien * vat_rate + 50) // 100
        rows.append({
            "ma_hang": code,
            "ten_hang": ten,
            "dvt": dvt,
            "so_luong": qty,
            "don_gia": price,
            "thue_suat": vat_rate,
            "thanh_tien": thanh_tien,
            "tien_vat": tien_vat,
        })
    if policy.sort_by_code:
        rows.sort(key=lambda r: r["ma_hang"])
    for idx, r in enumerate(rows, 1):
        r["stt"] = idx

    subtotal = sum(r["thanh_tien"] for r in rows)
    vat_total = sum(r["tien_vat"] for r in rows)
    total = subtotal + vat_total
    p30 = (total * 30 + 50) // 100
    p50 = (total * 50 + 50) // 100
    p20 = total - p30 - p50
    p40 = (total * 40 + 50) // 100
    p60 = total - p40
    bao_lanh = (total * 5 + 50) // 100

    wm = lambda n: vi_money(n, use_linh=policy.use_linh, use_bon=policy.use_bon, use_mot_plain=policy.use_mot_plain, chan=policy.chan)
    use_3_dot = (total >= THRESHOLD) and not policy.force_2_dot
    include_bao_lanh = (total >= THRESHOLD) and policy.keep_bao_lanh

    return {
        "so_hop_dong": CONTRACT_NO,
        "ngay_ky_dai": fmt_long_date(SIGN_DATE, pad_day=policy.pad_day, pad_month_12=policy.pad_month_12),
        "ngay_giao_dai": fmt_long_date(DELIVERY_DATE, pad_day=policy.pad_day, pad_month_12=policy.pad_month_12),
        "ben_a": {
            "ten": cust["ten"],
            "mst": cust["mst"],
            "dia_chi": dia_chi_a,
            "dai_dien": dai_dien_a,
            "chuc_vu": chuc_vu_a,
            "can_cu": can_cu_a,
        },
        "items": rows,
        "subtotal": subtotal,
        "vat_total": vat_total,
        "total": total,
        "total_words": wm(total),
        "p30": p30, "p30_words": wm(p30),
        "p50": p50, "p50_words": wm(p50),
        "p20": p20, "p20_words": wm(p20),
        "p40": p40, "p40_words": wm(p40),
        "p60": p60, "p60_words": wm(p60),
        "bao_lanh": bao_lanh, "bao_lanh_words": wm(bao_lanh),
        "include_3_dot": use_3_dot,
        "include_2_dot": not use_3_dot,
        "include_bao_lanh": include_bao_lanh,
        "include_ngoai_gio": policy.use_after_hours,
        "include_bao_hanh_mr": policy.use_extended_warranty,
        "strip_markers": policy.strip_markers,
    }


# ---------------------------------------------------------------- docx helpers
def scrub_zip_metadata(path: Path, author: str = "Phòng Pháp chế") -> None:
    """Remove generator library signatures (python-docx / openpyxl) from OOXML zip metadata."""
    buf = io.BytesIO()
    with zipfile.ZipFile(path, "r") as zin, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "docProps/core.xml":
                text = data.decode("utf-8", errors="ignore")
                text = re.sub(r"python-docx|openpyxl", author, text, flags=re.IGNORECASE)
                text = re.sub(r"<dc:description>.*?</dc:description>", "<dc:description/>", text, flags=re.DOTALL)
                data = text.encode("utf-8")
            elif item.filename == "docProps/app.xml":
                text = data.decode("utf-8", errors="ignore")
                text = re.sub(r"<Application>.*?</Application>", "<Application>Microsoft Office Word</Application>" if path.suffix == ".docx" else "<Application>Microsoft Excel</Application>", text, flags=re.DOTALL)
                text = re.sub(r"python-docx|openpyxl", author, text, flags=re.IGNORECASE)
                data = text.encode("utf-8")
            # Fixed timestamp for reproducibility
            info = zipfile.ZipInfo(item.filename, date_time=(2026, 10, 5, 9, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            zout.writestr(info, data)
    path.write_bytes(buf.getvalue())


def set_cell_shading(cell, fill_hex: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    tcPr.append(shd)


def set_table_borders(table, color: str = "444444", sz: str = "4") -> None:
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:left w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:bottom w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:right w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:insideH w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:insideV w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'</w:tblBorders>'
    )
    tblPr.append(borders)


def add_p(doc: Document, text: str, bold: bool = False, italic: bool = False, size: float = 11.5,
          align=WD_ALIGN_PARAGRAPH.JUSTIFY, space_before: float = 0, space_after: float = 4, color=None):
    p = doc.add_paragraph()
    p.alignment = align
    p.paragraph_format.space_before = Pt(space_before)
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = 1.18
    r = p.add_run(text)
    r.font.name = "Liberation Serif"
    r.font.size = Pt(size)
    r.bold = bold
    r.italic = italic
    if color:
        r.font.color.rgb = RGBColor(*color)
    return p


def set_cell_text(cell, text: str, bold: bool = False, size: float = 10.0, align=WD_ALIGN_PARAGRAPH.LEFT) -> None:
    cell.text = ""
    p = cell.paragraphs[0]
    p.alignment = align
    p.paragraph_format.space_before = Pt(1.5)
    p.paragraph_format.space_after = Pt(1.5)
    r = p.add_run(text)
    r.font.name = "Liberation Serif"
    r.font.size = Pt(size)
    r.bold = bold


def build_docx(path: Path, data: dict | None = None) -> None:
    """When data is None, write the template with placeholders and conditional markers.
    When data is provided, write the completed contract."""
    doc = Document()
    for s in doc.sections:
        s.page_width = Cm(21.0)
        s.page_height = Cm(29.7)
        s.top_margin = Cm(2.0)
        s.bottom_margin = Cm(2.0)
        s.left_margin = Cm(2.4)
        s.right_margin = Cm(1.8)

    style = doc.styles["Normal"]
    style.font.name = "Liberation Serif"
    style.font.size = Pt(11.5)
    rPr = style.element.get_or_add_rPr()
    rFonts = OxmlElement("w:rFonts")
    for attr in ("ascii", "hAnsi", "cs", "eastAsia"):
        rFonts.set(qn(f"w:{attr}"), "Liberation Serif")
    rPr.append(rFonts)

    is_tpl = data is None
    v = (lambda k, fallback="": f"{{{{{k}}}}}" if is_tpl else fallback)

    # Header motto
    add_p(doc, "CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM", bold=True, size=12, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=1)
    add_p(doc, "Độc lập - Tự do - Hạnh phúc", bold=True, size=11.5, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=2)
    add_p(doc, "──────────", size=10, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=8)

    add_p(doc, "HỢP ĐỒNG CUNG CẤP VÀ LẮP ĐẶT THIẾT BỊ", bold=True, size=14.5, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=3)
    add_p(doc, f"Số: {v('SO_HOP_DONG', data['so_hop_dong'] if data else '')}", bold=True, size=11.5, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6)
    add_p(doc, f"{PLACE}, {v('NGAY_KY_DAI', data['ngay_ky_dai'] if data else '')}", italic=True, size=11.5, align=WD_ALIGN_PARAGRAPH.RIGHT, space_after=8)

    # Legal basis
    add_p(doc, "- Căn cứ Bộ luật Dân sự số 91/2015/QH13 và Luật Thương mại số 36/2005/QH11;", italic=True, size=10.8, space_after=2)
    add_p(doc, "- Căn cứ nhu cầu và khả năng của hai Bên.", italic=True, size=10.8, space_after=6)

    # Party A
    a = data["ben_a"] if data else {}
    add_p(doc, f"BÊN A (BÊN MUA): {v('TEN_BEN_A', a.get('ten', '').upper())}", bold=True, space_before=4, space_after=2)
    add_p(doc, f"Mã số thuế: {v('MST_BEN_A', a.get('mst', ''))}", space_after=2)
    add_p(doc, f"Địa chỉ: {v('DIA_CHI_BEN_A', a.get('dia_chi', ''))}", space_after=2)
    add_p(doc, f"Người đại diện: {v('NGUOI_DAI_DIEN_A', a.get('dai_dien', ''))}    —    Chức vụ: {v('CHUC_VU_A', a.get('chuc_vu', ''))}", space_after=2)
    add_p(doc, f"Căn cứ ký kết: {v('CAN_CU_KY_A', a.get('can_cu', ''))}", space_after=5)

    # Party B
    add_p(doc, f"BÊN B (BÊN BÁN): {SELLER['ten'].upper()}", bold=True, space_before=2, space_after=2)
    add_p(doc, f"Mã số thuế: {SELLER['mst']}", space_after=2)
    add_p(doc, f"Địa chỉ: {SELLER['dia_chi']}", space_after=2)
    add_p(doc, f"Người đại diện: {SELLER['dai_dien']}    —    Chức vụ: {SELLER['chuc_vu']}", space_after=6)

    add_p(doc, "Hai Bên thống nhất ký kết hợp đồng cung cấp và lắp đặt thiết bị với các điều khoản sau:", space_after=5)

    # Article 1: Scope & table
    add_p(doc, "ĐIỀU 1. NỘI DUNG VÀ GIÁ TRỊ HỢP ĐỒNG", bold=True, space_before=5, space_after=3)
    add_p(doc, "1.1. Danh mục thiết bị, vật tư và dịch vụ lắp đặt do Bên B cung cấp:", space_after=3)

    headers = ["STT", "Mã hàng", "Tên hàng hóa, dịch vụ", "ĐVT", "SL", "Đơn giá (đ)", "VAT", "Thành tiền chưa VAT (đ)"]
    col_widths = [Cm(1.0), Cm(1.6), Cm(4.8), Cm(1.2), Cm(1.1), Cm(2.4), Cm(1.1), Cm(3.2)]
    tbl = doc.add_table(rows=1, cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_borders(tbl)
    for i, h in enumerate(headers):
        c = tbl.rows[0].cells[i]
        c.width = col_widths[i]
        set_cell_shading(c, "EAEAEA")
        set_cell_text(c, h, bold=True, size=9.5, align=WD_ALIGN_PARAGRAPH.CENTER)

    if is_tpl:
        row = tbl.add_row().cells
        tpl_vals = ["{{STT}}", "{{MA_HANG}}", "{{TEN_HANG}}", "{{DVT}}", "{{SO_LUONG}}", "{{DON_GIA}}", "{{THUE_SUAT}}", "{{THANH_TIEN}}"]
        for i, val in enumerate(tpl_vals):
            row[i].width = col_widths[i]
            set_cell_text(row[i], val, size=9.5, align=WD_ALIGN_PARAGRAPH.CENTER if i in (0, 1, 3, 4, 6) else WD_ALIGN_PARAGRAPH.LEFT)
    else:
        for r in data["items"]:
            cells = tbl.add_row().cells
            vals = [
                str(r["stt"]),
                r["ma_hang"],
                r["ten_hang"],
                r["dvt"],
                fmt_vnd(r["so_luong"]),
                fmt_vnd(r["don_gia"]),
                f"{r['thue_suat']}%",
                fmt_vnd(r["thanh_tien"]),
            ]
            for i, val in enumerate(vals):
                cells[i].width = col_widths[i]
                al = WD_ALIGN_PARAGRAPH.RIGHT if i in (4, 5, 7) else (WD_ALIGN_PARAGRAPH.CENTER if i in (0, 1, 3, 6) else WD_ALIGN_PARAGRAPH.LEFT)
                set_cell_text(cells[i], val, size=9.5, align=al)

    summary_rows = [
        ("Cộng tiền hàng (chưa gồm thuế GTGT)", v("TONG_CHUA_VAT", fmt_vnd(data["subtotal"]) if data else ""), False),
        ("Thuế giá trị gia tăng (GTGT)", v("TONG_VAT", fmt_vnd(data["vat_total"]) if data else ""), False),
        ("Tổng giá trị hợp đồng (đã gồm thuế GTGT)", v("TONG_DA_VAT", fmt_vnd(data["total"]) if data else ""), True),
    ]
    for label, amt, is_bold in summary_rows:
        rc = tbl.add_row().cells
        merged = rc[0].merge(rc[6])
        set_cell_text(merged, label, bold=is_bold, size=9.8, align=WD_ALIGN_PARAGRAPH.RIGHT)
        set_cell_text(rc[7], amt, bold=is_bold, size=9.8, align=WD_ALIGN_PARAGRAPH.RIGHT)
        if is_bold:
            set_cell_shading(merged, "F5F5F5")
            set_cell_shading(rc[7], "F5F5F5")

    add_p(doc, f"1.2. Tổng giá trị hợp đồng bằng số: {v('TONG_DA_VAT', fmt_vnd(data['total']) if data else '')} đồng.", space_before=5, space_after=2)
    add_p(doc, f"Bằng chữ: {v('TONG_TIEN_CHU', data['total_words'] if data else '')}", bold=False, italic=True, space_after=5)

    # Article 2: Delivery
    add_p(doc, "ĐIỀU 2. TIẾN ĐỘ VÀ ĐỊA ĐIỂM GIAO HÀNG, LẮP ĐẶT", bold=True, space_before=5, space_after=3)
    add_p(doc, f"2.1. Bên B hoàn thành giao hàng, lắp đặt và bàn giao chạy thử chậm nhất vào {v('NGAY_GIAO_DAI', data['ngay_giao_dai'] if data else '')}.", space_after=2)
    add_p(doc, f"2.2. Địa điểm bàn giao: tại trụ sở của Bên A ({v('DIA_CHI_BEN_A', a.get('dia_chi', ''))}).", space_after=4)

    # Article 3: Payment (mutually exclusive conditional clauses)
    add_p(doc, "ĐIỀU 3. PHƯƠNG THỨC VÀ TIẾN ĐỘ THANH TOÁN", bold=True, space_before=5, space_after=3)
    add_p(doc, "3.1. Thanh toán bằng chuyển khoản Việt Nam đồng (VND) theo tiến độ sau:", space_after=2)

    if is_tpl:
        add_p(doc, "[[THANH_TOAN_3_DOT_BAT_DAU]]", size=9.5, color=(120, 120, 120), space_after=1)
        add_p(doc, "- Đợt 1 (30% tổng giá trị hợp đồng): tạm ứng ngay sau khi ký hợp đồng, số tiền {{DOT1_SO}} đồng. Bằng chữ: {{DOT1_CHU}}", space_after=2)
        add_p(doc, "- Đợt 2 (50% tổng giá trị hợp đồng): thanh toán khi thiết bị tập kết đủ tại công trình, số tiền {{DOT2_SO}} đồng. Bằng chữ: {{DOT2_CHU}}", space_after=2)
        add_p(doc, "- Đợt 3 (20% tổng giá trị hợp đồng): thanh toán trong 10 ngày sau khi nghiệm thu bàn giao, số tiền {{DOT3_SO}} đồng. Bằng chữ: {{DOT3_CHU}}", space_after=1)
        add_p(doc, "[[THANH_TOAN_3_DOT_KET_THUC]]", size=9.5, color=(120, 120, 120), space_after=3)

        add_p(doc, "[[THANH_TOAN_2_DOT_BAT_DAU]]", size=9.5, color=(120, 120, 120), space_after=1)
        add_p(doc, "- Đợt 1 (40% tổng giá trị hợp đồng): tạm ứng khi ký hợp đồng, số tiền {{DOT1_40_SO}} đồng. Bằng chữ: {{DOT1_40_CHU}}", space_after=2)
        add_p(doc, "- Đợt 2 (60% tổng giá trị hợp đồng): thanh toán sau khi nghiệm thu bàn giao, số tiền {{DOT2_60_SO}} đồng. Bằng chữ: {{DOT2_60_CHU}}", space_after=1)
        add_p(doc, "[[THANH_TOAN_2_DOT_KET_THUC]]", size=9.5, color=(120, 120, 120), space_after=3)
    else:
        if not data["strip_markers"]:
            add_p(doc, "[[THANH_TOAN_3_DOT_BAT_DAU]]", size=9.5, color=(120, 120, 120), space_after=1)
        if data["include_3_dot"]:
            add_p(doc, f"- Đợt 1 (30% tổng giá trị hợp đồng): tạm ứng ngay sau khi ký hợp đồng, số tiền {fmt_vnd(data['p30'])} đồng. Bằng chữ: {data['p30_words']}", space_after=2)
            add_p(doc, f"- Đợt 2 (50% tổng giá trị hợp đồng): thanh toán khi thiết bị tập kết đủ tại công trình, số tiền {fmt_vnd(data['p50'])} đồng. Bằng chữ: {data['p50_words']}", space_after=2)
            add_p(doc, f"- Đợt 3 (20% tổng giá trị hợp đồng): thanh toán trong 10 ngày sau khi nghiệm thu bàn giao, số tiền {fmt_vnd(data['p20'])} đồng. Bằng chữ: {data['p20_words']}", space_after=3)
        if not data["strip_markers"]:
            add_p(doc, "[[THANH_TOAN_3_DOT_KET_THUC]]", size=9.5, color=(120, 120, 120), space_after=3)
        if data["include_2_dot"]:
            add_p(doc, f"- Đợt 1 (40% tổng giá trị hợp đồng): tạm ứng khi ký hợp đồng, số tiền {fmt_vnd(data['p40'])} đồng. Bằng chữ: {data['p40_words']}", space_after=2)
            add_p(doc, f"- Đợt 2 (60% tổng giá trị hợp đồng): thanh toán sau khi nghiệm thu bàn giao, số tiền {fmt_vnd(data['p60'])} đồng. Bằng chữ: {data['p60_words']}", space_after=3)

    # Article 4: Conditional clauses
    add_p(doc, "ĐIỀU 4. ĐIỀU KHOẢN BẢO LÃNH, THI CÔNG VÀ BẢO HÀNH", bold=True, space_before=5, space_after=3)
    add_p(doc, "4.1. Bảo hành tiêu chuẩn: Bên B bảo hành miễn phí toàn bộ thiết bị trong thời hạn 12 tháng kể từ ngày nghiệm thu bàn giao.", space_after=3)

    if is_tpl:
        add_p(doc, "[[BAO_LANH_BAT_DAU]]", size=9.5, color=(120, 120, 120), space_after=1)
        add_p(doc, "4.2. Bảo lãnh thực hiện hợp đồng: Trong vòng 07 ngày làm việc kể từ ngày ký, Bên B nộp thư bảo lãnh ngân hàng bằng 5% tổng giá trị hợp đồng, tương ứng {{BAO_LANH_SO}} đồng. Bằng chữ: {{BAO_LANH_CHU}}", space_after=1)
        add_p(doc, "[[BAO_LANH_KET_THUC]]", size=9.5, color=(120, 120, 120), space_after=3)

        add_p(doc, "[[THI_CONG_NGOAI_GIO_BAT_DAU]]", size=9.5, color=(120, 120, 120), space_after=1)
        add_p(doc, "4.3. Điều kiện thi công ngoài giờ: Theo yêu cầu mặt bằng của Bên A, đội lắp đặt được phép thi công ngoài giờ hành chính từ 18:00 đến 22:00 các ngày trong tuần. Bên A bố trí nguồn điện và người trực mở cửa khu vực lắp đặt.", space_after=1)
        add_p(doc, "[[THI_CONG_NGOAI_GIO_KET_THUC]]", size=9.5, color=(120, 120, 120), space_after=3)

        add_p(doc, "[[BAO_HANH_MO_RONG_BAT_DAU]]", size=9.5, color=(120, 120, 120), space_after=1)
        add_p(doc, "4.4. Gói bảo hành mở rộng 36 tháng: Bên B cung cấp thêm 24 tháng bảo hành mở rộng sau thời hạn tiêu chuẩn với chi phí bảo trì định kỳ 06 tháng/lần theo phụ lục đính kèm.", space_after=1)
        add_p(doc, "[[BAO_HANH_MO_RONG_KET_THUC]]", size=9.5, color=(120, 120, 120), space_after=3)
    else:
        if data["include_bao_lanh"]:
            add_p(doc, f"4.2. Bảo lãnh thực hiện hợp đồng: Trong vòng 07 ngày làm việc kể từ ngày ký, Bên B nộp thư bảo lãnh ngân hàng bằng 5% tổng giá trị hợp đồng, tương ứng {fmt_vnd(data['bao_lanh'])} đồng. Bằng chữ: {data['bao_lanh_words']}", space_after=3)
        if data["include_ngoai_gio"]:
            add_p(doc, "4.3. Điều kiện thi công ngoài giờ: Theo yêu cầu mặt bằng của Bên A, đội lắp đặt được phép thi công ngoài giờ hành chính từ 18:00 đến 22:00 các ngày trong tuần. Bên A bố trí nguồn điện và người trực mở cửa khu vực lắp đặt.", space_after=3)
        if data["include_bao_hanh_mr"]:
            add_p(doc, "4.4. Gói bảo hành mở rộng 36 tháng: Bên B cung cấp thêm 24 tháng bảo hành mở rộng sau thời hạn tiêu chuẩn với chi phí bảo trì định kỳ 06 tháng/lần theo phụ lục đính kèm.", space_after=3)

    # Article 5: General
    add_p(doc, "ĐIỀU 5. ĐIỀU KHOẢN CHUNG", bold=True, space_before=5, space_after=3)
    add_p(doc, "Hợp đồng được lập thành 04 bản có giá trị pháp lý như nhau, mỗi Bên giữ 02 bản và có hiệu lực kể từ ngày ký.", space_after=14)

    # Signature table (borderless)
    sig = doc.add_table(rows=1, cols=2)
    sig.alignment = WD_TABLE_ALIGNMENT.CENTER
    tblPr = sig._tbl.tblPr
    tblPr.append(parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="none"/><w:left w:val="none"/><w:bottom w:val="none"/>'
        '<w:right w:val="none"/><w:insideH w:val="none"/><w:insideV w:val="none"/>'
        '</w:tblBorders>'
    ))
    sc0, sc1 = sig.rows[0].cells
    sc0.width, sc1.width = Cm(8.4), Cm(8.4)
    p0 = sc0.paragraphs[0]
    p0.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r0 = p0.add_run(f"ĐẠI DIỆN BÊN A\n\n\n\n{v('NGUOI_DAI_DIEN_A', a.get('dai_dien', ''))}")
    r0.font.name = "Liberation Serif"
    r0.font.size = Pt(11.0)
    r0.bold = True

    p1 = sc1.paragraphs[0]
    p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r1 = p1.add_run(f"ĐẠI DIỆN BÊN B\n\n\n\n{SELLER['dai_dien']}")
    r1.font.name = "Liberation Serif"
    r1.font.size = Pt(11.0)
    r1.bold = True

    doc.core_properties.author = "Phòng Pháp chế"
    doc.core_properties.last_modified_by = "Phòng Pháp chế"
    doc.core_properties.title = "Hợp đồng cung cấp và lắp đặt thiết bị"
    doc.core_properties.comments = ""
    doc.core_properties.subject = ""

    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)
    scrub_zip_metadata(path)


# ---------------------------------------------------------------- other source files
def write_customers_csv(path: Path) -> None:
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=["ma_kh", "ten_cong_ty", "mst", "dia_chi", "nguoi_dai_dien", "chuc_vu", "email"], lineterminator="\n")
    w.writeheader()
    for c in CUSTOMERS:
        w.writerow({
            "ma_kh": c["ma_kh"],
            "ten_cong_ty": c["ten"],
            "mst": c["mst"],
            "dia_chi": c["dia_chi"],
            "nguoi_dai_dien": c["dai_dien"],
            "chuc_vu": c["chuc_vu"],
            "email": c["email"],
        })
    path.write_text(out.getvalue(), encoding="utf-8")


def write_quotes_xlsx(path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "BaoGia"
    headers = ["ma_hang", "ten_hang", "dvt", "so_luong", "don_gia", "thue_suat_vat", "ngay_bao_gia", "trang_thai"]
    ws.append(headers)
    head_fill = PatternFill("solid", fgColor="DCE6F1")
    for cell in ws[1]:
        cell.font = Font(name="Liberation Sans", bold=True, size=10)
        cell.fill = head_fill
        cell.alignment = Alignment(horizontal="center")
    for row in QUOTES:
        ws.append(list(row))
    for r in range(2, len(QUOTES) + 2):
        ws.cell(r, 4).number_format = "#,##0"
        ws.cell(r, 5).number_format = "#,##0"
        ws.cell(r, 6).number_format = "0"
    widths = [11, 40, 8, 11, 15, 14, 14, 12]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + i)].width = w
    wb.properties.creator = "Phòng Kinh doanh"
    wb.properties.lastModifiedBy = "Phòng Kinh doanh"
    wb.save(path)
    scrub_zip_metadata(path, author="Phòng Kinh doanh")


def email_thread_text() -> str:
    return f"""Chuỗi trao đổi xác nhận hợp đồng 14/2026/HĐCC-LG-SL
(Các thư sắp theo thứ tự thời gian từ cũ đến mới)

---
Từ: Phòng Kinh doanh <kinhdoanh@lamgiang.example>
Đến: muahang@nongsansonglo.example
Ngày: 29/09/2026 09:15
Chủ đề: Xác nhận báo giá cung cấp và lắp đặt thiết bị kho lạnh

Kính gửi Công ty Cổ phần Chế biến Nông sản Sông Lô,
Chúng tôi gửi kèm file bang_bao_gia.xlsx cho dự án kho lạnh Việt Trì. Lưu ý mã TB-02 đã được cập nhật đơn giá mới ngày 28/09/2026; mã TB-06 (cảm biến độ ẩm) tạm ngưng cung cấp nên đã ghi trạng thái HUY.
Mong Quý công ty phản hồi sớm các thông tin chốt hợp đồng.

---
Từ: Phòng Mua hàng - Sông Lô <muahang@nongsansonglo.example>
Đến: kinhdoanh@lamgiang.example
Ngày: 02/10/2026 16:40
Chủ đề: Re: Xác nhận báo giá cung cấp và lắp đặt thiết bị kho lạnh

Kính gửi Công ty TNHH Thiết bị Lạnh và Thông gió Lam Giang,
Bên chúng tôi xác nhận đặt hàng theo pháp nhân Công ty Cổ phần Chế biến Nông sản Sông Lô (không phải Công ty TNHH Nông sản Sông Lô Xanh) với các điều chỉnh sau:
1. Địa chỉ trụ sở mới (áp dụng từ ngày 01/10/2026): {NEW_ADDRESS}.
2. Người ký hợp đồng: Ông Bùi Đức Trọng đi công tác nước ngoài nên ủy quyền cho {AUTH_REP} ({AUTH_TITLE}) ký thay theo {AUTH_DOC}.
3. Số lượng mã TB-04 (Ống đồng bảo ôn phi 22) tăng từ 120 mét lên 150 mét. Các mặt hàng còn lại giữ nguyên số lượng như báo giá hiệu lực gần nhất.
4. Điều kiện thi công: Do nhà xưởng hoạt động ban ngày, đề nghị đưa điều khoản thi công ngoài giờ hành chính vào hợp đồng.
5. Bảo hành mở rộng 36 tháng: Chúng tôi không đăng ký gói bảo hành mở rộng, chỉ áp dụng bảo hành tiêu chuẩn 12 tháng.
6. Ngày ký hợp đồng thống nhất là 05/10/2026; hạn hoàn thành giao hàng và lắp đặt là 09/01/2027.
"""


def policy_html() -> str:
    return f"""<!doctype html><html lang="vi"><head><meta charset="utf-8"><title>Quy định soạn thảo hợp đồng</title><style>
@page{{size:A4;margin:18mm 20mm 18mm 22mm}} body{{font-family:"Liberation Serif",serif;font-size:11.2pt;line-height:1.38;margin:0}}
h1{{font-size:14pt;text-align:center;margin:8pt 0 3pt}} .sub{{text-align:center;margin:0 0 10pt;font-style:italic}}
p{{margin:0 0 6pt;text-align:justify}} .co{{font-weight:bold;margin:0}} .page{{break-before:page}} .sign{{margin-top:12pt;text-align:right}}
table{{border-collapse:collapse;width:100%;margin:4pt 0 8pt;font-size:10.4pt}} td,th{{border:0.7pt solid #555;padding:3pt 5pt;text-align:left;vertical-align:top}}
th{{background:#eee}}
</style></head><body>
<p class="co">{SELLER['ten'].upper()}</p><p>Số: 08/QĐ-PC</p>
<h1>QUY ĐỊNH SOẠN THẢO HỢP ĐỒNG TỪ BIỂU MẪU WORD</h1>
<p class="sub">Phòng Pháp chế — Ban hành ngày 15/09/2026</p>

<p><b>Điều 1. Thứ tự ưu tiên nguồn dữ liệu.</b> Thông tin điều chỉnh trong thư trao đổi và thông báo có ngày hiệu lực không muộn hơn ngày ký hợp đồng được ưu tiên hơn hồ sơ cũ (<code>ho_so_khach_hang.csv</code>, <code>bang_bao_gia.xlsx</code>). Với mặt hàng xuất hiện nhiều dòng trong bảng báo giá, bỏ qua dòng có trạng thái <b>HUY</b>; giữa các dòng còn hiệu lực cùng mã hàng, chỉ lấy dòng có <b>ngay_bao_gia</b> muộn nhất.</p>

<p><b>Điều 2. Bảng danh mục hàng hóa (số dòng biến đổi).</b> Thay thế dòng mẫu <code>{{{{STT}}}}</code> bằng đúng các dòng hàng còn hiệu lực, sắp xếp theo <b>ma_hang</b> tăng dần và đánh số <b>STT</b> từ 1 đến hết. Ghi đầy đủ mã hàng, tên hàng, ĐVT, số lượng, đơn giá, thuế suất VAT (dạng <code>10%</code> hoặc <code>8%</code>) và thành tiền chưa VAT (<code>so_luong × don_gia</code>). Định dạng số nguyên có dấu chấm ngăn cách hàng nghìn (ví dụ <code>145.000.000</code>). Cập nhật 3 dòng tổng cộng: cộng tiền hàng chưa VAT, tổng thuế GTGT và tổng giá trị hợp đồng đã gồm GTGT. Tiền thuế của từng dòng làm tròn đến đồng gần nhất (0,5 làm tròn lên).</p>

<p><b>Điều 3. Định dạng ngày tháng văn bản hành chính.</b> Ngày nhỏ hơn 10 và tháng 1, tháng 2 ghi thêm số 0 phía trước; các tháng 3 đến 12 ghi bình thường (tháng 10, 11, 12 có hai chữ số). Ví dụ: ngày 03/11/2025 ghi <b>ngày 03 tháng 11 năm 2025</b>; ngày 06/01/2026 ghi <b>ngày 06 tháng 01 năm 2026</b>; ngày 08/02/2026 ghi <b>ngày 08 tháng 02 năm 2026</b>.</p>

<p><b>Điều 4. Quy tắc đọc số tiền bằng chữ tiếng Việt.</b> Dùng thống nhất bộ từ chuẩn sau để tránh khác biệt vùng miền:</p>
<table><tr><th>Trường hợp</th><th>Cách đọc bắt buộc</th></tr>
<tr><td>Hàng trăm bằng 0 ở nhóm sau</td><td>Đọc <b>không trăm</b> (ví dụ 412.054.000 → … không trăm năm mươi tư nghìn)</td></tr>
<tr><td>Hàng chục bằng 0, hàng đơn vị &gt; 0</td><td>Đọc <b>lẻ</b> (không dùng "linh")</td></tr>
<tr><td>Hàng chục = 1, hàng đơn vị = 5</td><td>Đọc <b>mười lăm</b></td></tr>
<tr><td>Hàng chục ≥ 2, hàng đơn vị = 1 / 4 / 5</td><td>Lần lượt đọc <b>mốt</b> / <b>tư</b> / <b>lăm</b> (không dùng "một" / "bốn")</td></tr>
<tr><td>Nhóm 000 ở giữa</td><td>Bỏ qua cả nhóm đó; đơn vị lần lượt <b>tỷ</b>, <b>triệu</b>, <b>nghìn</b></td></tr>
<tr><td>Chữ hoa đầu và phần kết</td><td>Viết hoa chữ cái đầu tiên, kết thúc bằng <b>đồng chẵn.</b></td></tr></table>
<p><i>Ví dụ chuẩn:</i> <code>205.041.000</code> → <b>Hai trăm lẻ năm triệu không trăm bốn mươi mốt nghìn đồng chẵn.</b><br><code>184.315.000</code> → <b>Một trăm tám mươi tư triệu ba trăm mười lăm nghìn đồng chẵn.</b><br><code>409.725.000</code> → <b>Bốn trăm lẻ chín triệu bảy trăm hai mươi lăm nghìn đồng chẵn.</b></p>

<p class="page"><b>Điều 5. Điều khoản có điều kiện và các thẻ trong mẫu.</b> Các khối nằm giữa cặp thẻ <code>[[..._BAT_DAU]]</code> và <code>[[..._KET_THUC]]</code> được xử lý như sau:</p>
<table><tr><th>Khối điều khoản</th><th>Điều kiện đưa vào hợp đồng</th></tr>
<tr><td><code>THANH_TOAN_3_DOT</code></td><td>Tổng giá trị hợp đồng (đã gồm VAT) <b>≥ 500.000.000 đồng</b> (tạm ứng 30% - đợt 2 là 50% - đợt 3 là 20%)</td></tr>
<tr><td><code>THANH_TOAN_2_DOT</code></td><td>Tổng giá trị hợp đồng (đã gồm VAT) <b>&lt; 500.000.000 đồng</b> (40% - 60%)</td></tr>
<tr><td><code>BAO_LANH</code></td><td>Tổng giá trị hợp đồng (đã gồm VAT) <b>≥ 500.000.000 đồng</b> (mức bảo lãnh 5% tổng giá trị đã gồm VAT)</td></tr>
<tr><td><code>THI_CONG_NGOAI_GIO</code></td><td>Khách hàng xác nhận có nhu cầu thi công ngoài giờ hành chính</td></tr>
<tr><td><code>BAO_HANH_MO_RONG</code></td><td>Khách hàng đăng ký gói bảo hành mở rộng 36 tháng</td></tr></table>
<p>Khối không thỏa điều kiện phải <b>xóa toàn bộ nội dung</b>. Sau khi hoàn tất, không được còn bất kỳ thẻ <code>[[...]]</code> hay vị trí giữ chỗ <code>{{{{...}}}}</code> nào trong tệp kết quả.</p>
<p class="sign"><b>TRƯỞNG PHÒNG PHÁP CHẾ</b><br>(đã ký)<br>Lê Hoài Phương</p>

<p class="co" style="margin-top:20pt;padding-top:14pt;border-top:1pt solid #777">{SELLER['ten'].upper()}</p><p>Số: 12/TB-TCKT</p>
<h1>THÔNG BÁO</h1>
<p class="sub">Về việc áp dụng thuế suất GTGT 8% từ ngày 01/10/2026<br>Ngày ban hành: 28/09/2026</p>
<p>Căn cứ chính sách giảm thuế giá trị gia tăng có hiệu lực từ ngày <b>01/10/2026</b>, mọi hợp đồng ký từ ngày 01/10/2026 trở đi áp dụng mức thuế suất GTGT <b>8%</b> đối với nhóm thiết bị điều khiển, vật tư lắp đặt và nhân công thi công gồm các mã hàng: <b>TB-03, TB-04, TB-05</b>.</p>
<p>Các cụm máy lạnh công nghiệp chính (<b>TB-01, TB-02</b>) tiếp tục áp dụng mức thuế suất GTGT <b>10%</b>. Bộ phận soạn thảo hợp đồng cập nhật lại cột VAT và tổng tiền thuế tương ứng so với bảng báo giá lập trong tháng 09/2026.</p>
<p class="sign"><b>KẾ TOÁN TRƯỞNG</b><br>(đã ký)<br>Phạm Đức Mạnh</p>
</body></html>"""


def html_to_pdf(html: str) -> bytes:
    script = """from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox"]); g = b.new_page(); g.goto("file:///w/a.html")
    g.pdf(path="/w/a.pdf", prefer_css_page_size=True, print_background=True); b.close()
"""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        (root / "a.html").write_text(html, encoding="utf-8")
        (root / "a.py").write_text(script, encoding="utf-8")
        cmd = ["docker", "run", "--rm", "--network", "none", "--platform", "linux/amd64",
               "-v", f"{root}:/w", "--entrypoint", "bash", ENV_BASE, "-c", "python3 /w/a.py"]
        done = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=300)
        if done.returncode:
            sys.exit(done.stdout + done.stderr)
        return re.sub(rb"D:\d{14}\+00'00'", b"D:20261005000000+00'00'", (root / "a.pdf").read_bytes())


def sha_of(folder: Path) -> dict[str, str]:
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file()}


def main() -> None:
    files = HERE / "environment/files"
    shutil.rmtree(files, ignore_errors=True)
    files.mkdir(parents=True)
    build_docx(files / "mau_hop_dong.docx", data=None)
    write_customers_csv(files / "ho_so_khach_hang.csv")
    write_quotes_xlsx(files / "bang_bao_gia.xlsx")
    (files / "thu_trao_doi.txt").write_text(email_thread_text(), encoding="utf-8")
    (files / "quy_dinh_soan_hop_dong.pdf").write_bytes(html_to_pdf(policy_html()))

    gold_data = compute(Policy())
    build_docx(HERE / "solution/ket_qua/hop_dong_da_dien.docx", data=gold_data)
    (HERE / "solution/solve.sh").write_text("#!/bin/bash\nset -euo pipefail\nmkdir -p /app/output\ncp /solution/ket_qua/hop_dong_da_dien.docx /app/output/\n", encoding="utf-8")
    (HERE / "solution/solve.sh").chmod(0o755)

    (HERE / "tests").mkdir(exist_ok=True)
    (HERE / "tests/gold.json").write_text(json.dumps(gold_data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (HERE / "tests/files.json").write_text(json.dumps(sha_of(files), indent=1) + "\n", encoding="utf-8")
    (HERE / "tests/test.sh").write_text("#!/bin/bash\npython3 /tests/grade.py\n", encoding="utf-8")
    (HERE / "tests/test.sh").chmod(0o755)
    (HERE / "tests/Dockerfile").write_text(f"FROM {VERIFIER_BASE}\nCOPY . /tests/\n", encoding="utf-8")
    (HERE / "environment/Dockerfile").write_text(f"FROM {ENV_BASE}\nCOPY files/ /app/files/\nRUN mkdir -p /app/output\n", encoding="utf-8")
    (HERE / "task.toml").write_text(f"""schema_version = "1.4"

artifacts = [
  {{ source = "/app/output" }},
  {{ source = "/app/files" }},
]

[task]
name = "potato/{NAME}"
version = "0.1.0"

[agent]
timeout_sec = 600.0

[environment]
build_timeout_sec = 600.0
network_mode = "allowlist"
allowed_hosts = ["pypi.org", "files.pythonhosted.org", "deb.debian.org"]

[verifier]
timeout_sec = 120.0
environment_mode = "separate"
network_mode = "no-network"
""", encoding="utf-8")
    print("đã tạo", NAME)


if __name__ == "__main__":
    main()
