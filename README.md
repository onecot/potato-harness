# Potato

**Potato** là tên đội và tên agent tham gia Track 2 của VNPT AI Hackathon 2026. Đội xây dựng harness bằng Python trên Harbor để điều phối model VNPT AI làm việc trong môi trường Docker.

## Tiến độ

- [V0 · Đo kết quả ban đầu](V0.md) — Oracle và Terminus-2 với V Swift đều đạt 1.0 ở bài Excel D2. Một lượt Terminus-2 dùng 41.445 token.
- [V1.1 · Khung Potato](kit/potato/agent.py) — đã chạy qua Harbor, nhận đề D2 và ghi kết quả lệnh shell. Chưa gọi model.
- [Lộ trình phát triển](ROADMAP.md) — bước tiếp theo là để model chọn lệnh đầu tiên.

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

## Chạy lại V1.1

Từ `kit/` với môi trường trên đã kích hoạt, chạy lệnh sau. CLI vẫn yêu cầu `.env.team` dù Potato chưa gọi model.

```bash
track2 run -p tasks/examples/d2.tra-nhieu-ma.s0004 --agent-import-path potato.agent:Potato
```

Trong `jobs/<job>/<trial>/agent/trajectory.json`, bước 1 chứa đề bài. Bước 2 ghi thư mục `/app`, tên file `data.xlsx` và `return_code` bằng 0. Điểm D2 dự kiến bằng 0 vì phiên bản này chỉ kiểm tra đầu vào. Để đạt điểm, agent còn phải tạo `/app/output/data.xlsx` đúng yêu cầu.

Trong `kit/`, Git chỉ theo dõi phần mã của đội ở `potato/`. Starter kit, key, dữ liệu đề thi và kết quả chạy trong `kit/jobs/` được giữ ở máy cục bộ.
