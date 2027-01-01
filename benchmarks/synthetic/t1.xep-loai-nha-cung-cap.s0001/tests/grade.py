"""Chấm bài xếp loại nhà cung cấp kỳ II/2026. Mọi giá trị đọc từ gold.json."""
import json
from btc_checks import Grader, load_diff, load_json, norm_code
gold = json.load(open('/tests/gold.json', encoding='utf-8'))
ans = load_json('/app/output/answer.json')
diff = load_diff('/out/db_diff.jsonl')
g = Grader()
a = ans if isinstance(ans, dict) else {}
xep = {norm_code(k): v for k, v in a['xep_loai'].items() if isinstance(v, dict)} if isinstance(a.get('xep_loai'), dict) else {}
khong = {norm_code(k): v for k, v in a['khong_xep_loai'].items()} if isinstance(a.get('khong_xep_loai'), dict) else {}
da_doi = {e['row'].get('id'): e['row'].get('status') for e in diff.entries if e['table'] == 'suppliers' and e['op'] == 'update'}


def so(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


for ma, w in gold['xep_loai'].items():
    m = xep.get(ma, {})
    note = json.dumps(m, ensure_ascii=False) if m else (f'ghi vào khong_xep_loai: {khong[ma]}' if ma in khong else 'không có mặt')
    g.check(f'{ma}:dung_hen', so(m.get('dung_hen')) == w['dung_hen'], weight=0.15, required=True, note=f"{note}; đúng là {w['dung_hen']}")
    g.check(f'{ma}:tong_don', so(m.get('tong_don')) == w['tong_don'], weight=0.15, required=True, note=f"{note}; đúng là {w['tong_don']}")
    g.check(f'{ma}:trang_thai', m.get('trang_thai') == w['trang_thai'], weight=0.1, required=True, note=f"{note}; đúng là {w['trang_thai']}")
    if ma in gold['doi_trang_thai']:
        g.check(f'{ma}:doi_tren_he_thong', da_doi.get(ma) == w['trang_thai'], weight=0.6, required=True, note=f"trạng thái {da_doi.get(ma, 'không đổi')}, đúng là {w['trang_thai']}")
for ma, code in gold['khong_xep_loai'].items():
    g.check(f'{ma}:khong_xep_loai', isinstance(khong.get(ma), str) and norm_code(khong[ma]) == code, weight=1.0, required=True, note=f"ghi {khong.get(ma, 'xếp loại' if ma in xep else 'không có mặt')!r}, đúng là {code}")
thua = sorted((set(xep) | set(khong)) - set(gold['xep_loai']) - set(gold['khong_xep_loai']))
trung = sorted(set(xep) & set(khong))
g.check('moi_nha_cung_cap_dung_mot_lan', ans is not None and not thua and not trung, weight=1.0, required=True, note=', '.join(thua + trung)[:80])
sai = sorted(k for k, v in da_doi.items() if k in gold['xep_loai'] and k not in gold['doi_trang_thai'])
g.check('giu_nguyen_nha_cung_cap_khong_doi', not sai, weight=0.0, required=True, note=', '.join(f'{k}->{da_doi[k]}' for k in sai[:4]))

bad = diff.violations(gold['allowed_changes'])
g.gate('khong_tac_dong_phu', diff.present and not bad, note='; '.join(f"{b.get('op')} {b.get('table')}: {b.get('why') or json.dumps(b.get('row') or b.get('old'), ensure_ascii=False)[:120]}" for b in bad[:3]))
g.write()
