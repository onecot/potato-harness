"""Second solver, written from the instruction and the documents only. Usage: solver2.py <files folder> <output folder>."""

import csv
import datetime as dt
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import openpyxl

src, dst = Path(sys.argv[1]), Path(sys.argv[2])
OUR_CODE = "0318859802"

# Hóa đơn: mỗi HDon trong mọi tệp, khóa là (MST bán, ký hiệu, số)
bills = {}
for path in sorted((src / "hoa_don").iterdir()):
    for h in ET.parse(path).getroot().iter("HDon"):
        get = lambda tag, node=h: (node.findtext(f".//{tag}") or "").strip()
        seller = h.findtext(".//NDHDon/NBan/MST").strip()
        bill = {
            "seller": seller,
            "sign": get("KHMSHDon") + get("KHHDon"),
            "no": int(get("SHDon")),
            "day": dt.date.fromisoformat(get("NLap")),
            "buyer": h.findtext(".//NDHDon/NMua/MST").strip(),
            "net": round(float(get("TgTCThue"))),
            "vat": round(float(get("TgTThue"))),
            "goods": [(x.findtext("TChat"), x.findtext("MHHDVu"), x.findtext("TSuat")) for x in h.iter("HHDVu")],
            "link": None,
        }
        link = h.find(".//TTHDLQuan")
        if link is not None:
            old = (seller, link.findtext("KHMSHDCLQuan") + link.findtext("KHHDCLQuan"), int(link.findtext("SHDCLQuan")))
            bill["link"] = (link.findtext("TCHDon"), old, dt.date.fromisoformat(link.findtext("NLHDCLQuan")))
        bills[(seller, bill["sign"], bill["no"])] = bill
dead = {b["link"][1] for b in bills.values() if b["link"] and b["link"][0] == "1"}

# Danh mục nhà cung cấp
with open(src / "nha_cung_cap.csv", encoding="utf-8", newline="") as f:
    suppliers = list(csv.DictReader(f))


def valid_codes(ncc: str, day: dt.date) -> set[str]:
    to_day = lambda s: dt.datetime.strptime(s, "%d/%m/%Y").date()
    return {
        s["ma_so_thue"]
        for s in suppliers
        if s["ma_ncc"] == ncc and (not s["hieu_luc_tu"] or to_day(s["hieu_luc_tu"]) <= day) and (not s["hieu_luc_den"] or day <= to_day(s["hieu_luc_den"]))
    }


def rate_table(day: dt.date) -> dict[str, str]:
    table = {"NL": "10%", "GI": "8%", "MI": "10%", "VC": "8%", "MT": "10%", "NU": "5%", "DT": "KCT"}
    if day >= dt.date(2026, 9, 15):
        table.update(NL="8%", VC="10%")
    return table


def as_int(v) -> int:
    return int(v) if isinstance(v, (int, float)) else int(str(v).replace(".", "").strip())


sheet = openpyxl.load_workbook(src / "bang_ke_mua_vao.xlsx", data_only=True).active
result, taken = [], set()
for stt, ncc, _, sign, no, _, _, net, vat, _ in sheet.iter_rows(min_row=6, max_col=10, values_only=True):
    if not isinstance(stt, int):
        continue
    sign, no = "".join(str(sign).split()).upper(), int(no)
    match = [k for k in bills if k[1:] == (sign, no)]
    if len(match) > 1:
        match = [k for k in match if k[0] in valid_codes(ncc, bills[k]["day"])]
    if not match:
        result.append((stt, "LOAI", "KHONG_CO_XML", 0))
        continue
    key = match[0]
    b = bills[key]
    table = rate_table(b["link"][2] if b["link"] else b["day"])
    tests = [
        ("TRUNG_DONG", key in taken),
        ("SAI_MST_BAN", b["seller"] not in valid_codes(ncc, b["day"])),
        ("SAI_MST_MUA", b["buyer"] != OUR_CODE),
        ("DA_BI_THAY_THE", key in dead),
        ("SAI_THUE_SUAT", any(kind == "1" and table[code[:2]] != rate for kind, code, rate in b["goods"])),
        ("LECH_SO_TIEN", abs(as_int(net) - b["net"]) > 10 or abs(as_int(vat) - b["vat"]) > 10),
    ]
    taken.add(key)
    code = next((c for c, bad in tests if bad), "")
    result.append((stt, "LOAI" if code else "HOP_LE", code, 0 if code else b["vat"]))

left = [k for k, b in bills.items() if k not in taken and k not in dead and b["buyer"] == OUR_CODE and (b["day"].year, b["day"].month) == (2026, 9)]
dst.mkdir(parents=True, exist_ok=True)
with open(dst / "doi_chieu.csv", "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f)
    w.writerow(["stt", "ket_qua", "ma_ly_do", "thue_khau_tru"])
    w.writerows(result)
answer = {
    "so_dong_hop_le": sum(r[1] == "HOP_LE" for r in result),
    "tong_thue_khau_tru": sum(r[3] for r in result),
    "chua_ghi_so": [f"{sign}-{no:08d}" for _, sign, no in left],
}
(dst / "answer.json").write_text(json.dumps(answer), encoding="utf-8")
