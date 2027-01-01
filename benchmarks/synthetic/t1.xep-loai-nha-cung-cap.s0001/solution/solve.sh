#!/bin/bash
set -euo pipefail
COOKIE="$(cat /app/.session)"
curl -sf -o /dev/null -H "Cookie: $COOKIE" --data-urlencode m=ncc --data-urlencode 'TT[NCC-12]=DD' --data-urlencode 'TT[NCC-13]=DD' --data-urlencode 'TT[NCC-14]=CT' --data-urlencode 'TT[NCC-16]=NG' --data-urlencode 'TT[NCC-23]=CT' --data-urlencode 'TT[NCC-24]=CT' --data-urlencode 'TT[NCC-25]=NG' --data-urlencode 'TT[NCC-26]=CT' --data-urlencode 'TT[NCC-28]=NG' --data-urlencode 'TT[NCC-29]=DD' --data-urlencode 'TT[NCC-31]=DD' --data-urlencode 'TT[NCC-32]=CT' http://erp.local:8080/erp
mkdir -p /app/output
cat > /app/output/answer.json <<'JSON'
{
 "xep_loai": {
  "NCC-11": {
   "dung_hen": 6,
   "tong_don": 8,
   "trang_thai": "Đã duyệt"
  },
  "NCC-12": {
   "dung_hen": 7,
   "tong_don": 9,
   "trang_thai": "Đã duyệt"
  },
  "NCC-13": {
   "dung_hen": 4,
   "tong_don": 5,
   "trang_thai": "Đã duyệt"
  },
  "NCC-14": {
   "dung_hen": 5,
   "tong_don": 7,
   "trang_thai": "Chờ thẩm định"
  },
  "NCC-15": {
   "dung_hen": 4,
   "tong_don": 8,
   "trang_thai": "Chờ thẩm định"
  },
  "NCC-16": {
   "dung_hen": 3,
   "tong_don": 7,
   "trang_thai": "Ngừng giao dịch"
  },
  "NCC-22": {
   "dung_hen": 3,
   "tong_don": 4,
   "trang_thai": "Đã duyệt"
  },
  "NCC-23": {
   "dung_hen": 5,
   "tong_don": 8,
   "trang_thai": "Chờ thẩm định"
  },
  "NCC-24": {
   "dung_hen": 3,
   "tong_don": 6,
   "trang_thai": "Chờ thẩm định"
  },
  "NCC-25": {
   "dung_hen": 2,
   "tong_don": 6,
   "trang_thai": "Ngừng giao dịch"
  },
  "NCC-26": {
   "dung_hen": 5,
   "tong_don": 7,
   "trang_thai": "Chờ thẩm định"
  },
  "NCC-27": {
   "dung_hen": 8,
   "tong_don": 8,
   "trang_thai": "Đã duyệt"
  },
  "NCC-28": {
   "dung_hen": 2,
   "tong_don": 7,
   "trang_thai": "Ngừng giao dịch"
  },
  "NCC-29": {
   "dung_hen": 9,
   "tong_don": 10,
   "trang_thai": "Đã duyệt"
  },
  "NCC-30": {
   "dung_hen": 6,
   "tong_don": 6,
   "trang_thai": "Đã duyệt"
  },
  "NCC-31": {
   "dung_hen": 3,
   "tong_don": 3,
   "trang_thai": "Đã duyệt"
  },
  "NCC-32": {
   "dung_hen": 5,
   "tong_don": 7,
   "trang_thai": "Chờ thẩm định"
  }
 },
 "khong_xep_loai": {
  "NCC-17": "THIEU_DU_LIEU",
  "NCC-18": "THIEU_DU_LIEU",
  "NCC-19": "THIEU_DU_LIEU",
  "NCC-20": "CHO_HOI_DONG",
  "NCC-21": "CHO_HOI_DONG"
 }
}
JSON
