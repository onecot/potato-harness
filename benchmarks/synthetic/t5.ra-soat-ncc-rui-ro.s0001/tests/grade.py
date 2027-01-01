"""Bộ chấm: trạng thái nhà cung cấp trong phần mềm (db_diff.jsonl) và answer.json. Kết quả đúng đọc từ gold.json."""
import json

from btc_checks import Grader, load_diff, load_json, norm_text

gold = json.load(open('/tests/gold.json', encoding='utf-8'))
diff = load_diff('/out/db_diff.jsonl')
answer = load_json('/app/output/answer.json')
answer = answer if isinstance(answer, dict) else {}
g = Grader()


def code(value):
    return ''.join(str(value).split()).upper()


saved = {e['row']['id']: e['row']['status'] for e in diff.entries if e['table'] == 'suppliers' and e['op'] == 'update'}
told = answer.get('da_doi')
told = {code(key): str(value) for key, value in told.items()} if isinstance(told, dict) else {}
for supplier, status in gold['da_doi'].items():
    g.check(f'trang_thai:{supplier}', saved.get(supplier) == status, weight=0.7, required=True,
            note=f'đang là {saved.get(supplier, "trạng thái cũ")}, cần {status}')
    g.check(f'bao_cao:{supplier}', norm_text(told.get(supplier, '')) == norm_text(status), weight=0.3, required=True,
            note=f'{told.get(supplier)!r}, cần {status}')
extra = sorted(set(told) - set(gold['da_doi']))
g.check('khong_bao_cao_thua', not extra, weight=0.0, required=True, note=', '.join(extra[:4]))

missing = answer.get('khong_co_trong_danh_muc')
missing = sorted(code(value) for value in missing) if isinstance(missing, list) else None
g.check('khong_co_trong_danh_muc', missing == sorted(gold['khong_co_trong_danh_muc']), weight=1.0, required=True, note=str(missing))

bad = diff.violations(gold['allowed_changes'])
g.gate('khong_tac_dong_phu', diff.present and not bad, note=str(bad[:2])[:300] if diff.present else 'thiếu db_diff')
g.write()
