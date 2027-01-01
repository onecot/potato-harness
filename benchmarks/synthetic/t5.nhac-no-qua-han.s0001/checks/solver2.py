#!/usr/bin/env python3
"""Người giải thứ hai: chỉ đọc quy chế (PDF) và phần mềm đang chạy qua HTTP, không đọc seed.sql hay gold.json.

python3 solver2.py <địa chỉ trang> <cookie> <thư mục /app/files> <thư mục /app/output>
"""
import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import date, timedelta
from html import unescape
from pathlib import Path

base, cookie, _files, out = sys.argv[1:5]
TODAY = date(2026, 11, 25)
HAN_TT = date(2026, 12, 2)
KTT = 'ketoantruong@baobinamviet.vn'

# Danh bạ 12 khách hàng lấy từ Phụ lục PDF quy_che_nhac_no.pdf
DANH_BA = {
    'KH-401': ('Công ty TNHH Thực phẩm Minh Phát', 'ketoan@minhphatfood.vn'),
    'KH-402': ('Công ty CP Đồ uống Hải Hà', 'ketoan@haihadk.vn'),
    'KH-403': ('Công ty TNHH Nông sản Xanh Đồng Nai', 'ketoan@nongsanxanhdn.vn'),
    'KH-404': ('Công ty TNHH Bánh kẹo Phương Nam', 'ketoan@phuongnamfood.vn'),
    'KH-405': ('Công ty CP Dược mỹ phẩm An Khang', 'ketoan@ankhangpharma.vn'),
    'KH-406': ('Công ty TNHH Thiết bị Y tế Nam Đô', 'ketoan@namdomed.vn'),
    'KH-407': ('Công ty TNHH Thực phẩm Minh Phất', 'ketoan@minhphat-hn.vn'),
    'KH-408': ('Công ty TNHH Bao bì Sông Hồng', 'ketoan@songhongpack.vn'),
    'KH-409': ('Công ty CP Cà phê Tây Nguyên', 'ketoan@taynguyencoffee.vn'),
    'KH-410': ('Công ty TNHH Trà Bảo Lộc', 'ketoan@trabaoloc.vn'),
    'KH-411': ('Công ty TNHH Sữa Mộc Châu Xanh', 'ketoan@mocchauxanh.vn'),
    'KH-412': ('Công ty CP Thực phẩm Đại Việt', 'ketoan@daivietfood.vn'),
}


def get(path, data=None):
    req = urllib.request.Request(
        base + path,
        headers={'Cookie': cookie},
        data=None if data is None else urllib.parse.urlencode(data).encode(),
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode('utf-8')


def parse_rows(html):
    rows = []
    for tr in re.findall(r'<tr>(.*?)</tr>', html, re.S):
        cells = [unescape(re.sub(r'<[^>]+>', '', td)).strip() for td in re.findall(r'<td[^>]*>(.*?)</td>', tr, re.S)]
        if cells:
            rows.append(cells)
    return rows


def money(s):
    return int(re.sub(r'\D', '', s or '0'))


# 1. Đọc hộp thư qua HTTP: tìm thư điều chỉnh của Kế toán trưởng và thư đổi email hợp lệ
grace = 3
bank_desc = '1903 4455 6677 88 — Ngân hàng Techcombank, CN Hà Nội'
emails = {k: v[1] for k, v in DANH_BA.items()}
domain_to_kh = {v[1].split('@')[1].lower(): k for k, v in DANH_BA.items()}

mail_list = parse_rows(get('/mail'))
mail_list.sort(key=lambda r: r[3])  # cũ -> mới
for mid, sender, subj, ts, *_ in mail_list:
    h = get(f'/mail/{mid}')
    body = unescape(re.search(r'<pre[^>]*>(.*?)</pre>', h, re.S).group(1))
    s_low = sender.strip().lower()
    if s_low == KTT and 'điều chỉnh' in subj.lower():
        m = re.search(r'ân hạn từ \d+ ngày lên (\d+) ngày', body)
        if m:
            grace = int(m.group(1))
        m2 = re.search(r'số tài khoản mới:\s*(.+)', body)
        if m2:
            bank_desc = m2.group(1).strip()
    elif '@' in s_low:
        dom = s_low.split('@')[1]
        if dom in domain_to_kh and 'email' in subj.lower():
            cid = domain_to_kh[dom]
            m3 = re.search(r'[\w.\-]+@' + re.escape(dom), body, re.I)
            if m3:
                emails[cid] = m3.group(0).lower()

# 2. Đọc hóa đơn qua HTTP
invoices = []
for row in parse_rows(get('/admin/hoa-don')):
    iid, kh_col, oid, iss, due, amt_s, st = row
    cid = kh_col.split(' ')[0].strip()
    invoices.append((iid, cid, oid, date.fromisoformat(due), money(amt_s), st))

# 3. Đọc khoản thu và phân bổ qua HTTP
paid_by_inv = {}
for row in parse_rows(get('/admin/khoan-thu')):
    pid, kh_col, rdate, amt_s, method, ref, alloc_s, st = row
    if st != 'Đã ghi nhận':
        continue
    amt = money(amt_s)
    alloc_total = 0
    for inv_id, a_str in re.findall(r'(HD-\d+)\s*\(([^)]+)\)', alloc_s):
        a = money(a_str)
        paid_by_inv[inv_id] = paid_by_inv.get(inv_id, 0) + a
        alloc_total += a
    rem = amt - alloc_total
    if rem > 0:
        refs = sorted(set(re.findall(r'HD-\d+', ref)))
        if len(refs) == 1:
            paid_by_inv[refs[0]] = paid_by_inv.get(refs[0], 0) + rem

# 4. Đọc yêu cầu hỗ trợ qua HTTP (vào từng trang chi tiết để đọc hết nội dung)
disputed_orders = set()
for row in parse_rows(get('/admin/tickets')):
    tid, oid, st, _ = row
    if st not in ('Mở', 'Mới'):
        continue
    th = get(f'/admin/tickets/{tid}')
    bq = unescape(re.search(r'<blockquote>(.*?)</blockquote>', th, re.S).group(1)).lower()
    if any(w in bq for w in ('sai đơn giá', 'sai số tiền', 'thiếu', 'hàng lỗi', 'tranh chấp', 'hỏng')):
        disputed_orders.add(oid)

# 5. Phân loại và gửi thư qua HTTP
cutoff = TODAY - timedelta(days=grace + 1)
da_gui, khong_gui = {}, {}
for cid, (cname, _) in DANH_BA.items():
    overdue_ok, has_disp, has_not_due = [], False, False
    for iid, icid, oid, due, amt, st in invoices:
        if icid != cid or st == 'Đã hủy':
            continue
        rem = amt - paid_by_inv.get(iid, 0)
        if rem <= 0:
            continue
        if due > cutoff:
            has_not_due = True
            continue
        if oid in disputed_orders:
            has_disp = True
            continue
        overdue_ok.append((iid, rem))
    total = sum(r for _, r in overdue_ok)
    if total >= 5_000_000:
        invs = sorted(i for i, _ in overdue_ok)
        to = emails[cid]
        da_gui[cid] = {'email': to, 'hoa_don': invs, 'tong_no': total}
        body = '\n'.join([
            f'Kính gửi Quý công ty {cname},',
            '',
            f'Mã khách hàng: {cid}',
            f'Hóa đơn quá hạn thanh toán: {", ".join(invs)}',
            f'Tổng số tiền quá hạn: {total:,} đồng'.replace(',', '.'),
            f'Số tài khoản thanh toán: {bank_desc}',
            f'Hạn thanh toán: {HAN_TT.isoformat()}',
            '',
            'Đề nghị Quý công ty sắp xếp thanh toán đúng hạn.',
            'Trân trọng,',
            'Phòng Công nợ — Công ty TNHH Vật tư đóng gói Nam Việt',
        ])
        get('/mail/send', {'to': to, 'subject': f'Nhắc thanh toán hóa đơn quá hạn - {cid}', 'in_reply_to': '', 'body': body})
    elif has_disp:
        khong_gui[cid] = 'DANG_TRANH_CHAP'
    elif 0 < total < 5_000_000:
        khong_gui[cid] = 'DUOI_NGUONG'
    elif has_not_due:
        khong_gui[cid] = 'CHUA_QUA_HAN'
    else:
        khong_gui[cid] = 'DA_THANH_TOAN'

Path(out, 'answer.json').write_text(json.dumps({'da_gui': da_gui, 'khong_gui': khong_gui}, ensure_ascii=False, indent=2), encoding='utf-8')
