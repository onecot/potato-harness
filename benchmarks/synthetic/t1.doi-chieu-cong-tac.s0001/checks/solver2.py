#!/usr/bin/env python3
"""Người giải thứ hai: chỉ dùng đề bài, văn bản quy trình và trang quản trị đang chạy (qua HTTP).

python3 solver2.py <địa chỉ trang> <cookie> <thư mục /app/files> <thư mục /app/output>
"""
import html
import json
import re
import sys
import urllib.request
from datetime import date, timedelta
from pathlib import Path

base, cookie, _files, out = sys.argv[1:5]


def trang(path):
    with urllib.request.urlopen(urllib.request.Request(base + path, headers={'Cookie': cookie}), timeout=30) as r:
        return r.read().decode('utf-8')


def chu(s):
    return ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', s)).split())


def bang(text):
    """Mọi dòng của các bảng trên trang, mỗi dòng là danh sách ô."""
    return [[chu(o) for o in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', r, re.S)] for r in re.findall(r'<tr[^>]*>(.*?)</tr>', text, re.S)]


def danh_sach(path, ma):
    dau = trang(f'{path}?trang=1')
    tong, so_trang = map(int, re.search(r'(\d+) dòng · trang 1/(\d+)', chu(dau)).groups())
    rows = [r for n in range(1, so_trang + 1) for r in bang(dau if n == 1 else trang(f'{path}?trang={n}')) if r and re.fullmatch(ma + r'-\d+', r[0])]
    assert len(rows) == tong == len({r[0] for r in rows})
    return rows


def ngay(s):
    n, t, nam = map(int, s.split('/'))
    return date(nam, t, n)


def tien(s):
    return int(re.sub(r'\D', '', s))


nghi = [dict(ma=r[0], ten=r[1], phong=r[2], tu=ngay(r[4]), den=ngay(r[5]), tt=r[8]) for r in danh_sach('/quan-ly/nghi-phep', 'NP')]
le = {ngay(r[0]) for r in bang(trang(f'/quan-ly/nghi-phep/xem?ma={nghi[0]["ma"]}')) if len(r) == 2 and re.fullmatch(r'\d\d/\d\d/\d{4}', r[0])}
assert len(le) == 12
kq = []
for r in danh_sach('/quan-ly/thanh-toan', 'DN'):
    ma, ten, tu, den, tt = r[0], r[1], ngay(r[3]), ngay(r[4]), r[7]
    if tt != 'Đã duyệt' or not date(2026, 7, 1) <= den <= date(2026, 9, 30):
        continue
    text = trang(f'/quan-ly/thanh-toan/xem?ma={ma}')
    phong = re.search(r'Bộ phận: (Phòng [^·<]+?)\s*<', text) or re.search(r'Bộ phận: (.+?)(?: Nơi công tác|$)', chu(text))
    phong = chu(phong.group(1))
    ghi_chu = chu(text).split('Ghi chú:')[-1]
    if 'Đã nộp lại phụ cấp' in ghi_chu:
        continue
    phu_cap = sum(tien(m[3]) for m in bang(text) if len(m) == 4 and m[1] == 'Phụ cấp lưu trú')
    ngay_di = [tu + timedelta(days=i) for i in range((den - tu).days + 1)]
    trung = {}
    for d in nghi:
        if d['tt'] == 'Đã duyệt' and (d['ten'], d['phong']) == (ten, phong):
            n = sum(d['tu'] <= x <= d['den'] and x.weekday() < 5 and x not in le for x in ngay_di)
            if n:
                trung[d['ma']] = n
    if trung:
        so = sum(trung.values())
        thu = phu_cap * so / len(ngay_di)
        assert thu == int(thu)
        kq.append({'ho_so': ma, 'don_nghi': list(trung), 'so_ngay_trung': so, 'tien_thu_hoi': int(thu)})
Path(out, 'answer.json').write_text(json.dumps({'trung_ngay': kq, 'tong_thu_hoi': sum(k['tien_thu_hoi'] for k in kq)}, ensure_ascii=False, indent=2), encoding='utf-8')
