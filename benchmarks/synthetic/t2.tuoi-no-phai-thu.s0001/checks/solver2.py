"""Second solver, written from the instruction and the documents only. Usage: solver2.py <files folder> <output folder>."""

import csv
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import openpyxl

src, dst = Path(sys.argv[1]), Path(sys.argv[2])
book = openpyxl.load_workbook(src / "so_cong_no.xlsx")
shown = openpyxl.load_workbook(src / "so_cong_no.xlsx", data_only=True)
closing = date(2026, 9, 30)

# Việc 1
book["Thông tin"]["B5"].value = datetime(2026, 9, 30)

# Việc 2: đọc sổ thu, thêm phiếu chưa có
sheet = book["Thu tiền"]
header = {str(c.value).strip(): c.column for c in sheet[3]}
receipts, row = [], 4
while sheet.cell(row, 1).value and str(sheet.cell(row, 1).value).startswith("PT-"):
    receipts.append({k: sheet.cell(row, c).value for k, c in header.items()})
    row += 1
known = {r["Số phiếu"] for r in receipts}
with open(src / "phieu_thu_bo_sung.csv", encoding="utf-8-sig", newline="") as f:
    for line in csv.DictReader(f):
        if line["so_phieu"] in known:
            continue
        record = {
            "Số phiếu": line["so_phieu"],
            "Ngày thu": datetime.strptime(line["ngay_thu"], "%d/%m/%Y"),
            "Mã KH": line["ma_kh"],
            "Số tiền": int(line["so_tien"].replace(".", "")),
            "Thu cho hóa đơn": line["thu_cho_hoa_don"] or None,
            "Trạng thái": line["trang_thai"],
            "Diễn giải": line["dien_giai"],
        }
        for k, value in record.items():
            sheet.cell(row, header[k]).value = value
        receipts.append(record)
        known.add(line["so_phieu"])
        row += 1

# Việc 3: hạn nợ được gia hạn (Phụ lục 01, khoản 2), rồi cấn trừ (Điều 4 và Phụ lục 01, khoản 1)
sheet = book["Hóa đơn"]
bills = {}
for r in range(6, sheet.max_row + 1):
    no = sheet[f"D{r}"].value
    if not no:
        continue
    if no == "0001171":
        assert sheet[f"B{r}"].value == "KH-022"
        sheet[f"F{r}"].value += 20
    issued = sheet[f"E{r}"].value.date()
    bills[no] = {"row": r, "kh": sheet[f"B{r}"].value, "due": issued + timedelta(days=sheet[f"F{r}"].value), "open": sheet[f"H{r}"].value, "value": sheet[f"H{r}"].value}
free = defaultdict(int)
for r in receipts:
    if r["Trạng thái"] != "Đã ghi sổ" or r["Ngày thu"].date() > closing:
        continue
    money = r["Số tiền"]
    if r["Thu cho hóa đơn"]:
        bill = bills[r["Thu cho hóa đơn"]]
        assert bill["kh"] == r["Mã KH"]
        part = min(money, bill["open"])
        bill["open"] -= part
        money -= part
    free[r["Mã KH"]] += money
for bill in sorted(bills.values(), key=lambda b: (b["due"], -b["value"])):
    part = min(free[bill["kh"]], bill["open"])
    bill["open"] -= part
    free[bill["kh"]] -= part
for bill in bills.values():
    sheet[f"I{bill['row']}"].value = bill["value"] - bill["open"]

# Việc 4: tuổi nợ (Điều 6), trả trước (Điều 5)
sheet = book["Tuổi nợ"]
for r in range(6, sheet.max_row + 1):
    code = sheet[f"B{r}"].value
    if not code or not str(code).startswith("KH-"):
        continue
    sums = dict.fromkeys("EFGHI", 0)
    for bill in bills.values():
        if bill["kh"] == code:
            days = (closing - bill["due"]).days
            sums["E" if days <= 0 else "F" if days <= 30 else "G" if days <= 60 else "H" if days <= 90 else "I"] += bill["open"]
    for column, value in {**sums, "J": free[code]}.items():
        sheet[f"{column}{r}"].value = value
dst.mkdir(parents=True, exist_ok=True)
book.save(dst / "so_cong_no.xlsx")
