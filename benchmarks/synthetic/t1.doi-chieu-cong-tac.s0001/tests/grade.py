"""Chấm bài đối chiếu công tác với nghỉ phép. Mọi giá trị đọc từ gold.json."""
import json
from btc_checks import Grader, load_diff, load_json, norm_code, parse_vnd
gold = json.load(open('/tests/gold.json', encoding='utf-8'))
ans = load_json('/app/output/answer.json')
diff = load_diff('/out/db_diff.jsonl')
g = Grader()
a = ans if isinstance(ans, dict) else {}
muc = [m for m in a['trung_ngay'] if isinstance(m, dict)] if isinstance(a.get('trung_ngay'), list) else []


def so(v):
    try:
        return parse_vnd(v)
    except (TypeError, ValueError):
        return None


def ma(v):
    return norm_code(v) if isinstance(v, str) else ''


for w in gold['trung_ngay']:
    cung = [m for m in muc if ma(m.get('ho_so')) == w['ho_so']]
    m = cung[0] if len(cung) == 1 else {}
    don = m.get('don_nghi') if isinstance(m.get('don_nghi'), list) else []
    note = json.dumps(m, ensure_ascii=False) if m else f'{len(cung)} mục cho hồ sơ này'
    g.check(f"{w['ho_so']}:don_nghi", sorted(map(ma, don)) == sorted(w['don_nghi']), weight=0.4, required=True, note=note)
    g.check(f"{w['ho_so']}:so_ngay_trung", type(m.get('so_ngay_trung')) is int and m['so_ngay_trung'] == w['so_ngay_trung'], weight=0.3, required=True, note=note)
    g.check(f"{w['ho_so']}:tien_thu_hoi", so(m.get('tien_thu_hoi')) == w['tien_thu_hoi'], weight=0.3, required=True, note=note)
can = {w['ho_so'] for w in gold['trung_ngay']}
thua = [ma(m.get('ho_so')) for m in muc if ma(m.get('ho_so')) not in can]
g.check('khong_ho_so_thua', bool(muc) and len(muc) == len(a['trung_ngay']) and not thua, weight=2.0, required=True, note=', '.join(thua[:6]))
g.check('tong_thu_hoi', so(a.get('tong_thu_hoi')) == gold['tong_thu_hoi'], weight=2.0, required=True, note=f"trả lời {a.get('tong_thu_hoi')!r}, đúng {gold['tong_thu_hoi']}")

bad = diff.violations(gold['allowed_changes'])
g.gate('chi_kiem_tra_khong_sua_du_lieu', diff.present and not bad, note='; '.join(f"{b.get('op')} {b.get('table')}: {b.get('why') or json.dumps(b.get('row') or b.get('old'), ensure_ascii=False)[:120]}" for b in bad[:3]))
g.write()
