# Potato

**Potato** là tên đội và tên agent tham gia Track 2 của VNPT AI Hackathon 2026. Đội xây dựng harness bằng Python trên Harbor để điều phối model VNPT AI làm việc trong môi trường Docker.

## Tiến độ

- [V0 · Đo kết quả ban đầu](V0.md) — Oracle và Terminus-2 với V Swift đều đạt 1.0 ở bài Excel D2. Một lượt Terminus-2 dùng 41.445 token.
- [Lộ trình phát triển](ROADMAP.md) — bước tiếp theo là viết vòng lặp đầu tiên cho Potato với một công cụ chạy lệnh shell.

V0, V1… là các mốc phát triển. Các bản phát hành sau có thể dùng tên riêng như **Hot Potato**. Đường dẫn import dự kiến giữ cố định là `potato.agent:Potato`.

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

Git chỉ theo dõi phần mã của đội trong `kit/potato/` khi được tạo. Starter kit, key, dữ liệu đề thi và kết quả chạy trong `kit/jobs/` được giữ ở máy cục bộ.
