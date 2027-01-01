#!/usr/bin/env python3
"""Người giải thứ hai: chỉ dùng đề bài, quy chế (đọc từ PDF) và trang quản trị đang chạy (qua HTTP).

python3 solver2.py <địa chỉ trang> <cookie> <thư mục /app/files> <thư mục /app/output>
Điều chỉnh quy chế được đọc từ hộp thư của trang, không lấy từ dữ liệu sinh bài.
"""
import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import date, timedelta
from fractions import Fraction
from html import unescape
from pathlib import Path

base, cookie, _files, out = sys.argv[1:5]
GIAM_DOC = 'giamdoc.muahang@bepthachban.vn'
MA = {'Đã duyệt': 'DD', 'Chờ thẩm định': 'CT', 'Ngừng giao dịch': 'NG'}


def get(path, data=None):
    req = urllib.request.Request(base + path, headers={'Cookie': cookie}, data=None if data is None else urllib.parse.urlencode(data).encode())
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode('utf-8')


def ngay(s):
    d, m, y = map(int, s.split('.'))
    return date(y, m, d)


def hang(html):
    """Các dòng của mọi bảng: mỗi ô là chữ hiển thị, riêng ô có danh sách chọn hoặc nhãn mã thì lấy tên đầy đủ ở thuộc tính title."""
    kq = []
    for tr in re.findall(r'<tr>(.*?)</tr>', html, re.S):
        o = []
        for td in re.findall(r'<td[^>]*>(.*?)</td>', tr, re.S):
            m = re.search(r"<(?:select|span class='tt-ma')[^>]* title='([^']*)'", td)
            o.append(unescape(m.group(1)) if m else unescape(re.sub(r'<[^>]+>', '', td)).strip())
        if o:
            kq.append(o)
    return kq


def moi_trang(path):
    rows, n = [], 1
    while True:
        h = get(f'{path}&trang={n}')
        r = hang(h.split('<h2>')[0])
        if not r:
            return rows
        rows += r
        n += 1
        if not re.search(rf"trang={n}'", h):
            return rows


# --- điều chỉnh quy chế trong hộp thư: chỉ thư của đúng địa chỉ Giám đốc Mua hàng nói về kỳ II/2026
nguong_dd, nguong_ct, lui_bao, bao = Fraction(80, 100), Fraction(50, 100), 0, None
for so, tu, tieu_de, *_ in moi_trang('/erp?m=thu'):
    if tu != GIAM_DOC or 'Điều chỉnh' not in tieu_de or 'kỳ II/2026' not in tieu_de:
        continue
    nd = unescape(re.search(r"<pre class='thu'>(.*?)</pre>", get(f'/erp?m=thu&id={so}'), re.S).group(1))
    m = re.search(r'"Đã duyệt" lấy từ (\d+)% trở lên, mức "Chờ thẩm định" lấy từ (\d+)%', nd)
    nguong_dd, nguong_ct = Fraction(int(m.group(1)), 100), Fraction(int(m.group(2)), 100)
    m = re.search(r'từ (\d\d)/(\d\d)/(\d{4}) đến hết (\d\d)/(\d\d)/(\d{4}), được lùi hạn thêm (\d+) ngày', nd)
    bao = (date(int(m.group(3)), int(m.group(2)), int(m.group(1))), date(int(m.group(6)), int(m.group(5)), int(m.group(4))))
    lui_bao = int(m.group(7))

# --- nhà cung cấp, đơn mua
ncc = {r[0]: r[5] for r in moi_trang('/erp?m=ncc')}
don = [r for r in moi_trang('/erp?m=don-mua') if date(2026, 5, 1) <= ngay(r[4]) <= date(2026, 10, 31) and r[7] != 'Đã hủy']


def dung_hen(ma, du_kien):
    h = get(f'/erp?m=don-mua&id={ma}')
    mat_hang = hang(h.split('Chứng từ nhập của đơn')[0].split('Trạng thái đơn')[0])
    if any(int(r[3]) > int(r[4].replace(',', '')) for r in mat_hang if len(r) >= 7 and r[3].isdigit()):
        return False
    phieu = hang(h.split('Chứng từ nhập của đơn')[1])
    nhap = [ngay(r[4]) for r in phieu if r[1] == 'Nhập kho' and not r[6]]
    han = du_kien + timedelta(days=lui_bao if bao and bao[0] <= du_kien <= bao[1] else 0)
    return bool(nhap) and max(nhap) <= han


kq = {'xep_loai': {}, 'khong_xep_loai': {}}
doi = {}
for ma, ten in ncc.items():
    cua = [r for r in don if r[1].startswith(ma + ' ')]
    if ten == 'Ngừng giao dịch':
        kq['khong_xep_loai'][ma] = 'CHO_HOI_DONG'
    elif len(cua) < 3:
        kq['khong_xep_loai'][ma] = 'THIEU_DU_LIEU'
    else:
        d = sum(dung_hen(r[0], ngay(r[4])) for r in cua)
        ty = Fraction(d, len(cua))
        tt = 'Đã duyệt' if ty >= nguong_dd else 'Chờ thẩm định' if ty >= nguong_ct else 'Ngừng giao dịch'
        kq['xep_loai'][ma] = {'dung_hen': d, 'tong_don': len(cua), 'trang_thai': tt}
        if tt != ten:
            doi[ma] = MA[tt]
if doi:
    get('/erp', {'m': 'ncc', **{f'TT[{k}]': v for k, v in doi.items()}})
Path(out, 'answer.json').write_text(json.dumps(kq, ensure_ascii=False, indent=2), encoding='utf-8')
