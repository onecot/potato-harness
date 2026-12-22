# Potato

**Potato** là tên đội và tên agent tham gia Track 2 của VNPT AI Hackathon 2026. Đội xây dựng harness bằng Python trên Harbor để điều phối model VNPT AI làm việc trong môi trường Docker.

## Tiến độ

- [V0 · Đo kết quả ban đầu](V0.md) — Oracle và Terminus-2 với V Swift đều đạt 1.0 ở bài Excel D2. Một lượt Terminus-2 dùng 41.445 token.
- **V1.1** (commit `c51c6df`) — Potato nhận đề D2 và chạy lệnh cố định trong container, không gọi model.
- [V1.2 · Lệnh đầu tiên do model chọn](kit/potato/agent.py) — V Swift gọi `run_shell` một lần. Potato tìm thấy `data.xlsx` với 672 token.
- [Lộ trình phát triển](ROADMAP.md) — V1.3 sẽ gửi kết quả lệnh về model và lặp đến khi hoàn thành.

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

## V1.2 · Thử một lượt gọi công cụ

Từ `kit/` với môi trường trên đã kích hoạt, chạy test giả lập trước. Các test này không dùng Docker hay quota của đội.

```bash
python -m unittest discover -s ../tests -v
```

Lệnh sau dùng **một request thật** với model đầu tiên trong `VNPTAI_MODELS` của `.env.team`. Đặt V Swift đầu tiên để dùng cùng model với V0.

```bash
track2 run -p tasks/examples/d2.tra-nhieu-ma.s0004 --agent-import-path potato.agent:Potato
```

Trong `jobs/<job>/<trial>/agent/trajectory.json`, hai bước đầu ghi prompt hệ thống và đề bài. Ở bước 3, xem `extra.response_id` của phản hồi API, lệnh trong `tool_calls` và kết quả trong `observation.results`. Mỗi `source_call_id` phải khớp với `tool_call_id` của lệnh tương ứng.

Potato chỉ cho phép `pwd`, `ls -1 /app` hoặc `ls -1 /app/files`. Phiên bản này dừng sau khi ghi kết quả shell, nên điểm D2 dự kiến bằng 0 vì chưa tạo `/app/output/data.xlsx`.

Trong `kit/`, Git chỉ theo dõi phần mã của đội ở `potato/`. Starter kit, key, dữ liệu đề thi và kết quả chạy trong `kit/jobs/` được giữ ở máy cục bộ.
