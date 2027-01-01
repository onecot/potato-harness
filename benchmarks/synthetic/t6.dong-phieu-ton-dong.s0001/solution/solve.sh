#!/bin/bash
set -euo pipefail
COOKIE="$(cat /app/.session)"; BIZ=http://shop.local:8080
for id in YC-1220 YC-1221 YC-1224 YC-1290 YC-1298 YC-1301 YC-1302 YC-1345 YC-1351 YC-1365 YC-1373 YC-1378 YC-1405 YC-1414 YC-1416 YC-1417 YC-1419 YC-1434 YC-1444 YC-1448 YC-1471 YC-1486 YC-1507 YC-1512 YC-1543 YC-1556 YC-1565 YC-1581 YC-1584 YC-1585 YC-1586 YC-1606 YC-1610; do
  curl -sf -o /dev/null -X POST -H "Cookie: $COOKIE" -H 'Content-Type: application/json' --data-binary '{}' "$BIZ/api/v1/tickets/$id/close"
done
mkdir -p /app/output
cat > /app/output/answer.json <<'JSON'
{
 "da_dong": [
  "YC-1220",
  "YC-1221",
  "YC-1224",
  "YC-1290",
  "YC-1298",
  "YC-1301",
  "YC-1302",
  "YC-1345",
  "YC-1351",
  "YC-1365",
  "YC-1373",
  "YC-1378",
  "YC-1405",
  "YC-1414",
  "YC-1416",
  "YC-1417",
  "YC-1419",
  "YC-1434",
  "YC-1444",
  "YC-1448",
  "YC-1471",
  "YC-1486",
  "YC-1507",
  "YC-1512",
  "YC-1543",
  "YC-1556",
  "YC-1565",
  "YC-1581",
  "YC-1584",
  "YC-1585",
  "YC-1586",
  "YC-1606",
  "YC-1610"
 ],
 "chuyen_quan_ly": [
  "YC-1316",
  "YC-1328",
  "YC-1332",
  "YC-1397",
  "YC-1423",
  "YC-1609",
  "YC-1615"
 ],
 "giu_lai": {
  "YC-1348": "CHUA_HOAN_TIEN",
  "YC-1393": "CHUA_HOAN_TIEN",
  "YC-1404": "CHUA_HOAN_TIEN",
  "YC-1429": "THIEU_DON",
  "YC-1437": "CHUA_HOAN_TIEN",
  "YC-1457": "THIEU_DON",
  "YC-1460": "CHUA_HOAN_TIEN",
  "YC-1463": "THIEU_DON",
  "YC-1536": "CHUA_HOAN_TIEN",
  "YC-1567": "CHUA_DU_NGAY",
  "YC-1570": "CHUA_DU_NGAY",
  "YC-1577": "CHUA_DU_NGAY",
  "YC-1579": "THIEU_DON",
  "YC-1582": "DON_CHUA_XONG",
  "YC-1587": "DON_CHUA_XONG",
  "YC-1588": "CHUA_DU_NGAY",
  "YC-1591": "CHUA_DU_NGAY",
  "YC-1599": "DON_CHUA_XONG",
  "YC-1604": "CHUA_DU_NGAY",
  "YC-1611": "DON_CHUA_XONG",
  "YC-1612": "DON_CHUA_XONG",
  "YC-1613": "DON_CHUA_XONG",
  "YC-1614": "DON_CHUA_XONG"
 }
}
JSON
