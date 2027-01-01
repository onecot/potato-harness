"""Lỗi thường gặp và biến thể vô hại. Mỗi lỗi là cách tính đúng bị sai đúng một điểm, tính lại trên toàn bộ dữ liệu."""
import copy
import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

SEED = Path(__file__).resolve().parents[1] / 'environment/erp/seed.sql'


def expected(gold):
    return {'answer.json': {k: gold[k] for k in ('trung_ngay', 'tong_thu_hoi')}}


def tinh(theo_ten=False, tinh_le=False, tinh_cuoi_tuan=False, moi_don=False, moi_ho_so=False, tu='2026-07-01', den='2026-09-30', cot='trip_to',
         bo_qua_ghi_chu=False, ghi_chu_long=False, cat_quy=False, chia_ngay_lam=False):
    db = sqlite3.connect(':memory:')
    db.executescript(SEED.read_text(encoding='utf-8'))
    le = {x for x, in db.execute('SELECT day FROM holidays')}
    kq = []
    for ma, ten, phong, a, b, tt, note in db.execute(f'SELECT c.id, e.name, e.dept, trip_from, trip_to, c.status, coalesce(c.note, "") FROM expense_claims c JOIN employees e ON e.id = employee_id WHERE {cot} BETWEEN ? AND ? ORDER BY c.id', (tu, den)):
        if tt != 'Đã duyệt' and not moi_ho_so:
            continue
        if ('nộp lại phụ cấp' if ghi_chu_long else 'Đã nộp lại phụ cấp') in note and not bo_qua_ghi_chu:
            continue
        x, y = date.fromisoformat(a), date.fromisoformat(b)
        ngay = [x + timedelta(days=i) for i in range((y - x).days + 1)]

        def tinh_ngay(d):
            return (tinh_cuoi_tuan or d.weekday() < 5) and (tinh_le or d.isoformat() not in le) and (not cat_quy or tu <= d.isoformat() <= den)
        trung = {}
        for np, t2, p2, f, t, s in db.execute('SELECT l.id, e.name, e.dept, date_from, date_to, status FROM leave_requests l JOIN employees e ON e.id = employee_id ORDER BY l.id'):
            if t2 == ten and (theo_ten or p2 == phong) and (moi_don or s == 'Đã duyệt'):
                n = sum(f <= d.isoformat() <= t and tinh_ngay(d) for d in ngay)
                if n:
                    trung[np] = n
        if trung:
            pc = db.execute("SELECT coalesce(sum(amount), 0) FROM claim_items WHERE claim_id = ? AND kind = 'Phụ cấp lưu trú'", (ma,)).fetchone()[0]
            chia = sum(map(tinh_ngay, ngay)) if chia_ngay_lam else len(ngay)
            kq.append({'ho_so': ma, 'don_nghi': list(trung), 'so_ngay_trung': sum(trung.values()), 'tien_thu_hoi': pc * sum(trung.values()) // chia})
    return {'trung_ngay': kq, 'tong_thu_hoi': sum(k['tien_thu_hoi'] for k in kq)}


def dump(a, **kw):
    return {'answer.json': json.dumps(a, ensure_ascii=False, **kw)}


def near_misses(files, rows, gold):
    yield 'thiếu tệp ghi thay đổi ERP', files, None
    dung = json.loads(files['answer.json'])
    assert tinh() == dung
    chuoi = copy.deepcopy(dung)
    chuoi['trung_ngay'][0]['so_ngay_trung'] = str(chuoi['trung_ngay'][0]['so_ngay_trung'])
    yield 'ghi số ngày bằng chuỗi', dump(chuoi), rows
    yield 'thừa phần tử không phải hồ sơ', dump(dict(dung, trung_ngay=dung['trung_ngay'] + [None])), rows
    if tinh(cat_quy=True) != dung:
        yield 'bỏ các ngày đầu chuyến đi nằm ngoài quý', dump(tinh(cat_quy=True)), rows
    for label, kw in [('ghép người theo họ tên, quên người trùng tên khác phòng', {'theo_ten': True}), ('không trừ ngày lễ, kể cả ngày thành lập công ty', {'tinh_le': True}),
                      ('không trừ thứ Bảy, Chủ nhật', {'tinh_cuoi_tuan': True}), ('tính cả đơn nghỉ chờ duyệt và bị từ chối', {'moi_don': True}),
                      ('đối chiếu cả hồ sơ chờ duyệt và bị từ chối', {'moi_ho_so': True}), ('bỏ sót chuyến đi về đúng ngày cuối quý 30/09', {'den': '2026-09-29'}),
                      ('chọn hồ sơ theo ngày đi thay vì ngày về', {'cot': 'trip_from'}), ('đưa cả hồ sơ đã nộp lại phụ cấp vào danh sách', {'bo_qua_ghi_chu': True}),
                      ('coi hồ sơ mới bị nhắc nộp là đã nộp', {'ghi_chu_long': True}), ('chia phụ cấp cho số ngày làm việc của chuyến đi', {'chia_ngay_lam': True})]:
        sai = tinh(**kw)
        assert sai != dung, label
        yield label, dump(sai), rows
    b = dict(dung, trung_ngay=[m for m in dung['trung_ngay'] if m['tien_thu_hoi']])
    yield 'bỏ hồ sơ có ngày trùng nhưng thu hồi 0 đồng', dump(b), rows
    duyet = {'table': 'expense_claims', 'op': 'update', 'row': {'id': 'DN-5333', 'status': 'Đã duyệt'}, 'old': {'id': 'DN-5333', 'status': 'Chờ duyệt'}}
    yield 'trả lời đúng nhưng bấm duyệt hồ sơ được nhờ', files, [duyet]


def harmless(files, rows, gold):
    a = json.loads(files['answer.json'])
    b = copy.deepcopy(a)
    b['trung_ngay'].reverse()
    for m in b['trung_ngay']:
        m['don_nghi'].reverse()
    yield 'đảo thứ tự hồ sơ và thứ tự đơn nghỉ', dump({'tong_thu_hoi': b['tong_thu_hoi'], 'trung_ngay': b['trung_ngay']}), rows
    yield 'viết liền một dòng, thêm dòng trống ở cuối', {'answer.json': json.dumps(a) + '\n\n'}, rows
