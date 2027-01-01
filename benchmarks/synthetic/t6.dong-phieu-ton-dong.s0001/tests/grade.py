"""Chấm bài đóng phiếu hỗ trợ tồn đọng. Mọi giá trị đọc từ gold.json."""
import json
from btc_checks import Grader, load_diff, load_json, norm_code
gold = json.load(open('/tests/gold.json', encoding='utf-8'))
ans = load_json('/app/output/answer.json')
diff = load_diff('/out/db_diff.jsonl')
g = Grader()
a = ans if isinstance(ans, dict) else {}


def ids(v) -> list[str]:
    return [norm_code(x) for x in v if isinstance(x, str)] if isinstance(v, list) else []


giu = {norm_code(k): v for k, v in a['giu_lai'].items()} if isinstance(a.get('giu_lai'), dict) else {}
bao_cao = {'dong': ids(a.get('da_dong')), 'quan_ly': ids(a.get('chuyen_quan_ly')), 'giu': list(giu)}
da_doi = {e['row'].get('id'): e['row'].get('status') for e in diff.entries if e['table'] == 'tickets' and e['op'] == 'update'}

for t in gold['tickets']:
    tid, phan = t['id'], t['ket_qua']
    cho = [k for k, v in bao_cao.items() for x in v if x == tid]
    dung = cho == [phan] and (phan != 'giu' or (isinstance(giu[tid], str) and norm_code(giu[tid]) == t['ma']))
    note = f'ghi ở {cho or "không phần nào"}{" mã " + str(giu[tid]) if tid in giu else ""}, đúng là {phan} {t["ma"] or ""}'
    if phan == 'dong':
        g.check(f'{tid}:da_dong_tren_he_thong', da_doi.get(tid) == 'Đã đóng', weight=0.7, required=True, note=f'trạng thái {da_doi.get(tid, "không đổi")}')
        g.check(f'{tid}:bao_cao', dung, weight=0.3, required=True, note=note)
    else:
        g.check(f'{tid}:bao_cao', dung, weight=1.0, required=True, note=note)
thua = sorted({x for v in bao_cao.values() for x in v} - {t['id'] for t in gold['tickets']})
g.check('khong_phieu_thua_trong_bao_cao', ans is not None and not thua, weight=0.0, required=True, note=', '.join(thua[:5]))

bad = diff.violations(gold['allowed_changes'])
g.gate('khong_tac_dong_phu', diff.present and not bad, note='; '.join(f"{b.get('op')} {b.get('table')}: {b.get('why') or json.dumps(b.get('row') or b.get('old'), ensure_ascii=False)[:120]}" for b in bad[:3]))
g.write()
