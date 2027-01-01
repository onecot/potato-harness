# /// script
# requires-python = ">=3.12"
# dependencies = ["openpyxl==3.1.5", "lxml==6.2.1"]
# ///
"""Generator of t3.hoa-don-dien-tu.s0001. Run: uv run make.py (needs Docker for PDF and LibreOffice)."""

import base64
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
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from xml.sax.saxutils import escape

import openpyxl
from lxml import etree
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.properties import PageSetupProperties

HERE = Path(__file__).resolve().parent
NAME = "t3.hoa-don-dien-tu.s0001"
SEED = 912026
ENV_BASE = "vnptaihackathon/track2-env-base@sha256:3737df3e0e3b27601753ce36c12c8a294d7f513aca2f153b4983cfc2410f2c41"
VERIFIER_BASE = "vnptaihackathon/track2-verifier-base@sha256:3e849538653f22ad62a3fa8a6d5ad44bafc24c1e001d19df48825a36159c2148"
rng = random.Random(SEED)


def fake_tax_code(prefix: str) -> str:
    """Ten digits whose check digit is wrong on purpose, so no real company can own the number."""
    nine = prefix + "".join(str(rng.randrange(10)) for _ in range(9 - len(prefix)))
    right = 10 - sum(int(a) * b for a, b in zip(nine, (31, 29, 23, 19, 17, 13, 7, 5, 3))) % 11
    return nine + str(rng.choice([d for d in range(1, 10) if d != right]))


COMPANY, BUYER = "Công ty Cổ phần Bao bì Tân Thuận Phát", fake_tax_code("0318")
BRANCH = BUYER + "-001"
FIRST, LAST = date(2026, 9, 1), date(2026, 9, 30)
CHANGE = date(2026, 9, 15)
RATES = {"NL": "10%", "GI": "8%", "MI": "10%", "VC": "8%", "MT": "10%", "NU": "5%", "DT": "KCT"}
NEW_RATES = {"NL": "8%", "VC": "10%"}
GROUPS = {
    "NL": "Hạt nhựa, nguyên liệu nhựa",
    "GI": "Giấy, bìa carton",
    "MI": "Mực in, dung môi",
    "VC": "Dịch vụ vận chuyển",
    "MT": "Máy móc, phụ tùng thay thế",
    "NU": "Nước sạch",
    "DT": "Dịch vụ đào tạo",
}
TOLERANCE = 10

OLD7, NEW7 = fake_tax_code("0310"), fake_tax_code("0319")
SUPPLIERS = [
    # code, name, tax code, valid from, valid to
    ("NCC-01", "Công ty TNHH Hạt nhựa Bắc Sông Cấm", fake_tax_code("0201"), "", ""),
    ("NCC-02", "Công ty CP Giấy và Bìa Hồng Lĩnh Xanh", fake_tax_code("0302"), "", ""),
    ("NCC-03", "Công ty TNHH Mực in Sắc Việt Long", fake_tax_code("0313"), "", ""),
    ("NCC-04", "Công ty TNHH Vận tải Hai Con Voi", fake_tax_code("0316"), "", ""),
    ("NCC-05", "Công ty CP Cơ khí Phụ tùng Thái Bình Nguyên", fake_tax_code("0305"), "", ""),
    ("NCC-06", "Trung tâm Đào tạo An toàn Việt Tâm", fake_tax_code("0317"), "", ""),
    ("NCC-07", "Công ty TNHH Dung môi Nam Hồng Phát", OLD7, "01/01/2020", "10/09/2026"),
    ("NCC-07", "Công ty CP Dung môi Nam Hồng Phát", NEW7, "11/09/2026", ""),
    ("NCC-08", "Công ty TNHH Giấy Hồng Lĩnh Xanh", fake_tax_code("0315"), "", ""),
    ("NCC-09", "Công ty CP Cấp nước Sông Ray 2", fake_tax_code("0306"), "", ""),
]
TAX = {c: t for c, _, t, _, to in SUPPLIERS if not to}
SELLER = {t: n for _, n, t, _, _ in SUPPLIERS}
GOODS = {
    "NL": [("NL-PP01", "Hạt nhựa PP kéo sợi", "kg", 28_600), ("NL-PE07", "Hạt nhựa LDPE thổi màng", "kg", 33_450)],
    "GI": [("GI-KR15", "Giấy kraft định lượng 150", "kg", 14_300), ("GI-B05", "Bìa carton 5 lớp khổ 1,2 m", "tấm", 11_750)],
    "MI": [("MI-FX02", "Mực in flexo gốc nước màu xanh", "kg", 96_000), ("MI-DM10", "Dung môi pha mực", "lít", 41_300)],
    "VC": [("VC-HP01", "Cước vận chuyển tuyến Hải Phòng", "chuyến", 6_850_000), ("VC-BD02", "Cước vận chuyển tuyến Bình Dương", "chuyến", 2_140_000)],
    "MT": [("MT-DB12", "Dao bế khuôn tròn", "cái", 4_260_000), ("MT-TR03", "Trục in cao su", "cây", 7_915_000)],
    "NU": [("NU-SH01", "Nước sạch dùng cho sản xuất", "m3", 18_270)],
    "DT": [("DT-AT01", "Đào tạo an toàn vận hành máy", "khóa", 14_500_000)],
}


@dataclass
class Line:
    code: str
    name: str
    unit: str
    qty: int
    price: int
    rate: str
    nature: int = 1

    @property
    def amount(self) -> int:
        return self.qty * self.price

    @property
    def tax(self) -> int:
        return tax_of(self.amount, self.rate)


@dataclass
class Invoice:
    key: str
    tax_code: str
    symbol: str
    number: int
    day: date
    lines: list[Line]
    buyer: str = BUYER
    related: tuple[int, str] | None = None  # (1 replaces | 2 adjusts, key)
    style: str = "plain"
    file: str = ""

    @property
    def net(self) -> int:
        return sum(x.amount for x in self.lines)

    @property
    def tax(self) -> int:
        """Header total: tax is computed once per rate."""
        rates = {x.rate for x in self.lines}
        return sum(tax_of(sum(x.amount for x in self.lines if x.rate == r), r) for r in rates)

    @property
    def label(self) -> str:
        return f"1{self.symbol}-{self.number:08d}"


@dataclass
class Row:
    code: str
    symbol: str
    number: object
    day: date
    text: str
    net: object
    tax: object
    key: str
    note: str = ""


@dataclass(frozen=True)
class Policy:
    """The right rules; every near miss flips one of them."""

    notice: bool = True
    first_day_new_rate: bool = True
    original_date: bool = True
    skip_gift_lines: bool = True
    replacement: bool = True
    replacement_needs_row: bool = False
    replaced_same_seller: bool = True
    twins_by_seller: bool = True
    adjustment_cancels: bool = False
    seller_dates: bool = True
    seller_suffix: bool = True
    check_seller: bool = True
    check_buyer: bool = True
    tolerance: int = TOLERANCE
    tax_from_ledger: bool = False
    late_order: bool = False
    duplicates: bool = True
    drop_leading_zero: bool = True


def tax_of(amount: int, rate: str) -> int:
    if not rate.endswith("%"):
        return 0
    cents = abs(amount) * int(rate[:-1])
    value = (cents + 50) // 100
    return value if amount >= 0 else -value


def items(group: str, rate: str, *amounts: int) -> list[Line]:
    return [Line(*GOODS[group][n % len(GOODS[group])][:3], q, GOODS[group][n % len(GOODS[group])][3], rate) for n, q in enumerate(amounts)]


def build():
    d = lambda day, month=9: date(2026, month, day)
    q = rng.randint
    t = TAX
    inv = [
        Invoice("a1", t["NCC-01"], "C26TAC", 1187, d(3), items("NL", "10%", q(900, 1900), q(400, 800)), style="padded"),
        Invoice("a2", t["NCC-02"], "C26THL", 2046, d(4), items("GI", "8%", q(1500, 3000), q(600, 1100))),
        Invoice("a3", t["NCC-04"], "C26TVT", 318, d(5), items("VC", "8%", 6, 4), style="message"),
        Invoice("d1", t["NCC-02"], "C26THL", 2051, d(6), items("GI", "8%", 1820)),
        Invoice("a4", t["NCC-03"], "C26TAA", 512, d(7), items("MI", "10%", q(90, 160), q(200, 420)), style="padded"),
        Invoice("a5", t["NCC-05"], "C26TAA", 512, d(8), items("MT", "10%", 5, 2)),
        Invoice("a6", t["NCC-01"], "C26TAC", 1203, d(9), items("NL", "10%", 1340)),
        Invoice("d2", t["NCC-02"], "C26THL", 2077, d(10), items("GI", "8%", 1920), related=(1, "d1")),
        Invoice("a9", OLD7, "C26TNH", 88, d(10), items("MI", "10%", 75, 310), style="bom"),
        Invoice("a8", t["NCC-06"], "C26TDT", 41, d(11), items("DT", "KCT", 1)),
        Invoice("a10", OLD7, "C26TNH", 93, d(11), items("MI", "10%", 60, 260), style="bom"),
        Invoice("a24", t["NCC-03"], "C26TSW", 640, d(11), items("MI", "10%", 118), style="padded"),
        Invoice("a13", t["NCC-05"] + "-002", "C26MPT", 1055, d(12), items("MT", "8%", 3), style="message"),
        Invoice("a14", t["NCC-01"], "C26TAC", 1219, d(14), items("NL", "8%", q(700, 1300))),
        Invoice("a15", t["NCC-01"], "C26TAC", 1226, d(15), items("NL", "8%", q(700, 1300), q(300, 500))),
        Invoice("d3", t["NCC-02"], "C26THL", 2103, d(16), items("GI", "8%", 1890), related=(1, "d2")),
        Invoice("a5r", t["NCC-05"], "C26TAA", 547, d(17), items("MT", "10%", 5, 3), related=(1, "a5")),
        Invoice("a6r", t["NCC-01"], "C26TAC", 1240, d(17), items("NL", "10%", 1390), related=(1, "a6"), style="padded"),
        Invoice("a16", t["NCC-04"], "C26TVT", 351, d(18), items("VC", "8%", 5), style="message"),
        Invoice("a12", t["NCC-02"], "C26THL", 2111, d(18), items("GI", "8%", q(900, 1500))),
        Invoice("a18", t["NCC-03"], "C26TSW", 655, d(19), items("MI", "10%", 84), buyer=BRANCH, style="padded"),
        Invoice("a3x", t["NCC-04"], "C26TVT", 360, d(21), items("VC", "8%", -1), related=(2, "a3"), style="message"),
        Invoice("a19", t["NCC-02"], "C26THL", 2138, d(21), items("GI", "8%", 1333, 777)),
        Invoice("a11", NEW7, "C26TNH", 2, d(22), items("MI", "10%", 70, 180), style="bom"),
        Invoice("a17", t["NCC-04"], "C26TVT", 366, d(23), items("VC", "10%", 3, 5), style="message"),
        Invoice("a20", t["NCC-02"], "C26THL", 2150, d(24), items("GI", "8%", q(1200, 2100))),
        Invoice("a21", t["NCC-09"], "C26TSR", 90217, d(25), items("NU", "5%", 1286), style="bom"),
        Invoice("a25", t["NCC-05"], "C26TAA", 561, d(25), items("MT", "10%", 2, 1)),
        Invoice("u2", t["NCC-03"], "C26TSW", 671, d(26), items("MI", "10%", 52), buyer=BRANCH, style="padded"),
        Invoice("u1", t["NCC-03"], "C26TSW", 679, d(28), items("MI", "10%", 131, 95), style="padded"),
        Invoice("u3", t["NCC-01"], "C26TAC", 1288, d(1, 10), items("NL", "8%", 980), style="padded"),
    ]
    v = {i.key: i for i in inv}
    v["a5"].lines.append(Line("VC-BD02", "Cước vận chuyển tuyến Bình Dương", "chuyến", 1, 2_140_000, "8%"))
    gift = GOODS["MI"][1]
    v["a25"].lines.append(Line(gift[0], "Dung môi vệ sinh khuôn (hàng khuyến mại, không thu tiền)", gift[2], 5, 0, "0%", 2))
    names = {
        "a1": "1C26TAC_00001187.xml", "a2": "hoadon_20260904.xml", "a3": "TDiep_VT_0509.xml", "d1": "C26THL-2051.xml", "a4": "1C26TAA_00000512.xml",
        "a5": "phu_tung_0809.xml", "a6": "C26TAC-1203.xml", "d2": "C26THL-2077.xml", "a9": "HDDT_88.xml", "a8": "hoc_phi_an_toan.xml", "a10": "HDDT_93.xml",
        "a24": "1C26TSW_00000640.xml", "a13": "TDiep_phu_tung_1209.xml", "a14": "C26TAC-1219.xml", "a15": "C26TAC-1226.xml", "d3": "C26THL-2103.xml",
        "a5r": "phu_tung_1709.xml", "a6r": "1C26TAC_00001240.xml", "a16": "TDiep_VT_1809.xml", "a12": "hoadon_20260918.xml", "a18": "1C26TSW_00000655.xml",
        "a3x": "TDiep_VT_2109.xml", "a19": "hoadon_20260921.xml", "a11": "HDDT_2.xml", "a17": "TDiep_VT_2309.xml", "a20": "hoadon_20260924.xml",
        "a21": "tien_nuoc_T9.xml", "a25": "phu_tung_2509.xml", "u2": "1C26TSW_00000671.xml", "u1": "1C26TSW_00000679.xml", "u3": "1C26TAC_00001288.xml",
    }
    for i in inv:
        i.file = names[i.key]
    # One message holds two invoices; two invoices were downloaded twice.
    v["a3x"].file = v["a17"].file = "TDiep_VT_thang9_cuoi.xml"

    def row(key: str, code: str, text: str, symbol=None, number=None, net=0, tax=0, note="") -> Row:
        i = v[key]
        return Row(code, symbol or f"1{i.symbol}", i.number if number is None else number, i.day, text, i.net + net, i.tax + tax, key, note)

    rows = [
        row("a1", "NCC-01", "Hạt nhựa PP, LDPE"),
        row("a2", "NCC-02", "Giấy kraft, bìa carton", number="00002046"),
        row("a3", "NCC-04", "Cước vận chuyển đầu tháng 9", number="318"),
        row("a4", "NCC-03", "Mực in, dung môi", number="00000512"),
        row("a5", "NCC-05", "Dao bế, trục in", net=-2_140_000, tax=-171_200, note="Đã nhận bản mới ngày 17/09"),
        Row("NCC-04", "1C26TVT", 329, d(9), "Cước vận chuyển bổ sung", 8_560_000, 684_800, ""),
        row("d2", "NCC-02", "Giấy kraft"),
        row("a9", "NCC-07", "Mực in, dung môi", number="00000088"),
        row("a8", "NCC-06", "Đào tạo an toàn vận hành máy"),
        row("a10", "NCC-07", "Mực in, dung môi", number="00000093"),
        row("a24", "NCC-03", "Mực in flexo", symbol="1C26TSV"),
        row("a13", "NCC-05", "Dao bế khuôn tròn"),
        row("a14", "NCC-01", "Hạt nhựa PP"),
        row("a15", "NCC-01", "Hạt nhựa PP, LDPE", symbol="1c26tac"),
        row("a5r", "NCC-05", "Dao bế, trục in (bản mới)", number="00000547"),
        row("a6r", "NCC-01", "Hạt nhựa PP (thay hóa đơn 1203)"),
        row("a2", "NCC-02", "Giấy, bìa carton", symbol="1c26 thl", number=2046, net=-1_000_000, tax=-80_000),
        row("a16", "NCC-04", "Cước vận chuyển tuyến Hải Phòng", note="Nhà cung cấp xác nhận thuế suất 8%"),
        row("a12", "NCC-08", "Giấy kraft"),
        row("a18", "NCC-03", "Mực in flexo"),
        row("a3x", "NCC-04", "Điều chỉnh giảm cước vận chuyển"),
        row("a19", "NCC-02", "Giấy kraft, bìa carton", tax=-TOLERANCE),
        row("a11", "NCC-07", "Mực in, dung môi"),
        row("a17", "NCC-04", "Cước vận chuyển", number="00000366"),
        row("a20", "NCC-02", "Giấy kraft", net=TOLERANCE + 1),
        row("a21", "NCC-09", "Nước sạch tháng 9", number="00090217"),
        row("a25", "NCC-05", "Dao bế, trục in", number="561"),
    ]
    typed = str(rows[25].net)  # two digits typed the wrong way round
    rows[25].net = int(typed[:2] + typed[3] + typed[2] + typed[4:])
    # One amount was typed as text, as in many real ledgers.
    rows[8].net = dots(rows[8].net)
    return inv, rows


def dots(n: int) -> str:
    return f"{n:,}".replace(",", ".")


INVOICES, ROWS = build()
KEY = {i.key: i for i in INVOICES}
COPIES = {"a17_copy": ("TDiep_VT_2309 (1).xml", "a17"), "u1_copy": ("1C26TSW_00000679 (1).xml", "u1")}


# ---------------------------------------------------------------- the rules


def judge(policy: Policy = Policy()):
    """Return per ledger row (result, code, tax) and the list of unrecorded invoices."""
    p = policy
    plain = lambda s: re.sub(r"\s", "", str(s)).upper()
    iso = lambda s: datetime.strptime(s, "%d/%m/%Y").date() if s else None

    def right_seller(code: str, i: Invoice) -> bool:
        got = i.tax_code if p.seller_suffix else i.tax_code[:10]
        for c, _, tax_code, start, end in SUPPLIERS:
            if c == code and got == tax_code and (not p.seller_dates or (not start or iso(start) <= i.day) and (not end or i.day <= iso(end))):
                return True
        return False

    recorded = {r.key for r in ROWS if r.key}
    replaced = set()
    for i in INVOICES:
        if i.related and (i.related[0] == 1 and p.replacement or i.related[0] == 2 and p.adjustment_cancels):
            if p.replacement_needs_row and i.key not in recorded:
                continue
            old = KEY[i.related[1]]
            replaced |= {x.key for x in INVOICES if (x.symbol, x.number) == (old.symbol, old.number) and (x.tax_code == old.tax_code or not p.replaced_same_seller)}

    def wrong_rate(i: Invoice) -> bool:
        day = KEY[i.related[1]].day if i.related and p.original_date else i.day
        new = p.notice and (day >= CHANGE if p.first_day_new_rate else day > CHANGE)
        table = {**RATES, **(NEW_RATES if new else {})}
        return any(x.rate != table[x.code[:2]] for x in i.lines if x.nature == 1 or not p.skip_gift_lines)

    out, used = [], set()
    for r in ROWS:
        found = [i for i in INVOICES if plain(r.symbol) == f"1{i.symbol}" and int(r.number) == i.number]
        if not p.drop_leading_zero:
            found = [i for i in found if str(r.number) == (f"{i.number:08d}" if i.style == "padded" else str(i.number))]
        if len(found) > 1:
            found = [i for i in found if right_seller(r.code, i)] if p.twins_by_seller else found[-1:]
        i = found[0] if found else None
        net = int(str(r.net).replace(".", ""))
        if i is None:
            out.append(("LOAI", "KHONG_CO_XML", 0))
            continue
        errors = []
        if p.duplicates and i.key in used:
            errors.append("TRUNG_DONG")
        used.add(i.key)
        if p.check_seller and not right_seller(r.code, i):
            errors.append("SAI_MST_BAN")
        if p.check_buyer and i.buyer != BUYER:
            errors.append("SAI_MST_MUA")
        if i.key in replaced:
            errors.append("DA_BI_THAY_THE")
        if wrong_rate(i):
            errors.append("SAI_THUE_SUAT")
        if abs(net - i.net) > p.tolerance or abs(r.tax - i.tax) > p.tolerance:
            errors.append("LECH_SO_TIEN")
        if errors:
            out.append(("LOAI", errors[-1] if p.late_order else errors[0], 0))
        else:
            out.append(("HOP_LE", "", r.tax if p.tax_from_ledger else i.tax))
    missing = [i.label for i in INVOICES if FIRST <= i.day <= LAST and (i.buyer == BUYER or not p.check_buyer) and i.key not in replaced and i.key not in used]
    return out, sorted(missing)


# ---------------------------------------------------------------- XML files

ADDRESS = "Lô C7, Khu công nghiệp Tân Phú Trung 3, Thành phố Hồ Chí Minh"


def tag(name: str, value) -> str:
    return f"<{name}>{escape(str(value))}</{name}>"


def invoice_xml(i: Invoice, noise: random.Random) -> str:
    """One <HDon> in the structure used for Vietnamese electronic invoices."""
    padded, decimals = i.style == "padded", i.style in ("bom", "message")
    money = (lambda n: f"{n}.0000") if decimals else str
    number = lambda n: f"{n:08d}" if padded else str(n)
    related = ""
    if i.related:
        old = KEY[i.related[1]]
        related = "<TTHDLQuan>" + tag("TCHDon", i.related[0]) + tag("LHDCLQuan", 1) + tag("KHMSHDCLQuan", 1) + tag("KHHDCLQuan", old.symbol)
        related += tag("SHDCLQuan", number(old.number)) + tag("NLHDCLQuan", old.day.isoformat()) + "</TTHDLQuan>"
    kind = {None: "Hóa đơn giá trị gia tăng", 1: "Hóa đơn giá trị gia tăng (thay thế)", 2: "Hóa đơn giá trị gia tăng (điều chỉnh)"}[i.related and i.related[0]]
    head = tag("PBan", "2.0.1") + tag("THDon", kind) + tag("KHMSHDon", 1) + tag("KHHDon", i.symbol) + tag("SHDon", number(i.number)) + tag("NLap", i.day.isoformat())
    head += tag("DVTTe", "VND") + tag("TGia", 1) + tag("HTTToan", "TM/CK") + related
    name = SELLER.get(i.tax_code[:10], "")
    if "-" in i.tax_code:
        name = "Chi nhánh Đồng Nai - " + name
    buyer = COMPANY if i.buyer == BUYER else "Chi nhánh Long An - " + COMPANY
    lines = ""
    for n, x in enumerate(i.lines, 1):
        lines += "<HHDVu>" + tag("TChat", x.nature) + tag("STT", n) + tag("MHHDVu", x.code) + tag("THHDVu", x.name) + tag("DVTinh", x.unit) + tag("SLuong", x.qty)
        lines += tag("DGia", money(x.price)) + tag("ThTien", money(x.amount)) + tag("TSuat", x.rate) + "</HHDVu>"
    sums = ""
    for rate in dict.fromkeys(x.rate for x in i.lines):
        part = sum(x.amount for x in i.lines if x.rate == rate)
        sums += "<LTSuat>" + tag("TSuat", rate) + tag("ThTien", money(part)) + tag("TThue", money(tax_of(part, rate))) + "</LTSuat>"
    total = "<TToan><THTTLTSuat>" + sums + "</THTTLTSuat>" + tag("TgTCThue", money(i.net)) + tag("TgTThue", money(i.tax)) + tag("TgTTTBSo", money(i.net + i.tax)) + "</TToan>"
    body = "<NDHDon><NBan>" + tag("Ten", name) + tag("MST", i.tax_code) + "</NBan><NMua>" + tag("Ten", buyer) + tag("MST", i.buyer) + tag("DChi", ADDRESS) + "</NMua>"
    body += f"<DSHHDVu>{lines}</DSHHDVu>{total}</NDHDon>"
    blob = base64.b64encode(noise.randbytes(96)).decode()
    sign = f'<DSCKS><NBan><Signature xmlns="http://www.w3.org/2000/09/xmldsig#"><SignatureValue>{blob}</SignatureValue></Signature></NBan></DSCKS>'
    code = tag("MCCQT", noise.randbytes(17).hex().upper())
    return f'<HDon><DLHDon Id="data"><TTChung>{head}</TTChung>{body}</DLHDon>{code}{sign}</HDon>'


def xml_files() -> dict[str, bytes]:
    noise, files = random.Random(SEED + 1), {}
    grouped: dict[str, list[Invoice]] = {}
    for i in INVOICES:
        grouped.setdefault(i.file, []).append(i)
    for name, group in grouped.items():
        body = "".join(invoice_xml(i, noise) for i in group)
        if group[0].style == "message":
            body = "<TDiep><TTChung>" + tag("PBan", "2.0.1") + tag("MLTDiep", 200) + tag("SLuong", len(group)) + f"</TTChung><DLieu>{body}</DLieu></TDiep>"
        head = '<?xml version="1.0" encoding="UTF-8"?>'
        if group[0].style == "plain":
            data = etree.tostring(etree.fromstring(body), pretty_print=True, encoding="unicode")
            files[name] = (head + "\n" + data).encode()
        else:
            files[name] = (b"\xef\xbb\xbf" if group[0].style == "bom" else b"") + (head + body).encode()
    for name, key in COPIES.values():
        body = invoice_xml(KEY[key], random.Random(SEED + 2))
        files[name] = ('<?xml version="1.0" encoding="UTF-8"?>' + body).encode()
    return files


# ---------------------------------------------------------------- ledger

THIN = Side(style="thin", color="9AA5B1")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def ledger() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tháng 09-2026"
    for ref, text, size in (("A1:J1", "BẢNG KÊ HÓA ĐƠN, CHỨNG TỪ HÀNG HÓA, DỊCH VỤ MUA VÀO", 14), ("A2:J2", f"{COMPANY} · Mã số thuế {BUYER}", 11), ("A3:J3", "Kỳ tính thuế: tháng 09 năm 2026", 11)):
        ws.merge_cells(ref)
        c = ws[ref[:2]]
        c.value, c.font, c.alignment = text, Font(name="Times New Roman", size=size, bold=size == 14), Alignment(horizontal="center")
    names = {c: n for c, n, *_ in SUPPLIERS}
    heads = ["STT", "Mã NCC", "Tên nhà cung cấp", "Ký hiệu", "Số hóa đơn", "Ngày hóa đơn", "Nội dung", "Tiền chưa thuế", "Tiền thuế GTGT", "Ghi chú"]
    lines = [[n, r.code, names[r.code], r.symbol, r.number, datetime(r.day.year, r.day.month, r.day.day), r.text, r.net, r.tax, r.note or None] for n, r in enumerate(ROWS, 1)]
    end = 5 + len(lines)
    lines.append(["Tổng cộng", None, None, None, None, None, None, f"=SUM(H6:H{end})", f"=SUM(I6:I{end})", None])
    for r, line in enumerate([heads, *lines], 5):
        for c, value in enumerate(line, 1):
            cell = ws.cell(r, c, value)
            cell.font = Font(name="Times New Roman", size=11, bold=r in (5, end + 1))
            cell.border = BOX
            if r == 5:
                cell.fill = PatternFill("solid", fgColor="E2ECD9")
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            elif c == 6:
                cell.number_format = "dd/mm/yyyy"
            elif c in (8, 9):
                cell.number_format = "#,##0"
                cell.alignment = Alignment(horizontal="right")
    ws.merge_cells(start_row=end + 1, start_column=1, end_row=end + 1, end_column=7)
    for col, width in zip("ABCDEFGHIJ", (6, 9, 42, 11, 12, 13, 34, 16, 15, 36)):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A6"
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    ws.page_setup.orientation, ws.page_setup.paperSize, ws.page_setup.fitToHeight = "landscape", 9, 0
    wb.properties.creator = wb.properties.lastModifiedBy = "Phòng Kế toán"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


XCU = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="OOXMLRecalcMode" oor:op="fuse"><value>0</value></prop></item>
</oor:items>"""


def docker(image: str, script: str, folder: Path) -> None:
    cmd = ["docker", "run", "--rm", "--network", "none", "--platform", "linux/amd64", "-v", f"{folder}:/w", "--entrypoint", "bash", image, "-c", script]
    done = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=300)
    if done.returncode:
        sys.exit(done.stdout + done.stderr)


def recalculate(data: bytes) -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        (root / "p/user").mkdir(parents=True)
        (root / "p/user/registrymodifications.xcu").write_text(XCU, encoding="utf-8")
        (root / "a.xlsx").write_bytes(data)
        docker(VERIFIER_BASE, "soffice -env:UserInstallation=file:///w/p --headless --convert-to xlsx --outdir /w/out /w/a.xlsx", root)
        return (root / "out/a.xlsx").read_bytes()


def with_cached_values(raw: bytes, computed: bytes) -> bytes:
    """Store the computed result next to every formula, as Excel does, and fix all time stamps."""
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    values, out = openpyxl.load_workbook(io.BytesIO(computed), data_only=True), io.BytesIO()
    names = values.sheetnames
    with zipfile.ZipFile(io.BytesIO(raw)) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = src.read(item)
            sheet = re.fullmatch(r"xl/worksheets/sheet(\d+)\.xml", item.filename)
            if sheet:
                root = etree.fromstring(data)
                for cell in root.iter(f"{ns}c"):
                    if cell.find(f"{ns}f") is not None:
                        for v in cell.findall(f"{ns}v"):
                            cell.remove(v)
                        cell.attrib.pop("t", None)
                        etree.SubElement(cell, f"{ns}v").text = str(values[names[int(sheet[1]) - 1]][cell.get("r")].value)
                data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            if item.filename == "docProps/core.xml":
                data = re.sub(rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", b"2026-10-05T03:20:00Z", data)
            if item.filename == "docProps/app.xml":
                data = re.sub(rb"<Application>.*</AppVersion>", b"<Application>Microsoft Excel</Application><AppVersion>16.0300</AppVersion>", data)
            info = zipfile.ZipInfo(item.filename, (2026, 10, 5, 10, 20, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            dst.writestr(info, data)
    return out.getvalue()


# ---------------------------------------------------------------- policy document


def policy_html() -> str:
    tags = [
        ("KHMSHDon, KHHDon", "Mẫu số (1) và ký hiệu hóa đơn (ví dụ C26TAB)"),
        ("SHDon", "Số hóa đơn"),
        ("NLap", "Ngày lập hóa đơn, dạng năm-tháng-ngày"),
        ("TTHDLQuan", "Thông tin hóa đơn liên quan, chỉ có ở hóa đơn thay thế hoặc điều chỉnh"),
        ("TCHDon", "Tính chất, nằm trong TTHDLQuan: 1 là thay thế, 2 là điều chỉnh"),
        ("KHMSHDCLQuan, KHHDCLQuan, SHDCLQuan, NLHDCLQuan", "Mẫu số, ký hiệu, số và ngày lập của hóa đơn bị thay thế hoặc được điều chỉnh"),
        ("NBan / MST, NMua / MST", "Mã số thuế người bán, mã số thuế người mua"),
        ("TChat (trong HHDVu)", "Tính chất của dòng hàng: 1 là hàng hóa, dịch vụ; 2 là khuyến mại; 3 là chiết khấu; 4 là ghi chú"),
        ("MHHDVu, TSuat", "Mã hàng theo danh mục của Công ty; thuế suất của dòng hàng (KCT là không chịu thuế)"),
        ("TgTCThue, TgTThue", "Tổng tiền chưa thuế, tổng tiền thuế của hóa đơn"),
    ]
    codes = [
        ("KHONG_CO_XML", "Không có hóa đơn XML nào ghép được với dòng (Điều 3)"),
        ("TRUNG_DONG", "Hóa đơn ghép được với dòng này đã được ghép với một dòng có STT nhỏ hơn, dù dòng trước hợp lệ hay không"),
        ("SAI_MST_BAN", "Mã số thuế người bán không đúng (Điều 4)"),
        ("SAI_MST_MUA", "Mã số thuế người mua không đúng (Điều 4)"),
        ("DA_BI_THAY_THE", "Hóa đơn đã bị hóa đơn khác thay thế (Điều 5)"),
        ("SAI_THUE_SUAT", "Có dòng hàng sai thuế suất (Điều 7)"),
        ("LECH_SO_TIEN", "Số tiền trên bảng kê lệch với hóa đơn (Điều 8)"),
    ]
    row = lambda cells, el="td": "<tr>" + "".join(f"<{el}>{c}</{el}>" for c in cells) + "</tr>"
    return f"""<!doctype html><html lang="vi"><head><meta charset="utf-8"><title>Quy định kiểm tra hóa đơn điện tử đầu vào</title><style>
@page{{size:A4;margin:18mm 20mm 18mm 24mm}} body{{font-family:"Liberation Serif",serif;font-size:11.5pt;line-height:1.38;margin:0}}
h1{{font-size:14.5pt;text-align:center;margin:10pt 0 2pt}} h2{{font-size:12.5pt;margin:12pt 0 5pt}} .sub{{text-align:center;margin:0 0 10pt}}
p{{margin:0 0 6.5pt;text-align:justify}} .co{{font-weight:bold;margin:0}} .page{{break-before:page}} .sign{{margin-top:12pt;text-align:right}}
table{{border-collapse:collapse;width:100%;margin:2pt 0 8pt;font-size:10.8pt}} td,th{{border:0.7pt solid #555;padding:2.6pt 5pt;text-align:left;vertical-align:top}}
th{{background:#eee}} .c td:first-child,.c th:first-child{{text-align:center;width:9%}} tr,.whole{{break-inside:avoid}}</style></head><body>
<p class="co">{COMPANY.upper()}</p><p>Số: 08/QĐ-TTP</p>
<h1>QUY ĐỊNH KIỂM TRA HÓA ĐƠN ĐIỆN TỬ ĐẦU VÀO</h1><p class="sub">Áp dụng từ kỳ tính thuế tháng 01/2026</p>
<p><b>Điều 1. Căn cứ kiểm tra.</b> Tệp XML là hóa đơn gốc. Mọi thông tin của hóa đơn lấy từ các thẻ XML nêu ở Phụ lục A, không lấy từ tên tệp. Một tệp có thể chứa nhiều hóa đơn; một hóa đơn nằm ở nhiều tệp vẫn chỉ là một hóa đơn. Ghi chú trong bảng kê không làm thay đổi kết quả kiểm tra.</p>
<p><b>Điều 2. Nhận diện hóa đơn.</b> Một hóa đơn được xác định bằng ba thông tin: mã số thuế người bán, ký hiệu và số hóa đơn. Hai người bán khác nhau có thể dùng cùng ký hiệu và cùng số hóa đơn. Trong bảng kê, ký hiệu ghi liền mẫu số và ký hiệu, ví dụ 1C26TAB. Khi so ký hiệu, không phân biệt chữ hoa với chữ thường và bỏ qua khoảng trắng; khi so số hóa đơn, bỏ qua các chữ số 0 ở đầu.</p>
<p><b>Điều 3. Ghép bảng kê với hóa đơn.</b> Mỗi dòng của bảng kê được ghép với hóa đơn XML có cùng ký hiệu và cùng số hóa đơn. Nếu có hóa đơn của hai người bán cùng khớp thì lấy hóa đơn của người bán có mã số thuế đúng với mã NCC của dòng đó.</p>
<p><b>Điều 4. Mã số thuế.</b> Mã số thuế người bán trên hóa đơn phải là mã số thuế của mã NCC ghi ở dòng bảng kê, tra trong danh mục nhà cung cấp và còn hiệu lực vào ngày lập hóa đơn (ô ngày để trống là không giới hạn; ngày đầu và ngày cuối đều còn hiệu lực). Mã số thuế người mua phải là {BUYER}. Khi so phải đủ cả phần đuôi chi nhánh: 0123456789 và 0123456789-001 là hai mã số thuế khác nhau.</p>
<p><b>Điều 5. Hóa đơn thay thế.</b> Hóa đơn bị thay thế không còn giá trị khấu trừ, kể cả khi hóa đơn thay thế nó chưa được ghi vào bảng kê. Hóa đơn thay thế được xét như hóa đơn thường và cũng có thể bị một hóa đơn khác thay thế. Hóa đơn thay thế và hóa đơn bị thay thế luôn của cùng một người bán.</p>
<p><b>Điều 6. Hóa đơn điều chỉnh.</b> Số tiền trên hóa đơn điều chỉnh là phần tăng (số dương) hoặc phần giảm (số âm). Hóa đơn được điều chỉnh vẫn còn giá trị. Hai hóa đơn là hai dòng riêng của bảng kê và được xét riêng.</p>
<p><b>Điều 7. Thuế suất.</b> Mỗi dòng hàng có TChat bằng 1 phải có thuế suất đúng với nhóm hàng của nó trong Phụ lục B vào ngày lập hóa đơn; riêng hóa đơn thay thế và hóa đơn điều chỉnh thì xét thuế suất vào ngày ghi ở thẻ NLHDCLQuan. Nhóm hàng là hai chữ cái đầu của mã hàng. Dòng có TChat khác 1 không phải xét. Một dòng hàng sai thuế suất thì cả hóa đơn sai thuế suất.</p>
<p><b>Điều 8. Số tiền.</b> Tiền chưa thuế và tiền thuế trên bảng kê được so với thẻ TgTCThue và TgTThue. Mỗi số được phép lệch nhiều nhất {TOLERANCE} đồng; lệch đúng {TOLERANCE} đồng vẫn là khớp.</p>
<p><b>Điều 9. Kết luận.</b> Dòng không có lỗi nào là HOP_LE và được khấu trừ đúng số tiền ở thẻ TgTThue của hóa đơn (không lấy số trên bảng kê). Dòng có lỗi là LOAI và được khấu trừ 0 đồng. Dòng có nhiều lỗi chỉ ghi một mã lỗi, là mã đứng trước trong bảng sau:</p>
<table class="c whole">{row(("Thứ tự", "Mã lỗi", "Trường hợp"), "th")}{"".join(row((n, f"<b>{a}</b>", b)) for n, (a, b) in enumerate(codes, 1))}</table>
<p><b>Điều 10. Hóa đơn chưa ghi sổ.</b> Là hóa đơn XML thỏa mãn cả bốn điều kiện: ngày lập nằm trong kỳ tính thuế; mã số thuế người mua đúng; không bị hóa đơn khác thay thế; không được ghép với dòng nào của bảng kê.</p>
<h2>Phụ lục A. Các thẻ XML dùng để kiểm tra</h2>
<table>{row(("Thẻ", "Ý nghĩa"), "th")}{"".join(row((f"<b>{a}</b>", b)) for a, b in tags)}</table>
<h2>Phụ lục B. Thuế suất theo nhóm hàng</h2>
<table class="c">{row(("Nhóm", "Hàng hóa, dịch vụ", "Thuế suất"), "th")}{"".join(row((f"<b>{g}</b>", GROUPS[g], RATES[g] + (" (không chịu thuế)" if RATES[g] == "KCT" else ""))) for g in RATES)}</table>
<p class="sign"><b>KẾ TOÁN TRƯỞNG</b><br>(đã ký)<br>Lưu Thị Bích Hợp</p>
<p class="co page">{COMPANY.upper()}</p><p>Số: 31/TB-TTP</p>
<h1>THÔNG BÁO</h1><p class="sub">Về việc thay đổi thuế suất tại Phụ lục B của Quy định số 08/QĐ-TTP<br>Ngày 10/09/2026</p>
<p>Từ ngày <b>15/09/2026</b> (tính cả ngày này), thuế suất của hai nhóm hàng thay đổi như sau:</p>
<table class="c">{row(("Nhóm", "Hàng hóa, dịch vụ", "Đến hết ngày 14/09/2026", "Từ ngày 15/09/2026"), "th")}{"".join(row((f"<b>{g}</b>", GROUPS[g], RATES[g], NEW_RATES[g])) for g in NEW_RATES)}</table>
<p>Các nhóm hàng khác giữ nguyên thuế suất. Các điều khác của Quy định số 08/QĐ-TTP không thay đổi.</p>
<p class="sign"><b>KẾ TOÁN TRƯỞNG</b><br>(đã ký)<br>Lưu Thị Bích Hợp</p>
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
        docker(ENV_BASE, "python3 /w/a.py", root)
        return re.sub(rb"D:\d{14}\+00'00'", b"D:20260910000000+00'00'", (root / "a.pdf").read_bytes())


# ---------------------------------------------------------------- output


def write_output(folder: Path, policy: Policy = Policy()) -> None:
    rows, missing = judge(policy)
    folder.mkdir(parents=True, exist_ok=True)
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["stt", "ket_qua", "ma_ly_do", "thue_khau_tru"])
    w.writerows([n, *r] for n, r in enumerate(rows, 1))
    (folder / "doi_chieu.csv").write_text(out.getvalue(), encoding="utf-8")
    answer = {"so_dong_hop_le": sum(r[0] == "HOP_LE" for r in rows), "tong_thue_khau_tru": sum(r[2] for r in rows), "chua_ghi_so": missing}
    (folder / "answer.json").write_text(json.dumps(answer, ensure_ascii=False) + "\n", encoding="utf-8")


def gold() -> dict:
    rows, missing = judge()
    return {
        "dong": {str(n): dict(zip(("ket_qua", "ma_ly_do", "thue_khau_tru"), r)) for n, r in enumerate(rows, 1)},
        "answer": {"so_dong_hop_le": sum(r[0] == "HOP_LE" for r in rows), "tong_thue_khau_tru": sum(r[2] for r in rows), "chua_ghi_so": missing},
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
timeout_sec = 120.0
environment_mode = "separate"
network_mode = "no-network"
"""


def main() -> None:
    files, goc = HERE / "environment/files", HERE / "tests/goc"
    for folder in (files, goc):
        shutil.rmtree(folder, ignore_errors=True)
        (folder / "hoa_don").mkdir(parents=True)
    raw = ledger()
    (files / "bang_ke_mua_vao.xlsx").write_bytes(with_cached_values(raw, recalculate(raw)))
    (files / "quy_dinh_kiem_tra.pdf").write_bytes(html_to_pdf(policy_html()))
    for name, data in xml_files().items():
        (files / "hoa_don" / name).write_bytes(data)
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["ma_ncc", "ten_ncc", "ma_so_thue", "hieu_luc_tu", "hieu_luc_den"])
    w.writerows(SUPPLIERS)
    (files / "nha_cung_cap.csv").write_text(out.getvalue(), encoding="utf-8")
    shutil.copytree(files, goc, dirs_exist_ok=True)
    write_output(HERE / "solution/ket_qua")
    (HERE / "tests/gold.json").write_text(json.dumps(gold(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (HERE / "task.toml").write_text(TASK_TOML, encoding="utf-8")
    (HERE / "environment/Dockerfile").write_text(f"FROM {ENV_BASE}\nCOPY files/ /app/files/\nRUN mkdir -p /app/output\n", encoding="utf-8")
    (HERE / "tests/Dockerfile").write_text(f"FROM {VERIFIER_BASE}\nCOPY . /tests/\n", encoding="utf-8")
    print("đã tạo", NAME)


if __name__ == "__main__":
    main()
