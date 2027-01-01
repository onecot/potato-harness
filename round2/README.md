# Potato V4.7: gói cho vòng 2, Track 2 The Builder

Harness viết bằng Python cho Harbor 0.27.0. BTC gọi lớp ghi trong `submission.json`, không cần tuỳ chọn nào.

## Dựng image từ mã nguồn này

Chạy trong thư mục đã giải nén, trên Linux hoặc WSL, máy có mạng:

```bash
docker build --platform linux/amd64 -t potato-round2:v1 .
```

`requirements.txt` ghi các thư viện dùng trực tiếp. `constraints.txt` khoá phiên bản của mọi thư viện đi kèm, đúng như image đội đã dựng.

## Nội dung

| Đường dẫn | Nội dung |
| --- | --- |
| `submission.json` | Lớp agent: `potato.final:FinalPotato` |
| `potato/` | Mã harness, giống từng tệp với `/harness/potato` trong image |
| `potato/final.py` | Cấu hình nộp: mọi tuỳ chọn đã thử đều bật sẵn |
| `potato/wheels/` | `openpyxl` 3.1.5 và `et_xmlfile` 2.0.0 (giấy phép MIT), đưa vào môi trường task khi bài cần Excel |
| `Dockerfile`, `requirements.txt`, `constraints.txt` | Cách dựng image |
| `bao_cao_ky_thuat.pdf` | Báo cáo kỹ thuật |

Harness lấy địa chỉ gateway và key từ `model_connection`, tên model từ `VNPTAI_MODELS`. Model chính là V Pro. V Flash đọc ảnh và rà lại kết quả, V Swift đọc ảnh lần hai. Mỗi task mở tối đa 4 yêu cầu cùng lúc.
