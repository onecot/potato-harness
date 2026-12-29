<div align="center">
  <img src="assets/potato-logo.svg" alt="Potato logo" width="136" />
  <h1>Potato</h1>
  <p>
    Python agent harness trên <strong>Harbor</strong> cho <strong>VNPT AI Hackathon 2026 · Track 2</strong>.<br />
    Điều phối model VNPT AI giải tác vụ đa phương thức trong container Docker: dữ liệu, tài liệu, web và giao diện desktop.
  </p>
  <p>Điểm Public-100 chính thức cao nhất: <strong>99,4</strong> (V4.7, 29/12/2026).</p>
  <p>
    <a href="docs/guide.md">Tài liệu chi tiết</a> ·
    <a href="ROADMAP.md">Lộ trình &amp; Benchmark</a> ·
    <a href="RESEARCH_V2B.md">Nghiên cứu GUI</a> ·
    <a href="V0.md">Baseline V0</a>
  </p>
</div>

## Tính năng chính

- **Phiên Python giữ trạng thái & Shell** — `run_python` dùng chung biến/hàm xuyên suốt bài toán qua Unix socket, kết hợp `run_shell` để thao tác hệ thống.
- **Đọc tài liệu & hình ảnh** — Đọc sẵn PDF, Word, Excel, thư `.eml`, tệp nén, SQLite, ảnh và bản quét của đề trước lượt đầu. `view_image` mở ảnh hoặc phóng to từng vùng, `read_pdf` trích văn bản giữ bố cục (`pdftotext -layout`) và tự render trang khi PDF không có text, `copy_files` sao chép đầu vào có kiểm soát. Ảnh có chữ nhỏ được phóng to trước khi đọc.
- **Đọc web có cấu trúc** — `web_get` tự dùng phiên có sẵn của đề để trích bảng, liên kết, biểu mẫu và tải tệp đính kèm (hỗ trợ đọc theo lô với `web_batch=true`).
- **Điều khiển Desktop (X11 & HTTP)** — `look` chụp cả trang và đánh số từng điều khiển, `act` làm tới 20 bước một lần (bấm, điền ô, chọn, ngày giờ, kéo thả, phím), `read_records` đọc nhiều bản ghi trong một lần gọi. Model không dùng tọa độ.
- **Kiểm soát đầu ra & lập kế hoạch (V4.x)** — Mặc định bật lập kế hoạch theo đầu ra (`delivery_planning`), checkpoint tiến độ (`progress_checkpoints`), kiểm tra ngay sau khi ghi (`post_write_verify`) và phục hồi cắt trần `finish_reason=length`. Trước khi dừng, đáp án được so với mẫu trong đề và với dữ liệu nguồn.
- **Chịu lỗi** — Yêu cầu bị treo được gửi lại sau khoảng 10 giây, V Flash làm thay khi V Pro ngừng phục vụ hoặc hết hạn mức lúc sắp hết giờ, một phần trợ giúp hỏng không làm mất bài. Đáp án đã xong được giữ lại nếu lần làm lại bị dở dang.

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

### Chạy lô Public-100

Một lô là một lượt chạy liền cả 100 bài với một cấu hình. Không sửa `kit/potato` khi lô chưa xong. Lớp `potato.final:FinalPotato` bật sẵn mọi tuỳ chọn đã thử, nên lệnh không cần `--ak`. Đây cũng là lớp nộp ở vòng 2. Chạy từ `kit/`:

```bash
track2 batch run --batch-id <tên lô> -n 1 --env-file .env.team \
  --agent-import-path potato.final:FinalPotato

# Chạy tiếp lô bị ngắt, từ cùng thư mục và cùng mã nguồn
track2 batch resume <tên lô> --env-file .env.team

# Đóng gói để nộp
track2 submit pack <tên lô> --harness-version <mã commit> --env-file .env.team
```

Giữ `-n 1` và chỉ để một máy dùng key. Từ 27/12/2026 cổng chặn theo từng model, phần thừa của model này không dùng được cho model kia:

| Hạn mức | V Flash | V Swift | V Pro |
|---|---|---|---|
| Public, token mỗi phút của cả đội | 80.000 | 66.700 | 53.300 |
| Public, token mỗi ngày của cả đội | 60 triệu | 50 triệu | 40 triệu |
| Vòng 2, token mỗi phút của một task | 120.000 | 100.000 | 80.000 |

Một lô `-n 1` mất khoảng 5 giờ rưỡi và dùng 17–20 triệu token V Pro, nên mỗi ngày chạy được tối đa hai lô. Hạn mức ngày đặt lại lúc 0 giờ. Máy phải cắm sạc và không được ngủ trong lúc chạy. [Số đo với `-n 1` và `-n 3`](ROADMAP.md#v47--sửa-theo-lỗi-của-lô-chạy-bản-gui).

### Đóng gói bài nộp vòng 2

```bash
python round2/pack.py --report <đường dẫn>/bao_cao_ky_thuat.pdf
```

Lệnh lấy mã từ commit cuối, dựng image `linux/amd64`, tự kiểm với giới hạn trong hướng dẫn của BTC, so từng tệp giữa image và ZIP, rồi ghi `code.zip`, `image.tar.gz` và mã sha256 vào `kit/round2/`. Lệnh dừng nếu còn thay đổi chưa commit hoặc có tệp chứa key của đội.

Để chạy thử harness bên trong image với giới hạn của vòng 2 (không mạng, chỉ đọc, uid 65534, 5 yêu cầu cùng lúc), chép `round2/simulate.py` và `round2/simulate_inside.py` vào `kit/`, rồi chạy trong Linux hoặc WSL:

```bash
ROUND2_IMAGE=potato-round2:v1 track2 run -p tasks/examples --agent-import-path simulate:ImageAgent
```

Số yêu cầu, token và số lần bị từ chối của mỗi bài nằm trong `agent/round2.json`. Bộ giả lập chỉ chặn theo tổng 300.000 token mỗi phút, chưa chia theo từng model như cổng thật.

### Theo dõi quota VNPT

Từ thư mục gốc, chạy `python3 scripts/vnpt_quota.py`. Lệnh tự cộng usage của các lượt mới trong `kit/jobs`, lưu theo ID lượt chạy và báo số dư ước tính. Lệnh đọc log cục bộ nên không tốn quota API.

## Tùy chọn chính (`--ak`)

| Tùy chọn | Mặc định | Mô tả |
|---|---|---|
| `model_id` | Model đầu tiên trong `.env.team` | Chọn model, bằng tên đầy đủ hoặc phần cuối (VD `v-swift`, `v-pro`) |
| `thinking` | `false` | Bật chế độ suy luận (`enable_thinking` / `reasoning_effort`) |
| `max_turns` | `30` | Số lượt phản hồi tối đa (`1–80`, giới hạn thời gian 570s) |
| `web` / `web_batch` | `true` / `false` | Bật `web_get` và chế độ đọc nhiều URL theo lô |
| `progress_checkpoints` | `true` | Nhắc tiến độ và kiểm tra đầu ra ở các mốc ngân sách |
| `post_write_verify` | `true` | Kiểm tra metadata & cấu trúc đầu ra sau mỗi lệnh code |
| `delivery_planning` | `true` | Gắn kế hoạch ngắn theo đầu ra ngay trên tool call |
| `pdf_render` / `file_copy` | `true` / `true` | Render trang PDF không có text và bật `copy_files` |

Các tuỳ chọn dưới đây mặc định tắt ở lớp `Potato`. Lớp `FinalPotato` bật tất cả:

| Tùy chọn | Mô tả |
|---|---|
| `desktop_model` | Model riêng cho bài có màn hình |
| `extended` | Lịch sử dài hơn và số lượt tính theo thời gian còn lại |
| `python_state` / `stream` | Nhắc tên biến đang có trong `run_python`; nhận câu trả lời theo dòng để phát hiện yêu cầu bị treo |
| `prefetch` + `documents` | Đọc sẵn tệp, trang và bản quét của đề trước lượt đầu; thêm tool `read_documents` |
| `double_read` | V Swift đọc thêm lần thứ hai các bộ ảnh, bản quét tối đa 10 trang; chỗ hai bản đọc khác nhau được ghi cạnh nội dung, bản đọc giống nhau thì không cần mở lại |
| `stand_in` | Model làm thay khi model chính ngừng phục vụ quá 45 giây, bị từ chối, hết hạn mức ngày, hoặc hết hạn mức phút lúc sắp hết giờ |
| `web_python` + `site_data` | Hàm đọc trang trong `run_python`; đọc sẵn cả trang nội bộ, form và tệp đính kèm |
| `brief` | V Pro soạn quy tắc làm việc từ các điều khoản trước lượt đầu |
| `parallel_brief` | Bài web không chờ bản quy tắc: các lượt đầu đọc dữ liệu, quy tắc được đưa vào khi soạn xong |
| `audit` | Một lượt rà soát độc lập trước thay đổi đầu tiên hoặc trước `finish` |
| `second_solution` | Bài chỉ có tệp: V Pro viết một lời giải thứ hai bằng code, so từng giá trị trước `finish` |
| `code_check` | Bắt mã (kiểu `TRONG_DINH_MUC`) không có trong tài liệu, trang hay dữ liệu nào của đề, và cụm từ gõ lệch dấu so với nguồn |
| `typed_hint` | Nhắc khi code chép tay dữ kiện của đề |
| `keep_work` | Có lỗi sau khi đã làm việc thì vẫn kết thúc bình thường và giữ phần đã làm; tool hỏng được báo lại cho model |

## Cấu trúc dự án

```text
.
├── assets/          # Logo Potato (SVG & PNG)
├── docs/            # Tài liệu kiến trúc, công cụ và hướng dẫn chi tiết
├── kit/potato/      # Mã nguồn agent harness (agent, tools, context, desktop, web, verify)
├── round2/          # Bài nộp vòng 2: Dockerfile, đóng gói và chạy thử trong image
├── tests/           # Bộ unit test ngoại tuyến
├── ROADMAP.md       # Lộ trình phát triển và kết quả benchmark V0–V4.7
├── RESEARCH_V2B.md  # Nghiên cứu điều khiển desktop và phản hồi ảnh
└── V0.md            # Kết quả baseline ban đầu
```

> Trong `kit/`, Git chỉ theo dõi mã nguồn của đội tại `kit/potato/`. Starter kit, key, dữ liệu đề và log chạy trong `kit/jobs/` được giữ cục bộ.

## Tài liệu

- **[docs/guide.md](docs/guide.md)** — Kiến trúc vòng lặp, chi tiết từng mốc phát triển, quản lý ngữ cảnh, `run_python`, `read_pdf`, `web_get`, desktop X11/HTTP và lệnh tái lập thử nghiệm.
- **[ROADMAP.md](ROADMAP.md)** — Lộ trình từng phiên bản và bảng đo điểm/token.
- **[RESEARCH_V2B.md](RESEARCH_V2B.md)** — Ghi chép thử nghiệm điều hướng HTTP và nhận diện mục tiêu GUI.
- **[V0.md](V0.md)** — Mốc đối chứng Oracle và Terminus-2 ban đầu.
