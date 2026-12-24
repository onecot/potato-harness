<div align="center">
  <img src="assets/potato-logo.svg" alt="Potato logo" width="136" />
  <h1>Potato</h1>
  <p>
    Python agent harness trên <strong>Harbor</strong> cho <strong>VNPT AI Hackathon 2026 · Track 2</strong>.<br />
    Điều phối model VNPT AI giải tác vụ đa phương thức trong container Docker: dữ liệu, tài liệu, web và giao diện desktop.
  </p>
  <p>
    <a href="docs/guide.md">Tài liệu chi tiết</a> ·
    <a href="ROADMAP.md">Lộ trình &amp; Benchmark</a> ·
    <a href="RESEARCH_V2B.md">Nghiên cứu GUI</a> ·
    <a href="V0.md">Baseline V0</a>
  </p>
</div>

## Tính năng chính

- **Phiên Python giữ trạng thái & Shell** — `run_python` dùng chung biến/hàm xuyên suốt bài toán qua Unix socket, kết hợp `run_shell` để cài gói và thao tác hệ thống.
- **Đọc tài liệu & hình ảnh** — `view_image` đọc ảnh trực tiếp từ container, `read_pdf` trích văn bản giữ bố cục (`pdftotext -layout`) và tự render trang khi PDF không có text, `copy_files` sao chép đầu vào có kiểm soát.
- **Đọc web có cấu trúc** — `web_get` tự dùng phiên có sẵn của đề để trích bảng, liên kết, biểu mẫu và tải tệp đính kèm (hỗ trợ đọc theo lô với `web_batch=true`).
- **Điều khiển Desktop (X11 & HTTP)** — Hỗ trợ chụp ảnh, click, gõ phím, cuộn, so sánh thay đổi màn hình và đánh số mục click (`desktop_vision=targets`).
- **Kiểm soát đầu ra & lập kế hoạch (V4.x)** — Mặc định bật lập kế hoạch theo đầu ra (`delivery_planning`), checkpoint tiến độ (`progress_checkpoints`), kiểm tra ngay sau khi ghi (`post_write_verify`) và phục hồi cắt trần `finish_reason=length`.

## Cài đặt & Chạy nhanh

Yêu cầu: **Docker**, **[uv](https://docs.astral.sh/uv/)**, và starter kit `public-100` của BTC giải nén tại thư mục gốc sao cho có `kit/track2.json` cùng `kit/.env.team` (xem `kit/README.md`).

```bash
cd kit
uv venv --python 3.12
source .venv/bin/activate
uv pip install .
uv pip install -r ../requirements-gui.txt
track2 doctor
```

### Chạy test ngoại tuyến

Không dùng Docker hay quota API:

```bash
python -m unittest discover -s ../tests -v
```

### Chạy Potato trên bài mẫu

Đường dẫn import của agent là `potato.agent:Potato`. Trên Mac Apple Silicon, chạy `unset DOCKER_DEFAULT_PLATFORM` trước khi chạy Docker.

```bash
# Chạy một bài mẫu (dùng quota thật)
track2 run -p tasks/examples/d2.tra-nhieu-ma.s0004 \
  --agent-import-path potato.agent:Potato

# Chạy toàn bộ bộ examples tuần tự
track2 run -p tasks/examples -n 1 \
  --agent-import-path potato.agent:Potato
```

### Theo dõi quota VNPT

Từ thư mục gốc, chạy `python3 scripts/vnpt_quota.py`. Lệnh tự cộng usage của các lượt mới trong `kit/jobs`, lưu theo ID lượt chạy và báo số dư ước tính. Lệnh đọc log cục bộ nên không tốn quota API.

## Tùy chọn chính (`--ak`)

| Tùy chọn | Mặc định | Mô tả |
|---|---|---|
| `model_id` | Model đầu tiên trong `.env.team` | Chọn model (VD `vnptai-hackathon-2026/v-swift`, `.../v-pro`) |
| `thinking` | `false` | Bật chế độ suy luận (`enable_thinking` / `reasoning_effort`) |
| `max_turns` | `30` | Số lượt phản hồi tối đa (`1–40`, giới hạn thời gian 570s) |
| `desktop_vision` | `targets` | Phân tích màn hình GUI: `off`, `feedback`, hoặc `targets` |
| `web` / `web_batch` | `true` / `false` | Bật `web_get` và chế độ đọc nhiều URL theo lô |
| `progress_checkpoints` | `true` | Nhắc tiến độ và kiểm tra đầu ra ở các mốc ngân sách |
| `post_write_verify` | `true` | Kiểm tra metadata & cấu trúc đầu ra sau mỗi lệnh code |
| `delivery_planning` | `true` | Gắn kế hoạch ngắn theo đầu ra ngay trên tool call |
| `pdf_render` / `file_copy` | `true` / `true` | Render trang PDF không có text và bật `copy_files` |

## Cấu trúc dự án

```text
.
├── assets/          # Logo Potato (SVG & PNG)
├── docs/            # Tài liệu kiến trúc, công cụ và hướng dẫn chi tiết
├── kit/potato/      # Mã nguồn agent harness (agent, tools, context, desktop, web, verify)
├── tests/           # Bộ unit test ngoại tuyến
├── ROADMAP.md       # Lộ trình phát triển và kết quả benchmark V0–V4.3
├── RESEARCH_V2B.md  # Nghiên cứu điều khiển desktop và phản hồi ảnh
└── V0.md            # Kết quả baseline ban đầu
```

> Trong `kit/`, Git chỉ theo dõi mã nguồn của đội tại `kit/potato/`. Starter kit, key, dữ liệu đề và log chạy trong `kit/jobs/` được giữ cục bộ.

## Tài liệu

- **[docs/guide.md](docs/guide.md)** — Kiến trúc vòng lặp, chi tiết từng mốc phát triển, quản lý ngữ cảnh, `run_python`, `read_pdf`, `web_get`, desktop X11/HTTP và lệnh tái lập thử nghiệm.
- **[ROADMAP.md](ROADMAP.md)** — Lộ trình từng phiên bản và bảng đo điểm/token.
- **[RESEARCH_V2B.md](RESEARCH_V2B.md)** — Ghi chép thử nghiệm điều hướng HTTP và nhận diện mục tiêu GUI.
- **[V0.md](V0.md)** — Mốc đối chứng Oracle và Terminus-2 ban đầu.
