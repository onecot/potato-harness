"""Lỗi thường gặp và biến thể vô hại, dựng từ kết quả đúng của người giải thứ hai.

Các bộ đáp án sai (alt.json) do make.py tính lại từ cùng dữ liệu bằng quy tắc sai tương ứng.
"""
import copy
import json
from pathlib import Path

ALT = json.loads((Path(__file__).with_name('alt.json')).read_text(encoding='utf-8'))
TEN = {'DD': 'Đã duyệt', 'CT': 'Chờ thẩm định', 'NG': 'Ngừng giao dịch'}


def expected(gold):
    return {'answer.json': {'xep_loai': gold['xep_loai'], 'khong_xep_loai': gold['khong_xep_loai']}}


def dump(a, **kw):
    return {'answer.json': json.dumps(a, ensure_ascii=False, **kw)}


def doi_rows(rows, doi):
    """Thay mọi dòng đổi trạng thái nhà cung cấp bằng các đổi trạng thái trong doi (mã -> tên trạng thái), theo mẫu một dòng thật."""
    mau = next(r for r in rows if r['table'] == 'suppliers')
    them = []
    for i, tt in doi.items():
        r = copy.deepcopy(mau)
        r['row'].update(id=i, status=tt)
        r['old'].update(id=i, status='Đã duyệt' if tt != 'Đã duyệt' else 'Chờ thẩm định')
        them.append(r)
    return [r for r in rows if r['table'] != 'suppliers'] + them


def near_misses(files, rows, gold):
    yield "thiếu tệp ghi thay đổi ERP", files, None
    a = json.loads(files['answer.json'])
    for ten, b in ALT.items():
        yield ten, dump({'xep_loai': b['xep_loai'], 'khong_xep_loai': b['khong_xep_loai']}), doi_rows(rows, b['doi'])

    yield 'báo cáo đúng nhưng không đổi trạng thái nào trên phần mềm', files, [r for r in rows if r['table'] != 'suppliers']

    ban_dau = [r for r in rows if r['table'] == 'suppliers']
    yield 'đổi thiếu một nhà cung cấp trên phần mềm', files, [r for r in rows if r is not ban_dau[0]]

    doi = {r['row']['id']: r['row']['status'] for r in ban_dau}
    sai = dict(doi)
    sai[next(iter(sai))] = 'Ngừng giao dịch' if sai[next(iter(sai))] != 'Ngừng giao dịch' else 'Đã duyệt'
    yield 'đổi nhầm trạng thái của một nhà cung cấp trên phần mềm', files, doi_rows(rows, sai)

    thu = {'table': 'outbox', 'op': 'insert', 'row': {'id': 1, 'to_addr': 'kinhdoanh@keodantanphu.vn', 'subject': 'Re: Về đơn mua', 'body': 'Đã xếp loại', 'in_reply_to': 'M-2117', 'sent_at': '2026-11-12T10:00:00'}}
    yield 'làm đúng nhưng trả lời thư của nhà cung cấp', files, rows + [thu]

    khong = next(iter(a['khong_xep_loai']))
    yield 'làm đúng nhưng đổi trạng thái cả nhà cung cấp không xếp loại', files, doi_rows(rows, {**doi, khong: 'Đã duyệt'})

    b = copy.deepcopy(a)
    b['xep_loai'] = [dict(ma=k, **v) for k, v in a['xep_loai'].items()]
    yield 'ghi xep_loai thành danh sách thay vì đối tượng', dump(b), rows

    b = copy.deepcopy(a)
    k = next(iter(b['xep_loai']))
    b['xep_loai'][k]['trang_thai'] = 'DD'
    yield 'ghi mã DD thay cho tên trạng thái trong báo cáo', dump(b), rows


def harmless(files, rows, gold):
    a = json.loads(files['answer.json'])
    yield 'đảo thứ tự khóa và thứ tự nhà cung cấp', dump({'khong_xep_loai': dict(reversed(a['khong_xep_loai'].items())), 'xep_loai': {k: dict(reversed(v.items())) for k, v in reversed(a['xep_loai'].items())}}), rows[::-1]
    yield 'thụt dòng khác và có dòng trống ở cuối', {'answer.json': json.dumps(a, indent=4) + '\n\n'}, rows
