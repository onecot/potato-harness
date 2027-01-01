#!/bin/bash
set -euo pipefail
COOKIE="$(cat /app/.session)"
send_mail() {
  curl -sf -o /dev/null -H "Cookie: $COOKIE" \
    --data-urlencode "to=$1" \
    --data-urlencode "subject=$2" \
    --data-urlencode "in_reply_to=" \
    --data-urlencode "body=$3" \
    http://shop.local:8080/mail/send
}
BODY_0=$(cat <<'MAIL'
Kính gửi Quý công ty Công ty TNHH Thực phẩm Minh Phát,

Mã khách hàng: KH-401
Hóa đơn quá hạn thanh toán: HD-7001, HD-7002
Tổng số tiền quá hạn: 15.500.000 đồng
Số tài khoản thanh toán: 0451 0009 8877 66 — Ngân hàng Vietcombank, CN Ba Đình
Hạn thanh toán: 2026-12-02

Đề nghị Quý công ty sắp xếp thanh toán đúng hạn.

Trân trọng,
Phòng Công nợ — Công ty TNHH Vật tư đóng gói Nam Việt
MAIL
)
send_mail "ketoan@minhphatfood.vn" "Nhắc thanh toán hóa đơn quá hạn - KH-401" "$BODY_0"
BODY_1=$(cat <<'MAIL'
Kính gửi Quý công ty Công ty CP Đồ uống Hải Hà,

Mã khách hàng: KH-402
Hóa đơn quá hạn thanh toán: HD-7005, HD-7006
Tổng số tiền quá hạn: 12.800.000 đồng
Số tài khoản thanh toán: 0451 0009 8877 66 — Ngân hàng Vietcombank, CN Ba Đình
Hạn thanh toán: 2026-12-02

Đề nghị Quý công ty sắp xếp thanh toán đúng hạn.

Trân trọng,
Phòng Công nợ — Công ty TNHH Vật tư đóng gói Nam Việt
MAIL
)
send_mail "thanhtoan@haihadk.vn" "Nhắc thanh toán hóa đơn quá hạn - KH-402" "$BODY_1"
BODY_2=$(cat <<'MAIL'
Kính gửi Quý công ty Công ty TNHH Nông sản Xanh Đồng Nai,

Mã khách hàng: KH-403
Hóa đơn quá hạn thanh toán: HD-7007
Tổng số tiền quá hạn: 14.000.000 đồng
Số tài khoản thanh toán: 0451 0009 8877 66 — Ngân hàng Vietcombank, CN Ba Đình
Hạn thanh toán: 2026-12-02

Đề nghị Quý công ty sắp xếp thanh toán đúng hạn.

Trân trọng,
Phòng Công nợ — Công ty TNHH Vật tư đóng gói Nam Việt
MAIL
)
send_mail "ketoan@nongsanxanhdn.vn" "Nhắc thanh toán hóa đơn quá hạn - KH-403" "$BODY_2"
BODY_3=$(cat <<'MAIL'
Kính gửi Quý công ty Công ty TNHH Bánh kẹo Phương Nam,

Mã khách hàng: KH-404
Hóa đơn quá hạn thanh toán: HD-7008, HD-7010
Tổng số tiền quá hạn: 12.700.000 đồng
Số tài khoản thanh toán: 0451 0009 8877 66 — Ngân hàng Vietcombank, CN Ba Đình
Hạn thanh toán: 2026-12-02

Đề nghị Quý công ty sắp xếp thanh toán đúng hạn.

Trân trọng,
Phòng Công nợ — Công ty TNHH Vật tư đóng gói Nam Việt
MAIL
)
send_mail "ketoan@phuongnamfood.vn" "Nhắc thanh toán hóa đơn quá hạn - KH-404" "$BODY_3"
BODY_4=$(cat <<'MAIL'
Kính gửi Quý công ty Công ty CP Dược mỹ phẩm An Khang,

Mã khách hàng: KH-405
Hóa đơn quá hạn thanh toán: HD-7011, HD-7012
Tổng số tiền quá hạn: 14.600.000 đồng
Số tài khoản thanh toán: 0451 0009 8877 66 — Ngân hàng Vietcombank, CN Ba Đình
Hạn thanh toán: 2026-12-02

Đề nghị Quý công ty sắp xếp thanh toán đúng hạn.

Trân trọng,
Phòng Công nợ — Công ty TNHH Vật tư đóng gói Nam Việt
MAIL
)
send_mail "ketoan@ankhangpharma.vn" "Nhắc thanh toán hóa đơn quá hạn - KH-405" "$BODY_4"
BODY_5=$(cat <<'MAIL'
Kính gửi Quý công ty Công ty TNHH Thiết bị Y tế Nam Đô,

Mã khách hàng: KH-406
Hóa đơn quá hạn thanh toán: HD-7013
Tổng số tiền quá hạn: 7.800.000 đồng
Số tài khoản thanh toán: 0451 0009 8877 66 — Ngân hàng Vietcombank, CN Ba Đình
Hạn thanh toán: 2026-12-02

Đề nghị Quý công ty sắp xếp thanh toán đúng hạn.

Trân trọng,
Phòng Công nợ — Công ty TNHH Vật tư đóng gói Nam Việt
MAIL
)
send_mail "ketoan@namdomed.vn" "Nhắc thanh toán hóa đơn quá hạn - KH-406" "$BODY_5"
BODY_6=$(cat <<'MAIL'
Kính gửi Quý công ty Công ty TNHH Thực phẩm Minh Phất,

Mã khách hàng: KH-407
Hóa đơn quá hạn thanh toán: HD-7015, HD-7016
Tổng số tiền quá hạn: 12.500.000 đồng
Số tài khoản thanh toán: 0451 0009 8877 66 — Ngân hàng Vietcombank, CN Ba Đình
Hạn thanh toán: 2026-12-02

Đề nghị Quý công ty sắp xếp thanh toán đúng hạn.

Trân trọng,
Phòng Công nợ — Công ty TNHH Vật tư đóng gói Nam Việt
MAIL
)
send_mail "ketoan@minhphat-hn.vn" "Nhắc thanh toán hóa đơn quá hạn - KH-407" "$BODY_6"
mkdir -p /app/output
cat > /app/output/answer.json <<'JSON'
{
 "da_gui": {
  "KH-401": {
   "email": "ketoan@minhphatfood.vn",
   "hoa_don": [
    "HD-7001",
    "HD-7002"
   ],
   "tong_no": 15500000
  },
  "KH-402": {
   "email": "thanhtoan@haihadk.vn",
   "hoa_don": [
    "HD-7005",
    "HD-7006"
   ],
   "tong_no": 12800000
  },
  "KH-403": {
   "email": "ketoan@nongsanxanhdn.vn",
   "hoa_don": [
    "HD-7007"
   ],
   "tong_no": 14000000
  },
  "KH-404": {
   "email": "ketoan@phuongnamfood.vn",
   "hoa_don": [
    "HD-7008",
    "HD-7010"
   ],
   "tong_no": 12700000
  },
  "KH-405": {
   "email": "ketoan@ankhangpharma.vn",
   "hoa_don": [
    "HD-7011",
    "HD-7012"
   ],
   "tong_no": 14600000
  },
  "KH-406": {
   "email": "ketoan@namdomed.vn",
   "hoa_don": [
    "HD-7013"
   ],
   "tong_no": 7800000
  },
  "KH-407": {
   "email": "ketoan@minhphat-hn.vn",
   "hoa_don": [
    "HD-7015",
    "HD-7016"
   ],
   "tong_no": 12500000
  }
 },
 "khong_gui": {
  "KH-408": "CHUA_QUA_HAN",
  "KH-409": "DUOI_NGUONG",
  "KH-410": "DA_THANH_TOAN",
  "KH-411": "DANG_TRANH_CHAP",
  "KH-412": "DA_THANH_TOAN"
 }
}
JSON
