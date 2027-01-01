"""Independent second solver for t3.soan-hop-dong-dich-vu.s0001.

Reads ONLY /app/files/ (mau_hop_dong.docx, ho_so_khach_hang.csv, bang_bao_gia.xlsx,
thu_trao_doi.txt) and edits the supplied template directly via python-docx —
never imports make.py or reads tests/gold.json.
"""
import copy
import csv
import re
import sys
from datetime import date
from pathlib import Path

from docx import Document
from openpyxl import load_workbook


def fmt_dots(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def vn_date(d: date) -> str:
    dd = f"{d.day:02d}" if d.day < 10 else str(d.day)
    mm = f"{d.month:02d}" if d.month <= 2 else str(d.month)
    return f"ngày {dd} tháng {mm} năm {d.year}"


def read_group(val: int, force_hundred: bool) -> str:
    num = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]
    tram, rem = divmod(val, 100)
    chuc, dv = divmod(rem, 10)
    w = []
    if tram or force_hundred:
        w.append(num[tram] + " trăm")
    if chuc == 0 and dv > 0:
        if tram or force_hundred:
            w.append("lẻ")
        w.append(num[dv])
    elif chuc == 1:
        w.append("mười")
        if dv == 5:
            w.append("lăm")
        elif dv > 0:
            w.append(num[dv])
    elif chuc >= 2:
        w.append(num[chuc] + " mươi")
        if dv == 1:
            w.append("mốt")
        elif dv == 4:
            w.append("tư")
        elif dv == 5:
            w.append("lăm")
        elif dv > 0:
            w.append(num[dv])
    return " ".join(w)


def money_words(amount: int) -> str:
    names = ["", "nghìn", "triệu", "tỷ"]
    chunks = []
    x = amount
    while x:
        chunks.append(x % 1000)
        x //= 1000
    out = []
    for idx in range(len(chunks) - 1, -1, -1):
        if chunks[idx] == 0:
            continue
        piece = read_group(chunks[idx], idx < len(chunks) - 1)
        out.append((piece + " " + names[idx]).strip())
    s = " ".join(out) + " đồng chẵn."
    return s[0].upper() + s[1:]


def remove_paragraph(p) -> None:
    el = p._element
    el.getparent().remove(el)


def replace_in_paragraph(p, mapping: dict[str, str]) -> None:
    txt = p.text
    new_txt = txt
    for k, v in mapping.items():
        new_txt = new_txt.replace(k, v)
    if new_txt != txt:
        # Preserve paragraph formatting while putting clean text in the first run
        if p.runs:
            p.runs[0].text = new_txt
            for r in p.runs[1:]:
                r.text = ""
        else:
            p.add_run(new_txt)


def solve(files_dir: Path, out_dir: Path) -> None:
    # 1. Read email thread to extract confirmed amendments
    email = (files_dir / "thu_trao_doi.txt").read_text(encoding="utf-8")
    assert "Công ty Cổ phần Chế biến Nông sản Sông Lô" in email
    new_addr = re.search(r"Địa chỉ trụ sở mới[^:]*:\s*(.+?)\.", email).group(1).strip()
    rep_m = re.search(r"ủy quyền cho (.+?) \((.+?)\) ký thay theo (.+?)\.", email)
    auth_rep, auth_title, auth_doc = rep_m.group(1).strip(), rep_m.group(2).strip(), rep_m.group(3).strip()
    qty_m = re.search(r"mã (TB-\d+).*?tăng từ \d+ mét lên (\d+) mét", email)
    qty_override = {qty_m.group(1): int(qty_m.group(2))}
    after_hours = "đề nghị đưa điều khoản thi công ngoài giờ" in email.lower()
    ext_warranty = "không đăng ký gói bảo hành mở rộng" not in email.lower()
    sign_m = re.search(r"Ngày ký hợp đồng thống nhất là (\d{2})/(\d{2})/(\d{4})", email)
    deliv_m = re.search(r"hạn hoàn thành giao hàng và lắp đặt là (\d{2})/(\d{2})/(\d{4})", email)
    sign_dt = date(int(sign_m.group(3)), int(sign_m.group(2)), int(sign_m.group(1)))
    deliv_dt = date(int(deliv_m.group(3)), int(deliv_m.group(2)), int(deliv_m.group(1)))
    so_hd = re.search(r"hợp đồng (\S+)", email).group(1)

    # 2. Look up customer in CSV
    with open(files_dir / "ho_so_khach_hang.csv", encoding="utf-8", newline="") as f:
        cust = next(r for r in csv.DictReader(f) if r["ten_cong_ty"] == "Công ty Cổ phần Chế biến Nông sản Sông Lô")

    # 3. Read quotes Excel, skip HUY, keep latest ngay_bao_gia per ma_hang
    wb = load_workbook(files_dir / "bang_bao_gia.xlsx", data_only=True)
    ws = wb.active
    rows_raw = list(ws.iter_rows(values_only=True))
    head = list(rows_raw[0])
    latest = {}
    for vals in rows_raw[1:]:
        rec = dict(zip(head, vals))
        if rec["trang_thai"] == "HUY":
            continue
        code = rec["ma_hang"]
        if code not in latest or str(rec["ngay_bao_gia"]) > str(latest[code]["ngay_bao_gia"]):
            latest[code] = rec

    # Apply email qty override + Thông báo 12/TB-TCKT (8% VAT for TB-03, TB-04, TB-05)
    vat_8 = {"TB-03", "TB-04", "TB-05"}
    items = []
    for code in sorted(latest):
        r = latest[code]
        qty = qty_override.get(code, int(r["so_luong"]))
        price = int(r["don_gia"])
        vat = 8 if code in vat_8 else int(r["thue_suat_vat"])
        amt = qty * price
        vat_amt = (amt * vat + 50) // 100
        items.append((code, r["ten_hang"], r["dvt"], qty, price, vat, amt, vat_amt))

    subtotal = sum(x[6] for x in items)
    vat_total = sum(x[7] for x in items)
    total = subtotal + vat_total

    p30 = (total * 30 + 50) // 100
    p50 = (total * 50 + 50) // 100
    p20 = total - p30 - p50
    p40 = (total * 40 + 50) // 100
    p60 = total - p40
    bl = (total * 5 + 50) // 100

    # 4. Edit supplied mau_hop_dong.docx template directly
    doc = Document(files_dir / "mau_hop_dong.docx")

    # Conditional blocks: scan paragraphs linearly
    keep_block = {
        "THANH_TOAN_3_DOT": total >= 500_000_000,
        "THANH_TOAN_2_DOT": total < 500_000_000,
        "BAO_LANH": total >= 500_000_000,
        "THI_CONG_NGOAI_GIO": after_hours,
        "BAO_HANH_MO_RONG": ext_warranty,
    }
    to_remove = []
    active_block = None
    for p in doc.paragraphs:
        t = p.text.strip()
        m_start = re.fullmatch(r"\[\[([A-Z0-9_]+)_BAT_DAU\]\]", t)
        m_end = re.fullmatch(r"\[\[([A-Z0-9_]+)_KET_THUC\]\]", t)
        if m_start:
            active_block = m_start.group(1)
            to_remove.append(p)
        elif m_end:
            active_block = None
            to_remove.append(p)
        elif active_block is not None and not keep_block.get(active_block, False):
            to_remove.append(p)
    for p in to_remove:
        remove_paragraph(p)

    # Replace placeholders in paragraphs
    mapping = {
        "{{SO_HOP_DONG}}": so_hd,
        "{{NGAY_KY_DAI}}": vn_date(sign_dt),
        "{{NGAY_GIAO_DAI}}": vn_date(deliv_dt),
        "{{TEN_BEN_A}}": cust["ten_cong_ty"].upper(),
        "{{MST_BEN_A}}": cust["mst"],
        "{{DIA_CHI_BEN_A}}": new_addr,
        "{{NGUOI_DAI_DIEN_A}}": auth_rep,
        "{{CHUC_VU_A}}": auth_title,
        "{{CAN_CU_KY_A}}": auth_doc,
        "{{TONG_CHUA_VAT}}": fmt_dots(subtotal),
        "{{TONG_VAT}}": fmt_dots(vat_total),
        "{{TONG_DA_VAT}}": fmt_dots(total),
        "{{TONG_TIEN_CHU}}": money_words(total),
        "{{DOT1_SO}}": fmt_dots(p30),
        "{{DOT1_CHU}}": money_words(p30),
        "{{DOT2_SO}}": fmt_dots(p50),
        "{{DOT2_CHU}}": money_words(p50),
        "{{DOT3_SO}}": fmt_dots(p20),
        "{{DOT3_CHU}}": money_words(p20),
        "{{DOT1_40_SO}}": fmt_dots(p40),
        "{{DOT1_40_CHU}}": money_words(p40),
        "{{DOT2_60_SO}}": fmt_dots(p60),
        "{{DOT2_60_CHU}}": money_words(p60),
        "{{BAO_LANH_SO}}": fmt_dots(bl),
        "{{BAO_LANH_CHU}}": money_words(bl),
    }
    for p in doc.paragraphs:
        replace_in_paragraph(p, mapping)

    # Expand variable row table (Table 0)
    tbl = doc.tables[0]
    sample_tr = tbl.rows[1]._tr
    parent = sample_tr.getparent()
    for stt, (code, ten, dvt, qty, price, vat, amt, _) in enumerate(items, 1):
        new_tr = copy.deepcopy(sample_tr)
        parent.insert(parent.index(sample_tr), new_tr)
        vals = [str(stt), code, ten, dvt, fmt_dots(qty), fmt_dots(price), f"{vat}%", fmt_dots(amt)]
        tcs = new_tr.findall("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tc")
        for tc, val in zip(tcs, vals):
            ts = tc.findall(".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t")
            ts[0].text = val
            for extra in ts[1:]:
                extra.text = ""
    parent.remove(sample_tr)

    # Fill summary rows & signature table
    for t in doc.tables:
        for row in t.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    replace_in_paragraph(p, mapping)

    out_dir.mkdir(parents=True, exist_ok=True)
    doc.save(out_dir / "hop_dong_da_dien.docx")


if __name__ == "__main__":
    solve(Path(sys.argv[1]), Path(sys.argv[2]))
