# Tài liệu chi tiết Potato

Tài liệu này mô tả lịch sử phát triển theo từng mốc, cách vận hành vòng lặp agent, bộ công cụ (shell, Python, ảnh, PDF, web, desktop X11/HTTP) và các lệnh tái lập thử nghiệm của **Potato**.

## Tiến độ theo mốc

- [V0 · Đo kết quả ban đầu](history/V0.md) — Oracle và Terminus-2 với V Swift đều đạt 1.0 ở bài Excel D2. Một lượt Terminus-2 dùng 41.445 token.
- **V1.1** (commit `c51c6df`) — Potato nhận đề D2 và chạy lệnh cố định trong container, không gọi model.
- **V1.2** (commit `d9f8381`) — V Swift chọn một trong ba lệnh chỉ đọc và tìm thấy `data.xlsx` với 672 token.
- **V1.3** (commit `1d94f49`) — V Swift tự cài thư viện, viết Python, lưu và kiểm tra file. D2 đạt 1.0 với 16.872 token trong lượt chạy sau khi sửa `finish`. [Xem lộ trình và kết quả](history/ROADMAP.md#v1--viết-vòng-lặp-nhỏ-nhất).
- **V2a** (commit `f54f367`) — Potato dùng `view_image` để đọc hóa đơn D4 và ghi đúng ba trường vào CSV. [Xem cách ảnh đi từ container đến model](#đọc-ảnh-qua-bài-d4).
- **V2a.1** (commit `a0ce7dd`) — Potato nhắc model gom việc vào script, theo dõi số lượt còn lại và rút gọn kết quả cũ. Hai lần thử chưa vượt mốc V2a. [Kết quả sáu bài mẫu](history/ROADMAP.md#v2a1--quản-lý-lượt-và-lịch-sử).
- [V2a.2 · Chọn model và ngân sách](history/ROADMAP.md#v2a2--chọn-model-và-ngân-sách) (commit `d8dd4a6`) — thử V Pro, bật thinking hoặc tăng số lượt mà vẫn dùng cùng prompt và tool.
- [V2a.3 · Đọc PDF](#đọc-pdf-ở-v2a3) (commit `79b5ab1`) — model đọc văn bản theo từng phần và có thể dùng bản đầy đủ trong script Python.
- [V2a.3.1 · Giữ trạng thái Python](#giữ-trạng-thái-python-ở-v2a31) (commit `4f81cc9`) — các lần gọi `run_python` trong một bài dùng chung biến, hàm và thư viện đã import.
- [V2a.3.2 · Ghi kết quả sớm](#ghi-kết-quả-sớm-ở-v2a32) (commit `a4e2d90`) — Potato theo dõi các file đề yêu cầu, nhắc model ghi đủ kết quả rồi đọc lại để kiểm tra.
- [V2a.4 · Lập kế hoạch](#lập-kế-hoạch-ở-v2a4) (commit `6cf6e8a`) — Model cập nhật danh sách việc còn thiếu ngay khi gọi tool. Potato gửi lại bản mới nhất kèm kết quả thực thi.
- [V2b · Điều khiển desktop](#điều-khiển-desktop-ở-v2b) (commit `926e2b2`) — X11 có năm tool. Desktop HTTP hỗ trợ chụp ảnh và lưu báo cáo. Chưa bật thao tác thay đổi màn hình qua HTTP.
- [V2b.1 · Xử lý lỗi desktop](#xử-lý-lỗi-desktop-ở-v2b1) (commit `4c8cb4c`) — Bỏ qua dữ liệu thừa khi chụp ảnh và phát hiện sớm thao tác lặp cùng một lỗi.
- [V2b.2 · Thao tác qua HTTP](#thao-tác-qua-http-ở-v2b2) (commit `e465278`) — Kích hoạt click, nhập văn bản nhiều dòng, nhấn phím và cuộn đúng vùng.
- [V2b.3–V2b.4 · Phản hồi ảnh và chọn mục theo số](#desktop-vision) (commit `49ae8d2`) — So sánh ảnh sau thao tác, nhắc khi có dấu hiệu lặp và đánh số các mục có thể click.
- **V3.1 · Phục hồi cắt trần và thống nhất 30 lượt** — Tự thử lại tối đa 1 lần (tạm tắt thinking) khi phản hồi chạm trần `finish_reason=length`, nâng `max_turns` mặc định lên 30 và nhắc giải bài toán ràng buộc bằng `run_python`. [Kết quả sáu bài mẫu](history/ROADMAP.md#v31--phục-hồi-cắt-trần-và-ngân-sách-30-lượt).
- **V3.2 · Kiểm tra đầu ra** (commit `dbe755a`) — Kiểm tra cấu trúc file và báo cáo trước khi kết thúc để model có thể sửa lỗi cụ thể.
- [V3.3 · Đọc trang web bằng `web_get`](#web-get) — Đọc bảng, liên kết, biểu mẫu và tải tệp đính kèm bằng phiên có sẵn trong đề.
- **V4 · Checkpoint tiến độ** — Mặc định bật `progress_checkpoints`; nhắc lưu phần đã xác minh và kiểm tra trạng thái đầu ra ở bốn mốc ngân sách. Nhận diện cả thư mục đầu ra tường minh, phân biệt trạng thái quan sát được với thiếu hoặc không xác định; kiểm tra cấu trúc không thay thế đối chiếu nội dung. Dùng `--ak progress_checkpoints=false` để tắt riêng các mốc.
- **V4.1 · Kiểm tra ngay sau khi ghi** — Mặc định bật `post_write_verify`; so sánh metadata trước/sau mỗi `run_shell` hoặc `run_python`, kể cả lượt cuối, rồi kiểm tra cấu trúc khi thấy thay đổi. Lượt sau nhận số lượng tệp thực tế và độ dài mảng JSON cấp cao nhất để đối chiếu, không tự kết luận hai con số phải bằng nhau. Dùng `--ak post_write_verify=false` để giữ hành vi V4; thao tác GUI và báo cáo HTTP tiếp tục dùng kiểm tra hiện có.
- **V4.2 · Lập kế hoạch theo đầu ra** — Mặc định bật `delivery_planning`; tái sử dụng metadata `plan` trên cùng tool call để nêu deliverable/state change, bằng chứng còn thiếu và cách ghi/đọc lại thực tế hoặc prerequisite còn thiếu. Trong khoảng 20% lượt cuối, prompt tập trung vào blocker quyết định dựa trên bằng chứng và kiểm tra hiện có, không ép `finish` hay tăng `max_turns`. Dùng `--ak delivery_planning=false` để giữ hành vi gọi tool của V4.1.
- **V4.3 · Đọc trang PDF và sao chép đầu vào có giới hạn** — `read_pdf` có thể render một trang PDF vào `/tmp` khi cần. `copy_files` có trên bài nêu rõ thư mục đầu ra dưới `/app/output` và nhận tệp từ thư mục nguồn chuẩn hoặc từ đường dẫn đầu vào được nêu trong đề. Dùng `--ak pdf_render=false` hoặc `--ak file_copy=false` để tắt riêng từng thay đổi.
- **V4.4 · Kiểm tra chéo cho Public-100** — Bốn tuỳ chọn mới, mặc định tắt: `code_check` (mã và dấu tiếng Việt gõ lệch nguồn), `second_solution` (lời giải thứ hai bằng code), `parallel_brief` (bài web không chờ bản quy tắc), `double_read` (hai model đọc cùng bộ ảnh nhỏ). Luôn bật: dừng sớm khi suy luận quá dài và hỏi lại tối đa ba lần khi câu trả lời không có lệnh gọi tool. [Lỗi đã gặp và cách sửa](history/ROADMAP.md#v44--kiểm-tra-chéo-cho-public-100).
- **V4.5 · Sẵn sàng cho vòng 2** — `potato.final:FinalPotato` bật sẵn mọi tuỳ chọn đã thử, không cần `--ak`. Không cần mạng trong môi trường task, chờ khi gateway lỗi, giữ phần đã làm khi có lỗi. [Các điểm đã sửa](history/ROADMAP.md#v45--sẵn-sàng-cho-vòng-2).

- **V4.6 · Dạng bài mới và ba lần chạy giống nhau** — Đọc thêm nhiều loại tệp, đọc chữ nhỏ từ ảnh phóng to, so đáp án với mẫu trong đề, nhận ra nhiều điều khiển màn hình hơn, không mất bài khi một phần của harness hoặc V Pro gặp lỗi. [Thay đổi và số đo](history/ROADMAP.md#v46--dạng-bài-mới-và-ba-lần-chạy-giống-nhau).
- **V4.7 · Sửa theo lỗi của lô chạy bản GUI** (commit `fa13fa1`) — Đọc cả trang web bằng model thứ hai, rà soát trước quyết định đầu tiên trong chương trình X11, V Flash làm thay khi V Pro hết hạn mức, giữ đáp án đã xong. Lô Public-100 được **99,4 điểm**. [Lỗi đã gặp và kết quả các lô](history/ROADMAP.md#v47--sửa-theo-lỗi-của-lô-chạy-bản-gui).

V0, V1… là các mốc phát triển. Các bản phát hành sau có thể dùng tên riêng như **Hot Potato**. Đường dẫn import là `potato.agent:Potato`.

---

## Potato hiện nay (V4.7)

Mục này mô tả mã hiện tại khi chạy bằng lớp `FinalPotato`. Các mục phía sau ghi lại từng mốc phát triển, nên có thể nhắc tới tool và tệp đã được thay.

### Các bước của một lượt giải bài

1. **Đọc trước** ([prefetch.py](../kit/potato/prefetch.py), [documents.py](../kit/potato/documents.py)) — liệt kê đầu vào, trích chữ từ tài liệu, đọc bản quét bằng V Flash, đọc các trang của ứng dụng web. Thư mục có quá nhiều bản quét được đọc ở nền cạnh các lượt đầu.
2. **Bản quy tắc** ([brief.py](../kit/potato/brief.py)) — V Pro soạn quy tắc làm việc từ đề và các điều khoản. Bài web không chờ bước này.
3. **Vòng lặp** ([agent.py](../kit/potato/agent.py)) — V Pro chọn một tool mỗi lượt. Lịch sử cũ được rút gọn trong [context.py](../kit/potato/context.py).
4. **Rà soát** ([audit.py](../kit/potato/audit.py), [second.py](../kit/potato/second.py)) — trước thay đổi đầu tiên không thể hoàn tác hoặc trước `finish`, một lượt gọi riêng xem lại các quyết định. Ở chương trình X11, nút bấm cho một dòng đã chọn từ lần gọi trước cũng được xem lại. Với bài chỉ có tệp, V Pro viết thêm một lời giải bằng code để so từng giá trị.
5. **Kiểm tra trước khi dừng** — [verify.py](../kit/potato/verify.py) xem tệp có đủ và mở được. [shape.py](../kit/potato/shape.py) so với mẫu trong đề. [codes.py](../kit/potato/codes.py) tìm mã không có trong nguồn. [quotes.py](../kit/potato/quotes.py) so các trường phải chép nguyên văn. Chỗ lệch về định dạng chỉ được nêu một lần, đề yêu cầu đúng như vậy thì model vẫn dừng được.

### Đọc ảnh và bản quét

[pictures.py](../kit/potato/pictures.py) đổi mọi dạng ảnh về PNG hoặc JPEG và phóng to ảnh nhỏ tới 2 lần trước khi gửi, vì model hay nhầm dấu tiếng Việt khi chữ chỉ cao khoảng 13 pixel. Trang PDF được dựng với cạnh dài 2.000 pixel khi có tối đa 10 tệp và tổng cộng tối đa 10 ảnh/trang dựng, nhiều hơn thì 1.600 pixel. Hai model đọc chữ chạy ở nhiệt độ 0, nên các lần chạy cùng một bài nhận cùng một bản chữ. [Số đo theo cỡ ảnh và nhiệt độ](history/ROADMAP.md#v46--dạng-bài-mới-và-ba-lần-chạy-giống-nhau).

### Thao tác màn hình

Model không dùng tọa độ. [desktop.py](../kit/potato/desktop.py) chụp cả trang hoặc cả cửa sổ, [targets.py](../kit/potato/targets.py) đặt số màu hồng cạnh từng điều khiển, [screens.py](../kit/potato/screens.py) so ảnh trước và sau.

| Tool | Việc |
|---|---|
| `look(all?)` | Đọc lại màn hình. `all=true` đánh số thêm mọi chữ và biểu tượng, dùng cho tiêu đề cột và điều khiển lạ. Chữ không đổi giữ số cũ ở các lần sau |
| `act(steps)` | Tối đa 20 bước một lần: bấm, bấm đúp, chuột phải, điền ô, chọn trong danh sách, nhấn phím, cuộn, kéo thả, quay lại. Ô trống của một bảng được chỉ bằng số của dòng (`mark`) và số của tiêu đề cột (`column`) |
| `read_records(...)` | Mở lần lượt nhiều bản ghi hoặc nhiều dòng, trả về cả trang của từng bản ghi cùng tệp đính kèm |
| `calculate(code)` | Tính toán khi bài không cho dùng Python |
| `save_report(report)` | Ghi `/app/output/answer.json` rồi đọc lại, chỉ có ở bài HTTP cần báo cáo |

Bước không chắc chắn thì các bước sau trong cùng lần gọi dừng lại, ví dụ khi trang đổi, khi ô bị khóa hoặc khi danh sách mới mở mà chưa chọn. Số của một dòng chỉ còn dùng được khi chỗ đó vẫn là cùng một bản ghi.

Ba lỗi khi gửi biểu mẫu bị giữ lại một lần kèm lời giải thích, đề yêu cầu đúng như vậy thì model vẫn gửi được: tên trường thiếu phần đầu (`NOI_DUNG` thay cho `MOI[NOI_DUNG]`), thư y hệt một thư máy chủ đã nhận, và địa chỉ thư hơi khác mọi địa chỉ đã thấy.

### Khi có lỗi

- **Gateway** ([model_calls.py](../kit/potato/model_calls.py)) — cả lượt chạy mở tối đa 4 yêu cầu cùng lúc. Yêu cầu chưa có chữ đầu tiên sau 10 giây thì gửi thêm một bản và lấy bản đến trước. Lỗi tạm thời thì chờ rồi hỏi lại. V Pro ngừng phục vụ quá 45 giây thì V Flash làm thay.
- **Hết hạn mức** (HTTP 429) — bình thường thì chờ sang phút mới. Nếu chờ xong chỉ còn dưới 180 giây thì V Flash làm các lượt cho đến hết phút đó. Chờ quá 60 giây mà V Pro vẫn từ chối thì coi như hết hạn mức ngày: V Flash làm từng đợt 120 giây, sau mỗi đợt V Pro được thử lại một lần.
- **Đáp án đã xong** ([kept.py](../kit/potato/kept.py)) — khi một lượt rà soát giữ lại `finish`, thư mục kết quả được chép ra. Nếu hết giờ giữa lúc làm lại dở dang thì bản chép được trả về. V Flash không làm thay ở bước này.
- **Harness** ([safety.py](../kit/potato/safety.py)) — phần trợ giúp nào hỏng thì chỉ mất phần đó. Trace ghi ở `harness_errors`. Lỗi thoát ra tới Harbor làm bài được 0 điểm, nên lượt chạy luôn kết thúc bình thường và giữ phần đã làm.

---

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

---

## Đọc vòng lặp qua bài D2

Mở `jobs/<job>/<trial>/agent/trajectory.json`. Bước 1 và 2 là prompt hệ thống và đề bài. Từ bước 3, mỗi bước là một phản hồi của model, có ID trong `extra.response_id`. Đây là ví dụ từ lượt chạy `v13-potato-d2-finish`. Thứ tự lệnh có thể thay đổi khi chạy lại.

| Bước | Model chọn | Kết quả |
|---|---|---|
| 3–4 | Liệt kê file rồi chạy Python | Có file nhưng thiếu `openpyxl`, mã thoát 1 |
| 5 | `pip install openpyxl -q` | Cài thành công trong container |
| 6–7 | Đọc bảng, viết Python xử lý và lưu file | Có `/app/output/data.xlsx` |
| 8–9 | Mở lại file và kiểm tra thư mục | Đọc được dữ liệu đã lưu |
| 10 | `finish` | Potato dừng, Harbor chấm file |

**Vì sao model biết cần cài thư viện?** Sau bước 4, Potato thêm hai tin nhắn vào `messages`. Tin `assistant` giữ nguyên lệnh model vừa yêu cầu. Tin `tool` chứa mã thoát, stdout và stderr. Cả hai dùng cùng ID cho lệnh đó. Khi nhận lại lịch sử ở bước 5, model thấy `ModuleNotFoundError` và tự chọn cách sửa.

Mặc định Potato cho phép tối đa 30 lượt phản hồi của model (từ V3.1, trước đó là 20), tính cả `finish`. Nếu gặp HTTP 429 hoặc timeout từ gateway, Potato có thể gửi lại request một lần trong cùng lượt. Mỗi lần gọi `run_shell` mở một shell mới của cùng container. File và thư viện cài trong container vẫn còn ở lượt sau. Xem `extra.stop_reason` ở cấp ngoài cùng để biết vì sao vòng lặp dừng, rồi xem `verifier/checks.json` để biết điểm.

## Đọc ảnh qua bài D4

Ở lượt `v2a-potato-d4`, model chọn `view_image("/app/files/hoa_don/HD_5953.png")` ngay khi đọc đề. File nằm trong container của bài, nên chỉ gửi tên file cho model thì model chưa thấy ảnh.

1. [`view_image`](../kit/potato/tools.py) đọc ảnh qua `environment.exec`. Base64 giúp chuyển dữ liệu nhị phân qua stdout dạng văn bản mà không bị cắt như kết quả `run_shell`.
2. Potato gửi ảnh trong `content` của tin nhắn `tool` dưới dạng `image_url` với dữ liệu `data:image/png;base64,...`. Trường `tool_call_id` nối ảnh với đúng yêu cầu. Trong log, `observation` trỏ tới file `step-3.png` nằm cạnh `trajectory.json`.
3. Ở lượt tiếp theo, V Swift nhìn thấy ảnh. Model dùng `run_shell` tạo thư mục, ghi CSV, đọc lại file rồi gọi `finish`.

V2a nhận PNG và JPEG tối đa 4 MiB mỗi ảnh. Đây là giới hạn do đội chọn. Nếu ảnh quá lớn, model có thể dùng shell cắt vùng cần đọc rồi gọi lại tool. Lịch sử vẫn giữ ảnh ở các lượt sau nên cần theo dõi token trên bài nhiều ảnh.

## Cách V2a.1 quản lý 20 lượt

Ví dụ, để đọc mười trang dữ liệu, model có thể viết một vòng `for` bằng Python trong một lần `run_shell`. Script chạy trong container, đọc cookie từ file và trả lại số liệu cần thiết. Đó là một lượt gọi model, dù script gửi mười request HTTP đến ứng dụng của bài.

Trước mỗi lượt, [`request_messages`](../kit/potato/context.py) tạo bản lịch sử gửi đi. Model biết số lượt còn lại, kể cả lượt hiện tại. Năm cặp lệnh và kết quả mới nhất được giữ đủ nội dung. Với các cặp cũ hơn, Potato giữ ID, lệnh, mã thoát, đầu và cuối của văn bản dài. Potato ưu tiên giữ ảnh mới nhất và hai bản trích dài gần nhất từ `pdftotext`. Có thể mở lại ảnh cũ bằng `view_image`. Khi ba kết quả văn bản dài liên tiếp giống nhau, Potato nhắc model đổi hướng.

Để chạy sáu bài mẫu tuần tự, dùng lệnh sau từ `kit/`. Lệnh dùng quota thật và chấm từng bài ở máy.

```bash
track2 run -p tasks/examples -n 1 --agent-import-path potato.agent:Potato
```

## Thử V2a.2 trên D1 và D2

Từ `kit/`, lệnh sau chạy mốc V Swift, tắt thinking, 20 lượt. Mỗi lần chạy dùng quota thật.

```bash
track2 run -p tasks/examples -n 1 -i 'd1.*' -i 'd2.*' \
  --agent-import-path potato.agent:Potato --ak model_id=vnptai-hackathon-2026/v-swift
```

Để thử từng thay đổi, bắt đầu lại từ lệnh trên mỗi lần.

- **Đổi model** — thay `v-swift` bằng `v-pro`. Tên đầy đủ phải có trong `VNPTAI_MODELS`. Bỏ `--ak model_id=…` để dùng model mặc định của Harbor.
- **Bật thinking** — thêm `--ak thinking=true`. Theo mục 3.3 của hướng dẫn tích hợp API của BTC, V Swift và V Flash dùng `enable_thinking`. Với V Pro, đội chọn `reasoning_effort="medium"` khi bật.
- **Tăng số lượt** — thêm `--ak max_turns=40`. Potato nhận từ 1 đến 40 lượt và vẫn giới hạn thời gian ở 570 giây.

Xem `agent.model_name` và `agent.extra` trong `trajectory.json` để kiểm tra cấu hình Potato thực sự dùng. Harbor khởi tạo kết nối bằng model đầu tiên nên tên ở cấu hình job có thể khác. Mỗi phản hồi có trần 8.192 token, tính cả phần suy luận. Token sử dụng thực tế nằm trong `metrics` của từng bước.

## Đọc PDF ở V2a.3

Khi model gọi `read_pdf(path="/app/files/tai_lieu.pdf")`, [Potato](../kit/potato/tools.py) chạy `pdftotext -layout` trong container và lưu bản UTF-8 vào một file tạm.

- `stdout` chứa tối đa 8.000 ký tự liên tiếp, giữ khoảng trắng của bảng.
- `text_path` là đường dẫn trong container. Script chạy qua `run_shell` có thể đọc toàn bộ file này để xử lý bảng.
- `usage` minh họa cách mở đúng file đó bằng Python.
- Nếu còn văn bản, `next_offset` cho biết vị trí bắt đầu phần kế tiếp. Gọi lại `read_pdf` với cùng đường dẫn PDF và `offset` bằng giá trị đó. Mỗi lần gọi trích lại PDF vào một file tạm riêng.

Từ V4.3, nếu lần đọc thông thường không có văn bản, `read_pdf` tự thử render trang 1 và trả `image_path`; có thể truyền `page` để render trang khác rồi dùng `view_image`. Tool không tự chạy OCR. `--ak pdf_render=false` khôi phục API và luồng đọc PDF V4.2.

Để thử D2 và D3 với cấu hình đã đo ở V2a.2, chạy từ `kit/`. Lệnh dùng quota thật.

```bash
track2 run -p tasks/examples -n 1 -i 'd2.*' -i 'd3.*' \
  --agent-import-path potato.agent:Potato \
  --ak model_id=vnptai-hackathon-2026/v-swift --ak thinking=true --ak max_turns=20
```

[Kết quả D2 và D3](history/ROADMAP.md#v2a3--giảm-số-thao-tác-để-dùng-tool) ghi riêng từng cấu hình và chi phí token.

## Giữ trạng thái Python ở V2a.3.1

Ví dụ hai lần gọi tool từ model trong cùng một task.

```python
run_python(code="prices = [100, 200]\ndef total(): return sum(prices)")
run_python(code="prices.append(50)\nprint(total())")  # 350
```

1. Lần đầu, [PythonSession](../kit/potato/python_session.py) dùng `environment.exec` khởi động một tiến trình Python trong container của task. Mỗi lần gọi gửi code qua một Unix socket cục bộ. Mọi đoạn code chạy với cùng một từ điển chứa các biến và hàm.
2. Model dùng `print()` để nhận kết quả. [Tool](../kit/potato/tools.py) trả `return_code`, `stdout`, `stderr` và ghi cùng kết quả vào trajectory. `run_shell` vẫn dùng được để cài thư viện hoặc xử lý file, nhưng shell không thấy các biến Python.
3. Lỗi thông thường như `ValueError` trả traceback. Những thay đổi đã thực hiện trước khi lỗi vẫn có thể còn hiệu lực. Nếu tiến trình chết hoặc hết thời gian chạy code, Potato báo mất phiên. Lần gọi tiếp theo bắt đầu trống. Kiểm tra file hoặc trạng thái ứng dụng trước khi thử lại vì các thao tác trước đó có thể đã thành công.
4. Cuối task, Potato yêu cầu tiến trình dừng và xóa socket. Mỗi task có phiên riêng. Dùng lại lệnh D2 và D3 ở trên để [so sánh kết quả](history/ROADMAP.md#v2a31--giữ-trạng-thái-python).

### Nhắc model về biến và hàm có sẵn

Phiên Python luôn giữ trạng thái trong từng task. Cờ `--ak python_state=true` chỉ bật lời nhắc. Ví dụ sau khi tạo hàm `total` và danh sách `prices`, model sẽ thấy hai tên này trong `harness_note` ở lượt tiếp theo. Model có thể gọi ngay `print(total())`.

Worker lấy tối đa 12 tên trong phiên hiện tại, ưu tiên hàm rồi đến `dict`, `list` và `set`. Lời nhắc chỉ liệt kê tên, bỏ qua module, tên bắt đầu bằng `_` và tên dài hơn 32 ký tự. Danh sách được cập nhật sau cả những lần chạy có lỗi Python. Khi mất phiên, danh sách được xóa. Trong trajectory, xem `agent.extra.python_state` và `extra.python_names` ở mỗi bước `run_python`.

Lệnh sau chạy D3 ba lần liên tiếp từ `kit/` và dùng quota thật. Đổi `true` cuối dòng thành `false` để đo cùng bài khi tắt lời nhắc.

```bash
track2 run -p tasks/examples -i 'd3.*' -k 3 -n 1 \
  --agent-import-path potato.agent:Potato \
  --ak model_id=vnptai-hackathon-2026/v-swift --ak thinking=true \
  --ak max_turns=20 --ak python_state=true
```

## Ghi kết quả sớm ở V2a.3.2

**Mặc định tắt.** Trong ba lần thử D3, chưa lần nào Potato ghi đủ file trước hoặc đúng lượt 12. Lời nhắc chưa cho thấy cải thiện về điểm.

Ở các bản trước V4, `--ak early_output=true` bật kiểm tra sau mỗi lệnh code. V4 mặc định dùng checkpoint ngân sách và nhận diện đường dẫn tệp hoặc thư mục tường minh trong dấu backtick dưới `/app/output/`; không suy ra tên từ mẫu hoặc đường dẫn không tường minh.

Ví dụ khi có 20 lượt, Potato đặt mục tiêu ghi kết quả thật trong 12 lượt đầu. Đây là mốc nhắc việc của đội. Model vẫn có thể dùng đủ 20 lượt.

1. Sau mỗi lần `run_shell` hoặc `run_python`, Potato dùng một lệnh chỉ đọc trong container để kiểm tra các file. Lệnh này không gọi model. Thời gian kiểm tra tính vào ngân sách của bài.
2. Nếu còn thiếu file, từ sau lượt 5 Potato nhắc tên file và mốc ghi. Sau lượt 10, Potato đề nghị xử lý dữ liệu và ghi kết quả trong lần gọi kế tiếp.
3. Khi đã có đủ file thường và không rỗng, Potato đề nghị mở lại, đối chiếu với dữ liệu nguồn và sửa sai. Việc có file chưa đảm bảo nội dung chính xác. Agent vẫn phải kiểm tra các điều kiện trước khi thay đổi dữ liệu ứng dụng.

Xem `extra.progress_checkpoint.outputs` ở các bước checkpoint trong `trajectory.json`: mỗi đường dẫn có trạng thái quan sát, thiếu, sai loại hoặc không xác định. `empty_directory` chỉ ghi nhận thư mục đang rỗng, không tự kết luận là sai. Kiểm tra cấu trúc file không chứng minh nội dung đúng. `--ak progress_checkpoints=false` tắt các mốc; `--ak post_write_verify=false` tắt so sánh sau mỗi lệnh code. `early_output=true` giữ lời nhắc cũ theo từng lệnh code.

V4.1 ghi `steps[].extra.post_write_verify` sau mọi `run_shell`/`run_python`, gồm cả thao tác cuối. Snapshot chỉ đọc metadata; thư mục được duyệt tối đa 500 mục và 8 cấp. Nếu giới hạn hoặc timeout khiến kết quả chưa đầy đủ, trạng thái là `unknown`. Khi thấy thay đổi, Potato chạy kiểm tra cấu trúc hiện có và đưa số tệp đếm được cùng độ dài các mảng JSON cấp cao nhất vào lời nhắc kế tiếp; nội dung file không được chép vào prompt. Nếu báo cáo là `[]` trong khi thư mục có tệp, đây chỉ là dấu hiệu để đối chiếu với đề, không tự động bị đánh lỗi. Việc lưu trạng thái ứng dụng trên GUI vẫn do luồng browser hiện có kiểm tra.

Để chạy lại [thử nghiệm D3](history/ROADMAP.md#v2a32--ghi-kết-quả-sớm) từ `kit/`, dùng lệnh dưới đây. Ba lượt thử dùng quota thật.

```bash
track2 run -p tasks/examples -i 'd3.*' -k 3 -n 1 \
  --agent-import-path potato.agent:Potato \
  --ak model_id=vnptai-hackathon-2026/v-swift --ak thinking=true \
  --ak max_turns=20 --ak python_state=false --ak early_output=true
```

## Lập kế hoạch ở V2a.4

Ở mốc V2a.4, bật bằng `--ak planning=true`; tùy chọn này giữ checklist chi tiết cũ. Từ V4.2, `delivery_planning=true` mặc định bật kế hoạch ngắn theo đầu ra; dùng `--ak delivery_planning=false` để đối chứng với V4.1. Tùy chọn V2a.4 được giữ để so sánh lịch sử sau [thử nghiệm D6 và D2](history/ROADMAP.md#v2a4--lập-kế-hoạch-và-theo-dõi-việc-còn-thiếu), khi model thường ngừng cập nhật kế hoạch sau vài thao tác đầu. Ví dụ trên D6, model có thể gọi `read_pdf` với các tham số sau.

```json
{
  "path": "/app/files/chinh_sach_huy_doi_don.pdf",
  "plan": "Cần kiểm tra YC-812, YC-815, YC-820. Đọc chính sách và đối chiếu từng đơn trước khi sửa. Sau đó kiểm tra lại đơn và ghi answer.json."
}
```

1. [Agent](../kit/potato/agent.py) yêu cầu model ghi việc đã xác nhận, việc còn thiếu và điều kiện cần kiểm tra trước khi thay đổi dữ liệu. Khi bật tính năng, schema của bốn tool thao tác yêu cầu trường `plan` tối đa 400 ký tự. `finish` giữ nguyên.
2. [Tool](../kit/potato/tools.py) chỉ thực thi hành động được yêu cầu. Kế hoạch đi cùng lệnh nên không cần thêm lượt gọi model, nhưng vẫn tốn token.
3. [Hàm tạo context](../kit/potato/context.py) đưa kế hoạch gần nhất vào `harness_note` cạnh kết quả mới. Nếu model vẫn bỏ qua trường này, Potato giữ lệnh hợp lệ và dùng lại kế hoạch gần nhất nếu có. Lịch sử gửi đi bỏ các bản kế hoạch cũ. Trong `trajectory.json`, từng bản vẫn nằm ở `steps[].tool_calls[].arguments.plan`.

Kế hoạch do model tự ghi. Muốn biết đơn hàng đã đổi hay chưa, cần đọc lại trạng thái thực tế. Harness không tự xác minh từng mục hay chặn hành động dựa trên kế hoạch.

Chạy một lần từ `kit/` bằng quota thật. Đổi `d6.*` thành `d2.*` để thử bài Excel. Để đối chứng hành vi V4.1, thêm `--ak delivery_planning=false`.

```bash
track2 run -p tasks/examples -i 'd6.*' -k 1 -n 1 \
  --agent-import-path potato.agent:Potato \
  --ak model_id=vnptai-hackathon-2026/v-swift --ak thinking=true \
  --ak max_turns=20 --ak python_state=false --ak early_output=false --ak planning=true
```

<a id="desktop-vision"></a>

## Phản hồi ảnh và chọn mục theo số

Cài [NumPy và OpenCV](../requirements-gui.txt) trong môi trường Python chạy Potato. Hai thư viện xử lý ảnh đã nhận từ desktop. Chỉ những bài dùng desktop và bật phân tích ảnh mới nạp chúng. Nếu thiếu thư viện, agent cảnh báo và chuyển về `off`. Kiểm tra chế độ thực tế tại `agent.extra.desktop_vision` trong trajectory.

| Tùy chọn khi chạy | Phản hồi sau thao tác |
|---|---|
| `--ak desktop_vision=off` | Ảnh nguyên gốc, kích thước và mã khung. |
| `--ak desktop_vision=feedback` | Thêm vị trí các vùng thay đổi và cảnh báo sau hai thao tác tương tự liên tục mà chưa thấy tiến triển rõ ràng. |
| `--ak desktop_vision=targets` (mặc định) | Thêm số màu hồng trên ảnh và tool `click_target(frame_id, target_id)`. |

Bộ phân tích ảnh (`kit/potato/visual.py`, nay là [screens.py](../kit/potato/screens.py)) so sánh hai ảnh gốc cùng kích thước trước khi đánh số. Một thay đổi nhỏ gần con trỏ có thể là chuyển ô nhập hoặc chỉ là di chuột. Khi gõ, Potato chỉ ra ID ô ở ảnh trước nếu vùng thay đổi nằm trong ô. Model vẫn cần đọc nhãn và kiểm tra nội dung mới. Potato cũng phát hiện trường hợp click cùng vị trí làm hộp thoại liên tục mở rồi đóng. Cảnh báo không tự gửi lại lệnh, cũng không tự dừng bài.

[Bộ định vị](../kit/potato/targets.py) tìm vùng có hình dạng và màu sắc giống ô nhập, nút hoặc liên kết. Khi model chọn một số, Potato kiểm tra mã khung mới nhất rồi click vào tâm vùng tương ứng bằng X11 hoặc HTTP. Số có thể thay đổi ở mỗi ảnh. Khi một mục không được đánh số, model vẫn có thể dùng tọa độ pixel. Dữ liệu ảnh trong trajectory là ảnh model đã thấy, có thể kèm số màu hồng.

Trong `steps[].extra.screen`, xem `targets` của khung trước để đối chiếu ID với tọa độ click. `no_progress_streak` đếm các thao tác cùng loại liên tiếp thiếu thay đổi rõ ràng. Trên HTTP, các [phím đã kiểm chứng](history/RESEARCH_V2B.md#thử-nghiệm-điều-hướng-http) gồm `Tab`, `Enter`, `Backspace`, `Delete`, `Escape`, `Space`, mũi tên `Up`/`Down`/`Left`/`Right`, `Home`, `End`, `PageUp`, `PageDown`, `Shift+Tab`, `Alt+Left`, `Ctrl+A`, `Ctrl+S` và `Ctrl+W`.

Khi nhận `frame_id` lệch khung mới nhất, Potato trả rõ mã khung hiện tại để model sửa ngay thay vì lặp lỗi. Nếu API model trả phản hồi rỗng (`finish_reason=stop`, không có tool call) dù đã bật `tool_choice=required`, Potato thử gọi lại tối đa một lần mà không chạy lại thao tác desktop. Bộ định vị bỏ qua tiêu đề bảng màu xám nhạt có viền mờ, tách các số trang ngắn nằm gần nhau và nhận diện thêm nút hẹp cùng hộp chọn `<select>` có viền rõ.

Với desktop HTTP, mỗi lần gọi model giữ hai ảnh gần nhất và tối đa hai ảnh tham chiếu ở đầu và cuối chuỗi cuộn trước khi đóng tab bằng Ctrl+W. Khi bấm vào liên kết mà vùng nội dung còn trống, Potato chụp lại tối đa hai lần, mỗi lần cách nhau một giây. Nếu tài liệu có nhiều trang, model vẫn cần kiểm tra lại phần còn thiếu trước khi thao tác.

Potato chặn Ctrl+W lúc mới vào bài và sau mỗi lần đóng tab, kể cả khi mất phản hồi. Chỉ sau một lần click hoặc Enter có ảnh trả về, phím này mới khả dụng trở lại. Model vẫn phải nhìn ảnh để chắc chắn tab ứng dụng còn mở.

Nếu dịch vụ HTTP đã nhận thao tác nhưng lần chụp tiếp theo thất bại, Potato báo riêng hai trạng thái, xóa khung cũ và yêu cầu chụp lại. Khi mất hẳn phản hồi, kết quả vẫn chưa xác định. Cả hai trường hợp đều không tự gửi lại thao tác.

Ở chế độ `targets`, nếu Alt+Left đưa trình duyệt về biểu mẫu vừa gửi, Potato có thể chặn lần click lại cùng nút đã nhận diện và nhắc kiểm tra kết quả từ danh sách. So sánh ảnh không phát hiện được mọi trường hợp ghi trùng.

Với đề HTTP cần báo cáo, khi từ danh sách mở biểu mẫu có ô nhập, nút và thanh cuộn còn khoảng trống phía dưới, Potato yêu cầu cuộn xuống trước khi bấm nút đã nhận diện hoặc nhấn Enter. Đây là cách giảm nguy cơ bỏ qua phần bị cắt. Model vẫn cần đọc và kiểm tra nội dung sau khi cuộn.

Với bài HTTP yêu cầu `answer.json`, Potato nhắc model ghi kết quả đã xác minh và giữ nội dung lần ghi thành công gần nhất trong lời nhắc nếu đủ ngắn. Mỗi lần gọi `save_report` ghi đè toàn bộ báo cáo. Đọc lại file chỉ xác nhận dữ liệu đã ghi, model vẫn phải đối chiếu với kết quả trên màn hình.

Với `targets` và đề yêu cầu báo cáo HTTP, Potato đánh dấu `steps[].extra.form_view` khi sau click vào nút, ảnh không còn nút, ô nhập hoặc cột liên kết. Agent giữ tối đa hai ảnh như vậy. Model kiểm tra ảnh và chọn ghi báo cáo tích lũy bằng `save_report` hoặc gọi `screenshot` để tiếp tục nếu chưa thấy kết quả. Đây có thể là trang lỗi hoặc trang đang tải.

Nếu đã có ảnh dạng này, lượt cuối chỉ giữ các ảnh đó và cho chọn `save_report` hoặc `finish`. Nếu model gọi `finish` mà chưa có lần ghi báo cáo thành công, log ghi `stop_reason=missing_report`.

Để chạy lại từng bài đại diện từ `kit/`, dùng các lệnh dưới đây. Mỗi lệnh dùng quota thật. Đối chiếu ảnh trong `agent/`, các thay đổi trong `db_diff.jsonl` và báo cáo nếu đề yêu cầu. [Nhật ký chạy thử](history/ROADMAP.md#đo-trực-tiếp-trên-gui) ghi kết quả từng lần.

```bash
track2 run -p tasks/public/d1.duyet-phieu-chi-gui.s0104 \
  --agent-import-path potato.agent:Potato \
  --ak model_id=vnptai-hackathon-2026/v-swift --ak thinking=true \
  --ak desktop_vision=targets --ak max_turns=30 --ak planning=true

track2 run -p tasks/public/d4.xem-bao-cao.s0101 \
  --agent-import-path potato.agent:Potato \
  --ak model_id=vnptai-hackathon-2026/v-swift --ak thinking=true \
  --ak desktop_vision=targets --ak max_turns=20
```

<a id="web-get"></a>

## Đọc trang web bằng `web_get`

Potato bật `web_get(url)` cho bài HTTP có địa chỉ trang và `/app/.session` trong đề, theo chế độ không dùng GUI. Công cụ gửi GET từ container và kiểm tra host, cổng và giao thức của từng URL, kể cả khi chuyển hướng. Model không cần đọc cookie.

- Với HTML, công cụ trả đoạn văn bản ngắn, liên kết tuyệt đối, tên trường biểu mẫu và mẫu các dòng trong bảng. Dùng `json.load` trong `run_python` để đọc đầy đủ `text`, `links`, `forms` và `tables` từ `data_path`. Các bảng chứa `headers` và `rows`.
- Với tệp đính kèm, công cụ lưu dữ liệu trong container và trả `file_path` để dùng với công cụ đọc PDF, ảnh hoặc Python. Mỗi phản hồi có giới hạn 16 MiB.
- Bật đọc theo lô bằng `--ak web_batch=true`. Truyền `urls` là mảng URL hoặc `file` là đường dẫn tuyệt đối tới file JSON chứa danh sách URL trong container (tối đa 25 URL, file 64 KiB, tổng phản hồi 32 MiB, tối đa 20 giây). Kết quả từng mục nằm ở `result_path`. Đọc `results[i].data_path` cho trang HTML hoặc `results[i].file_path` cho tệp đính kèm. Một URL lỗi vẫn cho phép đọc các trang còn lại.
- Các bài yêu cầu cập nhật ứng dụng vẫn gửi thao tác ghi qua `run_python`. Sau khi gửi, agent có thể gọi `web_get` để kiểm tra lại bản ghi.

Dùng `--ak web=false` để chạy đối chứng bằng bộ công cụ cũ. Cấu hình mặc định `web_batch=false` dùng `web_get` như V3.3. [Cấu hình và kết quả đối chứng](history/ROADMAP.md#đọc-web-theo-lô)

## Điều khiển desktop ở V2b

[Potato](../kit/potato/agent.py) mặc định chọn desktop theo mô tả môi trường trong đề. Bài thông thường giữ nguyên bộ tool cũ. Trên bài GUI, model bắt đầu bằng `screenshot()` và dùng lời nhắc kiểm tra màn hình thay cho mốc ghi file sớm.

1. [X11](../kit/potato/desktop.py) nhận diện `DISPLAY=:99`. Potato dùng ImageMagick để chụp ảnh và `xdotool` để thao tác trong container. Model vẫn có thể đọc PDF cục bộ và dùng Python tính toán, ghi file.
2. HTTP (`kit/potato/desktop_http.py`, nay gộp trong [desktop_io.py](../kit/potato/desktop_io.py)) nhận diện `http://gui.local:8000` cùng đường dẫn `/app/.gui_token`. Một đoạn Python trong container đọc token và tải ảnh. Model không nhận token hay quyền gọi shell, Python và tool đọc file tùy ý. Nếu đề yêu cầu `/app/output/answer.json`, tool `save_report(report)` ghi đối tượng JSON rồi đọc lại để đối chiếu.

Ví dụ, ảnh trả về ghi `frame_id=3, 1280x800 pixels`. Để bấm vào điểm cách cạnh trái 400 pixel và cạnh trên 250 pixel, model gọi `click` như sau.

```json
{"frame_id": 3, "x": 400, "y": 250}
```

Potato giữ kích thước ảnh gốc. Sau mỗi thao tác, model nhận ảnh mới và mã mới. Nếu mất phản hồi, Potato bỏ mã cũ và yêu cầu chụp lại, tránh tự bấm lần hai. Có thể dùng `type_text` cho một dòng chữ, `press_key` cho phím đặc biệt và `scroll` cho 1–10 nấc cuộn.

**Giới hạn ban đầu** — V2b và V2b.1 chỉ cho quan sát desktop HTTP và lưu báo cáo vì tài liệu đi kèm chưa nêu tên trường JSON, cách mã hóa phím và đơn vị cuộn của `/v1/action`. V2b.2 mở các lệnh đã [kiểm chứng trên biểu mẫu thử](history/RESEARCH_V2B.md).

## Xử lý lỗi desktop ở V2b.1

V Swift từng gửi `frame_id` và `native_image_bytes` khi gọi `screenshot()`. [Desktop.run](../kit/potato/desktop.py) luôn chụp toàn màn hình với `{}`, bỏ qua các trường này. Lời gọi gốc vẫn nằm trong `trajectory.json`. Các thao tác click, nhập chữ, nhấn phím và cuộn vẫn phải có đúng tham số hợp lệ.

Potato đếm lỗi liên tiếp của năm tool màn hình. Nếu cùng tool trả cùng thông báo lỗi hai lần liên tiếp, [agent](../kit/potato/agent.py) nhắc model sửa tham số hoặc đổi cách làm. Lần thứ ba, agent dừng với `stop_reason=repeated_desktop_error`. Đổi tool, đổi lỗi hoặc nhận ảnh thành công sẽ ngắt chuỗi lỗi. Xem `extra.consecutive_desktop_errors` ở từng bước trong log.

## Thao tác qua HTTP ở V2b.2

Model dùng cùng tên tool trên X11 và HTTP. [Desktop](../kit/potato/desktop.py) kiểm tra tham số trước khi lớp HTTP (`kit/potato/desktop_http.py`, nay gộp trong [desktop_io.py](../kit/potato/desktop_io.py)) tạo JSON cho `POST /v1/action`. Ví dụ với khung hình số 3 còn hiệu lực, model gửi lệnh cuộn lên hai nấc.

```json
{"frame_id":3,"x":640,"y":560,"direction":"up","steps":2}
```

Potato kiểm tra điểm nằm trong ảnh rồi gửi lệnh dưới đây. Mã ảnh chỉ dùng bên trong Potato.

```json
{"type":"scroll","x":640,"y":560,"dy":-2}
```

| Tool | HTTP | X11 |
|---|---|---|
| `click(frame_id, x, y)` | Click trái theo pixel | Di chuyển tới điểm rồi bấm nút 1 |
| `scroll(frame_id, x, y, direction, steps)` | `dy` dương cuộn xuống, âm cuộn lên | Di chuyển tới điểm rồi cuộn bằng nút 5 hoặc 4 |
| `type_text(text)` | Tối đa 2.000 ký tự, cho phép xuống dòng bằng LF | Một dòng, tối đa 1.000 ký tự |
| `press_key(key)` | `Tab`, `Enter`, `Ctrl+A`. Phím tắt gửi thành `["ctrl","a"]` | Các phím đã khai báo trong `KEYS` |

Cả hai môi trường yêu cầu **điểm cuộn trên ảnh mới nhất** từ V2b.2. Lệnh cuộn cũ chỉ có hướng và số nấc sẽ bị từ chối. HTTP phải trả mã 2xx và `ok=true` trước khi Potato chụp ảnh tiếp. Nếu mất phản hồi, Potato yêu cầu quan sát lại trước khi thử tiếp. Model vẫn cần kiểm tra nội dung hiển thị vì lệnh hợp lệ có thể bấm nhầm mục tiêu.
