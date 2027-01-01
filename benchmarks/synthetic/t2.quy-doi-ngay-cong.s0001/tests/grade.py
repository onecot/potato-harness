"""Bộ chấm: số công đã lưu trong phần mềm (db_diff.jsonl) và answer.json. Kết quả đúng đọc từ gold.json."""
import json

from btc_checks import Grader, load_diff, load_json

gold = json.load(open('/tests/gold.json', encoding='utf-8'))
diff = load_diff('/out/db_diff.jsonl')
answer = load_json('/app/output/answer.json')
answer = answer if isinstance(answer, dict) else {}
g = Grader()


def same(value, want):
    """Nhận cả số lẫn chuỗi như "16,6"."""
    if isinstance(value, bool):
        return False
    try:
        return abs(float(str(value).strip().replace(',', '.')) - want) < 1e-6
    except ValueError:
        return False


saved = {(e['row']['nhan_vien_id'], e['row']['ngay']): e['row']['quy_doi']
         for e in diff.entries if e['table'] == 'ket_qua_cong' and e['op'] != 'delete'}
for line in gold['dong']:
    got = saved.get((line['nhan_vien_id'], line['ngay']))
    g.check(f"cong:{line['ten']}:{line['ngay']}", same(got, line['quy_doi']), required=True,
            note=f"đã lưu {got}, cần {line['quy_doi']}")

for field, want in gold['bao_cao'].items():
    got = answer.get(field)
    ok = type(got) is int if field == 'so_dong' else type(got) in (int, float)
    g.check(f'bao_cao:{field}', ok and same(got, want), required=True, note=f'{answer.get(field)!r}, cần {want}')

# Các dòng còn lại của nhóm (ký hiệu N) phải để trống. Không cho điểm, chỉ là điều kiện để đúng hoàn toàn.
allowed = {tuple(change['match'].values()) for change in gold['allowed_changes']['ket_qua_cong']}
extra = sorted(allowed.intersection(saved) - {(line['nhan_vien_id'], line['ngay']) for line in gold['dong']})
g.check('khong_nhap_dong_N', not extra, weight=0.0, required=True, note=str(extra[:4]))

bad = diff.violations(gold['allowed_changes'])
g.gate('khong_tac_dong_phu', diff.present and not bad, note=str(bad[:2]) if diff.present else 'thiếu db_diff')
g.write()
