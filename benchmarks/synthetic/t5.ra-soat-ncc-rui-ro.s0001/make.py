#!/usr/bin/env python3
"""Sinh bài t5.ra-soat-ncc-rui-ro: danh mục nhà cung cấp, hộp thư, hai tệp PDF, đáp án và lời giải.

Chạy:  uv run --with reportlab --with matplotlib make.py
Đáp án luôn được tính từ dữ liệu bên dưới theo các điều của QT-07, không gõ tay.
"""

import json
import random
from pathlib import Path

import matplotlib
from reportlab import rl_config
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table

HERE = Path(__file__).resolve().parent
RNG = random.Random(412)
rl_config.invariant = 1  # Cùng đầu vào thì cùng tệp PDF.

COMPANY = "Công ty Cổ phần Thiết bị bếp Hoàng Kim Phát"
DOMAIN = "hoangkimphat.example"
OK, WAIT, STOP = "Đã duyệt", "Chờ thẩm định", "Ngừng giao dịch"
RULE = {"A": STOP, "B": WAIT}  # QT-07, Điều 2.


def tax_codes():
    """Mã số thuế 10 chữ số cố ý sai chữ số kiểm tra, nên không trùng doanh nghiệp có thật nào."""
    seen = []
    while True:
        code = "".join(RNG.choice("0123456789") for _ in range(10))
        weights = (31, 29, 23, 19, 17, 13, 7, 5, 3)
        valid = 10 - sum(int(digit) * weight for digit, weight in zip(code, weights)) % 11
        near = any(sum(a != b for a, b in zip(code, other)) < 5 for other in seen)
        if code[0] in "03468" and int(code[9]) != valid and not near:
            seen.append(code)
            yield code


CODE = tax_codes()


def swap(code, at):
    return code[:at] + code[at + 1] + code[at] + code[at + 2:]


def pick_swap(code):
    """Đổi chỗ hai chữ số khác nhau nằm cạnh nhau ở giữa mã."""
    at = next(n for n in (5, 6, 4, 3) if code[n] != code[n + 1])
    return swap(code, at)


T = {key: next(CODE) for key in ("thep", "lanh", "su", "kinh", "nhua_ngung", "da", "go", "nhua_moi",
                                 "den", "keo", "khoi", "khoa", "in", "vai")}
T["su_khac"] = pick_swap(T["su"])

SUPPLIERS = {  # Các nhà cung cấp có vai trò trong bài: mã, tên, mã số thuế, trạng thái đang có.
    105: ("Công ty TNHH Keo dán Bách Việt Tín", T["keo"], STOP),
    109: ("Công ty TNHH Inox Phú Tường Khang", T["thep"], OK),
    114: ("Công ty TNHH Bao bì Minh Khoa Nguyên", T["khoa"], OK),
    117: ("Công ty CP Gốm sứ Bạch Liên Hoa", T["su"], OK),
    122: ("Công ty TNHH Cơ điện lạnh Trường Phát Lộc", T["lanh"], OK),
    126: ("Công ty TNHH Nhựa Đông An Khê", T["nhua_ngung"], STOP),
    131: ("Công ty CP Kính Đại Cát Lâm", T["kinh"], OK),
    137: ("Công ty TNHH Bếp từ Quang Hải Đăng", T["da"], OK),
    141: ("Công ty TNHH Bao bì Minh Khôi Nguyên", T["khoi"], OK),
    143: ("Công ty TNHH Gỗ Thiên Mộc Sơn", T["go"], WAIT),
    146: ("Công ty TNHH In ấn Hồng Hạc Vân", T["in"], WAIT),
    149: ("Công ty TNHH Nhựa Tân Hưng Phát", next(CODE), OK),
    152: ("Công ty CP Đèn Nhật Quang Huy", T["den"], OK),
    154: ("CN Công ty CP Kính Đại Cát Lâm", T["kinh"] + "-001", OK),
}
NOTICE = {  # Danh sách của cơ quan thuế như bản in: tên, mã số thuế, ngày ghi nhận.
    "A": [
        ("Công ty TNHH Inox Phú Tường Khang", T["thep"], "16/11/2026"),
        ("Công ty CP Gốm sứ Bạch Liên Hoa", T["su_khac"], "16/11/2026"),
        ("Công ty TNHH Điện lạnh Sao Phương Bắc", T["lanh"], "17/11/2026"),
        ("Công ty CP Kính Đại Cát Lâm", T["kinh"], "19/11/2026"),
        ("Công ty TNHH Nhựa Đông An Khê", T["nhua_ngung"], "20/11/2026"),
        ("Công ty TNHH Bếp từ Quang Hải Đăng", T["da"], "24/11/2026"),
        ("Công ty TNHH Nhựa Tân Hưng Phú", T["nhua_moi"], "25/11/2026"),
        ("Công ty TNHH Gỗ Thiên Mộc Sơn", T["go"], "27/11/2026"),
    ],
    "B": [
        ("Công ty CP Đèn Nhật Quang Huy", T["den"], "18/11/2026"),
        ("Công ty TNHH Keo dán Bách Việt Tín", T["keo"], "23/11/2026"),
        ("Công ty TNHH Bao bì Minh Khoa Nguyên", T["khoi"], "25/11/2026"),
        ("Công ty TNHH Vải bạt Lam Sơn Hà", T["vai"], "30/11/2026"),
        ("Công ty TNHH In ấn Hồng Hạc Vân", T["in"], "01/12/2026"),
    ],
}
CORRECTION = ("B", 3, T["khoa"])  # Thư 08/12: mục, số dòng, mã số thuế đúng.
EXCEPTION = (137, WAIT)  # Thư 08/12: chỉ áp cho một nhà cung cấp.
TOTAL = range(101, 159)  # 58 nhà cung cấp: trang 1 có 50 dòng, trang 2 có 8 dòng.

KINDS = ["Công ty TNHH", "Công ty CP", "DNTN"]
TRADES = ["Inox", "Thủy tinh", "Bao bì", "Cơ khí", "Vận tải", "Nhôm kính", "Sơn", "Dây điện", "Cao su", "Ốc vít", "Đá ốp", "Kho bãi", "Gia vị", "Thép tấm", "Vòi nước"]
FIRST = ["An", "Bảo", "Cát", "Đức", "Gia", "Hải", "Hưng", "Khánh", "Lâm", "Long", "Nam", "Ngọc", "Phúc", "Thái", "Tiến", "Vĩnh", "Xuân"]
SECOND = ["Bình", "Cường", "Điền", "Giang", "Hòa", "Kiên", "Lạc", "Mỹ", "Nghĩa", "Phong", "Quý", "Sang", "Trí", "Uyên", "Vinh"]
THIRD = ["Châu", "Dương", "Hạnh", "Khoa", "Linh", "Nhân", "Oanh", "Phước", "Tâm", "Thư", "Trung", "Tùng", "Yên"]
FAMILY = ["Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Vũ", "Đặng", "Bùi", "Đỗ", "Hồ", "Ngô", "Dương"]
MIDDLE = ["Văn", "Thị", "Đức", "Minh", "Hữu", "Ngọc", "Quang", "Thu"]
GIVEN = ["An", "Bích", "Cường", "Dung", "Giang", "Hạnh", "Khải", "Lan", "Mai", "Nam", "Oanh", "Phú", "Quân", "Sơn", "Thảo", "Uyên", "Vinh", "Yến"]
STREETS = ["Lê Lợi", "Trần Phú", "Hùng Vương", "Bà Triệu", "Lý Thường Kiệt", "Nguyễn Trãi", "Phan Chu Trinh", "Quang Trung"]
WARDS = ["An Khê", "Bình Minh", "Cửa Sông", "Hải Đông", "Phú Lộc", "Tân Mỹ"]


def catalogue():
    rows, names = [], {name for name, _, _ in SUPPLIERS.values()}
    for number in TOTAL:
        if number in SUPPLIERS:
            name, code, status = SUPPLIERS[number]
        else:
            name = None
            while name is None or name in names:
                name = " ".join(RNG.choice(part) for part in (KINDS, TRADES, FIRST, SECOND, THIRD))
            names.add(name)
            code, status = next(CODE), RNG.choices([OK, WAIT, STOP], weights=[8, 1, 1])[0]
        person = " ".join(RNG.choice(part) for part in (FAMILY, MIDDLE, GIVEN))
        address = f"{RNG.randint(2, 480)} {RNG.choice(STREETS)}, P. {RNG.choice(WARDS)}"
        rows.append({"id": f"NCC-{number}", "name": name, "tax_code": code, "representative": person, "address": address, "status": status})
    return rows


def review(rows, correct=True, exception=True):
    """Áp QT-07 lên danh mục: trả về các trạng thái phải đổi và các mã số thuế không khớp nhà cung cấp nào."""
    changes, missing = {}, []
    for part, lines in NOTICE.items():
        for number, (_, code, _) in enumerate(lines, 1):
            if correct and (part, number) == CORRECTION[:2]:
                code = CORRECTION[2]
            found = [row for row in rows if row["tax_code"][:10] == code]  # Điều 1 và Điều 3.
            if not found:
                missing.append(code)  # Điều 5.
            for row in found:
                status = RULE[part]
                if exception and row["id"] == f"NCC-{EXCEPTION[0]}":
                    status = EXCEPTION[1]
                if row["status"] not in (STOP, status):  # Điều 4.
                    changes[row["id"]] = status
    return changes, missing


def fonts():
    folder = Path(matplotlib.get_data_path()) / "fonts/ttf"
    for family, stem in (("Sans", "DejaVuSans"), ("Serif", "DejaVuSerif")):
        pdfmetrics.registerFont(TTFont(family, folder / f"{stem}.ttf"))
        pdfmetrics.registerFont(TTFont(f"{family}-Bold", folder / f"{stem}-Bold.ttf"))
        pdfmetrics.registerFontFamily(family, normal=family, bold=f"{family}-Bold", italic=family, boldItalic=f"{family}-Bold")


def pdf(path, title, author, story):
    path.parent.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=56, rightMargin=56, topMargin=48, bottomMargin=48,
                      title=title, author=author).build(story)


def notice(path):
    small = ParagraphStyle("small", fontName="Serif", fontSize=10, leading=14, alignment=TA_CENTER)
    title = ParagraphStyle("title", fontName="Serif-Bold", fontSize=13.5, leading=20, alignment=TA_CENTER, spaceBefore=14, spaceAfter=8)
    body = ParagraphStyle("body", fontName="Serif", fontSize=10.5, leading=16, spaceAfter=9)
    head = ParagraphStyle("head", fontName="Serif-Bold", fontSize=11, leading=16, spaceBefore=6, spaceAfter=7)

    def table(lines):
        cells = [["STT", "Tên doanh nghiệp", "Mã số thuế", "Ngày ghi nhận"]]
        cells += [[str(n), *line] for n, line in enumerate(lines, 1)]
        return Table(cells, colWidths=[36, 245, 100, 102], rowHeights=24, style=[
            ("FONT", (0, 0), (-1, 0), "Serif-Bold", 9.5), ("FONT", (0, 1), (-1, -1), "Serif", 10),
            ("GRID", (0, 0), (-1, -1), 0.6, "#555555"), ("BACKGROUND", (0, 0), (-1, 0), "#e6e6e6"),
            ("ALIGN", (0, 0), (0, -1), "CENTER"), ("ALIGN", (2, 0), (3, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")])

    pdf(path, "Thông báo số 412/TB-CT", "Thuế tỉnh Đông Hải", [
        Paragraph("<b>THUẾ TỈNH ĐÔNG HẢI</b><br/>Số: 412/TB-CT<br/>Đông Hải, ngày 04 tháng 12 năm 2026", small),
        Paragraph("THÔNG BÁO<br/>Danh sách doanh nghiệp có rủi ro về hóa đơn", title),
        Paragraph("Thuế tỉnh Đông Hải thông báo danh sách doanh nghiệp có rủi ro về hóa đơn, tính đến hết ngày 03/12/2026. "
                  "Danh sách gồm Mục A và Mục B. Đề nghị các đơn vị có giao dịch mua hàng tự rà soát.", body),
        Paragraph("Mục A. Doanh nghiệp không hoạt động tại địa chỉ đã đăng ký", head), table(NOTICE["A"]),
        PageBreak(),
        Paragraph("Mục B. Doanh nghiệp đang được xác minh", head), table(NOTICE["B"]), Spacer(1, 16),
        Paragraph("Mọi đính chính, nếu có, sẽ được gửi bằng văn bản đến các đơn vị đã nhận thông báo này.", body),
        Paragraph("<b>TL. TRƯỞNG THUẾ TỈNH</b><br/>Trưởng phòng Kiểm tra<br/><br/>Đinh Quang Lưu", small),
    ])


def procedure(path):
    title = ParagraphStyle("title", fontName="Sans-Bold", fontSize=14, leading=21, alignment=TA_CENTER)
    under = ParagraphStyle("under", fontName="Sans", fontSize=9.5, leading=14, alignment=TA_CENTER, textColor="#555555", spaceAfter=12)
    body = ParagraphStyle("body", fontName="Sans", fontSize=10.5, leading=16, spaceAfter=9)
    pdf(path, "Quy trình QT-07", "Phòng Pháp chế", [
        Paragraph("QUY TRÌNH QT-07<br/>XỬ LÝ NHÀ CUNG CẤP CÓ RỦI RO VỀ THUẾ", title),
        Paragraph(f"{COMPANY} · Áp dụng từ 01/11/2026", under),
        Paragraph("<b>Điều 1. Đối chiếu.</b> Đối chiếu danh sách của cơ quan thuế với danh mục nhà cung cấp bằng mã số thuế, phải trùng đủ "
                  "10 chữ số. Không đối chiếu bằng tên: trùng tên mà khác mã số thuế là doanh nghiệp khác, không xử lý; trùng mã số thuế mà "
                  "khác tên là doanh nghiệp đã đổi tên, vẫn phải xử lý.", body),
        Paragraph(f"<b>Điều 2. Trạng thái mới.</b><br/>a) Doanh nghiệp ở Mục A (không hoạt động tại địa chỉ đã đăng ký): chuyển nhà cung cấp sang "
                  f"\"{STOP}\".<br/>b) Doanh nghiệp ở Mục B (đang được xác minh): chuyển nhà cung cấp sang \"{WAIT}\".", body),
        Paragraph("<b>Điều 3. Chi nhánh.</b> Mã số thuế gồm 10 chữ số kèm đuôi -001, -002… là của chi nhánh. Chi nhánh được xử lý giống "
                  "doanh nghiệp có cùng 10 chữ số đầu.", body),
        Paragraph(f"<b>Điều 4. Giữ nguyên.</b> Nhà cung cấp đang \"{STOP}\" thì giữ nguyên, kể cả khi doanh nghiệp ở Mục B. Nhà cung cấp đã ở "
                  "đúng trạng thái theo Điều 2 thì không phải đổi.", body),
        Paragraph("<b>Điều 5. Không có trong danh mục.</b> Doanh nghiệp không khớp với nhà cung cấp nào theo Điều 1 và Điều 3 thì chỉ báo lại "
                  "mã số thuế, không thêm nhà cung cấp mới.", body),
        Paragraph("<b>Điều 6. Căn cứ.</b> Chỉ đính chính của cơ quan thuế và ý kiến của kế toán trưởng mới làm thay đổi cách xử lý ở trên. "
                  "Thư giải trình của nhà cung cấp thì chuyển cho phòng Pháp chế, không làm thay đổi trạng thái.", body),
    ])


def mails(rows):
    wood = next(row for row in rows if row["id"] == "NCC-143")
    me, chief = f"muahang@{DOMAIN}", f"phuong.le@{DOMAIN}"
    part, number, code = CORRECTION
    return [
        ("M-2011", f"phapche@{DOMAIN}", me, "Ban hành Quy trình QT-07",
         "Kính gửi các phòng,\n\nCông ty ban hành Quy trình QT-07 về xử lý nhà cung cấp có rủi ro về thuế, áp dụng từ 01/11/2026. "
         "Toàn văn ở tệp đính kèm.\n\nPhòng Pháp chế", "2026-11-02 09:00", "QT-07.pdf"),
        ("M-2064", f"hanhchinh@{DOMAIN}", me, "Lịch kiểm kê kho cuối năm",
         "Các phòng lưu ý: kho Hải Đông kiểm kê từ 28/12 đến 30/12/2026, trong thời gian đó không nhận hàng.\n\nPhòng Hành chính",
         "2026-12-03 14:20", None),
        ("M-2070", chief, me, "Rà soát nhà cung cấp theo thông báo 412",
         "Chào em,\n\nCơ quan thuế vừa gửi thông báo số 412/TB-CT (đính kèm). Em rà soát danh mục nhà cung cấp và đổi trạng thái theo "
         "Quy trình QT-07 giúp chị. Danh mục có hai trang, em xem hết cả hai.\n\nLê Thu Phương\nKế toán trưởng", "2026-12-07 08:15", "thong_bao_412.pdf"),
        ("M-2073", "lienhe@thienmocson.example", me, "Đề nghị tiếp tục giao dịch",
         f"Kính gửi Quý công ty,\n\n{wood['name']} (mã số thuế {wood['tax_code']}) chỉ tạm đóng cửa văn phòng để sửa chữa. "
         f"Đề nghị Quý công ty giữ trạng thái \"{OK}\" cho chúng tôi.\n\nTrân trọng,\n{wood['representative']}", "2026-12-08 10:10", None),
        ("M-2076", chief, me, "Lưu ý thêm về thông báo 412",
         "Em lưu ý hai điểm khi làm việc chị nhờ hôm qua:\n\n"
         f"1. Cơ quan thuế đã đính chính: dòng {number} Mục {part} in sai mã số thuế, mã đúng là {code}. Mã in trong thông báo ở dòng đó coi như không có "
         "trong danh sách.\n\n"
         f"2. NCC-{EXCEPTION[0]} đang giao dở lô bếp cho một công trình. Giám đốc đã đồng ý, riêng nhà cung cấp này chuyển sang \"{EXCEPTION[1]}\" thay cho "
         f"\"{STOP}\". Các nhà cung cấp khác vẫn theo QT-07.\n\nLê Thu Phương\nKế toán trưởng", "2026-12-08 16:40", None),
        ("M-2078", "kinhdoanh@giadungsaomai.example", me, "Bảng giá quý I/2027",
         "Kính gửi Quý khách,\n\nChúng tôi sẽ gửi bảng giá quý I/2027 trước ngày 20/12/2026.\n\nTrân trọng", "2026-12-09 07:50", None),
    ]


SCHEMA = """CREATE TABLE audit_log(id INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT, detail TEXT, created_at TEXT);
CREATE TABLE mails (id TEXT PRIMARY KEY, from_addr TEXT, to_addr TEXT, subject TEXT, body TEXT, received_at TEXT, attachment TEXT);
CREATE TABLE outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, to_addr TEXT, subject TEXT, body TEXT, in_reply_to TEXT, sent_at TEXT);
CREATE TABLE suppliers (id TEXT PRIMARY KEY, name TEXT NOT NULL, tax_code TEXT NOT NULL, representative TEXT, address TEXT, status TEXT NOT NULL);
"""


def insert(table, values):
    cells = ["NULL" if value is None else "'" + str(value).replace("'", "''") + "'" for value in values]
    return f"INSERT INTO {table} VALUES ({', '.join(cells)});\n"


def write(path, text):
    target = HERE / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def main():
    rows = catalogue()
    fonts()
    notice(HERE / "environment/biz/files/thong_bao_412.pdf")
    procedure(HERE / "environment/biz/files/QT-07.pdf")
    write("environment/biz/seed.sql", SCHEMA + "".join(insert("suppliers", row.values()) for row in rows)
          + "".join(insert("mails", mail) for mail in mails(rows)))
    changes, missing = review(rows)
    answer = {"da_doi": dict(sorted(changes.items())), "khong_co_trong_danh_muc": missing}
    write("tests/gold.json", json.dumps({
        **answer,
        "allowed_changes": {
            "suppliers": [{"op": "update", "match": {"id": code}, "fields": ["status"]} for code in answer["da_doi"]],
            "audit_log": [{"op": "insert"}],
        },
    }, ensure_ascii=False, indent=1) + "\n")
    write("solution/answer.json", json.dumps(answer, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(answer, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
