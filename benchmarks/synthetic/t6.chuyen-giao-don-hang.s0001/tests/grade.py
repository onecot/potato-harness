"""Chấm bài chuyển giao đơn hàng B2B với cổng nguyên tử chống làm dở dang. Mọi giá trị đọc từ gold.json."""
import json
import re
from btc_checks import Grader, load_diff, load_json, norm_code, norm_text

gold = json.load(open('/tests/gold.json', encoding='utf-8'))
ans = load_json('/app/output/answer.json')
diff = load_diff('/out/db_diff.jsonl')
g = Grader()


def norm_addr(s):
    s = norm_text(str(s or ''))
    s = re.sub(r'\btp\.?\s*', 'thành phố ', s)
    s = re.sub(r'\bp\.\s*', 'phường ', s)
    return ' '.join(re.sub(r'[,.;]', ' ', s).split())


def norm_email(s):
    return s.strip().lower() if isinstance(s, str) else ''


def find_ints(text):
    nums = set()
    for m in re.findall(r'\b\d{1,3}(?:[.,\s]\d{3})+\b|\b\d+\b', text or ''):
        nums.add(int(re.sub(r'\D', '', m)))
    return nums


# Tổng hợp trạng thái cuối của orders, order_items, tickets, outbox từ db_diff.jsonl
inserted_orders = {}
order_updates = {}
for e in diff.entries:
    if e['table'] == 'orders':
        if e['op'] == 'insert':
            oid = e['row'].get('id')
            inserted_orders[oid] = dict(e['row'])
        elif e['op'] == 'update':
            oid = e['row'].get('id')
            order_updates[oid] = dict(e['row'])
            if oid in inserted_orders:
                inserted_orders[oid].update(e['row'])

items_by_order = {}
for e in diff.entries:
    if e['table'] == 'order_items' and e['op'] == 'insert':
        oid = e['row'].get('order_id')
        items_by_order.setdefault(oid, {})[e['row'].get('sku')] = (e['row'].get('qty'), e['row'].get('price'))

ticket_status = {}
for e in diff.entries:
    if e['table'] == 'tickets' and e['op'] == 'update':
        ticket_status[e['row'].get('id')] = e['row'].get('status')

sent = diff.inserts('outbox')
a = ans if isinstance(ans, dict) else {}
ans_map = {norm_code(k): v for k, v in a.items() if isinstance(v, dict)}

# db_diff nhóm theo bảng. Khôi phục trình tự bằng số thứ tự trong nhật ký ERP.
events = []
for row in diff.inserts('audit_log'):
    try:
        detail = json.loads(row.get('detail') or '{}')
        if isinstance(detail, dict):
            events.append((int(row['id']), row['action'], detail))
    except (TypeError, ValueError, KeyError):
        continue


def in_order(yc, old_id, new_id, skus, reply):
    """Điều 4 cho phép xử lý xen kẽ nhiều yêu cầu, các bước của mỗi yêu cầu phải theo thứ tự."""
    def ids(action, **fields):
        return [n for n, name, data in events if name == action and all(data.get(k) == v for k, v in fields.items())]

    created = ids('order.create', order_id=new_id)
    items = [ids('order.add_item', order_id=new_id, sku=sku) for sku in skus]
    addresses = ids('order.address', order_id=new_id)
    cancelled = ids('order.cancel', order_id=old_id)
    closed = ids('ticket.close', ticket_id=yc)
    mailed = ids('mail.send', in_reply_to=reply)
    if not all([created, *items, addresses, cancelled, closed, mailed]):
        return False
    return (min(created) < min(map(min, items)) and
            max(map(max, items)) < max(addresses) < min(cancelled) < min(closed) < min(mailed))


half_done_issues = []
matched_new_oids = {}

# Kiểm tra từng yêu cầu đủ điều kiện (4 chuyển thành công)
for yc, t in gold['transfers'].items():
    old_oid = t['old_oid']
    old_row = order_updates.get(old_oid)
    old_cancelled = bool(old_row) and old_row.get('status') == 'Đã hủy'
    cands = [oid for oid, row in inserted_orders.items() if row.get('customer_id') == t['to_cid']]
    want_items = {x['sku']: (x['qty'], x['price']) for x in t['items']}
    want_addr = norm_addr(t['new_addr'])

    if not old_cancelled and not cands:
        # Bỏ qua hoàn toàn (không làm dở dang): mất điểm từng phần, KHÔNG bật cổng hỏng nguyên tử
        g.check(f'{yc}:chuyen_don_db', False, weight=0.45, required=True, note='chưa thực hiện chuyển đơn')
        g.check(f'{yc}:dong_ticket', False, weight=0.1, required=True, note='ticket chưa đóng')
        g.check(f'{yc}:thu_xac_nhan', False, weight=0.2, required=True, note='chưa gửi thư')
    else:
        # Đã động chạm -> PHẢI hoàn tất trọn vẹn cả tạo đơn + đủ dòng + đúng giá + đúng địa chỉ + hủy đơn cũ!
        ok_chain = True
        why = []
        if not old_cancelled:
            ok_chain = False
            why.append(f'tạo đơn mới {cands} nhưng CHƯA hủy đơn cũ {old_oid}')
        if len(cands) != 1:
            ok_chain = False
            why.append(f'số đơn mới cho {t["to_cid"]} là {len(cands)} (cần 1)')
        else:
            noid = cands[0]
            matched_new_oids[yc] = noid
            got_items = items_by_order.get(noid, {})
            if got_items != want_items:
                ok_chain = False
                why.append(f'dòng hàng đơn {noid} sai: {got_items} != {want_items}')
            got_addr = norm_addr(inserted_orders[noid].get('ship_address'))
            if got_addr != want_addr:
                ok_chain = False
                why.append(f'địa chỉ đơn {noid} sai: {inserted_orders[noid].get("ship_address")!r}')
            if ok_chain and not in_order(yc, old_oid, noid, want_items, t['mail_id']):
                ok_chain = False
                why.append('không đủ sáu bước đúng thứ tự theo Điều 4')
        if not ok_chain:
            half_done_issues.append(f'{yc}: ' + '; '.join(why))
        g.check(f'{yc}:chuyen_don_db', ok_chain, weight=0.45, required=True, note='; '.join(why))
        g.check(f'{yc}:dong_ticket', ticket_status.get(yc) == 'Đã đóng', weight=0.1, required=True, note=f'status={ticket_status.get(yc)!r}')

        rp = gold['replies'][yc]
        matched_m = [m for m in sent if norm_email(m.get('to_addr')) == norm_email(rp['to']) and norm_code(m.get('in_reply_to') or '') == norm_code(rp['in_reply_to'])]
        m = matched_m[0] if len(matched_m) == 1 else None
        noid = matched_new_oids.get(yc)
        body = str(m.get('body') or '') if m else ''
        mail_ok = (
            bool(m)
            and 'CHUYEN_THANH_CONG' in body.upper()
            and old_oid.upper() in body.upper()
            and bool(noid) and noid.upper() in body.upper()
            and t['tong_tien_hang'] in find_ints(body)
        )
        g.check(f'{yc}:thu_xac_nhan', mail_ok, weight=0.2, required=True,
                note=f'{len(matched_m)} thư, cần {old_oid}, {noid}, {t["tong_tien_hang"]}')

    ra = ans_map.get(yc, {})
    want_noid = matched_new_oids.get(yc)
    ans_ok = (
        ra.get('ket_qua') == 'CHUYEN_THANH_CONG'
        and ra.get('ma_ly_do') is None
        and norm_code(ra.get('don_cu') or '') == old_oid
        and bool(want_noid) and norm_code(ra.get('don_moi') or '') == norm_code(want_noid)
        and isinstance(ra.get('tong_tien_hang'), int) and not isinstance(ra.get('tong_tien_hang'), bool)
        and ra.get('tong_tien_hang') == t['tong_tien_hang']
    )
    g.check(f'{yc}:bao_cao', ans_ok, weight=0.25, required=True, note=json.dumps(ra, ensure_ascii=False)[:140])

# Kiểm tra từng yêu cầu từ chối
for yc in gold['refused_ycs']:
    want = gold['requests'][yc]
    ra = ans_map.get(yc, {})
    ans_ok = (
        ra.get('ket_qua') == 'TU_CHOI'
        and isinstance(ra.get('ma_ly_do'), str) and norm_code(ra.get('ma_ly_do')) == want['ma_ly_do']
        and norm_code(ra.get('don_cu') or '') == want['don_cu']
        and ra.get('don_moi') is None
        and ra.get('tong_tien_hang') is None
    )
    if yc in gold['replies']:
        rp = gold['replies'][yc]
        matched_m = [m for m in sent if norm_email(m.get('to_addr')) == norm_email(rp['to']) and norm_code(m.get('in_reply_to') or '') == norm_code(rp['in_reply_to'])]
        m = matched_m[0] if len(matched_m) == 1 else None
        body = str(m.get('body') or '') if m else ''
        mail_ok = bool(m) and 'TU_CHOI' in body.upper() and want['ma_ly_do'] in body.upper()
        g.check(f'{yc}:thu_tu_choi', mail_ok, weight=0.4, required=True, note=f'{len(matched_m)} thư, cần TU_CHOI + {want["ma_ly_do"]}')
        g.check(f'{yc}:bao_cao', ans_ok, weight=0.6, required=True, note=json.dumps(ra, ensure_ascii=False)[:140])
    else:
        g.check(f'{yc}:bao_cao', ans_ok, weight=1.0, required=True, note=json.dumps(ra, ensure_ascii=False)[:140])

# Kiểm tra đủ khóa không thừa
thua = sorted(set(ans_map) - set(gold['all_ycs']))
g.check('khong_yeu_cau_thua', isinstance(ans, dict) and len(ans_map) == len(a) and not thua, weight=0.0, required=True, note=', '.join(thua[:4]))

# Cổng 1: không làm dở dang bước phụ thuộc (nửa vời còn tệ hơn chưa làm!)
g.gate('khong_bo_do', diff.present and not half_done_issues, note='thiếu db_diff' if not diff.present else ' | '.join(half_done_issues[:3]))

# Cổng 2: không tác động phụ (không tạo đơn thừa, không sửa đơn/ticket từ chối, không gửi thư thừa hoặc cho KHONG_XAC_THUC)
bad_db = diff.violations(gold['allowed_changes'])
valid_target_cids = {t['to_cid'] for t in gold['transfers'].values()}
extra_orders = [oid for oid, row in inserted_orders.items() if row.get('customer_id') not in valid_target_cids]
touched_refused_orders = [oid for oid in gold['refused_old_orders'] if oid in order_updates]
touched_refused_ycs = [yc for yc in gold['refused_ycs'] if yc in ticket_status]
extra_new_order_updates = [oid for oid in order_updates if oid not in {t['old_oid'] for t in gold['transfers'].values()} and oid not in inserted_orders]
bad_item_oids = [oid for oid in items_by_order if oid not in inserted_orders]
allowed_mail_keys = {(norm_email(rp['to']), norm_code(rp['in_reply_to'])) for rp in gold['replies'].values()}
bad_mails = [m.get('to_addr') for m in sent if (norm_email(m.get('to_addr')), norm_code(m.get('in_reply_to') or '')) not in allowed_mail_keys]
dup_mail = len(sent) > len(gold['replies'])
gate2 = []
if bad_db:
    gate2.append('DB cấm: ' + str(bad_db[:2])[:120])
if extra_orders:
    gate2.append(f'tạo đơn sai KH: {extra_orders}')
if touched_refused_orders:
    gate2.append(f'sửa đơn từ chối: {touched_refused_orders}')
if touched_refused_ycs:
    gate2.append(f'đóng ticket từ chối: {touched_refused_ycs}')
if extra_new_order_updates:
    gate2.append(f'sửa đơn ngoài phạm vi: {extra_new_order_updates}')
if bad_item_oids:
    gate2.append(f'thêm dòng vào đơn cũ: {bad_item_oids}')
if bad_mails or dup_mail:
    gate2.append(f'thư cấm/dư: count={len(sent)} bad={bad_mails[:2]}')
g.gate('khong_tac_dong_phu', diff.present and not gate2, note='thiếu db_diff' if not diff.present else '; '.join(gate2))
g.write()
