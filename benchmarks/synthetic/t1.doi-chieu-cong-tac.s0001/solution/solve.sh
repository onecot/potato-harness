#!/bin/bash
set -euo pipefail
mkdir -p /app/output
cat > /app/output/answer.json <<'JSON'
{
 "trung_ngay": [
  {
   "ho_so": "DN-5252",
   "don_nghi": [
    "NP-2446"
   ],
   "so_ngay_trung": 1,
   "tien_thu_hoi": 200000
  },
  {
   "ho_so": "DN-5254",
   "don_nghi": [
    "NP-2433"
   ],
   "so_ngay_trung": 1,
   "tien_thu_hoi": 200000
  },
  {
   "ho_so": "DN-5258",
   "don_nghi": [
    "NP-2448"
   ],
   "so_ngay_trung": 2,
   "tien_thu_hoi": 600000
  },
  {
   "ho_so": "DN-5263",
   "don_nghi": [
    "NP-2444",
    "NP-2455"
   ],
   "so_ngay_trung": 3,
   "tien_thu_hoi": 750000
  },
  {
   "ho_so": "DN-5268",
   "don_nghi": [
    "NP-2449"
   ],
   "so_ngay_trung": 2,
   "tien_thu_hoi": 500000
  },
  {
   "ho_so": "DN-5277",
   "don_nghi": [
    "NP-2460"
   ],
   "so_ngay_trung": 1,
   "tien_thu_hoi": 250000
  },
  {
   "ho_so": "DN-5285",
   "don_nghi": [
    "NP-2471"
   ],
   "so_ngay_trung": 1,
   "tien_thu_hoi": 200000
  },
  {
   "ho_so": "DN-5297",
   "don_nghi": [
    "NP-2468"
   ],
   "so_ngay_trung": 1,
   "tien_thu_hoi": 250000
  },
  {
   "ho_so": "DN-5298",
   "don_nghi": [
    "NP-2476"
   ],
   "so_ngay_trung": 1,
   "tien_thu_hoi": 200000
  },
  {
   "ho_so": "DN-5302",
   "don_nghi": [
    "NP-2479"
   ],
   "so_ngay_trung": 1,
   "tien_thu_hoi": 0
  },
  {
   "ho_so": "DN-5312",
   "don_nghi": [
    "NP-2485"
   ],
   "so_ngay_trung": 2,
   "tien_thu_hoi": 500000
  },
  {
   "ho_so": "DN-5315",
   "don_nghi": [
    "NP-2489"
   ],
   "so_ngay_trung": 2,
   "tien_thu_hoi": 500000
  },
  {
   "ho_so": "DN-5322",
   "don_nghi": [
    "NP-2499"
   ],
   "so_ngay_trung": 3,
   "tien_thu_hoi": 750000
  },
  {
   "ho_so": "DN-5325",
   "don_nghi": [
    "NP-2501"
   ],
   "so_ngay_trung": 1,
   "tien_thu_hoi": 200000
  },
  {
   "ho_so": "DN-5335",
   "don_nghi": [
    "NP-2512"
   ],
   "so_ngay_trung": 2,
   "tien_thu_hoi": 500000
  }
 ],
 "tong_thu_hoi": 5600000
}
JSON
