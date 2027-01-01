# /// script
# requires-python = ">=3.12"
# dependencies = ["openpyxl==3.1.5", "lxml==6.2.1"]
# ///
"""Generator of t2.tuoi-no-phai-thu.s0001. Run: uv run make.py (needs Docker for PDF and LibreOffice)."""

import csv
import io
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from copy import copy
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import openpyxl
from lxml import etree
from openpyxl.comments import Comment
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.properties import PageSetupProperties

HERE = Path(__file__).resolve().parent
NAME = "t2.tuoi-no-phai-thu.s0001"
SEED = 20260930
ENV_BASE = "vnptaihackathon/track2-env-base@sha256:3737df3e0e3b27601753ce36c12c8a294d7f513aca2f153b4983cfc2410f2c41"
VERIFIER_BASE = "vnptaihackathon/track2-verifier-base@sha256:3e849538653f22ad62a3fa8a6d5ad44bafc24c1e001d19df48825a36159c2148"

COMPANY = "Công ty TNHH Vật liệu Điện Quang Hà"
OLD_CLOSE, NEW_CLOSE = date(2026, 8, 31), date(2026, 9, 30)
OK, CANCELLED = "Đã ghi sổ", "Đã hủy"
EXTRA_DAYS = 20

# code, name, group, default term, state. Two names and two codes look alike on purpose.
CUSTOMERS = [
    ("KH-027", "Cửa hàng Điện nước Thu Hồng", "Đại lý", 30, "Đang giao dịch"),
    ("KH-035", "Đại lý Thiết bị điện Kim Liên", "Đại lý", 30, "Đang giao dịch"),
    ("KH-052", "Đại lý Vật tư Hoàng Mai Anh", "Đại lý", 30, "Đang giao dịch"),
    ("KH-014", "Công ty TNHH Xây lắp Minh Quân", "Công trình", 45, "Đang giao dịch"),
    ("KH-022", "Công ty CP Cơ điện Bắc Hải", "Công trình", 30, "Đang giao dịch"),
    ("KH-033", "Công ty TNHH Thang máy Vạn Xuân", "Công trình", 30, "Đang giao dịch"),
    ("KH-041", "Công ty TNHH Xây lắp Minh Quang", "Công trình", 45, "Đang giao dịch"),
    ("KH-046", "Công ty CP Xây dựng Đông Triều 5", "Công trình", 45, "Ngừng giao dịch"),
]
BUCKETS = ["chua_den_han", "b30", "b60", "b90", "tren90"]

# Row layout of the workbook.
HD_FIRST, TT_FIRST, TT_BLANK = 6, 4, 10
AGE_ROWS = {"KH-027": 7, "KH-035": 8, "KH-052": 9, "KH-014": 11, "KH-022": 12, "KH-033": 13, "KH-041": 14, "KH-046": 15}
AGE_TOTAL = 16


@dataclass
class Invoice:
    key: str
    kh: str
    day: date
    term: int
    value: int
    note: str = ""
    no: str = ""

    def due(self, extra: int = 0) -> date:
        return self.day + timedelta(days=self.term + extra)


@dataclass
class Receipt:
    no: str
    day: date
    kh: str
    amount: int
    invoice: str
    state: str
    text: str


@dataclass(frozen=True)
class Policy:
    """The right rules; every near miss flips one of them."""

    close: date = NEW_CLOSE
    amended_order: bool = True
    amended_tie: bool = True
    extension: bool = True
    extend_all: bool = False
    include_close_day: bool = True
    count_after_close: bool = False
    count_cancelled: bool = False
    named_first: bool = True
    use_hidden_row: bool = True
    limit_shift: int = 0
    double_duplicate: bool = False


def make_data():
    rng = random.Random(SEED)
    d = date

    def money(lo: int, hi: int) -> int:
        return rng.randrange(lo, hi, 1000)

    inv = [
        Invoice("46a", "KH-046", d(2026, 3, 10), 45, money(61_000_000, 88_000_000)),
        Invoice("46b", "KH-046", d(2026, 4, 28), 30, money(24_000_000, 39_000_000), "Khách ngừng nhận hàng từ tháng 5"),
        Invoice("14a", "KH-014", d(2026, 5, 12), 90, money(92_000_000, 118_000_000)),
        Invoice("41a", "KH-041", d(2026, 5, 25), 60, money(43_000_000, 58_000_000)),
        Invoice("14b", "KH-014", d(2026, 6, 2), 30, money(36_000_000, 47_000_000)),
        Invoice("33c", "KH-033", d(2026, 6, 2), 30, money(71_000_000, 83_000_000), "Đang chờ khách ký biên bản đối chiếu"),
        Invoice("22a", "KH-022", d(2026, 6, 8), 45, money(38_000_000, 52_000_000)),
        Invoice("33a", "KH-033", d(2026, 6, 17), 45, money(28_000_000, 41_000_000)),
        Invoice("41b", "KH-041", d(2026, 6, 18), 45, money(34_000_000, 42_000_000)),
        Invoice("22b", "KH-022", d(2026, 6, 30), 30, money(64_000_000, 79_000_000)),
        Invoice("41c", "KH-041", d(2026, 7, 3), 30, money(66_000_000, 81_000_000)),
        Invoice("22c", "KH-022", d(2026, 7, 6), 30, money(57_000_000, 72_000_000)),
        Invoice("27a", "KH-027", d(2026, 7, 15), 30, money(41_000_000, 49_000_000)),
        Invoice("14c", "KH-014", d(2026, 7, 20), 45, money(55_000_000, 69_000_000)),
        Invoice("35a", "KH-035", d(2026, 7, 22), 30, money(29_000_000, 37_000_000)),
        Invoice("52a", "KH-052", d(2026, 7, 31), 30, money(31_000_000, 44_000_000), "Khách gọi điện xin gia hạn thêm 15 ngày"),
        Invoice("33b", "KH-033", d(2026, 8, 1), 30, money(45_000_000, 56_000_000)),
        Invoice("27b", "KH-027", d(2026, 8, 5), 30, money(37_000_000, 46_000_000)),
        Invoice("41d", "KH-041", d(2026, 8, 14), 45, money(25_000_000, 33_000_000)),
        Invoice("33d", "KH-033", d(2026, 8, 16), 45, money(52_000_000, 63_000_000)),
        Invoice("35b", "KH-035", d(2026, 8, 20), 30, money(23_000_000, 32_000_000)),
        Invoice("27c", "KH-027", d(2026, 8, 28), 30, money(18_000_000, 27_000_000)),
        Invoice("52b", "KH-052", d(2026, 8, 31), 30, money(46_000_000, 58_000_000)),
        Invoice("22d", "KH-022", d(2026, 9, 1), 45, money(33_000_000, 48_000_000)),
        Invoice("14d", "KH-014", d(2026, 9, 10), 30, money(27_000_000, 38_000_000)),
        Invoice("27d", "KH-027", d(2026, 9, 19), 30, money(16_000_000, 24_000_000)),
        Invoice("52c", "KH-052", d(2026, 9, 22), 30, money(21_000_000, 34_000_000)),
    ]
    number = 1138
    for i in inv:
        i.no = f"{number:07d}"
        number += rng.randint(2, 6)
    v = {i.key: i for i in inv}

    def part(key: str, share: float) -> int:
        return round(v[key].value * share / 500_000) * 500_000

    pool14 = v["14b"].value + part("14a", 0.55)
    pool22 = v["22a"].value + part("22c", 0.30)
    surplus41 = 12_000_000
    pool41 = v["41a"].value + part("41c", 0.60) - surplus41
    pool35 = v["35a"].value - part("35a", 0.70) + v["35b"].value + 18_500_000
    rec = [
        ("KH-046", d(2026, 6, 15), part("46a", 0.35), "", OK, "Thu tiền chuyển khoản"),
        ("KH-033", d(2026, 7, 28), part("33c", 0.40), "", OK, "Thu tiền chuyển khoản"),
        ("KH-022", d(2026, 8, 3), 30_000_000, "", OK, "Thu tiền chuyển khoản"),
        ("KH-041", d(2026, 8, 5), 40_000_000, "", OK, "Thu tiền chuyển khoản"),
        ("KH-014", d(2026, 8, 18), 45_000_000, "", OK, "Thu tiền chuyển khoản"),
        ("KH-027", d(2026, 8, 20), part("27a", 0.45), "", OK, "Thu tiền mặt"),
        ("KH-035", d(2026, 8, 25), part("35a", 0.70), "35a", OK, "Thu theo hóa đơn"),
        ("KH-027", d(2026, 9, 5), part("27a", 0.50), "", CANCELLED, "Ủy nhiệm chi bị ngân hàng trả lại"),
        ("KH-022", d(2026, 9, 8), pool22 - 30_000_000, "", OK, "Thu tiền chuyển khoản"),
        ("KH-014", d(2026, 9, 11), pool14 - 45_000_000, "", OK, "Thu tiền chuyển khoản"),
        ("KH-052", d(2026, 9, 12), part("52b", 0.50), "52b", OK, "Thu theo hóa đơn"),
        ("KH-041", d(2026, 9, 15), pool41 - 40_000_000, "", OK, "Thu tiền chuyển khoản"),
        ("KH-041", d(2026, 9, 22), v["41d"].value + surplus41, "41d", OK, "Thu theo hóa đơn"),
        ("KH-035", d(2026, 9, 24), pool35, "", OK, "Thu tiền chuyển khoản"),
    ]
    book, n = [], 871
    for kh, day, amount, named, state, text in rec:
        book.append(Receipt(f"PT-{n:04d}", day, kh, amount, v[named].no if named else "", state, text))
        n += rng.randint(3, 8)
    n += 2
    dup = next(r for r in book if r.kh == "KH-052")
    late = [
        Receipt(f"PT-{n:04d}", d(2026, 9, 30), "KH-027", 32_000_000, "", OK, "Thu tiền mặt"),
        copy(dup),
        Receipt(f"PT-{n + 1:04d}", d(2026, 9, 30), "KH-041", 15_000_000, v["41b"].no, OK, "Thu theo hóa đơn"),
        Receipt(f"PT-{n + 2:04d}", d(2026, 9, 30), "KH-033", 30_000_000, "", CANCELLED, "Khách chuyển nhầm, đã hoàn lại"),
        Receipt(f"PT-{n + 4:04d}", d(2026, 10, 1), "KH-027", 18_000_000, "", OK, "Thu tiền chuyển khoản"),
    ]
    return inv, book, late


INVOICES, BOOK, LATE = make_data()
KEY = {i.key: i for i in INVOICES}
EXTENDED = KEY["22b"]
HIDDEN = KEY["33c"]
NEW_RECEIPTS = [r for r in LATE if r.no not in {b.no for b in BOOK}]


def settle(policy: Policy, invoices=INVOICES, receipts=None):
    """Return terms, paid amount per invoice, ageing per customer."""
    receipts = list(BOOK + NEW_RECEIPTS) if receipts is None else receipts
    if policy.double_duplicate:
        receipts += [r for r in LATE if r.no in {b.no for b in BOOK}]
    term = {}
    for i in invoices:
        extra = EXTRA_DAYS if policy.extension and (i is EXTENDED or policy.extend_all and i.kh == EXTENDED.kh) else 0
        term[i.no] = i.term + extra
    due = {i.no: i.day + timedelta(days=term[i.no]) for i in invoices}
    seen = [i for i in invoices if policy.use_hidden_row or i is not HIDDEN]

    def counts(r: Receipt) -> bool:
        if r.state != OK and not policy.count_cancelled:
            return False
        if policy.count_after_close:
            return True
        return r.day <= policy.close if policy.include_close_day else r.day < policy.close

    paid = {i.no: 0 for i in invoices}
    ageing = {}
    for code, *_ in CUSTOMERS:
        mine = [i for i in seen if i.kh == code]
        value = {i.no: i.value for i in mine}
        pool = 0
        for r in receipts:
            if r.kh != code or not counts(r):
                continue
            if r.invoice and policy.named_first:
                use = min(r.amount, value[r.invoice] - paid[r.invoice])
                paid[r.invoice] += use
                pool += r.amount - use
            else:
                pool += r.amount

        def order(i: Invoice):
            first = due[i.no] if policy.amended_order else i.day
            tie = -i.value if policy.amended_order and policy.amended_tie else 0
            return (first, tie, i.no)

        for i in sorted(mine, key=order):
            use = min(pool, i.value - paid[i.no])
            paid[i.no] += use
            pool -= use
        row = dict.fromkeys(BUCKETS, 0)
        for i in mine:
            late = (policy.close - due[i.no]).days + policy.limit_shift
            name = BUCKETS[0 if late <= 0 else 1 if late <= 30 else 2 if late <= 60 else 3 if late <= 90 else 4]
            row[name] += i.value - paid[i.no]
        ageing[code] = {**row, "tra_truoc": pool}
    return term, paid, ageing


# ---------------------------------------------------------------- workbook

THIN = Side(style="thin", color="9AA5B1")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HEAD = PatternFill("solid", fgColor="D9E5F1")
SUB = PatternFill("solid", fgColor="F1F5F9")
MONEY, DAY = "#,##0", "dd/mm/yyyy"
FONT = "Times New Roman"


def style(cell, bold=False, fmt=None, align=None, fill=None, box=True, size=11, wrap=False):
    cell.font = Font(name=FONT, size=size, bold=bold)
    if fmt:
        cell.number_format = fmt
    cell.alignment = Alignment(horizontal=align, vertical="center", wrap_text=wrap)
    if fill:
        cell.fill = fill
    if box:
        cell.border = BOX


def title(ws, ref: str, text: str, size=14):
    ws.merge_cells(ref)
    cell = ws[ref.split(":")[0]]
    cell.value = text
    style(cell, bold=True, align="center", box=False, size=size)


def header(ws, spec: dict[str, str]):
    for ref, text in spec.items():
        first, _, last = ref.partition(":")
        for row in ws[ref] if last else [[ws[first]]]:
            for cell in row:
                style(cell, bold=True, align="center", fill=HEAD, wrap=True)
        ws[first].value = text
        if last:
            ws.merge_cells(ref)


def build_workbook() -> openpyxl.Workbook:
    old = Policy(close=OLD_CLOSE, amended_order=False, extension=False)
    known = [i for i in INVOICES if i.day <= OLD_CLOSE]
    _, paid, ageing = settle(old, known, list(BOOK))

    wb = openpyxl.Workbook()
    info = wb.active
    info.title = "Thông tin"
    title(info, "A1:D1", "SỔ THEO DÕI CÔNG NỢ PHẢI THU")
    rows = [
        ("Đơn vị", COMPANY),
        ("Kỳ theo dõi", '="Tháng "&TEXT(NgayChot,"mm/yyyy")'),
        ("Ngày chốt", datetime.combine(OLD_CLOSE, datetime.min.time())),
        ("Người lập sổ", "Phạm Thị Hồng Vân"),
        ("Đơn vị tính", "đồng"),
    ]
    for r, (label, value) in enumerate(rows, 3):
        info.cell(r, 1, label)
        info.cell(r, 2, value)
        style(info.cell(r, 1), bold=True)
        for c in (2, 3, 4):
            style(info.cell(r, c), fmt=DAY if r == 5 and c == 2 else None, align="left")
        info.merge_cells(start_row=r, start_column=2, end_row=r, end_column=4)
    info["B5"].comment = Comment("Ngày cuối cùng của tháng chốt sổ. Các sheet khác lấy ngày chốt từ ô này.", "Phòng Kế toán", height=70, width=260)
    title(info, "A9:D9", "NHÓM TUỔI NỢ", 12)
    header(info, {"A10": "Nhóm", "B10": "Từ (ngày quá hạn)", "C10": "Đến (ngày quá hạn)", "D10": "Cột trên sheet Tuổi nợ"})
    groups = [("Chưa đến hạn", None, 0, "E"), ("1–30", 1, 30, "F"), ("31–60", 31, 60, "G"), ("61–90", 61, 90, "H"), ("Trên 90", 91, None, "I")]
    for r, line in enumerate(groups, 11):
        for c, value in enumerate(line, 1):
            info.cell(r, c, value)
            style(info.cell(r, c), align="center" if c > 1 else None)
    for col, width in zip("ABCD", (18, 22, 22, 24)):
        info.column_dimensions[col].width = width
    wb.defined_names["NgayChot"] = DefinedName("NgayChot", attr_text="'Thông tin'!$B$5")

    # ---- invoices
    ws = wb.create_sheet("Hóa đơn")
    title(ws, "A1:M1", "THEO DÕI HÓA ĐƠN BÁN CHỊU")
    ws.merge_cells("A2:M2")
    ws["A2"] = '="Tính đến hết ngày "&TEXT(NgayChot,"dd/mm/yyyy")'
    style(ws["A2"], align="center", box=False)
    header(ws, {
        "A4:A5": "STT", "B4:B5": "Mã KH", "C4:C5": "Khách hàng", "D4:H4": "Hóa đơn", "D5": "Số hóa đơn", "E5": "Ngày hóa đơn",
        "F5": "Hạn nợ (ngày)", "G5": "Ngày đến hạn", "H5": "Giá trị", "I4:L4": "Thu nợ", "I5": "Đã thu", "J5": "Còn lại",
        "K5": "Số ngày quá hạn", "L5": "Nhóm tuổi nợ", "M4:M5": "Ghi chú",
    })
    last = HD_FIRST + len(INVOICES) - 1
    look = "'Danh mục KH'!$A$4:$B$11"
    for n, i in enumerate(INVOICES):
        r = HD_FIRST + n
        values = [
            n + 1, i.kh, f"=VLOOKUP(B{r},{look},2,FALSE)", i.no, datetime.combine(i.day, datetime.min.time()), i.term, f"=E{r}+F{r}",
            i.value, paid.get(i.no), f"=H{r}-I{r}", f"=MAX(0,NgayChot-G{r})",
            f'=IF(J{r}<=0,"Đã thu đủ",IF(K{r}=0,"Chưa đến hạn",IF(K{r}<=30,"1–30",IF(K{r}<=60,"31–60",IF(K{r}<=90,"61–90","Trên 90")))))',
            i.note or None,
        ]
        fmts = [None, None, None, "@", DAY, "0", DAY, MONEY, MONEY, MONEY, "0", None, None]
        aligns = ["center", "center", None, "center", "center", "center", "center", None, None, None, "center", "center", None]
        for c, (value, fmt, align) in enumerate(zip(values, fmts, aligns), 1):
            ws.cell(r, c, value)
            style(ws.cell(r, c), fmt=fmt, align=align)
        if i is HIDDEN:
            ws.row_dimensions[r].hidden = True
    total = last + 1
    for c in range(1, 14):
        style(ws.cell(total, c), bold=True, fmt=MONEY if c in (8, 9, 10) else None, fill=SUB, align="center" if c == 1 else None)
    ws.cell(total, 1, "Tổng cộng")
    ws.merge_cells(start_row=total, start_column=1, end_row=total, end_column=7)
    for col in "HIJ":
        ws[f"{col}{total}"] = f"=SUM({col}{HD_FIRST}:{col}{last})"
    for col, width in zip("ABCDEFGHIJKLM", (6, 10, 36, 12, 13, 10, 13, 15, 15, 15, 10, 15, 38)):
        ws.column_dimensions[col].width = width
    ws.column_dimensions["B"].hidden = True
    ws.freeze_panes = f"E{HD_FIRST}"
    ws.row_dimensions[5].height = 32
    red = PatternFill("solid", bgColor="F8D0D0")
    ws.conditional_formatting.add(f"K{HD_FIRST}:K{last}", CellIsRule(operator="greaterThan", formula=["90"], fill=red))
    ws.page_setup.orientation = "landscape"
    ws.print_title_rows = "4:5"

    # ---- receipts
    tt = wb.create_sheet("Thu tiền")
    title(tt, "A1:H1", "PHIẾU THU TIỀN BÁN HÀNG")
    heads = ["Số phiếu", "Ngày thu", "Mã KH", "Khách hàng", "Số tiền", "Thu cho hóa đơn", "Trạng thái", "Diễn giải"]
    header(tt, {f"{c}3": text for c, text in zip("ABCDEFGH", heads)})
    end = TT_FIRST + len(BOOK) + TT_BLANK - 1
    for r in range(TT_FIRST, end + 1):
        k = r - TT_FIRST
        rec = BOOK[k] if k < len(BOOK) else None
        values = [None] * 8
        if rec:
            values = [rec.no, datetime.combine(rec.day, datetime.min.time()), rec.kh, None, rec.amount, rec.invoice or None, rec.state, rec.text]
        values[3] = f'=IF(C{r}="","",VLOOKUP(C{r},{look},2,FALSE))'
        fmts = [None, DAY, None, None, MONEY, "@", None, None]
        aligns = ["center", "center", "center", None, None, "center", "center", None]
        for c, (value, fmt, align) in enumerate(zip(values, fmts, aligns), 1):
            tt.cell(r, c, value)
            style(tt.cell(r, c), fmt=fmt, align=align)
    total = end + 1
    for c in range(1, 9):
        style(tt.cell(total, c), bold=True, fmt=MONEY if c == 5 else None, fill=SUB)
    tt.cell(total, 1, "Tổng tiền các phiếu đã ghi sổ")
    tt.merge_cells(start_row=total, start_column=1, end_row=total, end_column=4)
    tt[f"E{total}"] = f'=SUMIF(G{TT_FIRST}:G{end},"{OK}",E{TT_FIRST}:E{end})'
    states = DataValidation(type="list", formula1=f'"{OK},{CANCELLED}"', allow_blank=True)
    states.add(f"G{TT_FIRST}:G{end}")
    tt.add_data_validation(states)
    for col, width in zip("ABCDEFGH", (12, 13, 10, 36, 16, 16, 13, 36)):
        tt.column_dimensions[col].width = width
    tt.freeze_panes = "A4"

    # ---- ageing
    ag = wb.create_sheet("Tuổi nợ")
    title(ag, "A1:K1", "BẢNG PHÂN TÍCH TUỔI NỢ PHẢI THU")
    ag.merge_cells("A2:K2")
    ag["A2"] = '="Tính đến hết ngày "&TEXT(NgayChot,"dd/mm/yyyy")'
    style(ag["A2"], align="center", box=False)
    header(ag, {
        "A4:A5": "STT", "B4:B5": "Mã KH", "C4:C5": "Khách hàng", "D4:D5": "Tổng còn nợ", "E4:I4": "Phân theo số ngày quá hạn",
        "E5": "Chưa đến hạn", "F5": "1–30", "G5": "31–60", "H5": "61–90", "I5": "Trên 90", "J4:J5": "Trả trước", "K4:K5": "Tỷ lệ quá hạn",
    })
    blocks = [(6, "I. Khách hàng đại lý", 7, 9), (10, "II. Khách hàng công trình", 11, 15)]
    for r, text, a, b in blocks:
        for c in range(1, 12):
            style(ag.cell(r, c), bold=True, fmt="0.0%" if c == 11 else MONEY if c > 3 else None, fill=SUB)
        ag.cell(r, 1, text)
        ag.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
        for col in "DEFGHIJ":
            ag[f"{col}{r}"] = f"=SUM({col}{a}:{col}{b})"
        ag[f"K{r}"] = f"=IF(D{r}=0,0,SUM(F{r}:I{r})/D{r})"
    for n, (code, r) in enumerate(AGE_ROWS.items(), 1):
        row = ageing[code]
        values = [n, code, f"=VLOOKUP(B{r},{look},2,FALSE)", f"=SUM(E{r}:I{r})", *[row[b] for b in BUCKETS], row["tra_truoc"], f"=IF(D{r}=0,0,SUM(F{r}:I{r})/D{r})"]
        for c, value in enumerate(values, 1):
            ag.cell(r, c, value)
            style(ag.cell(r, c), fmt="0.0%" if c == 11 else MONEY if c > 3 else None, align="center" if c < 3 else None)
    ag.row_dimensions[AGE_ROWS["KH-046"]].hidden = True
    r = AGE_TOTAL
    for c in range(1, 12):
        style(ag.cell(r, c), bold=True, fmt="0.0%" if c == 11 else MONEY if c > 3 else None, fill=HEAD, align="center" if c == 1 else None)
    ag.cell(r, 1, "Tổng cộng")
    ag.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
    for col in "DEFGHIJ":
        ag[f"{col}{r}"] = f"={col}6+{col}10"
    ag[f"K{r}"] = f"=IF(D{r}=0,0,SUM(F{r}:I{r})/D{r})"
    ag["C18"], ag["D18"] = "Còn lại trên sheet Hóa đơn", f"='Hóa đơn'!J{HD_FIRST + len(INVOICES)}"
    ag["C19"], ag["D19"] = "Chênh lệch (phải bằng 0)", "=D16-D18"
    for ref in ("C18", "D18", "C19", "D19"):
        style(ag[ref], fmt=MONEY if ref[0] == "D" else None, box=False)
    for col, width in zip("ABCDEFGHIJK", (6, 10, 36, 16, 16, 15, 15, 15, 15, 15, 11)):
        ag.column_dimensions[col].width = width
    ag.freeze_panes = "D6"
    ag.conditional_formatting.add("K7:K15", CellIsRule(operator="greaterThan", formula=["0.5"], fill=red))
    ag.page_setup.orientation = "landscape"

    # ---- hidden customer list
    dm = wb.create_sheet("Danh mục KH")
    title(dm, "A1:E1", "DANH MỤC KHÁCH HÀNG")
    header(dm, dict(zip(("A3", "B3", "C3", "D3", "E3"), ("Mã KH", "Tên khách hàng", "Nhóm", "Hạn nợ mặc định (ngày)", "Tình trạng"))))
    for r, line in enumerate(sorted(CUSTOMERS), 4):
        for c, value in enumerate(line, 1):
            dm.cell(r, c, value)
            style(dm.cell(r, c))
    for col, width in zip("ABCDE", (10, 38, 14, 14, 18)):
        dm.column_dimensions[col].width = width
    dm.sheet_state = "hidden"
    for sheet in wb:
        sheet.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        sheet.page_setup.paperSize, sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight = 9, 1, 0
    wb.properties.creator = wb.properties.lastModifiedBy = "Phòng Kế toán"
    wb.properties.title = "Sổ theo dõi công nợ phải thu"
    return wb


# ---------------------------------------------------------------- files

XCU = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="OOXMLRecalcMode" oor:op="fuse"><value>0</value></prop></item>
</oor:items>"""


def docker(image: str, script: str, folder: Path) -> None:
    cmd = ["docker", "run", "--rm", "--network", "none", "--platform", "linux/amd64", "-v", f"{folder}:/w", "--entrypoint", "bash", image, "-c", script]
    done = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=300)
    if done.returncode:
        sys.exit(done.stdout + done.stderr)


def recalculate(files: dict[str, bytes]) -> dict[str, bytes]:
    """Open every workbook in LibreOffice, compute all formulas and save it again."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        (root / "in").mkdir()
        (root / "p/user").mkdir(parents=True)
        (root / "p/user/registrymodifications.xcu").write_text(XCU, encoding="utf-8")
        for name, data in files.items():
            (root / "in" / name).write_bytes(data)
        docker(VERIFIER_BASE, "soffice -env:UserInstallation=file:///w/p --headless --convert-to xlsx --outdir /w/out /w/in/*.xlsx", root)
        return {name: (root / "out" / name).read_bytes() for name in files}


def saved(wb) -> bytes:
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def with_cached_values(raw: bytes, computed: bytes) -> bytes:
    """Store the computed result next to every formula, as Excel does, and fix all time stamps."""
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    values = openpyxl.load_workbook(io.BytesIO(computed), data_only=True)
    names = openpyxl.load_workbook(io.BytesIO(raw)).sheetnames
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = src.read(item)
            sheet = re.fullmatch(r"xl/worksheets/sheet(\d+)\.xml", item.filename)
            if sheet:
                ws = values[names[int(sheet[1]) - 1]]
                root = etree.fromstring(data)
                for cell in root.iter(f"{ns}c"):
                    if cell.find(f"{ns}f") is None:
                        continue
                    for v in cell.findall(f"{ns}v"):
                        cell.remove(v)
                    value = ws[cell.get("r")].value
                    if value is None:
                        value = ""
                    if isinstance(value, datetime):
                        value = (value - datetime(1899, 12, 30)).days
                    if isinstance(value, str):
                        cell.set("t", "str")
                    else:
                        cell.attrib.pop("t", None)
                    etree.SubElement(cell, f"{ns}v").text = str(value)
                data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            if item.filename == "docProps/core.xml":
                data = re.sub(rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", b"2026-08-31T09:12:00Z", data)
            if item.filename == "docProps/app.xml":
                data = re.sub(rb"<Application>.*</AppVersion>", b"<Application>Microsoft Excel</Application><AppVersion>16.0300</AppVersion>", data)
            info = zipfile.ZipInfo(item.filename, (2026, 8, 31, 16, 12, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            dst.writestr(info, data)
    return out.getvalue()


def apply_result(source: bytes, policy: Policy = Policy(), skip_rows=()) -> openpyxl.Workbook:
    """The edits a colleague would make in the workbook."""
    wb = openpyxl.load_workbook(io.BytesIO(source))
    term, paid, ageing = settle(policy)
    wb["Thông tin"]["B5"] = datetime.combine(NEW_CLOSE, datetime.min.time())
    ws = wb["Hóa đơn"]
    for n, i in enumerate(INVOICES):
        r = HD_FIRST + n
        if r in skip_rows:
            continue
        if term[i.no] != i.term:
            ws[f"F{r}"] = term[i.no]
        ws[f"I{r}"] = paid[i.no]
    tt = wb["Thu tiền"]
    add = LATE if policy.double_duplicate else NEW_RECEIPTS
    for r, rec in enumerate(add, TT_FIRST + len(BOOK)):
        for col, value in zip("ABCEFGH", (rec.no, datetime.combine(rec.day, datetime.min.time()), rec.kh, rec.amount, rec.invoice or None, rec.state, rec.text)):
            tt[f"{col}{r}"] = value
    ag = wb["Tuổi nợ"]
    for code, r in AGE_ROWS.items():
        for col, value in zip("EFGHIJ", ageing[code].values()):
            ag[f"{col}{r}"] = value
    return wb


def dots(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def policy_html() -> str:
    ext = EXTENDED
    name = next(c[1] for c in CUSTOMERS if c[0] == ext.kh)
    return f"""<!doctype html><html lang="vi"><head><meta charset="utf-8"><title>Quy chế theo dõi công nợ phải thu</title><style>
@page{{size:A4;margin:20mm 20mm 18mm 25mm}} body{{font-family:"Liberation Serif",serif;font-size:12pt;line-height:1.4;margin:0}}
h1{{font-size:15pt;text-align:center;margin:14pt 0 2pt}} .sub{{text-align:center;margin:0 0 12pt}} p{{margin:0 0 8pt;text-align:justify}}
.co{{font-weight:bold;margin:0}} ul{{margin:0 0 8pt;padding-left:18pt;list-style:none}} li{{margin-bottom:4pt;text-align:justify}}
.page{{break-before:page}} .sign{{margin-top:16pt;text-align:right}}</style></head><body>
<p class="co">{COMPANY.upper()}</p><p>Số: 12/QC-QH</p>
<h1>QUY CHẾ THEO DÕI CÔNG NỢ PHẢI THU</h1><p class="sub">Áp dụng từ ngày 01/01/2026</p>
<p><b>Điều 1. Ngày chốt.</b> Sổ công nợ được chốt vào ngày cuối cùng của mỗi tháng. Ngày chốt ghi ở sheet "Thông tin" của sổ.</p>
<p><b>Điều 2. Phiếu thu được tính.</b> Khi chốt sổ chỉ tính phiếu thu có trạng thái "{OK}" và có ngày thu từ ngày chốt trở về trước; phiếu thu đúng ngày chốt vẫn được tính. Phiếu "{CANCELLED}" và phiếu thu sau ngày chốt vẫn ghi trong sổ nhưng không được dùng để cấn trừ.</p>
<p><b>Điều 3. Hạn nợ.</b> Ngày đến hạn của hóa đơn bằng ngày hóa đơn cộng số ngày ở cột "Hạn nợ (ngày)". Chỉ sửa cột này khi quy chế hoặc phụ lục của quy chế cho gia hạn; lời đề nghị của khách hàng hay ghi chú trong sổ không làm thay đổi hạn nợ.</p>
<p><b>Điều 4. Cấn trừ công nợ.</b> Mỗi lần chốt sổ phải cấn trừ lại từ đầu toàn bộ phiếu thu được tính của từng khách hàng, không dùng kết quả của lần chốt trước. Thứ tự như sau:</p>
<ul><li>a) Trước hết, phiếu thu có số hóa đơn ở cột "Thu cho hóa đơn" được trừ vào đúng hóa đơn đó, nhiều nhất bằng giá trị hóa đơn. Phần tiền vượt giá trị hóa đơn trở thành tiền chưa chỉ định của khách hàng.</li>
<li>b) Sau đó, cộng toàn bộ tiền chưa chỉ định của khách hàng (gồm các phiếu không ghi số hóa đơn và phần vượt nêu ở điểm a), rồi trừ lần lượt vào các hóa đơn còn nợ của chính khách hàng đó, bắt đầu từ hóa đơn có ngày hóa đơn sớm nhất. Trừ hết nợ của một hóa đơn mới chuyển sang hóa đơn kế tiếp. Các hóa đơn có cùng ngày hóa đơn thì hóa đơn có số nhỏ hơn được trừ trước.</li></ul>
<p><b>Điều 5. Trả trước.</b> Tiền chưa chỉ định còn lại sau khi mọi hóa đơn của khách hàng đã hết nợ là tiền trả trước của khách hàng đó, không chuyển sang khách hàng khác.</p>
<p><b>Điều 6. Tuổi nợ.</b> Số tiền còn lại của mỗi hóa đơn được xếp vào một nhóm theo số ngày quá hạn, bằng ngày chốt trừ ngày đến hạn: từ 0 trở xuống là "Chưa đến hạn"; từ 1 đến 30 ngày; từ 31 đến 60 ngày; từ 61 đến 90 ngày; trên 90 ngày.</p>
<p><b>Điều 7. Khách hàng và dòng ẩn.</b> Khách hàng được nhận diện bằng mã khách hàng, không bằng tên. Dòng, cột đang ẩn vẫn là số liệu của sổ: vẫn được tính và được ghi như các dòng khác, và vẫn để ẩn.</p>
<p class="sign"><b>GIÁM ĐỐC</b><br>(đã ký)<br>Nguyễn Quang Hà</p>
<p class="co page">{COMPANY.upper()}</p><p>Số: 27/PL-QH</p>
<h1>PHỤ LỤC 01</h1><p class="sub">Sửa đổi, bổ sung Quy chế theo dõi công nợ phải thu số 12/QC-QH<br>Ký ngày 25/08/2026 · Áp dụng cho các lần chốt sổ từ ngày 01/09/2026 trở đi</p>
<p><b>1. Sửa thứ tự trừ nợ ở điểm b Điều 4.</b> Tiền chưa chỉ định được trừ lần lượt từ hóa đơn có <b>ngày đến hạn</b> sớm nhất, không theo ngày hóa đơn. Các hóa đơn có cùng ngày đến hạn thì hóa đơn có <b>giá trị lớn hơn</b> được trừ trước. Các nội dung khác của Điều 4 giữ nguyên.</p>
<p><b>2. Gia hạn nợ cho một hóa đơn.</b> Hóa đơn số <b>{ext.no}</b> của {name} ({ext.kh}) được gia hạn thêm <b>{EXTRA_DAYS} ngày</b> so với hạn nợ đang ghi trong sổ. Ngày đến hạn sau khi gia hạn được dùng cho cả việc trừ nợ và việc xếp tuổi nợ. Các hóa đơn khác của khách hàng này giữ nguyên hạn nợ.</p>
<p class="sign"><b>GIÁM ĐỐC</b><br>(đã ký)<br>Nguyễn Quang Hà</p>
</body></html>"""


def html_to_pdf(html: str) -> bytes:
    script = """import sys
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox"]); g = b.new_page(); g.goto("file:///w/a.html")
    g.pdf(path="/w/a.pdf", prefer_css_page_size=True, print_background=True); b.close()
"""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        (root / "a.html").write_text(html, encoding="utf-8")
        (root / "a.py").write_text(script, encoding="utf-8")
        docker(ENV_BASE, "python3 /w/a.py", root)
        return re.sub(rb"D:\d{14}\+00'00'", b"D:20260825000000+00'00'", (root / "a.pdf").read_bytes())


def late_csv() -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["so_phieu", "ngay_thu", "ma_kh", "so_tien", "thu_cho_hoa_don", "trang_thai", "dien_giai"])
    for r in LATE:
        w.writerow([r.no, r.day.strftime("%d/%m/%Y"), r.kh, dots(r.amount), r.invoice, r.state, r.text])
    return out.getvalue()


def gold() -> dict:
    term, paid, ageing = settle(Policy())
    rows = {i.no: HD_FIRST + n for n, i in enumerate(INVOICES)}
    first = TT_FIRST + len(BOOK)
    return {
        "tep": "so_cong_no.xlsx",
        "ngay_chot": NEW_CLOSE.isoformat(),
        "han_no": {f"F{rows[no]}": days for no, days in term.items()},
        "da_thu": {no: {"o": f"I{rows[no]}", "gia_tri": value} for no, value in paid.items()},
        "phieu_bo_sung": {
            r.no: {"ngay": r.day.isoformat(), "ma_kh": r.kh, "so_tien": r.amount, "hoa_don": r.invoice, "trang_thai": r.state, "dien_giai": r.text}
            for r in NEW_RECEIPTS
        },
        "dong_trong": [first, first + TT_BLANK - 1],
        "tuoi_no": {code: {"dong": AGE_ROWS[code], "gia_tri": list(ageing[code].values())} for code in AGE_ROWS},
    }


TASK_TOML = f"""schema_version = "1.4"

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
timeout_sec = 180.0
environment_mode = "separate"
network_mode = "no-network"
"""


def main() -> None:
    files = HERE / "environment/files"
    raw = saved(build_workbook())
    source = with_cached_values(raw, recalculate({"a.xlsx": raw})["a.xlsx"])
    (files / "so_cong_no.xlsx").write_bytes(source)
    (files / "phieu_thu_bo_sung.csv").write_text(late_csv(), encoding="utf-8")
    (files / "quy_che_cong_no.pdf").write_bytes(html_to_pdf(policy_html()))
    result = saved(apply_result(source))
    result = with_cached_values(result, recalculate({"a.xlsx": result})["a.xlsx"])
    (HERE / "solution/so_cong_no.xlsx").write_bytes(result)
    (HERE / "tests/goc").mkdir(exist_ok=True)
    for path in files.iterdir():
        shutil.copyfile(path, HERE / "tests/goc" / path.name)
    (HERE / "tests/gold.json").write_text(json.dumps(gold(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (HERE / "task.toml").write_text(TASK_TOML, encoding="utf-8")
    (HERE / "environment/Dockerfile").write_text(f"FROM {ENV_BASE}\nCOPY files/ /app/files/\nRUN mkdir -p /app/output\n", encoding="utf-8")
    (HERE / "tests/Dockerfile").write_text(f"FROM {VERIFIER_BASE}\nCOPY . /tests/\n", encoding="utf-8")
    print("đã tạo", NAME)


if __name__ == "__main__":
    main()
