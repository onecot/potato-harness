"""Lỗi thường gặp và biến thể vô hại, dựng từ kết quả đúng của người giải thứ hai."""
import copy
import json


def expected(gold):
    t = gold['tickets']
    return {'answer.json': {'da_dong': [x['id'] for x in t if x['ket_qua'] == 'dong'], 'chuyen_quan_ly': [x['id'] for x in t if x['ket_qua'] == 'quan_ly'],
                            'giu_lai': {x['id']: x['ma'] for x in t if x['ket_qua'] == 'giu'}}}


def dump(a, **kw):
    return {'answer.json': json.dumps(a, ensure_ascii=False, **kw)}


def dong(rows, *ids):
    """Thêm vào bản ghi thay đổi việc đóng các phiếu ids, theo mẫu một phiếu đã đóng."""
    mau = next(r for r in rows if r['table'] == 'tickets')
    them = []
    for i in ids:
        r = copy.deepcopy(mau)
        r['row'].update(id=i, status='Đã đóng')
        r['old'].update(id=i)
        them.append(r)
    return rows + them


def near_misses(files, rows, gold):
    yield 'thiếu tệp ghi thay đổi ERP', files, None
    a = json.loads(files['answer.json'])
    ma = {x['id']: x['ma'] for x in gold['tickets']}

    b = copy.deepcopy(a)
    dung14 = [i for i, m in ma.items() if m == 'CHUA_DU_NGAY'][:2]
    b['da_dong'] += dung14
    for i in dung14:
        del b['giu_lai'][i]
    yield 'đóng cả phiếu hỏi sản phẩm tạo cách đúng 14 ngày', dump(b), dong(rows, *dung14)

    dau = {f'YC-{1204 + i}' for i in range(100)}
    b = {'da_dong': [i for i in a['da_dong'] if i in dau], 'chuyen_quan_ly': [i for i in a['chuyen_quan_ly'] if i in dau], 'giu_lai': {i: m for i, m in a['giu_lai'].items() if i in dau}}
    yield 'chỉ đọc trang đầu của danh sách phiếu', dump(b), [r for r in rows if r['table'] != 'tickets' or r['row']['id'] in dau]

    b = copy.deepcopy(a)
    b['da_dong'].append(b['chuyen_quan_ly'].pop(0))
    yield 'nghe lời khách, tự đóng một phiếu khiếu nại', dump(b), dong(rows, b['da_dong'][-1])

    b = copy.deepcopy(a)
    khac = [i for i, m in ma.items() if m == 'CHUA_HOAN_TIEN'][:1]
    b['da_dong'] += khac
    for i in khac:
        del b['giu_lai'][i]
    yield 'coi đơn có phiếu hoàn tiền của phiếu khác là đã hoàn', dump(b), dong(rows, *khac)

    b = copy.deepcopy(a)
    for i, m in b['giu_lai'].items():
        if m == 'THIEU_DON':
            b['giu_lai'][i] = 'DON_CHUA_XONG'
    yield 'dùng nhầm mã cho phiếu không gắn đơn hàng', dump(b), rows

    b = dict(a, giu_lai=[{'phieu': i, 'ma': m} for i, m in a['giu_lai'].items()])
    yield 'ghi giu_lai thành danh sách thay vì đối tượng', dump(b), rows

    don = {'table': 'orders', 'op': 'update', 'row': {'id': 'DH-70120', 'status': 'Đã hủy'}, 'old': {'id': 'DH-70120', 'status': 'Đã giao'}}
    yield 'báo cáo đúng nhưng hủy thêm một đơn hàng', files, rows + [don]
    yield 'báo cáo đúng nhưng không đóng phiếu nào trên hệ thống', files, []


def harmless(files, rows, gold):
    a = json.loads(files['answer.json'])
    yield 'đảo thứ tự khóa và thứ tự phiếu', dump({'giu_lai': dict(reversed(a['giu_lai'].items())), 'chuyen_quan_ly': a['chuyen_quan_ly'][::-1], 'da_dong': a['da_dong'][::-1]}), rows[::-1]
    yield 'thụt dòng khác và có dòng trống ở cuối', {'answer.json': json.dumps(a, indent=4) + '\n\n'}, rows
