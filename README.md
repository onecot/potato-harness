# Potato

**Potato** là tên đội và tên agent tham gia Track 2 của VNPT AI Hackathon 2026. Đội xây dựng harness bằng Python trên Harbor để điều phối model VNPT AI làm việc trong môi trường Docker.

## Tiến độ

- [V0 · Đo kết quả ban đầu](V0.md) — Oracle và Terminus-2 với V Swift đều đạt 1.0 ở bài Excel D2. Một lượt Terminus-2 dùng 41.445 token.
- **V1.1** (commit `c51c6df`) — Potato nhận đề D2 và chạy lệnh cố định trong container, không gọi model.
- **V1.2** (commit `d9f8381`) — V Swift chọn một trong ba lệnh chỉ đọc và tìm thấy `data.xlsx` với 672 token.
- [V1.3 · Vòng lặp của Potato](kit/potato/agent.py) — V Swift tự cài thư viện, viết Python, lưu và kiểm tra file. D2 đạt 1.0 với 16.872 token trong lượt chạy sau khi sửa `finish`. [Xem lộ trình và kết quả](ROADMAP.md#v1--viết-vòng-lặp-nhỏ-nhất).

V0, V1… là các mốc phát triển. Các bản phát hành sau có thể dùng tên riêng như **Hot Potato**. Đường dẫn import là `potato.agent:Potato`.

## Chạy lại V0

Cần Docker, uv và starter kit `public-100` của BTC. Giải nén gói của BTC ở thư mục gốc repo sao cho có `kit/track2.json`. Tạo `kit/.env.team` theo hướng dẫn trong `kit/README.md` bằng key của đội.

```bash
cd kit
uv venv --python 3.12
source .venv/bin/activate
uv pip install .
track2 doctor
track2 run -p tasks/examples/d2.tra-nhieu-ma.s0004 -a oracle
```

Oracle chạy lời giải mẫu. Để thử agent có sẵn của Harbor, thay `oracle` bằng `terminus-2`. Lượt này dùng quota của đội.

## V1.3 · Chạy vòng lặp

Từ `kit/` với môi trường trên đã kích hoạt, chạy test giả lập trước. Các test này không dùng Docker hay quota của đội.

```bash
python -m unittest discover -s ../tests -v
```

Lệnh sau dùng **quota thật** của model đầu tiên trong `VNPTAI_MODELS` của `.env.team`. Đặt V Swift đầu tiên để dùng cùng model với V0. Trên Mac Apple Silicon, chạy `unset DOCKER_DEFAULT_PLATFORM` trước để Docker tự chọn kiến trúc cho từng image.

```bash
track2 run -p tasks/examples/d2.tra-nhieu-ma.s0004 --agent-import-path potato.agent:Potato
```

### Đọc vòng lặp qua bài D2

Mở `jobs/<job>/<trial>/agent/trajectory.json`. Bước 1 và 2 là prompt hệ thống và đề bài. Từ bước 3, mỗi bước là một phản hồi của model, có ID trong `extra.response_id`. Đây là ví dụ từ lượt chạy `v13-potato-d2-finish`. Thứ tự lệnh có thể thay đổi khi chạy lại.

| Bước | Model chọn | Kết quả |
|---|---|---|
| 3–4 | Liệt kê file rồi chạy Python | Có file nhưng thiếu `openpyxl`, mã thoát 1 |
| 5 | `pip install openpyxl -q` | Cài thành công trong container |
| 6–7 | Đọc bảng, viết Python xử lý và lưu file | Có `/app/output/data.xlsx` |
| 8–9 | Mở lại file và kiểm tra thư mục | Đọc được dữ liệu đã lưu |
| 10 | `finish` | Potato dừng, Harbor chấm file |

**Vì sao model biết cần cài thư viện?** Sau bước 4, Potato thêm hai tin nhắn vào `messages`. Tin `assistant` giữ nguyên lệnh model vừa yêu cầu. Tin `tool` chứa mã thoát, stdout và stderr. Cả hai dùng cùng ID cho lệnh đó. Khi nhận lại lịch sử ở bước 5, model thấy `ModuleNotFoundError` và tự chọn cách sửa.

Potato cho phép tối đa 20 lượt gọi model, tính cả `finish`. Mỗi lệnh chạy trong shell mới của cùng container. File và thư viện cài trong container vẫn còn ở lượt sau. Xem `extra.stop_reason` ở cấp ngoài cùng để biết vì sao vòng lặp dừng, rồi xem `verifier/checks.json` để biết điểm.

Trong `kit/`, Git chỉ theo dõi phần mã của đội ở `potato/`. Starter kit, key, dữ liệu đề thi và kết quả chạy trong `kit/jobs/` được giữ ở máy cục bộ.
