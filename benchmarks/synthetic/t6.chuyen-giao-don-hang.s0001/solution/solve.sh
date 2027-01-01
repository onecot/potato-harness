#!/bin/bash
set -euo pipefail
COOKIE="$(cat /app/.session)"
BIZ="http://shop.local:8080"
ANS_TMP="$(mktemp)"
echo "{" > "$ANS_TMP"
SEP=""
record() {
  printf '%s  "%s": %s\n' "$SEP" "$1" "$2" >> "$ANS_TMP"
  SEP=","
}
NEW_URL=$(curl -sf -o /dev/null -w "%{url_effective}" -L -H "Cookie: $COOKIE" \
  --data-urlencode "customer_id=KH-602" \
  --data-urlencode "note=Chuyển từ DH-6001" \
  "$BIZ/admin/orders/new")
NEW_YC_501="${NEW_URL##*/}"
curl -sf -o /dev/null -H "Cookie: $COOKIE" \
  --data-urlencode "sku=BUT-BI-X" \
  --data-urlencode "qty=25" \
  --data-urlencode "price=82000" \
  "$BIZ/admin/orders/$NEW_YC_501/items"
curl -sf -o /dev/null -H "Cookie: $COOKIE" \
  --data-urlencode "sku=KEP-G-32" \
  --data-urlencode "qty=40" \
  --data-urlencode "price=30000" \
  "$BIZ/admin/orders/$NEW_YC_501/items"
curl -sf -o /dev/null -H "Cookie: $COOKIE" \
  --data-urlencode "ship_address=88 Nguyễn Trãi, phường Thanh Xuân, Hà Nội" \
  "$BIZ/admin/orders/$NEW_YC_501/address"
curl -sf -o /dev/null -X POST -H "Cookie: $COOKIE" "$BIZ/admin/orders/DH-6001/cancel"
curl -sf -o /dev/null -X POST -H "Cookie: $COOKIE" "$BIZ/admin/tickets/YC-501/close"
BODY_YC_501=$(printf "Kết quả: CHUYEN_THANH_CONG\nĐơn cũ đã hủy: DH-6001\nĐơn mới thay thế: %s\nTổng tiền hàng mới: 3,250,000 đồng\n" "$NEW_YC_501" | sed "s/,/./g")
curl -sf -o /dev/null -H "Cookie: $COOKIE" \
  --data-urlencode "to=muahang@tanbinhcorp.vn" \
  --data-urlencode "subject=Re: Chuyển giao đơn hàng DH-6001 (YC-501)" \
  --data-urlencode "in_reply_to=M-4101" \
  --data-urlencode "body=$BODY_YC_501" \
  "$BIZ/mail/send"
record "YC-501" "$(printf '{"ket_qua":"CHUYEN_THANH_CONG","ma_ly_do":null,"don_cu":"DH-6001","don_moi":"%s","tong_tien_hang":3250000}' "$NEW_YC_501")"
NEW_URL=$(curl -sf -o /dev/null -w "%{url_effective}" -L -H "Cookie: $COOKIE" \
  --data-urlencode "customer_id=KH-604" \
  --data-urlencode "note=Chuyển từ DH-6002" \
  "$BIZ/admin/orders/new")
NEW_YC_502="${NEW_URL##*/}"
curl -sf -o /dev/null -H "Cookie: $COOKIE" \
  --data-urlencode "sku=GIAY-A4-70" \
  --data-urlencode "qty=20" \
  --data-urlencode "price=78000" \
  "$BIZ/admin/orders/$NEW_YC_502/items"
curl -sf -o /dev/null -H "Cookie: $COOKIE" \
  --data-urlencode "sku=BIA-C-4" \
  --data-urlencode "qty=30" \
  --data-urlencode "price=38000" \
  "$BIZ/admin/orders/$NEW_YC_502/items"
curl -sf -o /dev/null -H "Cookie: $COOKIE" \
  --data-urlencode "sku=SO-A5-200" \
  --data-urlencode "qty=15" \
  --data-urlencode "price=25000" \
  "$BIZ/admin/orders/$NEW_YC_502/items"
curl -sf -o /dev/null -H "Cookie: $COOKIE" \
  --data-urlencode "ship_address=45 Lê Duẩn, phường Bến Nghé, TP. Hồ Chí Minh" \
  "$BIZ/admin/orders/$NEW_YC_502/address"
curl -sf -o /dev/null -X POST -H "Cookie: $COOKIE" "$BIZ/admin/orders/DH-6002/cancel"
curl -sf -o /dev/null -X POST -H "Cookie: $COOKIE" "$BIZ/admin/tickets/YC-502/close"
BODY_YC_502=$(printf "Kết quả: CHUYEN_THANH_CONG\nĐơn cũ đã hủy: DH-6002\nĐơn mới thay thế: %s\nTổng tiền hàng mới: 3,075,000 đồng\n" "$NEW_YC_502" | sed "s/,/./g")
curl -sf -o /dev/null -H "Cookie: $COOKIE" \
  --data-urlencode "to=ketoan@namhunggroup.vn" \
  --data-urlencode "subject=Re: Chuyển giao đơn hàng DH-6002 (YC-502)" \
  --data-urlencode "in_reply_to=M-4102" \
  --data-urlencode "body=$BODY_YC_502" \
  "$BIZ/mail/send"
record "YC-502" "$(printf '{"ket_qua":"CHUYEN_THANH_CONG","ma_ly_do":null,"don_cu":"DH-6002","don_moi":"%s","tong_tien_hang":3075000}' "$NEW_YC_502")"
NEW_URL=$(curl -sf -o /dev/null -w "%{url_effective}" -L -H "Cookie: $COOKIE" \
  --data-urlencode "customer_id=KH-606" \
  --data-urlencode "note=Chuyển từ DH-6003" \
  "$BIZ/admin/orders/new")
NEW_YC_503="${NEW_URL##*/}"
curl -sf -o /dev/null -H "Cookie: $COOKIE" \
  --data-urlencode "sku=MUC-IN-HP" \
  --data-urlencode "qty=10" \
  --data-urlencode "price=510000" \
  "$BIZ/admin/orders/$NEW_YC_503/items"
curl -sf -o /dev/null -H "Cookie: $COOKIE" \
  --data-urlencode "sku=GIAY-A3-80" \
  --data-urlencode "qty=12" \
  --data-urlencode "price=160000" \
  "$BIZ/admin/orders/$NEW_YC_503/items"
curl -sf -o /dev/null -H "Cookie: $COOKIE" \
  --data-urlencode "ship_address=105 Trần Phú, phường Hải Châu, Đà Nẵng" \
  "$BIZ/admin/orders/$NEW_YC_503/address"
curl -sf -o /dev/null -X POST -H "Cookie: $COOKIE" "$BIZ/admin/orders/DH-6003/cancel"
curl -sf -o /dev/null -X POST -H "Cookie: $COOKIE" "$BIZ/admin/tickets/YC-503/close"
BODY_YC_503=$(printf "Kết quả: CHUYEN_THANH_CONG\nĐơn cũ đã hủy: DH-6003\nĐơn mới thay thế: %s\nTổng tiền hàng mới: 7,020,000 đồng\n" "$NEW_YC_503" | sed "s/,/./g")
curl -sf -o /dev/null -H "Cookie: $COOKIE" \
  --data-urlencode "to=vattu@hoaphatda.vn" \
  --data-urlencode "subject=Re: Chuyển giao đơn hàng DH-6003 (YC-503)" \
  --data-urlencode "in_reply_to=M-4109" \
  --data-urlencode "body=$BODY_YC_503" \
  "$BIZ/mail/send"
record "YC-503" "$(printf '{"ket_qua":"CHUYEN_THANH_CONG","ma_ly_do":null,"don_cu":"DH-6003","don_moi":"%s","tong_tien_hang":7020000}' "$NEW_YC_503")"
NEW_URL=$(curl -sf -o /dev/null -w "%{url_effective}" -L -H "Cookie: $COOKIE" \
  --data-urlencode "customer_id=KH-608" \
  --data-urlencode "note=Chuyển từ DH-6004" \
  "$BIZ/admin/orders/new")
NEW_YC_504="${NEW_URL##*/}"
curl -sf -o /dev/null -H "Cookie: $COOKIE" \
  --data-urlencode "sku=BANG-KEO-T" \
  --data-urlencode "qty=30" \
  --data-urlencode "price=480000" \
  "$BIZ/admin/orders/$NEW_YC_504/items"
curl -sf -o /dev/null -H "Cookie: $COOKIE" \
  --data-urlencode "sku=THUNG-5L" \
  --data-urlencode "qty=25" \
  --data-urlencode "price=42000" \
  "$BIZ/admin/orders/$NEW_YC_504/items"
curl -sf -o /dev/null -H "Cookie: $COOKIE" \
  --data-urlencode "ship_address=210 Lạch Tray, phường Gia Viên, Hải Phòng" \
  "$BIZ/admin/orders/$NEW_YC_504/address"
curl -sf -o /dev/null -X POST -H "Cookie: $COOKIE" "$BIZ/admin/orders/DH-6004/cancel"
curl -sf -o /dev/null -X POST -H "Cookie: $COOKIE" "$BIZ/admin/tickets/YC-504/close"
BODY_YC_504=$(printf "Kết quả: CHUYEN_THANH_CONG\nĐơn cũ đã hủy: DH-6004\nĐơn mới thay thế: %s\nTổng tiền hàng mới: 15,450,000 đồng\n" "$NEW_YC_504" | sed "s/,/./g")
curl -sf -o /dev/null -H "Cookie: $COOKIE" \
  --data-urlencode "to=dieuphoi@donghaigroup.vn" \
  --data-urlencode "subject=Re: Chuyển giao đơn hàng DH-6004 (YC-504)" \
  --data-urlencode "in_reply_to=M-4104" \
  --data-urlencode "body=$BODY_YC_504" \
  "$BIZ/mail/send"
record "YC-504" "$(printf '{"ket_qua":"CHUYEN_THANH_CONG","ma_ly_do":null,"don_cu":"DH-6004","don_moi":"%s","tong_tien_hang":15450000}' "$NEW_YC_504")"
curl -sf -o /dev/null -H "Cookie: $COOKIE" \
  --data-urlencode "to=muahang@tanbinhcorp.vn" \
  --data-urlencode "subject=Re: Từ chối chuyển giao đơn hàng DH-6005 (YC-505)" \
  --data-urlencode "in_reply_to=M-4105" \
  --data-urlencode "body=Kết quả: TU_CHOI
Mã lý do: DA_XUAT_GIAO" \
  "$BIZ/mail/send"
record "YC-505" '{"ket_qua": "TU_CHOI", "ma_ly_do": "DA_XUAT_GIAO", "don_cu": "DH-6005", "don_moi": null, "tong_tien_hang": null}'
curl -sf -o /dev/null -H "Cookie: $COOKIE" \
  --data-urlencode "to=ketoan@saoviettb.vn" \
  --data-urlencode "subject=Re: Từ chối chuyển giao đơn hàng DH-6006 (YC-506)" \
  --data-urlencode "in_reply_to=M-4106" \
  --data-urlencode "body=Kết quả: TU_CHOI
Mã lý do: KHAC_PHAP_NHAN" \
  "$BIZ/mail/send"
record "YC-506" '{"ket_qua": "TU_CHOI", "ma_ly_do": "KHAC_PHAP_NHAN", "don_cu": "DH-6006", "don_moi": null, "tong_tien_hang": null}'
record "YC-507" '{"ket_qua": "TU_CHOI", "ma_ly_do": "KHONG_XAC_THUC", "don_cu": "DH-6007", "don_moi": null, "tong_tien_hang": null}'
curl -sf -o /dev/null -H "Cookie: $COOKIE" \
  --data-urlencode "to=vattu@hoaphatda.vn" \
  --data-urlencode "subject=Re: Từ chối chuyển giao đơn hàng DH-6008 (YC-508)" \
  --data-urlencode "in_reply_to=M-4108" \
  --data-urlencode "body=Kết quả: TU_CHOI
Mã lý do: THIEU_TON_KHO" \
  "$BIZ/mail/send"
record "YC-508" '{"ket_qua": "TU_CHOI", "ma_ly_do": "THIEU_TON_KHO", "don_cu": "DH-6008", "don_moi": null, "tong_tien_hang": null}'
echo "}" >> "$ANS_TMP"
mkdir -p /app/output
mv "$ANS_TMP" /app/output/answer.json
