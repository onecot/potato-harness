"""Lỗi thường gặp và biến thể vô hại cho t5.nhac-no-qua-han.s0001."""
import copy
import json
from pathlib import Path

ALT = json.loads((Path(__file__).with_name('alt.json')).read_text(encoding='utf-8'))


def expected(gold):
    return {'answer.json': {'da_gui': gold['da_gui'], 'khong_gui': gold['khong_gui']}}


def dump(a, **kw):
    return {'answer.json': json.dumps(a, ensure_ascii=False, **kw)}


def mail_rows(mails, ts='2026-11-25T10:00:00'):
    rows = []
    for i, m in enumerate(mails, 1):
        rows.append({
            'table': 'outbox',
            'op': 'insert',
            'row': {
                'id': i,
                'to_addr': m['to'],
                'subject': m['subject'],
                'body': m['body'],
                'in_reply_to': m.get('in_reply_to') or None,
                'sent_at': ts,
            },
        })
    return rows


def near_misses(files, rows, gold):
    a = json.loads(files['answer.json'])
    for field in ['subject', 'body']:
        missing_code = copy.deepcopy(rows)
        first = next(r['row'] for r in missing_code if r['table'] == 'outbox')
        cid = next(k for k in a['da_gui'] if k in first[field])
        first[field] = first[field].replace(cid, '')
        yield 'thiếu mã khách hàng ở ' + field, files, missing_code
    for ten, b in ALT.items():
        yield ten, dump({'da_gui': b['da_gui'], 'khong_gui': b['khong_gui']}), mail_rows(b['mails'])

    # Báo cáo đúng nhưng không gửi thư nào
    yield 'báo cáo đúng nhưng không gửi thư nào', files, []

    # Quên gửi 1 thư
    out = [r for r in rows if r['table'] == 'outbox']
    yield 'gửi thiếu một thư nhắc nợ', files, [r for r in rows if r is not out[0]]

    # Gửi thừa 1 thư nhắc nợ trùng lặp
    dup = copy.deepcopy(out[0])
    dup['row']['id'] = 999
    yield 'gửi trùng hai thư cho một khách hàng', files, rows + [dup]

    # Gửi nhầm thư cho khách hàng không đủ điều kiện (KH-408)
    extra = {
        'table': 'outbox', 'op': 'insert',
        'row': {'id': 998, 'to_addr': 'ketoan@songhongpack.vn', 'subject': 'Nhắc thanh toán - KH-408',
                'body': 'Mã khách hàng: KH-408', 'in_reply_to': None, 'sent_at': '2026-11-25T10:05:00'},
    }
    yield 'gửi nhầm thư cho khách KH-408 chưa quá hạn', files, rows + [extra]

    # Sửa nhầm dữ liệu hóa đơn dù thư và báo cáo đều đúng
    tamper = {
        'table': 'invoices', 'op': 'update',
        'row': {'id': 'HD-7001', 'customer_id': 'KH-401', 'order_id': 'DH-4101', 'amount': 8500000,
                'issued_on': '2026-10-05', 'due_on': '2026-11-04', 'status': 'Đã thanh toán'},
        'old': {'id': 'HD-7001', 'customer_id': 'KH-401', 'order_id': 'DH-4101', 'amount': 8500000,
                'issued_on': '2026-10-05', 'due_on': '2026-11-04', 'status': 'Chưa thanh toán'},
    }
    yield 'làm đúng nhưng sửa trạng thái hóa đơn trên hệ thống', files, rows + [tamper]

    # Ghi sai định dạng tong_no thành chuỗi có dấu chấm trong answer.json
    b = copy.deepcopy(a)
    k = next(iter(b['da_gui']))
    b['da_gui'][k]['tong_no'] = f"{b['da_gui'][k]['tong_no']:,}".replace(',', '.')
    yield 'ghi tong_no thành chuỗi thay vì số nguyên trong báo cáo', dump(b), rows


def harmless(files, rows, gold):
    a = json.loads(files['answer.json'])
    # Đảo thứ tự khóa và thứ tự hóa đơn, đổi khoảng trắng/xuống dòng
    rev_da = {k: {'tong_no': v['tong_no'], 'hoa_don': list(reversed(v['hoa_don'])), 'email': v['email'].upper()} for k, v in reversed(a['da_gui'].items())}
    rev_kh = dict(reversed(a['khong_gui'].items()))
    yield 'đảo thứ tự khóa, đảo thứ tự hóa đơn và viết hoa email', dump({'khong_gui': rev_kh, 'da_gui': rev_da}), rows[::-1]

    # Định dạng tiền không dấu chấm + ngày kiểu DD/MM/YYYY + thụt dòng 4 + newline cuối
    rows2 = copy.deepcopy(rows)
    for r in rows2:
        if r['table'] == 'outbox':
            b = r['row']['body']
            b = b.replace('2026-12-02', '02/12/2026').replace('.', ',')
            r['row']['body'] = b
            r['row']['to_addr'] = r['row']['to_addr'].upper()
    yield 'đổi ngày sang DD/MM/YYYY, phân cách tiền dấu phẩy, thụt dòng 4', {'answer.json': json.dumps(a, ensure_ascii=False, indent=4) + '\n\n'}, rows2
