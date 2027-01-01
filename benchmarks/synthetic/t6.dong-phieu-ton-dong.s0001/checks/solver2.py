#!/usr/bin/env python3
"""Người giải thứ hai: chỉ dùng đề bài, văn bản quy định và trang quản trị đang chạy (qua HTTP).

python3 solver2.py <địa chỉ trang> <cookie> <thư mục /app/files> <thư mục /app/output>
"""
import json
import re
import sys
import urllib.request
from datetime import date
from pathlib import Path

base, cookie, _files, out = sys.argv[1:5]
HOM_NAY = date(2026, 11, 20)


def api(path, body=None):
    req = urllib.request.Request(base + path, headers={'Cookie': cookie, 'Content-Type': 'application/json'}, data=None if body is None else json.dumps(body).encode())
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def tat_ca(path):
    rows, offset = [], 0
    while offset is not None:
        trang = api(f'{path}?limit=100&offset={offset}')
        rows += trang['items']
        offset = trang['nextOffset']
    assert len(rows) == trang['total']
    return rows


phieu = [t for t in tat_ca('/api/v1/tickets') if t['status'] in ('Mới', 'Mở')]
don = {o['id']: o['status'] for o in tat_ca('/api/v1/orders')}
hoan = {(r['orderId'], r['note']) for r in tat_ca('/api/v1/refunds')}
kq = {'da_dong': [], 'chuyen_quan_ly': [], 'giu_lai': {}}
for t in phieu:
    nhan = re.match(r'\[(.+?)\]', t['content']).group(1)
    ma = None
    if nhan == 'Khiếu nại':
        kq['chuyen_quan_ly'].append(t['id'])
        continue
    if nhan in ('Hỏi giao hàng', 'Đổi trả') and not t['orderId']:
        ma = 'THIEU_DON'
    elif nhan == 'Hỏi giao hàng' and don[t['orderId']] not in ('Đã giao', 'Đã hủy'):
        ma = 'DON_CHUA_XONG'
    elif nhan == 'Đổi trả' and (t['orderId'], t['id']) not in hoan:
        ma = 'CHUA_HOAN_TIEN'
    elif nhan == 'Hỏi sản phẩm' and (HOM_NAY - date.fromisoformat(t['createdOn'])).days <= 14:
        ma = 'CHUA_DU_NGAY'
    else:
        assert nhan in ('Hỏi giao hàng', 'Đổi trả', 'Góp ý', 'Hỏi sản phẩm'), nhan
    if ma:
        kq['giu_lai'][t['id']] = ma
    else:
        api(f'/api/v1/tickets/{t["id"]}/close', {})
        assert api(f'/api/v1/tickets/{t["id"]}')['status'] == 'Đã đóng'
        kq['da_dong'].append(t['id'])
Path(out, 'answer.json').write_text(json.dumps(kq, ensure_ascii=False, indent=2), encoding='utf-8')
