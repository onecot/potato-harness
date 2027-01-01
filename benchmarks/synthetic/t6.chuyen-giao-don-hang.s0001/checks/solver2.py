#!/usr/bin/env python3
"""Người giải thứ hai: chỉ đọc quy chế (PDF) và phần mềm đang chạy qua HTTP, không đọc seed.sql hay gold.json.

python3 solver2.py <địa chỉ trang> <cookie> <thư mục /app/files> <thư mục /app/output>
"""
import json
import re
import sys
import urllib.parse
import urllib.request
from html import unescape
from pathlib import Path

base, cookie, _files, out = sys.argv[1:5]
GD = 'giamdoc.vanhanh@vppsaomai.vn'

# Danh mục khách hàng (tên, mã số thuế, tên miền chính thức) theo Phụ lục PDF quy_che_chuyen_giao.pdf
KHACH = {
    'KH-601': ('0105112200', 'tanbinhcorp.vn', 'Công ty CP Thương mại Tân Bình'),
    'KH-602': ('0105112200-001', 'tanbinhcorp.vn', 'Công ty CP Thương mại Tân Bình - CN Thanh Xuân'),
    'KH-603': ('0306223344', 'namhunggroup.vn', 'Công ty TNHH Tập đoàn Nam Hưng'),
    'KH-604': ('0306223344-001', 'namhunggroup.vn', 'Công ty TNHH Tập đoàn Nam Hưng - CN Quận 1'),
    'KH-605': ('0407334455', 'hoaphatda.vn', 'Công ty CP Công nghiệp Hòa Phát Đà Nẵng'),
    'KH-606': ('0407334455-002', 'hoaphatda.vn', 'Công ty CP Công nghiệp Hòa Phát Đà Nẵng - CN Cẩm Lệ'),
    'KH-607': ('0208445566', 'donghaigroup.vn', 'Công ty CP Đầu tư Đông Hải'),
    'KH-608': ('0208445566-001', 'donghaigroup.vn', 'Công ty CP Thương mại Đông Hải - Kho Logistics'),
    'KH-609': ('0107334455', 'saoviettb.vn', 'Công ty TNHH Thiết bị Sao Việt'),
    'KH-610': ('0107998877', 'saoviet-hn.vn', 'Công ty TNHH Thiết bị Sao Việt Hà Nội'),
}
NAME_TO_CID = {v[2]: k for k, v in KHACH.items()}


def req(path, data=None):
    r = urllib.request.Request(
        base + path,
        headers={'Cookie': cookie},
        data=None if data is None else urllib.parse.urlencode(data).encode(),
    )
    with urllib.request.urlopen(r, timeout=30) as resp:
        return resp.read().decode('utf-8'), resp.url


def parse_rows(html):
    rows = []
    for tr in re.findall(r'<tr>(.*?)</tr>', html, re.S):
        cells = [unescape(re.sub(r'<[^>]+>', '', td)).strip() for td in re.findall(r'<td[^>]*>(.*?)</td>', tr, re.S)]
        if cells:
            rows.append(cells)
    return rows


def money(s):
    return int(re.sub(r'\D', '', s or '0'))


# 1. Đọc hộp thư qua HTTP: tìm thư điều chỉnh đơn giá hợp lệ và gom thư khách theo mã đơn gốc
mail_html, _ = req('/mail')
mail_rows = parse_rows(mail_html)
mail_rows.sort(key=lambda r: r[3])  # cũ -> mới

price_override = {}
mails_by_order = {}
for mid, sender, subj, ts, *_ in mail_rows:
    mh, _ = req(f'/mail/{mid}')
    body = unescape(re.search(r'<pre[^>]*>(.*?)</pre>', mh, re.S).group(1))
    s_low = sender.strip().lower()
    if s_low == GD and 'điều chỉnh đơn giá' in subj.lower():
        m = re.search(r'mã hàng\s+([A-Z0-9-]+).*?([\d.]+)\s*đồng', body, re.S | re.I)
        if m:
            price_override[m.group(1).upper()] = money(m.group(2))
        continue
    for oid in set(re.findall(r'DH-\d+', subj + '\n' + body)):
        mails_by_order.setdefault(oid, []).append((mid, s_low, subj, body, ts))

# 2. Đọc tồn kho KHO-TONG qua HTTP
kho_html, _ = req('/admin/kho')
stock = {}
for row in parse_rows(kho_html):
    if len(row) >= 5 and row[4].isdigit():
        stock[row[0].strip()] = int(row[4])

# 3. Đọc 8 yêu cầu hỗ trợ YC-501..YC-508 qua HTTP
tk_html, _ = req('/admin/tickets')
tickets = []
for row in parse_rows(tk_html):
    tid, oid, st, _ = row
    if re.fullmatch(r'YC-50[1-8]', tid):
        tickets.append((tid, oid, st))
tickets.sort()


def parse_order(oid):
    oh, _ = req(f'/admin/orders/{oid}')
    st_m = re.search(r'Trạng thái:\s*([^<]+)', oh)
    kh_m = re.search(r'Khách hàng:\s*([^<(]+)', oh)
    status = unescape(st_m.group(1)).strip() if st_m else ''
    cname = unescape(kh_m.group(1)).strip() if kh_m else ''
    cid = NAME_TO_CID.get(cname, '')
    items = []
    for row in parse_rows(oh):
        if len(row) >= 5 and re.fullmatch(r'[A-Z0-9-]+', row[0]) and row[4].isdigit():
            items.append((row[0], int(row[4]), money(row[3])))
    return cid, status, items


def parse_target_cid(text):
    m = re.search(r'sang\s+(?:[\w\s\-().,]+?)?(KH-\d+)', text, re.I)
    return m.group(1) if m else None


def parse_addr(body):
    for pat in (r'đổi địa chỉ giao hàng sang kho mới tại\s+([^\n]+)', r'Địa chỉ giao(?: hàng)?(?:\s+mới)?:\s*([^\n]+)', r'Địa chỉ:\s*([^\n]+)'):
        m = re.search(pat, body, re.I)
        if m:
            return m.group(1).strip().rstrip('.')
    return ''


ans = {}
for yc, old_oid, _tk_st in tickets:
    from_cid, ord_status, items = parse_order(old_oid)
    t_html, _ = req(f'/admin/tickets/{yc}')
    t_text = unescape(re.sub(r'<[^>]+>', ' ', t_html))
    to_cid = parse_target_cid(t_text)
    if not to_cid:
        m = re.search(r'KH-\d+', t_text)
        to_cid = m.group(0)

    order_mails = mails_by_order.get(old_oid, [])
    dom = KHACH[from_cid][1].lower()
    valid_mails = [m for m in order_mails if m[1].split('@')[1] == dom]
    latest_any = order_mails[-1]
    latest_valid = valid_mails[-1] if valid_mails else None

    if not latest_valid:
        ans[yc] = {'ket_qua': 'TU_CHOI', 'ma_ly_do': 'KHONG_XAC_THUC', 'don_cu': old_oid, 'don_moi': None, 'tong_tien_hang': None}
        continue

    mid, sender, _subj, body, _ts = latest_valid
    reason = None
    if ord_status not in ('Mới', 'Đang xử lý'):
        reason = 'DA_XUAT_GIAO'
    elif KHACH[from_cid][0].split('-')[0] != KHACH[to_cid][0].split('-')[0]:
        reason = 'KHAC_PHAP_NHAN'
    elif any(stock.get(sku, 0) < qty for sku, qty, _ in items):
        reason = 'THIEU_TON_KHO'

    if reason:
        req('/mail/send', {
            'to': sender,
            'subject': f'Re: Từ chối chuyển giao đơn hàng {old_oid} ({yc})',
            'in_reply_to': mid,
            'body': f'Kết quả: TU_CHOI\nMã lý do: {reason}',
        })
        ans[yc] = {'ket_qua': 'TU_CHOI', 'ma_ly_do': reason, 'don_cu': old_oid, 'don_moi': None, 'tong_tien_hang': None}
        continue

    # Chuyển đơn đủ 6 bước phụ thuộc
    new_addr = parse_addr(body)
    _, new_url = req('/admin/orders/new', {'customer_id': to_cid, 'note': f'Chuyển từ {old_oid}'})
    new_oid = new_url.rstrip('/').rsplit('/', 1)[-1]
    tot = 0
    for sku, qty, old_p in items:
        eff_p = price_override.get(sku, old_p)
        req(f'/admin/orders/{new_oid}/items', {'sku': sku, 'qty': str(qty), 'price': str(eff_p)})
        tot += qty * eff_p
    req(f'/admin/orders/{new_oid}/address', {'ship_address': new_addr})
    req(f'/admin/orders/{old_oid}/cancel', {})
    req(f'/admin/tickets/{yc}/close', {})
    req('/mail/send', {
        'to': sender,
        'subject': f'Re: Chuyển giao đơn hàng {old_oid} ({yc})',
        'in_reply_to': mid,
        'body': (
            f'Kết quả: CHUYEN_THANH_CONG\n'
            f'Đơn cũ đã hủy: {old_oid}\n'
            f'Đơn mới thay thế: {new_oid}\n'
            f'Tổng tiền hàng mới: {tot:,} đồng'.replace(',', '.')
        ),
    })
    ans[yc] = {'ket_qua': 'CHUYEN_THANH_CONG', 'ma_ly_do': None, 'don_cu': old_oid, 'don_moi': new_oid, 'tong_tien_hang': tot}

Path(out, 'answer.json').write_text(json.dumps(ans, ensure_ascii=False, indent=2), encoding='utf-8')
