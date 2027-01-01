# Potato · Track 2 · Từ một lệnh shell đến một agent có thể kiểm chứng

> Nhật ký phát triển từ 23 tới 30/12/2026, giữ nguyên như lúc viết nên có thể nhắc tới kế hoạch đã bỏ. Kết quả cuối: **99,4 điểm** ở Public Test với V4.7. Đội không nộp kịp bài vòng 2 trong ngày 31/12/2026, nên không có điểm Private Test. Key của BTC đã hết hạn từ 31/12/2026.

**Đích đầu tiên** là tự giải D2 tra nhiều mã (`d2.tra-nhieu-ma.s0004`) và giải thích được từng bước trong log. Các phiên bản bên dưới là đề xuất của đội. Mục tiêu thi là một harness chạy tự động. Giao diện cho người dùng (OpenUI) để sau, khi cần demo hoặc làm portfolio.

Để mở đề theo mã bài, tìm `instruction.md` trong `kit/tasks/examples/<mã bài>/` hoặc `kit/tasks/public/<mã bài>/` sau khi giải nén kit.

## Hình dung hệ thống

Harbor gọi `run(instruction, environment, context)` của đội. Trong mỗi vòng, harness gửi đề và lịch sử cho model VNPT, nhận yêu cầu dùng tool, kiểm tra tham số, chạy tool trong container và đưa kết quả về cho model. Khi dừng, bộ chấm xem file hoặc trạng thái ứng dụng.

Theo `kit/README.md`, harness kế thừa `BaseAgent`, nhận kết nối từ Harbor, dùng `environment.exec/upload_file/download_file` để tương tác với container và ghi `trajectory.json` sau mỗi bước, gồm ID phản hồi và nội dung model trả về. Giữ bí mật key. Chỉ dùng model BTC cho phép. [Thể lệ Track 2](https://vnptai.io/sovereign-intelligence-now) quy định tối đa 10 phút mỗi lượt, cấm cài sẵn lời giải từng đề. Tên D1–D6 bên dưới chỉ dùng để chọn bài kiểm thử.

## V0 · Hiểu cách chấm trước khi viết agent

**Đã chạy trên D2.** [Kết quả V0 và phân tích từng bước](V0.md) — Oracle và Terminus-2 với V Swift cùng đạt 1.0. Mốc so sánh cho V1 là 41.445 token trong một lượt Terminus-2. Chưa đo độ ổn định.

Cài một lần từ thư mục gốc bằng `cd kit && uv venv --python 3.12 && uv pip install .`. Cấu hình `.env.team` theo `kit/README.md` và mở Docker. Các lệnh dưới chạy từ `kit/`. Lệnh dùng Terminus-2 tiêu tốn quota.

**Mac Apple Silicon** — Trong lần thử D2, ép toàn bộ lượt chạy sang AMD64 làm Docker từ chối container phụ kiểm soát mạng của Harbor vì nó được build cho ARM64. Để Docker chọn kiến trúc cho từng image. Oracle đã đạt 1.0 với cách này.

```bash
source .venv/bin/activate
unset DOCKER_DEFAULT_PLATFORM
track2 doctor
task=tasks/examples/d2.tra-nhieu-ma.s0004
track2 run -p "$task" -a oracle
track2 run -p "$task" -a terminus-2
```

- **Cần hiểu** vì sao Oracle chạy script mẫu, còn Terminus-2 phải gọi model. Oracle kỳ vọng 1.0. Nếu sai, xử lý môi trường trước.
- **Ghi lại** model thực tế, điểm, số bước, token, thời gian và lỗi đầu tiên nếu có. Terminus-2 dùng model đầu danh sách. Dùng cùng model khi so hai harness.
- **Cơ sở** — [τ-bench](https://arxiv.org/abs/2406.12045) đo trạng thái cuối và khả năng thành công lặp lại. Một lượt tốt chưa nói được độ ổn định.

## V1 · Viết vòng lặp nhỏ nhất

**V1.1 đã kiểm tra xong** — Potato (commit `c51c6df`) nhận đề từ Harbor, chạy một lệnh cố định và lưu hai bước theo định dạng ATIF. Trên D2, lệnh tìm thấy `data.xlsx` và trả mã 0. Không có lượt gọi model, nên bước shell ghi `llm_call_count=0` và không có ID phản hồi API. Bộ chấm cho 0 điểm vì chưa có file kết quả.

**V1.2 đã kiểm tra tool calling** — Potato (commit `d9f8381`) cho V Swift chọn một trong ba lệnh chỉ đọc. Trên D2, model chọn `ls -1 /app/files`, shell trả về `data.xlsx` với mã 0. Đã đối chiếu ID phản hồi, ID tool và kết quả trong ATIF. Lượt này dùng 640 token vào và 32 token ra. Bộ chấm đã ghi 0 điểm vì chưa có file kết quả. Tiến trình bị ngắt trước khi Harbor hoàn tất báo cáo tổng hợp, nên không dùng lượt này để đo thời gian.

**V1.3 đã qua D2** — [Vòng lặp](../../kit/potato/agent.py) dùng V Swift với `run_shell(command)` và `finish(reason?)`. Mỗi lượt model chọn đúng một hành động. [Đọc từng bước trên D2](../guide.md#đọc-vòng-lặp-qua-bài-d2).

- **Ngân sách do đội chọn** — tối đa 20 lượt, dành 570 giây trong 600 giây của Harbor. Mỗi request và lệnh shell có timeout tối đa 60 giây, giảm theo thời gian còn lại. Giữ tối đa 1.000 ký tự đầu và 1.000 ký tự cuối cho mỗi luồng đầu ra dài.
- **Lỗi** — lệnh trả mã khác 0 vẫn được gửi lại cho model cùng stdout và stderr. Tool call sai schema sẽ dừng vòng lặp trước khi chạy lệnh. Lỗi gateway được giữ nguyên loại để CLI áp dụng chính sách thử lại.
- **D2 lần đầu** — 19.055 token, 7/7 ô đúng nhưng có `ValueError` vì model thêm `reason` vào `finish()`. Đã thêm trường chuỗi tùy chọn này vào schema và test.
- **D2 sau khi sửa** — 7 lệnh shell và 1 lần `finish`, 15.563 token vào và 1.309 token ra. Agent chạy 10,9 giây, cả lượt 32,1 giây. Không có exception. File mở lại được, chỉ D5–D11 đổi giá trị, bộ chấm cho 1.0. Đây là một lượt với phiên bản đã sửa, chưa đủ để kết luận về độ ổn định.
- **D1 tra cứu** — gặp `RateLimitError` (HTTP 429) cả khi CLI tự thử lại hai lần. Chưa có `answer.json`. Lần đầu đã dùng 206.893 token qua 13 phản hồi do lịch sử chứa nhiều HTML và cả dữ liệu PDF thô. Chưa xác định được hạn mức cụ thể khiến gateway từ chối.
- **Sau D1** — nhắc model trích dữ liệu trong container, rút ngắn stdout và stderr từ 6.000 xuống 2.000 ký tự mỗi luồng và che giá trị cookie dạng `session=...` trước khi ghi log và gửi cho model. Đã kiểm tra lại bằng dữ liệu ghi sẵn của D1 và D2. Cần chạy lại D1 để đo hiệu quả trên gateway. Giữ log cũ ở máy vì có cookie của shop mô phỏng.

```bash
track2 run -p tasks/examples/d2.tra-nhieu-ma.s0004 --agent-import-path potato.agent:Potato
track2 run -p tasks/examples/d1.tra-cuu-doanh-so.s0001 --agent-import-path potato.agent:Potato
```

**Nghiên cứu** — [ReAct](https://arxiv.org/abs/2210.03629) cho thấy lợi ích của việc xen kẽ hành động và quan sát trên WebShop. [CodeAct](https://arxiv.org/abs/2402.01030) thử 17 LLM và ghi nhận mức tăng tỷ lệ thành công tới 20% khi dùng code thực thi được. Ở đây ta mượn ý tưởng để model gom thao tác vào Python, chưa tái hiện toàn bộ CodeAct.

## V2 · Đọc ảnh, cải thiện cách giải bài và điều khiển desktop

### V2a · Đọc ảnh trong container

**Đã qua D4 và D2 với V Swift.** [Vòng lặp](../../kit/potato/agent.py) giữ nguyên cách ghép yêu cầu và kết quả theo `tool_call_id`. [Bộ công cụ](../../kit/potato/tools.py) nhận thêm `view_image(path)`. Ảnh đi thẳng vào tin nhắn `tool` theo mục 3.4 của tài liệu API BTC. [Xem từng bước của bài D4](../guide.md#đọc-ảnh-qua-bài-d4).

- **D4** — model đọc một ảnh PNG, ghi CSV và đọc lại file. Bộ chấm xác nhận đúng tiền, ngày, tổng số lượng và không thừa dòng. Ảnh lưu cạnh log khớp từng byte với ảnh đầu vào.
- **D2** — lượt đầu đúng 7/7 ô nhưng dùng 43.717 token. Model gọi `cat` trên file Excel khiến dữ liệu nhị phân lặp lại trong lịch sử. Đã thêm bộ lọc cho đầu ra shell có cả ký tự NUL và ký tự thay thế Unicode. Khi kiểm tra trên dữ liệu đã lưu, bộ lọc thay đúng đoạn này bằng thông báo ngắn và giữ nguyên kết quả D4. Lượt D2 sau dùng 9.658 token, vẫn đúng 7/7. Lần này model mở file qua Python ngay từ đầu, nên không thể quy mức giảm token cho bộ lọc.

**Kết quả sáu bài mẫu** — mỗi dòng lấy lượt cuối được chấm của bài đó trong quá trình phát triển V2a. Token tính theo phản hồi có trong log của lượt ấy, chưa tính các lượt thử trước. Chưa chạy Public-100.

| Bài | Điểm | Lượt gọi model | Token | Quan sát |
|---|---:|---:|---:|---|
| D1 · Tra doanh số | 0 | 20 | 58.798 | CLI thử lại sau HTTP 429. Lượt sau hết bước, thiếu `answer.json`. |
| D2 · Excel | 1 | 5 | 9.658 | Đúng 7/7 ô. |
| D3 · Chuyển dữ liệu | 0 | 20 | 92.171 | Gọi `view_image` với PDF, nhận lỗi định dạng. Hết lượt trước khi tạo CSV. |
| D4 · Hóa đơn | 1 | 5 | 9.308 | Đúng 3/3 trường, dùng `view_image` một lần. |
| D5 · Xếp lịch | 0 | 20 | 73.614 | Hết lượt trước khi gọi `view_image` để đọc thông báo ngày nghỉ. |
| D6 · Xử lý đơn | 1 | 20 | 106.224 | Đúng cả trạng thái ứng dụng và báo cáo. |

**Sau lượt D5** — model đã dùng lệnh in mã của file phiên và đưa cookie mô phỏng vào lệnh sau. Không chia sẻ log cũ. Đã thêm kiểm tra cho lệnh nhắc đến `.session` cùng `xxd`, `od`, `hexdump` hoặc `base64`. Kiểm tra ngoại tuyến chặn được cả hai lệnh đã gặp. Đây chỉ là bộ lọc cho một số cách in dữ liệu, chưa bao quát mọi lệnh shell. Chưa chạy lại sáu bài với thay đổi này.

**Trước khi tăng giới hạn 20 lượt** — xem lại các bước lặp trên D1 và D5. Thử hướng dẫn dùng cookie trực tiếp trong script và chuyển trang PDF thành PNG khi cần đọc bằng mắt. Đo lại số lượt, token và điểm trước khi quyết định tăng ngân sách.

### V2a.1 · Quản lý lượt và lịch sử

**Giả thuyết** — V2a hết 20 lượt ở D1, D3 và D5. Giữ nguyên V Swift, ba tool và giới hạn 20 lượt. Đo xem model có tạo được đầu ra sớm hơn khi gom các thao tác cùng loại vào Python hay không. Tham khảo [CodeAct](https://arxiv.org/abs/2402.01030) và [The Complexity Trap](https://arxiv.org/abs/2508.21433) cho ý tưởng thực thi code và thu gọn lịch sử. Các ngưỡng dưới đây là lựa chọn thử nghiệm của đội.

- [Prompt và vòng lặp](../../kit/potato/agent.py) — hướng dẫn gom thao tác, đọc PDF theo loại, dùng cookie ngay trong container và lưu script để tái sử dụng. Mục tiêu ba lượt khảo sát chỉ là lời nhắc. Mỗi request có số lượt còn lại, kể cả lượt hiện tại.
- [Ngữ cảnh](../../kit/potato/context.py) — giữ đề, mọi lệnh, ID và năm cặp lệnh/kết quả gần nhất. Với kết quả cũ hơn, giữ 300 ký tự đầu và 150 ký tự cuối của mỗi luồng dài hơn 500 ký tự. Giữ ảnh mới nhất. Sau thử nghiệm D1, ưu tiên hai bản trích PDF dài gần nhất từ lệnh bắt đầu bằng `pdftotext`, tối đa 4.000 ký tự stdout mỗi bản. Log ATIF vẫn chứa các quan sát trước bước rút gọn này.
- [Phản hồi tool](../../kit/potato/tools.py) — khi model mở PDF bằng `view_image`, chỉ cách trích văn bản hoặc render trang. Chặn lệnh `cat` đơn giản in file phiên và nhắc cách đọc giá trị cookie khi model dùng `curl -b` trực tiếp với đường dẫn `.session`. Bộ lọc lệnh không phải cơ chế cô lập bảo mật.
- **Lỗi gateway** — thử lại cùng request tối đa một lần nếu còn thời gian. Với 429, dùng số giây trong `Retry-After` hoặc mặc định 30 giây. Với `APITimeoutError`, chờ 1 giây. Khi thành công ghi `extra.retry_wait_sec` ở bước tương ứng. Nếu vẫn lỗi thì chuyển cho CLI xử lý. Request thử lại chưa tạo hành động mới nên không chạy lại lệnh shell.

**So sánh trên sáu bài mẫu** — dùng cùng V Swift. Hai job V2a.1 đều chạy tuần tự bằng `-n 1`. Lấy điểm `reward` của bộ chấm. Tổng token cộng input và output trong từng trajectory, không tính lượt lỗi không trả về số liệu. Kết quả chỉ cho thấy hành vi của từng lượt thử.

1. Job `v2a1-potato-examples` có lời nhắc ở system prompt. Chỉ D2 đạt trọn điểm. D1 tính xong nhưng chỉ in JSON. D3, D5, D6 hết 20 lượt. D4 gặp timeout khi gọi model. D6 đã tiếp tục sau một lần chờ 30 giây do 429.
2. Job `v2a1-potato-reminders` thêm lời nhắc vào kết quả tool sau hành động thứ 3, thứ 10 và trong bốn lượt cuối. Lời nhắc chỉ tồn tại trong request hiện tại. Bản này cũng nhắc cú pháp cookie tại tool và thử lại một lần khi gateway timeout.

| Bản thử | D1 | D2 | D3 | D4 | D5 | D6 | Reward trung bình | Tổng token |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| V2a, các lượt ghi ở trên | 0 | 1 | 0 | 1 | 0 | 1 | 0,500 | 349.773 |
| V2a.1, lần 1 | 0 | 1 | 0 | 0 | 0 | 0 | 0,167 | 411.847 |
| V2a.1, lần 2 | 0,125 | 1 | 0 | 1 | 0 | 0 | 0,354 | 411.701 |

**Điều quan sát được ở lần 2** — D1 đã ghi file và đúng một câu. Script vẫn cộng phí vận chuyển dù quy ước yêu cầu loại ra. Phần hướng dẫn này đã bị cắt trong lịch sử gửi model. D3 dùng nhiều lệnh riêng để đọc từng file và hết 20 lượt. D5 đọc được 6 thư nhưng sau đó nhận 12 trang “Không tìm thấy” giống nhau. D6 đã đăng nhập và đọc được đơn, nhưng chưa hoàn thành các yêu cầu khi hết lượt. V2a.1 chưa cải thiện điểm chung hoặc tổng token so với mốc V2a.

**Kiểm tra riêng sau lần 2** — job `v2a1-potato-docs` thử hai điều chỉnh. Giữ văn bản PDF lâu hơn như mô tả ở trên và nhắc đổi cách làm khi ba kết quả văn bản liên tiếp giống hệt nhau, dài hơn 160 ký tự. Cả ba bài đều hết 20 lượt. Không gộp điểm vào hai lượt chạy toàn bộ.

| Bài | Reward | Token | Quan sát |
|---|---:|---:|---|
| D1 | 0 | 103.476 | Quy chế có trong ngữ cảnh, model in đúng mã hàng bán chạy nhất nhưng thiếu file trả lời. |
| D5 | 0 | 73.396 | Model đổi lệnh sau ba trang lỗi giống nhau, nhưng vẫn chỉ thao tác với hộp thư và chưa tạo lịch. |
| D6 | 0 | 91.050 | Thiếu báo cáo. Bộ chấm phát hiện thay đổi ngoài yêu cầu trong shop mô phỏng, nên toàn bài nhận 0. |

**Quyết định** — dùng V2a tại commit `f54f367` làm mốc so sánh. Bản thử cuối mới chạy D1, D5, D6. Hai lượt sáu bài và lượt kiểm tra riêng ghi nhận tổng cộng 1.091.470 token. Không suy ra chi phí được gateway tính cho các request lỗi từ con số này.

### V2a.2 · Chọn model và ngân sách

**Câu hỏi** — D1 thiếu lượt hay model chưa chọn được cách làm? Giữ nguyên prompt, tool và cách rút gọn lịch sử của V2a.1. So từng cấu hình với cùng một mốc V Swift, tắt thinking, 20 lượt.

1. Đổi riêng model sang V Pro.
2. Quay về V Swift và bật thinking.
3. Quay về V Swift, tắt thinking và tăng trần lên 40 lượt. Giữ thời hạn 570 giây của Potato.

Thử trước trên D1 (thường hết lượt) và D2 (đã làm được). Đo reward, số lượt thực dùng, token, thời gian và lý do dừng. Chạy cấu hình triển vọng trên cả sáu bài mẫu, kiểm tra riêng lỗi thay đổi dữ liệu ngoài yêu cầu ở D6. Một lượt tốt chỉ là tín hiệu để thử tiếp.

**Cách đo** — [chạy bằng cờ `--ak`](../guide.md#thử-v2a2-trên-d1-và-d2). Theo mục 3.3 tài liệu tích hợp LLM của BTC, phần suy luận cũng tính vào trần đầu ra. Đội đặt `max_tokens=8192` cho cả bốn cấu hình, so với 4.096 ở V2a.1. Đo lại mốc V Swift với trần mới. Từng job chạy tuần tự, một lượt thử mỗi bài. Token là tổng input và output do gateway trả về, giây tính từ lúc Harbor bắt đầu đến khi kết thúc từng bài, gồm cả khởi tạo và chấm.

| Cấu hình | D1 reward | Lượt | Token | Giây | D2 reward | Lượt | Token | Giây |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| V Swift · 20 | 0 | 20 | 110.419 | 59,6 | 1 | 6 | 14.781 | 36,5 |
| V Pro · 20 | 0 | 20 | 119.521 | 85,4 | 1 | 7 | 15.260 | 41,3 |
| V Swift · thinking · 20 | 0,375 | 20 | 200.866 | 113,2 | 1 | 7 | 20.253 | 42,0 |
| V Swift · 40 | 0 | 40 | 241.324 | 137,3 | 1 | 6 | 12.353 | 33,9 |

**D1 khi tắt thinking** — V Swift dùng 17 lệnh có `curl` trong 20 lượt và 37 lệnh có `curl` trong 40 lượt. Cả hai lần đều hết lượt mà không tạo `answer.json`. Lần 40 lượt có 60 giây chờ thử lại. V Pro ghi file ở lượt cuối nhưng ba câu báo thiếu dữ liệu và một câu trả danh sách rỗng. Bộ chấm đánh sai cả bốn câu.

**D1 khi bật thinking** — V Swift gọi `finish`, đúng ba câu đầu. Doanh số thuần cao hơn đáp án 75.000 đồng. Script trừ các khoản hoàn tiền của đơn tháng 9 mà không xét ngày khóa sổ theo Điều 3. Chưa xác minh lỗi này giải thích toàn bộ chênh lệch. Bộ chấm ghi `p=0.75`, `f=0`, `g=1`, `reward=0.375`. Trên D2, cả bốn cấu hình đều gọi `finish` và đạt trọn điểm.

**Chọn thử tiếp** — V Swift bật thinking trong 20 lượt là cấu hình duy nhất có điểm D1 ở lần sàng lọc này. Dùng lại D1, D2 của job `v2a2-swift-thinking20` và chạy bốn bài còn lại ở job `v2a2-swift-thinking20-rest`. Đây là hai job trên bộ examples, mỗi bài một lần với cùng cấu hình.

| Bài còn lại | Reward | Lượt | Token | Giây | Kết quả |
|---|---:|---:|---:|---:|---|
| D3 | 0 | 20 | 263.084 | 143,3 | Hết lượt, thiếu cả CSV và JSON. Trong bốn lần đọc bảng mã PDF, ba kết quả bị cắt. |
| D4 | 1 | 4 | 9.036 | 32,2 | Gọi `finish`, đúng cả ba trường hóa đơn. |
| D5 | 0 | 20 | 126.362 | 87,9 | Hết lượt. Có điểm thành phần nhưng trượt điều kiện `lich_hop_le_khong_chong`. Qua kiểm tra tác động phụ. |
| D6 | 1 | 18 | 113.183 | 72,2 | Gọi `finish`, đúng cả năm yêu cầu và qua kiểm tra `khong_tac_dong_phu`. |

**Kết luận tạm thời** — V Swift bật thinking đạt trọn điểm D2, D4, D6 và một phần D1. Reward trung bình 0,5625 với 732.784 token, so với 0,5000 và 349.773 token ở V2a. Hai mốc khác cả cách quản lý lịch sử và trần đầu ra, nên chưa thể quy toàn bộ khác biệt cho thinking. Tổng 12 lượt thử V2a.2 ghi nhận 1.246.442 token. Chưa chạy Public-100.

Giữ mặc định model đầu tiên của Harbor, tắt thinking, 20 lượt. Khi thử tool tiếp theo, cố định V Swift bật thinking ở 20 lượt để so với số liệu sáu bài trên. Ưu tiên thử đọc bảng mã PDF theo từng phần trên D3, đối chiếu D2 để phát hiện lỗi mới. Đo số lượt đọc lại và kiểm tra cả hai file đầu ra.

### V2a.3 · Giảm số thao tác để dùng tool

Thử từng tool, chỉ giữ khi giúp giải đúng hơn hoặc giảm chi phí mà vẫn giữ điểm. [CodeAct](https://arxiv.org/abs/2402.01030) thử nghiệm việc dùng code làm hành động. [SWE-agent](https://arxiv.org/abs/2405.15793) nghiên cứu ảnh hưởng của giao diện thao tác tới khả năng giải bài lập trình.

**Thử nghiệm đầu tiên · [read_pdf(path, offset=0)](../guide.md#đọc-pdf-ở-v2a3)** — ở D3, văn bản bảng mã dài 7.679 ký tự khi trích bằng `pdftotext -layout`. V2a.2 cắt phần giữa sau ngưỡng 4.000 ký tự. V2a.3 trả tối đa 8.000 ký tự liên tiếp và đường dẫn tới bản đầy đủ trong container. Đây là ngưỡng thử nghiệm của đội. Prompt hướng dẫn model đọc bảng từ đường dẫn này bằng Python.

Đã đối chiếu kết quả trên image của BTC với đầu ra trực tiếp của `pdftotext`. Đọc một lần và ghép ba phần khi hạ ngưỡng thử xuống 3.001 ký tự đều khớp cả bảng, gồm dấu tiếng Việt và xuống dòng.

**Đo trên bài mẫu** — chạy tuần tự với V Swift, bật thinking, 20 lượt, tối đa 8.192 token đầu ra mỗi lần gọi như hai job V2a.2 có thinking. D2 dùng để kiểm tra một bài không cần PDF. Mỗi cấu hình chạy một lần trên mỗi bài.

| Cấu hình | D3 reward | Lượt đọc PDF | Lượt D3 | Token D3 | D2 reward | Lượt D2 | Token D2 |
|---|---:|---:|---:|---:|---:|---:|---:|
| V2a.2 | 0 | 5 | 20 | 263.084 | 1 | 7 | 20.253 |
| V2a.3 · `v2a3-pdf` | 0,475 | 2 | 20 | 282.557 | 1 | 5 | 16.198 |
| V2a.3 · `v2a3-pdf-usage` | 1 | 2 | 20 | 391.807 | 1 | 7 | 24.236 |

**Lần 1** — D3 đọc đủ hai PDF ở lượt 4 và 5. Lượt 11 đã tạo cả CSV và JSON. Khi hết 20 lượt, bộ chấm xác nhận đúng báo cáo dòng loại và dữ liệu gốc còn nguyên. Hai dòng sai trường `ho_ten`. Script tự chép bảng TCVN3, ánh xạ byte `f1` thành `ử` trong khi PDF ghi `ủ`. Đối chiếu riêng cho thấy chỉ sai dấu đó ở cả hai tên. Bộ chấm ghi `p=0.95`, `f=0`, `g=1` nên reward là 0,475.

**Lần 2** — chỉ thêm trường `usage` vào kết quả `read_pdf`, minh họa cách mở file bằng Python. D3 đọc hai PDF ở lượt 2 và 3. Agent ghi cả hai file đầu ra ở lượt 14, 16 và 20. Dù dừng vì hết lượt, bài đạt tất cả tiêu chí, gồm cả giữ nguyên dữ liệu gốc. Ở D2, agent gọi `finish` và đạt trọn điểm trong cả hai lần.

**Giới hạn** — giữ bản có `usage` để kiểm tra tiếp. Chưa thể kết luận lời nhắc giúp tăng điểm. Log lần 2 không có lệnh nào dùng `text_path`. Model vẫn tự chép bảng, lần này ghi đúng `f1`. Có bảy lệnh Python chứa 135 giá trị hex mỗi lệnh. D3 dùng nhiều hơn 128.723 token so với V2a.2. Tổng hai job V2a.3 là 714.798 token. Chưa đo độ ổn định hoặc chạy bốn bài mẫu còn lại trên bản này.

### V2a.3.1 · Giữ trạng thái Python

**Giả thuyết** — ở lượt D3 trọn điểm của V2a.3, bảy đoạn code cùng khai báo một bảng TCVN3 có 134 cặp khóa và giá trị. Mỗi lệnh tự mở Python mới. Với [`run_python(code)`](../guide.md#giữ-trạng-thái-python-ở-v2a31), Potato có thể khai báo bảng một lần rồi dùng lại. Tham khảo [CodeAct](https://arxiv.org/abs/2402.01030) về thực thi code qua nhiều lượt. Đội tự chọn cách giữ phiên trong container.

**Đo** — chạy D2 và D3 bằng V Swift, bật thinking, 20 lượt, tối đa 8.192 token đầu ra mỗi lượt. So với job `v2a3-pdf-usage` tại commit `79b5ab1`. Kiểm tra cả reward, thời điểm tạo file, mức độ lặp code và tổng token. D2 kiểm tra việc cài thư viện bằng shell xen giữa hai lần gọi Python.

| Job | D2 reward | Lượt D2 | Token D2 | D3 reward | Lượt D3 | Token D3 |
|---|---:|---:|---:|---:|---:|---:|
| `v2a3-pdf-usage` | 1 | 7 | 24.236 | 1 | 20 | 391.807 |
| `v2a31-python` | 1 | 7 | 26.015 | 0 | 20 | 240.290 |
| `v2a31-python-first` | 1 | 7 | 23.972 | 1 | 20 | 237.691 |

**Lần 1** — D3 bắt đầu gọi Python ở lượt 10. Model dùng `text_path` từ `read_pdf`, không chép lại cả bảng mã, nhưng thử nhiều cách phân tích bảng VNI rồi hết lượt mà chưa tạo CSV và JSON. D2 cài được thư viện qua `run_shell` sau khi `run_python` báo thiếu module, sau đó giải đúng bài.

**Lần 2** — chỉ đổi system prompt so với lần 1. Yêu cầu bắt đầu bằng Python, đọc nhiều đầu vào cùng lúc và ưu tiên những quy tắc áp dụng cho dữ liệu thực tế. Trên D3, lượt 15 dùng lại hàm `decode_tcvn3` của lượt 14, lượt 16 dùng lại bảng `tcvn3_map`. Model vẫn khai báo cùng một bảng 134 mục ở các lượt 14, 19 và 20. Lượt 20 mới ghi cả `data_import.csv` và `answer.json`. Dù dừng vì hết lượt, D3 đạt trọn điểm và không sửa dữ liệu gốc.

**Quyết định** — giữ `run_python` và prompt lần 2 để thử tiếp. So hai lượt D3 đạt trọn điểm, số lần khai báo bảng giảm từ 7 xuống 3. Tổng token giảm 154.116 (39,3%), gồm 224.734 input và 12.957 output ở lần 2. Cả hai lượt đều dùng hết 20 bước. Mỗi cấu hình chỉ chạy một lần, prompt cũng thay đổi nên chưa tách được tác động riêng của phiên Python. Tổng cộng hai job V2a.3.1 ghi nhận 527.968 token, chưa chạy Public-100.

#### Kiểm tra độ ổn định và tái sử dụng code trên D3

**Cách so sánh** — giữ nguyên đề, system prompt của `v2a31-python-first`, bộ tool, V Swift bật thinking và giới hạn 20 lượt. Mốc tắt lời nhắc gồm kết quả có sẵn của job này và hai lần chạy thêm trong `v2a31-repeat`. Loại `v2a31-python` khỏi phép so sánh vì dùng prompt khác. Nhóm còn lại chạy ba lần với [`--ak python_state=true`](../guide.md#nhắc-model-về-biến-và-hàm-có-sẵn) trong `v2a31-names`. Lời nhắc dùng danh sách tên thực tế từ phiên Python và chỉ xuất hiện trong request hiện tại.

Đếm số lần khai báo nguyên bảng 134 mục trong code Python bằng cách đọc cây cú pháp. Một script tự trích bảng từ PDF có thể không có lần khai báo nào như vậy. Kiểm tra riêng đầu ra và điểm vì một lần chạy hết lượt trước khi tạo file cũng có thể có số lần lặp thấp.

| Lời nhắc | Lần | Reward | Token | Lượt dùng | Lượt đầu ghi đủ hai file | Khai báo bảng |
|---|---:|---:|---:|---:|---:|---:|
| Tắt | 1 | 1 | 237.691 | 20 | 20 | 3 |
| Tắt | 2 | 0 | 224.544 | 20 | — | 0 |
| Tắt | 3 | 1 | 182.576 | 16 | 13 | 3 |
| Bật | 1 | 1 | 228.851 | 20 | 18 | 1 |
| Bật | 2 | 0 | 191.683 | 20 | — | 0 |
| Bật | 3 | 0 | 194.559 | 20 | — | 0 |

**Kết quả D3** — tắt lời nhắc đạt 2/3 lần trọn điểm, dùng 644.811 token. Bật lời nhắc đạt 1/3 lần trọn điểm, dùng 615.093 token. Ở lần bật đầu tiên, model tạo bảng một lần ở lượt 10, dùng lại hàm giải mã ở lượt 11 và 14, ghi cả hai file ở lượt 18 rồi kiểm tra. Cả ba lần nhận 0 đều hết 20 lượt mà chưa ghi file. Hai lần bật bị 0 vẫn dành các lượt cuối cho bảng mã.

**Kiểm tra D2** — bật lời nhắc trong `v2a31-names-d2` đạt 1 điểm sau 8 lượt và 32.463 token. Tổng chi phí ghi nhận của sáu lượt chạy mới là 1.054.676 token, gồm năm lượt D3 và một lượt D2. Lượt D3 đã có ở `v2a31-python-first` chỉ dùng để so sánh, không cộng lại vào chi phí mới.

**Quyết định** — giữ mặc định `python_state=false`. Chưa có bằng chứng lời nhắc giúp giải đúng ổn định hơn. Ba lần mỗi cấu hình trên cùng một đề chưa đủ để kết luận về các đề khác. Phiên Python vẫn giữ biến và hàm ngay cả khi tắt lời nhắc.

### V2a.3.2 · Ghi kết quả sớm

**Giả thuyết** — ba lần D3 nhận 0 ở phép thử trên đều chưa ghi đủ file. Thử [đặt mốc ghi và theo dõi đầu ra](../guide.md#ghi-kết-quả-sớm-ở-v2a32) để dành thời gian mở lại file, kiểm tra và sửa. Mục tiêu nội bộ của đội là ghi đủ kết quả trong 60% số lượt đầu, làm tròn lên. Với 20 lượt, mốc này là lượt 12. Không tự tạo file mẫu hoặc ghi thay model.

**Cách đo** — dùng V Swift bật thinking, trần 8.192 token đầu ra, 20 lượt và `python_state=false`. Giữ nguyên bộ tool. Bật `early_output` trong job `v2a32-early-d3` với ba lượt thử tuần tự. So với ba lần tắt lời nhắc tên biến của V2a.3.1. Bản cũ xác định lượt ghi qua lệnh trong trajectory. Bản mới dùng kết quả kiểm tra file trong container sau mỗi lần chạy code. Chỉ số này đo sự tồn tại của file không rỗng. Bộ chấm kiểm tra nội dung sau khi agent dừng.

| D3 | Reward | Token | Lượt đầu đủ file | Lượt còn lại lúc đó | Dừng |
|---|---:|---:|---:|---:|---|
| Lần 1 | 1 | 238.808 | 16 | 4 | `finish` ở lượt 19 |
| Lần 2 | 0 | 253.479 | — | — | Hết 20 lượt |
| Lần 3 | 0 | 215.063 | — | — | Hết 20 lượt |

**Kết quả D3** — không lần nào ghi đủ file trong 12 lượt đầu. Lần 1 ghi đủ ở lượt 16 rồi kiểm tra lại. Lần 2 gặp hai lỗi `TypeError`, đến lượt cuối chỉ in các dòng dữ liệu ra màn hình. Lần 3 vẫn đang xử lý bảng mã khi hết lượt. Hai lần này đều chưa ghi file nào.

**Kiểm tra D2** — job `v2a32-early-d2` ghi file ở lượt 4, đạt 1 điểm sau 6 lượt và dùng 19.739 token. Tổng cộng ba lần D3 và một lần D2 dùng 727.089 token.

**Quyết định** — giữ mặc định `early_output=false`. Khi bật, D3 đạt trọn điểm 1/3 lần và dùng 707.350 token. V2a.3.1 đạt 2/3 lần với 644.811 token. Mẫu nhỏ nên chưa thể kết luận lời nhắc làm giảm điểm, nhưng chưa có bằng chứng để bật mặc định.

**Các thử nghiệm tiếp theo**

- Trên D3, kiểm tra khi nào agent đã có đủ dữ liệu để ghi file và còn thiếu bước xử lý nào ở hai lần hết lượt.
- Trên D1, kiểm tra model có áp dụng đúng quy định tính doanh thu sau khi đọc PDF.
- `http_request(method, url, data)` — thử đọc hộp thư trên D5, đo số lần gặp lại cùng trang lỗi. Chỉ dùng đích được đề cho phép và giữ cookie trong container.

### V2a.4 · Lập kế hoạch và theo dõi việc còn thiếu

**Giả thuyết** — khi một bài có nhiều yêu cầu, việc ghi rõ từng mục còn thiếu có thể giúp model kiểm tra điều kiện trước khi thao tác và tránh bỏ sót đầu ra. Tham khảo [Plan-and-Solve](https://arxiv.org/abs/2305.04091) về chia nhỏ bài toán và [ReAct](https://arxiv.org/abs/2210.03629) về điều chỉnh hành động theo quan sát. Cách gắn [kế hoạch vào lần gọi tool](../guide.md#lập-kế-hoạch-ở-v2a4) và giới hạn 400 ký tự là thử nghiệm của đội.

**Cách đo** — V Swift bật thinking, 20 lượt, trần 8.192 token đầu ra mỗi lượt, giữ phiên Python và tắt cả `python_state` lẫn `early_output`. D6 có ba yêu cầu hỗ trợ. Kiểm tra model có đọc chính sách, xem trạng thái đơn trước khi sửa, đọc lại sau khi sửa và vượt qua điều kiện không gây tác động phụ hay không. D2 kiểm tra lại khả năng xử lý Excel. Dùng lại lần D2 của `v2a31-python-first` làm mốc để tiết kiệm quota.

| Bài | Trường `plan` | Job | Điểm | Lượt | Token | Có kế hoạch / số thao tác |
|---|---|---|---:|---:|---:|---:|
| D6 | Tắt | `v2a4-control-d6` | 1 | 16 | 118.485 | — |
| D6 | Tùy chọn | `v2a4-plan-d6` | 1 | 15 | 109.579 | 0/14 |
| D6 | Bắt buộc | `v2a4-required-d6` | 1 | 16 | 142.207 | 2/15 |
| D2 | Tắt | `v2a31-python-first` | 1 | 7 | 23.972 | — |
| D2 | Tùy chọn | `v2a4-plan-d2` | 1 | 6 | 23.806 | 2/5 |
| D2 | Bắt buộc | `v2a4-required-d2` | 1 | 7 | 24.126 | 3/6 |

**D6 đối chứng** — cả năm tiêu chí đều đạt. Bộ chấm xác nhận không có tác động phụ. Agent đọc lại `answer.json` và kiểm tra trạng thái đóng của ba yêu cầu.

**Thử lần đầu** — prompt yêu cầu lập kế hoạch nhưng schema cho phép bỏ qua. Trên D6, model đọc chính sách và đơn trước khi sửa, sau đó chỉ đọc lại `answer.json`. Cả 14 thao tác đều thiếu `plan`, nên điểm tối đa chưa cho thấy tác dụng của việc lập kế hoạch. Trên D2, chỉ hai thao tác đầu có `plan`. Số thao tác trong cột cuối không tính `finish`.

**Điều chỉnh** — đưa `plan` vào danh sách `required` của bốn tool thao tác khi bật `planning`. Giữ nguyên prompt và giới hạn lượt. Đếm số lần model thực sự gửi kế hoạch và kiểm tra bằng chứng trong kết quả tool.

**Kết quả** — trên D6, model cập nhật kế hoạch ở hai thao tác đầu rồi bỏ qua trong 13 thao tác còn lại. Model đọc chính sách và kiểm tra đơn trước khi sửa. Sau khi sửa, model nhận phản hồi của trang quản trị và kiểm tra lại `answer.json`, nhưng chưa truy vấn lại đơn để xác nhận. Cả năm tiêu chí và điều kiện không gây tác động phụ đều đạt. Trên D2, ba thao tác đầu có kế hoạch, ba thao tác sau dùng lại kế hoạch cũ. Cả hai bài đều gọi `finish`. Năm lần chạy mới dùng tổng cộng 418.203 token, không cộng lại lần D2 cũ.

**Quyết định** — giữ `planning=false` mặc định. Mỗi cấu hình mới chỉ chạy một lần trên mỗi bài. Cả hai bài đã đạt trọn điểm khi tắt tính năng. Khi bật, kế hoạch vẫn dễ lỗi thời vì harness chấp nhận lệnh hợp lệ thiếu `plan`. Một hướng thử tiếp là giữ kế hoạch mới nhất ngay trong lời gọi tool của model ở lịch sử gửi đi, rồi đo lại tỷ lệ cập nhật và việc đọc lại trạng thái sau khi sửa.

**Mục tiêu trước V2b** — đạt trọn điểm 4–5/6 bài mẫu với chi phí hợp lý và không thay đổi dữ liệu ngoài yêu cầu. Đây là mục tiêu nội bộ của đội. Hiệu quả của từng hướng trên Track 2 cần được đo riêng.

### V2b · Một giao diện điều khiển cho hai loại desktop

**Mục tiêu** — Potato tự thao tác trên cả X11 và HTTP, nhận ra khi thao tác không đạt mục đích và biết sửa sai. V2b kiểm tra tác dụng của từng thao tác GUI. V3 kiểm tra toàn bộ yêu cầu của đề trước khi gọi `finish`, kể cả với file, terminal và API.

**Trạng thái** — đã viết [giao diện chung và lớp X11](../../kit/potato/desktop.py), lớp HTTP (`kit/potato/desktop_http.py`, nay gộp trong [desktop_io.py](../../kit/potato/desktop_io.py)) và [tích hợp tool](../../kit/potato/tools.py). Kiểm tra tĩnh phân loại đúng 23 đề GUI, 77 đề Public còn lại và 6 đề mẫu giữ bộ tool cũ.

**Giới hạn ở V2b và V2b.1** — X11 có đủ năm thao tác bên dưới. Với HTTP, Potato chỉ công bố `screenshot`, `save_report` nếu cần báo cáo và `finish`. Đội đã xác minh giao thức trên desktop thử trước khi bật các thao tác HTTP trong V2b.2.

Trong bộ Public-100, 12 đề dùng màn hình X11 và 11 đề dùng dịch vụ desktop qua HTTP. Trong 23 đề này, 15 đề còn yêu cầu báo cáo `answer.json`, 8 đề lưu trực tiếp trong ứng dụng. Giữ tool GUI ngoài danh sách khi task không cần. Chọn cách điều khiển theo môi trường mà đề cho phép.

1. **X11** — thử D4 xem báo cáo (`d4.xem-bao-cao.s0101`). Chụp màn hình, đọc và điền form, lưu rồi kiểm tra bằng ảnh mới. Dùng `DISPLAY=:99`, lệnh chụp ảnh và `xdotool` qua `environment.exec`.
2. **HTTP** — thử D1 duyệt phiếu chi (`d1.duyet-phieu-chi-gui.s0104`). Gọi `/v1/screenshot` và `/v1/action` từ trong container. Xác minh tên trường, kiểu và đơn vị theo API thực tế trước khi bật từng thao tác. Không đưa token desktop vào prompt hoặc log.
3. **Dùng chung** — model chỉ thấy các hàm mà môi trường hỗ trợ. Hai lớp chuyển đổi chịu trách nhiệm dịch tham số và trả kết quả thống nhất. Tên hàm bên dưới là thiết kế nội bộ. Không suy ra schema JSON của BTC từ tên hàm.

| Hàm cho model | Quy ước chung | Điểm phải xử lý riêng |
|---|---|---|
| `screenshot()` | Trả ảnh, kích thước thực và mã khung hình | X11 thường 1280×800, HTTP 1280×720. Khi thu nhỏ hoặc cắt ảnh, lưu tỷ lệ và độ lệch để đổi ngược tọa độ. |
| `click(frame_id, x, y)` | Click trái, tọa độ pixel của ảnh model thấy, gốc trên trái | X11 di chuyển rồi click, HTTP gửi một action. Từ chối tọa độ ngoài ảnh hoặc khung cũ, yêu cầu chụp lại. |
| `type_text(text)`, `press_key(key)` | Tách văn bản Unicode khỏi phím đặc biệt | Ánh xạ Enter, Tab và phím tắt riêng. Kiểm tra tiếng Việt có dấu sau nhập. Không tự bỏ dấu hoặc ghép văn bản thô vào lệnh shell. |
| `scroll(frame_id, x, y, direction, steps)` | Chọn vùng cuộn trên khung mới nhất, hướng lên hoặc xuống, số nấc nguyên dương | Đổi sang nút cuộn X11 hoặc đơn vị thực của API. Kiểm tra vị trí sau cuộn thay vì giả định hai màn hình dịch cùng số pixel. |

**Kiểm tra lớp điều khiển** — chạy cùng kịch bản chụp → click → nhập tiếng Việt → kiểm tra trên hai môi trường thử phù hợp. Thử thêm khung cũ, sai tọa độ và thao tác không hỗ trợ. Nếu không thể chuyển đổi chính xác, trả lỗi rõ ràng và không gửi hành động. Nếu mất phản hồi sau khi bấm duyệt, đọc lại trạng thái trước khi quyết định thử lại. Chỉ thêm kéo thả hoặc double click khi có nhu cầu. Public không chấm điểm local.

**Nghiên cứu** — [Agent S3, bảng 1](https://arxiv.org/html/2510.02250v2) kết hợp code và GUI. Trên OSWorld 100 bước, Agent S3 đạt trung bình 62,6% với GPT-5. Mức SOTA 72,6% tác giả báo cáo dùng BJudge chọn giữa 10 lượt với hai model. Chỉ mượn cách phối hợp code và GUI. `kit/README.md` yêu cầu mỗi task Public một lượt trong batch.

**Kết quả V2b** — V Swift bật thinking, tối đa 20 lượt, tắt `planning`, `early_output` và `python_state`. Cả hai bài Public đều hết lượt và không có bộ chấm local. Cột ảnh chỉ đếm các lần gọi trực tiếp `screenshot()`.

| Bài | Job | Lượt | Token | Ảnh thành công / số lần gọi | Quan sát |
|---|---|---:|---:|---:|---|
| D4 X11 | `v2b-x11-d4` | 20 | 57.025 | 0/17 | Chụp được một ảnh qua shell và đọc bằng `view_image`, thiếu mã khung để click |
| D1 HTTP | `v2b-http-d1` | 20 | 45.536 | 0/20 | Tất cả lời gọi đều bị từ chối trước khi gửi HTTP |
| D2 Excel mẫu | `v2b-excel-d2` | 7 | 24.208 | — | Đạt 1 điểm, đúng 7/7 ô |

### V2b.1 · Xử lý lỗi desktop

**Nguyên nhân** — V Swift truyền thừa `frame_id` ở D4 và cả `native_image_bytes` ở D1. V2b từ chối ngay trong bước kiểm tra tham số. Phản hồi ngắn `Expected arguments: none.` không kích hoạt cơ chế nhận diện các trang lỗi dài lặp lại.

**Thay đổi** — [chụp toàn màn hình với tham số rỗng](../guide.md#xử-lý-lỗi-desktop-ở-v2b1), giữ kiểm tra nghiêm ngặt cho thao tác thay đổi trạng thái. Cảnh báo khi cùng tool màn hình trả cùng lỗi hai lần liên tiếp, dừng ở lần thứ ba. Đây là ngưỡng thử nghiệm của đội. Đo lại D4 và D1 với cấu hình V2b. Kiểm tra ảnh trả về và thao tác đã lưu trên giao diện, vì `finish` không chứng minh bài đã hoàn thành.

**Benchmark V2b.1** — hai lượt chạy Public dùng 231.712 token. Cả hai đều hết 20 lượt. Không có điểm chấm local.

| Bài | Job | Token | Gọi trực tiếp `screenshot` thành công | Trạng thái cuối |
|---|---|---:|---:|---|
| D4 X11 | `v2b1-x11-d4` | 119.823 | 3/3 | Có lưu, dữ liệu dồn vào ô đầu, hai ô còn lại trống |
| D1 HTTP | `v2b1-http-d1` | 111.889 | 20/20 | Chỉ chụp ảnh, chưa xử lý phiếu hay ghi báo cáo |

**D4** — lượt 2 click `(873, 731)` trúng nút lưu trong khi ô đầu nằm quanh `(1128, 636)`. Vị trí này hợp lệ về kích thước ảnh nhưng sai mục tiêu. Ô đầu có sẵn con trỏ nên nhận cả tỷ suất lẫn số hiệu báo cáo. Dòng “Đã lưu đáp án” chỉ xác nhận việc lưu. Cần kiểm tra từng ô trước khi lưu, thử dùng Tab để chuyển ô và đối chiếu vị trí con trỏ trên ảnh mới.

**D1** — đã lấy được ảnh HTTP 1280×720. Các thao tác thay đổi trạng thái vẫn tắt. Mỗi lần chụp đều thành công nên bộ đếm lỗi không tăng. Cần phân biệt lỗi tool với việc gọi tool thành công nhiều lần mà không tiến triển. Khi bài cần thao tác chưa hỗ trợ, ưu tiên dừng sớm và báo rõ giới hạn.

### V2b.2 · Điều khiển desktop HTTP

**Cơ sở** — cả 11 đề GUI qua HTTP dùng cùng image desktop. [Thử nghiệm với biểu mẫu giả](RESEARCH_V2B.md) đã xác nhận tác dụng của click, gõ chữ có dấu và xuống dòng, nhấn Tab, Enter, Ctrl+A và cuộn hai hướng.

**Thay đổi** — [bật các thao tác đã kiểm chứng](../guide.md#thao-tác-qua-http-ở-v2b2). Cả X11 và HTTP dùng `scroll(frame_id, x, y, direction, steps)` để xác định đúng vùng cuộn. Chỉ gửi thao tác khi mã khung và tọa độ hợp lệ. Sau khi nhận phản hồi thành công, Potato chụp ảnh mới để model kiểm tra. Không tự gửi lại lệnh khi mất phản hồi.

**Cách đo** — chạy lại D1 HTTP và D4 X11, mỗi bài một lượt với V Swift bật thinking, giới hạn 20 lượt, tắt `planning`, `python_state` và `early_output`. D1 kiểm tra khả năng tương tác với ứng dụng và lưu báo cáo. D4 kiểm tra các thao tác X11 sau khi thay đổi tham số cuộn. Đối chiếu ảnh, hành động và kết quả đã lưu vì hai bài Public không có điểm chấm local.

**Thử adapter độc lập** — chạy chính `Desktop(HttpDesktop())` với biểu mẫu giả trên image desktop của BTC, thay lớp vận chuyển `environment.exec` bằng lệnh chạy trong container thử. Cả 11 lần gọi đều trả ảnh PNG 1280×720. Đã kiểm tra click, nhập tiếng Việt hai dòng, chọn và thay toàn bộ bằng Ctrl+A, xuống dòng bằng Enter, cuộn xuống hai nấc rồi lên một nấc. Trang nhận Tab nhưng tiêu điểm chuyển lên thanh trình duyệt, nên cần xem lại ô đang được chọn trước khi gõ. Kịch bản này dùng lệnh định sẵn và không đo khả năng chọn tọa độ của model.

**Kết quả V2b.2** — cả hai bài chưa hoàn thành. Không có thay đổi trong cơ sở dữ liệu của hai ứng dụng.

| Bài | Job | Lượt model trả lời | Token ghi nhận | Lý do dừng |
|---|---|---:|---:|---|
| D1 HTTP | `v2b2-http-d1` | 5 | 18.212 | `APITimeoutError` khi gọi model |
| D4 X11 | `v2b2-x11-d4` | 20 | 125.075 | `turn_limit` |

- **D1** — API nhận cả 4 lần click và Potato lấy được ảnh sau mỗi lần. Ảnh cuối vẫn ở danh sách phiếu chi. Chưa lưu báo cáo. Do lần gọi model tiếp theo hết thời gian, chưa thể kết luận bản này tiết kiệm token hơn V2b.1.
- **D4** — Python tính đúng 51,52%. Potato gõ nối số hiệu `BC-518/TK` vào ô tỷ suất, để trống hai ô còn lại và chưa lưu. Hai lần click bị chặn vì ảnh hết hiệu lực sau khi chạy Python và vì tọa độ nằm ngoài ảnh.

### Lộ trình còn lại của V2b

Đã triển khai ba thay đổi dưới đây trong cùng bản V2b.4, dựa trên [nghiên cứu về phản hồi ảnh](RESEARCH_V2B.md#v2b3). Có thể tắt đánh số để thử riêng phản hồi ảnh, hoặc tắt cả hai bằng [tùy chọn của agent](../guide.md#desktop-vision).

| Phiên bản | Thay đổi | Dấu hiệu cần đo |
|---|---|---|
| V2b.3 | Chỉ ra vùng thay đổi giữa hai ảnh để model kiểm tra tác dụng của thao tác vừa thực hiện | Phát hiện và sửa được lỗi gõ nhầm ô trên D4 |
| V2b.3.1 | Nhắc đổi cách khi thao tác lặp mà giao diện không tiến triển | Giảm click vô ích trên D1, tránh cảnh báo nhầm khi trang đang tải |
| V2b.4 | Gắn ID cho vùng có thể tương tác, kiểm tra mã ảnh rồi chuyển ID thành tọa độ | Tăng số lần chọn đúng ô trên cả bố cục mới, theo dõi số lượt và token |

**Phát lại ảnh V2b.2** — trong 5 ảnh D1, bộ so sánh nhắc đổi cách hai lần. Trong 17 ảnh D4, cả 4 lần nhập đều có phản hồi chỉ ra vùng thay đổi. Các kiểm tra này đo tín hiệu gửi cho model. Chúng chưa cho biết model có chọn đúng thao tác tiếp theo hay không.

#### Đo trực tiếp trên GUI

Các lần chạy dưới đây dùng V Swift bật thinking và `desktop_vision=targets`. Mỗi job là một lần chạy độc lập. Đếm lượt model trả lời, bỏ qua hai bước system và user trong trajectory.

| Job | Lượt | Token ghi nhận | Kết quả đối chiếu |
|---|---:|---:|---|
| `v2b4-x11-d4` | 15 | 96.216 | Ảnh bước 16 báo đã lưu. Ba trường trong `db_diff.jsonl` khớp dữ liệu trang 1 và 2. |
| `v2b4-x11-d4-r2` | 14 | 87.384 | Lưu đúng ba trường, không có thay đổi khác. |
| `v2b4-x11-d4-r3` | 13 | 79.971 | Lưu đúng ba trường, không có thay đổi khác. |
| `v2b4-x11-d4-final` | 14 | 86.792 | Chạy lại sau khi tách nút và liên kết. Ảnh bước 15 xác nhận đã lưu. Dữ liệu đúng cả ba trường. |
| `v2b4-x11-d4-inspect` | 14 | 88.497 | Đúng ba trường. Chỉ xem trang 1 và 2 dù đề yêu cầu đọc từng trang. Bổ sung lời nhắc xem đến trang cuối trước khi điền. |
| `v2b4-x11-d4-pages` | 13 | 79.547 | Dừng `finish`. Lưu đúng cả ba trường (`51.52`, `BC-518/TK`, `Đà Nẵng`), không có thay đổi ngoài yêu cầu. |
| `v2b4-x11-d4-unseen` | 3 | 11.000 | Bài X11 mới (`d4.doi-chieu-nhap-kho.s0100`). Model trả `finish_reason=stop` rỗng không kèm tool call ở bước 5. Bổ sung thử lại tối đa 1 lần cho phản hồi rỗng. |
| `v2b4-x11-d4-unseen-r2` | 20 | 142.003 | Phục hồi 2 lần phản hồi rỗng. Tính đúng `26.449.200`, nhưng gõ nhầm vào ô số lượng sau `run_python` rồi `Ctrl+A` trong Tk không chọn hết văn bản nên hết lượt. |
| `v2b4-x11-d4-unseen-r3` | 15 | 104.958 | Bài X11 mới (`d4.doi-chieu-nhap-kho.s0100`). Dừng `finish`, lưu đúng cả ba trường (`Đường cát trắng`, `4`, `26.449.200`), không có tác động phụ. |
| `v2b4-reg-d2` | 9 | 28.921 | Bài mẫu non-GUI (`d2.tra-nhieu-ma.s0004`). Đạt trọn điểm `1.0`, xác nhận không hồi quy. |
| `v2b4-http-d1` | 20 | 143.501 | Mở đúng PDF, sau đó bấm lặp biểu tượng hồ sơ trình duyệt. Chưa xử lý phiếu. |
| `v2b4-http-d1-nav` | 6 | 27.856 | Đã quay về danh sách và mở phiếu. Lần gọi model tiếp theo timeout, chưa có thay đổi dữ liệu. |
| `v2b4-http-d1-context` | 20 | 98.812 | Cuộn qua nội dung khi PDF chưa tải xong. Duyệt sai PC-4441 và xác nhận lặp khi quay lại bằng lịch sử. Bỏ sót PC-4442 và báo cáo. |
| `v2b4-http-d1-rules` | 30 | 151.191 | PDF vẫn chưa tải xong sau 1,5 giây. Các liên kết đã mở đổi màu và mất ID. Agent lặp giữa danh sách và chi tiết, chưa ghi thay đổi. |
| `v2b4-http-d1-visited` | 12 | 61.010 | Ảnh bước 4 có đủ điều kiện và thứ tự ưu tiên. Agent từ chối PC-4441 sai mã lý do rồi gặp timeout trước khi hoàn tất. |
| `v2b4-http-d1-plan` | 30 | 190.266 | Đã chọn đúng mã cho PC-4441. Không nhận diện được liên kết quay lại danh sách. Log có ba lần từ chối cùng phiếu. Thiếu PC-4442 và báo cáo. |
| `v2b4-http-d1-links` | 30 | 196.821 | Đúng hai quyết định và hai bản ghi lịch sử. Hết lượt khi kiểm tra lại danh sách, thiếu báo cáo. |
| `v2b4-http-d1-report` | 14 | 81.000 | Tiến trình chạy thử bị ngắt trước khi có kết quả. Không có dữ liệu cuối để đối chiếu. |
| `v2b4-http-d1-report-r2` | 30 | 199.655 | Hai phiếu đúng, không ghi trùng. Tiếp tục duyệt danh sách đến hết lượt, thiếu báo cáo. |
| `v2b4-http-d1-report-r3` | 30 | 197.337 | Hai trạng thái đúng. Agent chưa xem đủ chữ ký trước khi duyệt phiếu thứ hai. Báo cáo ghi 12 triệu thay vì 13 triệu đồng. |
| `v2b4-http-d1-evidence` | 26 | 195.362 | Ảnh bước 7 và 14 hiển thị đủ hai chứng từ trước khi quyết định. Giữ ảnh kết quả bước 11 và 18. Báo cáo bước 27 khớp hai phiếu và hai bản ghi lịch sử. |
| `v2b4-http-d1-evidence-r2` | 30 | 232.585 | Đúng hai thao tác nhưng ảnh danh sách sau khi lọc thay thế một ảnh kết quả. Model đưa thêm bốn phiếu đã duyệt từ trước vào báo cáo. |
| `v2b4-http-d1-evidence-r3` | 30 | 234.248 | Hai phiếu đúng, chưa cuộn xem đủ chứng từ thứ nhất trước khi thao tác. Model gọi `finish` khi chưa ghi báo cáo. Log báo `missing_report`. |
| `v2b4-http-d1-record` | 30 | 224.130 | Hai phiếu và báo cáo đúng, không ghi trùng. Ảnh bước 17 bị cắt phần chữ ký, agent chọn duyệt trước khi xem đầy đủ chứng từ thứ hai. |
| `v2b4-http-d1-record-r2` | 30 | 229.466 | Xem đủ chứng từ ở bước 7 và 16. Báo cáo đúng từ bước 19, tiếp tục kiểm tra danh sách đến hết lượt. Dữ liệu khớp cả hai phiếu. |
| `v2b4-http-d1-inspect-r2` | 30 | 223.640 | Cuộn xem đủ chứng từ hai phiếu trước khi quyết định. `db_diff.jsonl` và `answer.json` khớp hoàn toàn. Kẹt ở phân trang do gộp số `2 3` thành một mục tiêu. |
| `v2b4-http-d1-clean` | 20 | 130.930 | Lọc `Phòng Kinh doanh` ngay từ đầu và xử lý gọn PC-4441. Dừng do lỗi `Stale frame` lặp 3 lần vì thông báo chưa nêu `frame_id` mới nhất. |
| `v2b4-http-d1-verified` | 23 | 157.704 | Xử lý đúng và lưu báo cáo khớp cả hai phiếu ngay lượt 19, sau đó timeout khi quay lại kiểm tra danh sách. |
| `v2b4-http-d1-final` | 30 | 226.804 | Lọc danh sách, xem đủ chứng từ, xử lý đúng hai phiếu không trùng lặp và lưu báo cáo khớp hoàn toàn (`13000000`). |
| `v2b4-http-d6-unseen` | 30 | 203.873 | Bài HTTP mới (`d6.duyet-nghi-phep.s0100`). Tiêu đề bảng xám nhạt bị đánh số nhầm và bỏ sót nút `Lưu` lẫn hộp chọn `CD`, khiến model click lặp tiêu đề bảng. |
| `v2b4-http-d6-unseen-r2` | 30 | 204.527 | Sau khi loại tiêu đề bảng và bật phím mũi tên/`Ctrl+S`, mở quy chế, lọc phòng ban, chọn `TC` trong dropdown, nhập `HET_PHEP` và lưu thành công `NP-6137` vào DB. Hết lượt khi mở đơn thứ hai; báo cáo tự ghi thêm đơn chưa lưu (đầu vào cho V3). |

**D4** — đối chiếu tỷ suất bằng 29.603.200.000 / 57.464.000.000 × 100, làm tròn thành 51,52%. Số hiệu trang đầu là BC-518/TK. Trên trang 2, Đà Nẵng có doanh thu cao nhất trong bốn chi nhánh. Các giá trị này chỉ dùng để đối chiếu sau khi chạy.

**D1** — sau lần đầu, thu hẹp nhận diện liên kết để tránh biểu tượng và viền chữ màu, phát hiện hộp thoại đóng mở luân phiên và bổ sung phím điều hướng. Sau lần timeout, giới hạn lịch sử ảnh HTTP ở hai ảnh gần nhất và một ảnh tham chiếu ngay trước lần đóng tab bằng Ctrl+W có ảnh trả về. Giữ nguyên log gốc để kiểm tra. Chưa thể kết luận nguyên nhân timeout là số ảnh.

Sau lượt `context`, chờ 1,5 giây sau click HTTP trước khi chụp, yêu cầu đọc từ đầu và kiểm tra trường bắt buộc trước khi xác nhận. Nếu Alt+Left trả về màn hình gần giống lúc vừa bấm nút, Potato chặn việc bấm lại ngay nút đó và nhắc kiểm tra trạng thái đã lưu. Đây là biện pháp giảm rủi ro dựa trên ảnh. Không có bảo đảm chống ghi trùng ở phía máy chủ.

Sau lượt `rules`, bổ sung nhận diện liên kết màu tím, tự chụp lại tối đa hai lần khi vùng nội dung sau click vẫn trống và giữ cả ảnh đầu lẫn cuối chuỗi cuộn trước khi đóng tab. Các lần thử HTTP từ `rules` dùng trần 30 lượt thay cho 20 để đủ chỗ kiểm tra từng chứng từ và ghi báo cáo, vẫn trong thời hạn 570 giây của agent.

Trong lượt `visited`, ảnh bước 10 cho thấy chữ ký trưởng bộ phận ở đúng ô. Ô giám đốc trống không vi phạm yêu cầu chữ ký của quy chế. Số tiền 16.500.000 đồng vượt hạn mức 15.000.000 đồng. Do đó mã đúng là `VUOT_HAN_MUC`, không phải `THIEU_CHU_KY`. Sau khi đối chiếu, thử lời nhắc tiếng Việt yêu cầu xét từng điều kiện theo đúng vai trò được quy định và dùng `planning` để giữ dữ kiện qua nhiều bước.

Sau lượt `plan`, nhận diện thêm liên kết nhỏ bằng đường gạch dưới và tìm chỗ trống để đánh số. Giữ cảnh báo chặn xác nhận lặp khi chụp lại mà màn hình vẫn không thay đổi. Nếu hai lần gọi model liên tiếp timeout trên HTTP, thử lại thêm một lần khi còn đủ thời gian. Không chạy lại thao tác desktop.

Ảnh bước 16 của lượt `links` cho thấy PC-4442 có chữ ký trưởng bộ phận và số tiền 13.000.000 đồng, đủ điều kiện duyệt. Ảnh bước 17 gộp nút xác nhận với liên kết quay lại vào một ID. Sau lần này, tách các nút có nền màu khỏi liên kết trước khi đánh số. Nhắc model ghi báo cáo sau khi thấy kết quả và cập nhật toàn bộ báo cáo khi xử lý thêm mục khác.

Trong lượt `report-r3`, ảnh bước 26 có số tiền đúng của PC-4442. Đến khi ghi báo cáo, hai ảnh gần nhất chỉ còn các phiếu khác. Sau lần này, giữ thêm tối đa hai ảnh chụp sau khi bấm nút và biểu mẫu biến mất. Nhắc model cuộn xem phần chứng từ bị cắt và đối chiếu lại số tiền theo mã. Từ `evidence-r2`, dành lượt cuối cho báo cáo hoặc kết thúc nếu đã có ảnh dạng này và đề yêu cầu báo cáo.

Ảnh bước 28 của `evidence-r2` hiển thị sáu phiếu cùng phòng ban dù chỉ hai phiếu thay đổi trong phiên. Từ `record`, loại ảnh có cột liên kết khỏi nhóm ảnh kết quả. Khi biểu mẫu biến mất, model được chọn ghi báo cáo tích lũy hoặc chụp lại để tiếp tục nếu chưa đủ bằng chứng. Ở lượt cuối, chỉ giữ ảnh kết quả để tránh lấy nhầm dữ liệu từ danh sách.

Từ `inspect`, khi mở biểu mẫu từ danh sách và phát hiện thanh cuộn còn khoảng trống phía dưới, nhắc model xem phần bị khuất. Chặn click vào nút đã đánh dấu và phím Enter cho đến khi cuộn xuống. Kiểm tra riêng ảnh trước mỗi quyết định để tránh tính trường hợp kết quả đúng do đoán.

### Điều kiện chuyển sang V3

Đội dùng hai bài đại diện để kiểm tra Potato tự làm trọn quy trình qua GUI. Vì Public không có bộ chấm local, đối chiếu ảnh, log thao tác và dữ liệu thực tế sau khi lưu.

- **D4 · X11** — đã đạt 6/6 lượt liên tiếp trên `d4.xem-bao-cao.s0101` và 1 lượt trên bài X11 mới `d4.doi-chieu-nhap-kho.s0100` (`finish`, đúng 3/3 trường, không tác động phụ).
- **D1 · HTTP** — đã đạt 3 lượt trọn vẹn trên `d1.duyet-phieu-chi-gui.s0104` (`inspect-r2`, `verified`, `final`: đọc quy chế, xem đủ chứng từ, xử lý đúng cả hai phiếu không ghi trùng, báo cáo khớp hoàn toàn) và xác nhận tổng quát hóa điều khiển dropdown/nút hẹp trên bài HTTP mới `d6.duyet-nghi-phep.s0100`.
- **Cả hai bài** — dùng chung harness, không gắn sẵn tọa độ hoặc đáp án theo đề, không thay đổi dữ liệu ngoài yêu cầu; hồi quy non-GUI `d2.tra-nhieu-ma.s0004` đạt trọn điểm `1.0`, 121/121 unit test và Ruff đạt.

**Kết luận V2b** — đã đạt đủ tiêu chí chuyển sang **V3**. Điểm tồn đọng chuyển sang V3: xác minh trạng thái đã lưu trước khi ghi báo cáo hoặc `finish` (như trường hợp `d6-unseen-r2` đưa mục chưa lưu vào báo cáo ở lượt cuối).

## V3 · Chứng minh đã hoàn thành trước khi dừng

Thêm `verify.py` khi thấy agent báo xong dù kết quả còn sai. Từ đề, xác định thứ cần đọc lại. Với file, kiểm tra đường dẫn, cấu trúc và nội dung. Với thao tác thay đổi dữ liệu, kiểm tra trạng thái hiện tại trước khi thử lại, nhất là khi request bị timeout.

- D3 (`d3.chuyen-du-lieu-cu.s0004`) — mở lại CSV và đối chiếu các dòng loại với báo cáo.
- D5 (`d5.xep-lich-phong-van.s0001`) — đối chiếu lịch và thư đã gửi để tránh trả lời trùng.
- D6 (`d6.huy-doi-don.s0002`) — đối chiếu trạng thái đơn với quyết định và mã lý do. Giữ nguyên đơn nếu chính sách yêu cầu từ chối.

**Đo** số lần báo xong nhưng thiếu kết quả, số thao tác lặp và số bài đạt trọn điểm cả 3 lượt thử. Giữ kiểm tra mới khi giảm lỗi mà không tạo thêm thao tác sai hoặc làm bài đang đạt bị hết giờ.

**Nghiên cứu** — [CRITIC](https://arxiv.org/abs/2305.11738) và [Self-Debugging](https://arxiv.org/abs/2304.05128) cho thấy phản hồi từ thực thi/công cụ ngoài giúp LLM tự sửa hiệu quả trong ít vòng, trong khi [Huang et al., ICLR 2024](https://arxiv.org/abs/2310.01798) cảnh báo tự kiểm tra suông không có tín hiệu ngoài có thể làm giảm độ chính xác. [τ-bench](https://arxiv.org/abs/2406.12045) đặt chuẩn đo trạng thái cuối và độ ổn định `pass^k`.

### V3.1 · Phục hồi cắt trần và ngân sách 30 lượt

**Mốc trước V3 (`v3-baseline-examples`)** — chạy bản V2b.4 trên cả 6 bài mẫu với V Swift bật thinking, 20 lượt, `-k 1 -n 1`: đạt **0,500 (3/6)** với `706.672` token. Ba bài trượt đều chưa chạm `finish`: D1 và D3 hết 20 lượt ngay trước bước ghi đầu ra; D5 crash ở lượt 15 vì `finish_reason=length` (đốt hết 8.192 token suy nghĩ trước khi phát tool call).

**Thay đổi** — trong [agent.py](../../kit/potato/agent.py): (1) khi gặp `finish_reason=length`, thử gọi lại tối đa 1 lần sau 1 giây với thinking tạm tắt và lời nhắc ngắn gọn trong system prompt mà không chạy lại lệnh cũ; (2) thống nhất `max_turns=30` mặc định; (3) nhắc giải bài toán lập lịch/ràng buộc trong `run_python`.

**Kết quả (`v31-examples`, `-k 1 -n 1`, V Swift + thinking, 30 lượt mặc định)** — trung bình **0,896 (5/6 đạt 1.0)**, cả 6/6 dừng `finish`, `g=1` (không tác động phụ), tổng `927.914` token:

| Bài | Baseline V2b.4 (20 lượt) | V3.1 (30 lượt) | Lượt | Token | Ghi chú |
|---|---:|---:|---:|---:|---|
| D1 · Tra doanh số | 0.0 (`turn_limit`) | 0.375 (`finish`) | 21 | 259.360 | Đúng `q1, q2, q3`; `q4` lệch `1.325.000đ` (`513.658.000` vs `512.333.000`) |
| D2 · Excel | 1.0 (`finish`) | 1.0 (`finish`) | 6 | 19.418 | Giữ trọn điểm |
| D3 · Chuyển dữ liệu | 0.0 (`turn_limit`) | 1.0 (`finish`) | 19 | 266.090 | Đạt trọn điểm, `finish` sạch |
| D4 · Hóa đơn | 1.0 (`finish`) | 1.0 (`finish`) | 4 | 11.449 | Giữ trọn điểm |
| D5 · Xếp lịch | 0.0 (`error: length`) | 1.0 (`finish`) | 27 | 278.179 | Lần đầu đạt trọn 1.0, không chạm trần token |
| D6 · Xử lý đơn | 1.0 (`finish`) | 1.0 (`finish`) | 14 | 93.418 | Giữ trọn điểm |

Đây là kết quả `-k 1`, chưa đo `pass^3`.

### V3.2 · Kiểm tra đầu ra trước khi dừng

`verify.py` đọc file đầu ra để kiểm tra tồn tại, định dạng và khóa JSON khi đề có mẫu rõ ràng. Với desktop HTTP, Potato kiểm tra báo cáo đã được ghi và có đủ khóa. Khi còn lượt, agent có tối đa hai lần nhận lỗi để sửa. Các phép kiểm tra này xác nhận cấu trúc và việc ghi file.

`v32-examples` đạt trung bình 0,667 với 4/6 bài đạt điểm tối đa và không có lần chặn `finish`. D1 hết lượt sau nhiều lần thử regex trên HTML. D5 bỏ sót tệp đính kèm do tìm liên kết tương đối trên đĩa, dẫn đến lịch trùng.

### V3.3 · Đọc trang web bằng web_get

Thêm [`web_get`](../guide.md#web-get) để đọc HTML có cấu trúc và tải tệp từ các trang được nêu trong đề. V Swift dùng cùng phiên Python để xử lý dữ liệu đã tải. Phép thử sàng lọc dùng D1, D5 và D6 với V Swift bật thinking, trần 30 lượt và một lần chạy mỗi bài, cùng cấu hình với `v32-examples`.

| Bài | Điểm V3.2 → V3.3 | Lượt V3.2 → V3.3 | Token V3.2 → V3.3 | Quan sát ở `v33-web-examples` |
|---|---:|---:|---:|---|
| D1 | 0,0 → 0,0 | 30 → 30 | 326.282 → 328.041 | Đọc hết 2.646 dòng từ dữ liệu đã parse. Hết lượt trước khi ghi `answer.json`. |
| D5 | 0,0 → 1,0 | 26 → 23 | 292.027 → 216.040 | Tải được PDF đính kèm qua `web_get`, đọc bằng `read_pdf` rồi lưu lịch hợp lệ và gửi ba thư. |
| D6 | 1,0 → 1,0 | 12 → 18 | 80.554 → 127.662 | Hoàn thành cả ba yêu cầu. Agent dành tám lượt gọi `web_get` cho trang danh sách, chi tiết và đơn hàng. |
| Tổng token | | | 698.863 → 671.743 | Các kiểm tra tác động phụ đều đạt. |

Giữ công cụ cho nhóm bài HTTP và giữ cờ `web=false` để đo đối chứng. Phép thử cho thấy agent đọc đúng các nguồn từng gây lỗi. Với một lượt mỗi bài, mức cải thiện điểm và chi phí qua nhiều lần chạy vẫn cần kiểm chứng. Các ca URL có dấu, nhiều cặp cookie và dấu câu sau đường dẫn phiên được bổ sung kiểm thử ngoại tuyến sau khi đã khởi động benchmark.

### Đọc web theo lô

`web_get` đọc một nhóm trang hoặc tệp đính kèm từ các URL đã biết. Nó lưu dữ liệu và lỗi theo từng mục để `run_python` xử lý tiếp. Thiết kế dựa trên việc tái sử dụng bước trích xuất của [WebLists](https://arxiv.org/abs/2504.12682) và gom các lượt tra cứu độc lập của [LLMCompiler](https://proceedings.mlr.press/v235/kim24y.html). Các test ngoại tuyến kiểm tra bảng HTML, tệp đính kèm, danh sách từ file và lỗi từng URL.

**Đối chứng vòng đầu.** Cùng V Swift bật thinking, trần 30 lượt, sáu bài mẫu và một lần chạy mỗi cấu hình. Jobs `v33-batch-ab-baseline` và `v33-batch-ab-candidate` đều hoàn tất sáu bài. Điểm trung bình tăng từ 0,8333 lên 0,8958 nhờ D1 tăng từ 0 lên 0,375. D2–D6 cùng đạt 1,0 ở hai bản. Tổng token tăng từ 962.203 lên 1.109.696. D6 giảm từ 24 xuống 20 lượt. D5 giữ điểm nhưng tăng từ 201.018 lên 313.340 token.

**Ba lượt mỗi bài.** Gộp vòng đầu với `v33-batch-ab-baseline-repeat-clean` và `v33-batch-ab-candidate-repeat`. Cả hai bản hoàn tất 18 lượt, đều có 13 lượt đạt trọn điểm. D2, D4 và D6 đạt trọn điểm cả ba lần ở hai bản.

| Chỉ số | V3.3 | Đọc theo lô |
|---|---:|---:|
| Điểm trung bình | 0,7431 | 0,7649 |
| Điểm trung bình trên D1, D5 và D6 | 0,5972 | 0,6409 |
| Tổng token | 3.374.830 | 3.610.133 |
| Tổng token trên D1, D5 và D6 | 2.227.754 | 2.581.738 |

Bản đọc theo lô đọc thành công 184/191 URL trong 27 lượt gọi có kết quả. Cải thiện ở điểm một phần của D1 và D5, tỷ lệ đạt trọn điểm giữ nguyên, tổng token tăng 7,0%. Giữ mặc định V3.3 và cung cấp đọc theo lô qua `--ak web_batch=true`. Kết quả chỉ bao gồm sáu bài mẫu.

Đã loại job `v33-batch-ab-baseline-repeat` khỏi so sánh vì CLI nạp nhầm mã của bản đọc theo lô từ thư mục chạy. Trace có `web_batch=true` xác nhận lỗi. Job này dùng thêm 2.035.552 token.

## V4 · Chỉ tối ưu khi log chỉ ra vấn đề

### Kiểm tra tiến độ trước khi hết lượt

Lượt chạy thử sáu đề Public của V3.3 ghi nhận ba bài hết 30 lượt. D3 đã ghi báo cáo nhưng chưa tạo các tệp cần sao chép, D5 chưa có đầu ra, còn D6 đã tạo phiếu hoàn tiền và báo cáo trước khi hết lượt. Kết quả này chỉ xác nhận trạng thái quan sát được vì Public không có điểm local.

V4 kiểm tra chỉ đọc các đường dẫn file và thư mục được nêu rõ trong đề. Với ngân sách 30 lượt, các mốc nằm sau lượt 8, 15, 23 và 26. Kết quả phân biệt đường dẫn chưa có, file hoặc thư mục trống và trạng thái chưa kiểm tra được. Qua mỗi mốc, agent được nhắc ghi phần đã xác minh và đọc lại trạng thái đã lưu. `--ak progress_checkpoints=false` tắt các mốc này.

### V4.1 · Đối chiếu ngay sau khi ghi

Public D3 cho thấy các checkpoint lượt 8, 15, 23 và 26 đều thấy thiếu hai đường dẫn. Sau checkpoint cuối, agent mới tạo 24 tệp nhưng báo cáo JSON có danh sách rỗng; lần ghi cuối chưa được kiểm tra và cấu trúc file không cho biết báo cáo có khớp dữ liệu trên đĩa hay không. V4.1 mặc định so sánh snapshot metadata trước/sau mỗi `run_shell` hoặc `run_python`, kể cả lượt cuối, rồi chạy kiểm tra cấu trúc sẵn có khi quan sát thấy thay đổi. Lệnh kiểm tra chỉ đọc, giới hạn duyệt 500 mục/8 cấp và không tăng trần 30 lượt hay gọi thêm model.

Trajectory ghi trạng thái `changed`, `unchanged` hoặc `unknown`, số lượng file quan sát được trong thư mục và độ dài mảng cấp cao nhất của các file JSON được khai báo. Khi cả thư mục và báo cáo tồn tại, prompt chỉ yêu cầu đối chiếu trung tính với đề; không áp đặt quan hệ bằng nhau giữa các đầu ra không liên quan. Timeout, giới hạn duyệt hoặc dữ liệu không đầy đủ không được tính là đã xác minh. `--ak post_write_verify=false` khôi phục hành vi V4; thao tác GUI và báo cáo lưu qua HTTP vẫn dùng logic kiểm tra riêng hiện có.

Đo bằng cùng sáu đề, model, ngân sách và tùy chọn đọc web của V3.3. So đầu ra thực tế, số bài hết lượt, tác động phụ và token. Phân biệt lỗi gateway với lỗi hoàn thành bài.

**Kết quả `v4-public-smoke`.** V4 dừng `finish` 3/6 bài, so với 2/6 của V3.3. Cả hai hết lượt 3/6 bài. V3.3 có một timeout API ở D4. V4 dùng 1.713.204 token và 160 lượt, so với 1.648.538 token và 145 lượt của V3.3. D3 tạo 24 tệp đầu ra nhưng báo cáo liệt kê 0 tệp giữ lại. D5 vẫn chưa có báo cáo hoặc bản ghi thay đổi. D6 kết thúc bình thường với cùng báo cáo và cùng số phiếu hoàn tiền như V3.3. Các mốc kiểm tra giúp thấy đường dẫn thiếu, còn quan hệ giữa nội dung báo cáo và dữ liệu đã lưu vẫn cần kiểm tra riêng.

**Kết quả `v41-public-smoke`.** Cùng sáu đề và trần 30 lượt. V4.1 dừng `finish` 3/6 bài và hết lượt 3/6 bài. D1 kết thúc ở lượt 15 thay vì 28, D2 kết thúc ở lượt 25 thay vì hết lượt, và D4 giữ kết quả lưu qua GUI. D3 mất 24 tệp và báo cáo đã thấy ở V4, D5 vẫn thiếu đầu ra, D6 hết lượt mà chưa ghi báo cáo hay tạo phiếu hoàn tiền. Các kiểm tra sau thao tác ghi nhận 83 lần đầu ra không đổi và hai lần thay đổi ở D1 và D2. Không có điểm chấm local.

Sáu lượt cuối dùng 1.369.646 token. Lần chạy đầu của D4 bị ngắt do giới hạn 600 giây của lệnh chạy, sau đó job tiếp tục phần còn lại. Tính cả lượt D4 bị ngắt, mức dùng quan sát được là 1.524.884 token, giảm khoảng 11% so với V4. Kết quả này kiểm chứng khả năng quan sát đầu ra sau ghi. Với D3, D5 và D6, nút thắt xảy ra trước lúc ghi đầu ra nên phép kiểm tra chưa có kết quả nào để đối chiếu.

### V4.2 · Đưa đường ghi vào kế hoạch sớm

V4.1 xác nhận D3 còn lặp sai cách đọc DOCX/OCR, D5 tiếp tục thất bại khi trích XML sau khi đã có đầu vào, và D6 chỉ tìm thấy quy trình cập nhật trạng thái gần cuối lượt rồi không ghi. V4.2 mặc định tái sử dụng trường `plan` trong cùng tool call để nêu deliverable hoặc thay đổi trạng thái, bằng chứng còn thiếu, và đường ghi/đọc lại thực tế hoặc prerequisite còn thiếu. Kế hoạch chỉ dựa trên dữ kiện đã quan sát; không tạo đầu ra giả, không thay đổi trạng thái khi chưa đủ bằng chứng, và không coi kết quả chính sách hoàn tiền một phần tự nó là công việc chưa hoàn tất.

Trong khoảng 20% lượt cuối (6 lượt ở ngân sách 30), prompt yêu cầu tập trung vào blocker quyết định, dựa trên các kết quả kiểm tra sẵn có; không cấm tool, ép kết thúc, tăng giới hạn lượt hay thêm lần gọi model. Lỗi tool chỉ nhận nhắc đổi cách làm khi cùng hành động thất bại hoặc lỗi có cấu trúc lặp lại; các lần đọc thành công không kích hoạt lời nhắc này. `--ak delivery_planning=false` giữ hành vi gọi tool V4.1.

**Kết quả `v42-public-smoke`.** V4.2 dừng `finish` 4/6 bài, so với 3/6 của V4.1. D6 lưu một phiếu hoàn tiền và báo cáo ở lượt chạy kết thúc sau 15 lượt thay vì hết 30 lượt. D2 giảm từ 25 xuống 19 lượt, còn D1 tăng từ 15 lên 24. D3 hết lượt với báo cáo liệt kê 12 tệp giữ lại và thư mục đầu ra vẫn rỗng. D5 cũng hết lượt, chưa có báo cáo hay thay đổi DB và đã tạo bốn ảnh PNG trong thư mục đầu vào mà đề yêu cầu giữ nguyên.

V4.2 dùng 131 lượt và 1.440.879 token, so với 143 lượt và 1.369.646 token của sáu lượt cuối V4.1 (+5,2% token). V4.2 chạy 13 phút 06 giây, không có lỗi runner hay lượt thử lại. V4.1 chạy 22 phút 53 giây gồm lần tiếp tục job sau khi D4 bị ngắt. Mỗi bài chỉ chạy một lần mỗi bản và Public không có điểm local.

### V4.3 · Render trang PDF và sao chép đầu ra có giới hạn

`read_pdf` giữ nguyên trích xuất văn bản/phân trang; có thể yêu cầu render một trang, và tự thử trang 1 khi lần đọc thông thường không có văn bản. PNG nằm trong thư mục tạm riêng, không ghi cạnh PDF. `--ak pdf_render=false` giữ hành vi API V4.2.

`copy_files` có khi đề khai báo thư mục đầu ra dưới `/app/output`. Tool sao chép tệp thường từ `/app/files` hoặc đường dẫn đầu vào nêu rõ trong đề tới đích đã khai báo. Nó giới hạn số lượng và kích thước, từ chối symlink, traversal và ghi đè nội dung khác. Kết quả từng tệp được ghi trong trace và đi qua kiểm tra sau ghi V4.1. `--ak file_copy=false` tắt công cụ và lời nhắc liên quan.

**Lượt đầu `v43-public-smoke`.** Cùng sáu đề và trần 30 lượt với V4.2. Ba bài kết thúc ở `finish`, D3 hết lượt, D5 và D6 dừng do model truyền `command` cho `web_get` thay cho `url`. D3 chưa gọi `copy_files` và chưa ghi đầu ra. D5 render bốn PDF vào `/tmp` và mở được ảnh, giữ nguyên thư mục nguồn. V4.3 dùng 1.518.763 token trong 13 phút 50 giây. Kết quả Public local dựa trên trace và dữ liệu đã lưu.

**Chạy lại D5 và D6 sau khi sửa lỗi tham số.** `web_get` trả lỗi kèm schema khi nhận object tham số sai thay vì làm dừng cả lượt. Test ngoại tuyến xác nhận model có thể sửa ở lượt kế tiếp mà lệnh sai chưa từng được thực thi. Cả hai bài trong `v43-public-recovery` hết 30 lượt, thiếu đầu ra và không thay đổi DB. Không bài nào lặp lỗi tham số khi chạy lại. D5 giữ nguyên sáu tệp nguồn. Gộp bốn bài đầu với hai bài chạy lại để chẩn đoán cho kết quả 3/6 `finish` và 1.908.072 token, so với 4/6 `finish` và 1.440.879 token của V4.2. Tính cả 188.962 token trong hai lượt lỗi đầu, toàn bộ phép thử V4.3 dùng 2.097.034 token.

**Phục hồi tham số cho các tool đã khai báo.** Sau khi V Pro dừng ở cả D3 và D5 vì tham số `run_python` sai, Potato áp dụng phản hồi schema cho mọi tool có trong request. Chạy lại trên cùng V4.3, cả hai lượt Swift hết 30 lượt và cả hai lượt Pro dừng do `APITimeoutError`. Không lượt nào phát sinh lỗi tham số để kiểm chứng phục hồi trực tiếp. D3 và D5 vẫn thiếu đầu ra.

Các lượt Public trên đây là smoke test dựa trên đầu ra quan sát được. Hiệu quả riêng của từng cờ cần được kiểm chứng trên đề khác quy trình.

### V4.4 · Kiểm tra chéo cho Public-100

Lô `v43-20261226-c` (V4.3, commit `b50c0cc`, 4 bài song song, từ 04:07 tới 06:31 ngày 26-12-2026) là lô Public-100 đầu tiên. Đối chiếu tay với đáp án tính độc lập: 87 bài đúng, 11 bài sai, 2 bài chưa chắc. Đây không phải điểm của BTC. Mỗi nguyên nhân sai lặp lại được sửa ở phần dùng chung, không viết riêng cho đề nào:

| Nguyên nhân thấy trong log | Cách sửa ở V4.4 |
|---|---|
| V Pro suy luận tới trần 8.192 token rồi bị cắt, mất khoảng 100 giây và toàn bộ phần đã nghĩ | Ước lượng token ngay khi nhận dòng, dừng ở khoảng 5.000 token, đưa phần đã nghĩ lại cho model và tắt thinking |
| Câu trả lời không có lệnh gọi tool hai lần liền làm bài kết thúc sớm | Hỏi lại tối đa ba lần mỗi lượt, kèm phần đã nghĩ |
| Code tính sai mà không có gì đối chiếu | `second_solution`: V Pro viết lời giải thứ hai từ đề, so từng giá trị trước `finish` |
| Mã hoặc dấu tiếng Việt gõ lệch nguồn (`Đà Nắng` thay cho `Đà Nẵng`) | `code_check`: giữ lại lệnh một lần và nêu cách viết đã thấy trong nguồn |
| Chữ viết tay bị đọc sai | `double_read`: hai model đọc cùng bộ ảnh, nêu chỗ lệch để phóng to. Ảnh có cạnh dài tối đa 1.200 pixel được phóng to gấp đôi trước khi đọc, nếu cả lượt đọc có tối đa 10 ảnh |
| Đoán số thứ tự của mục trong danh sách thả xuống rồi bấm nút luôn, nên đơn bị từ chối sai mã và không sửa được | Khi mục được chọn chưa từng hiện trong ảnh, các bước bấm sau đó dừng lại, kèm ảnh các mục để kiểm tra |
| Mẫu tìm số bỏ sót số viết theo nhóm, như `092 010 - 988 040` | Kết quả đọc tài liệu nêu ví dụ có trong tệp và mẫu tìm được cả số |
| Đếm mã số thuế trong bảng CSV hoặc Excel thành số điện thoại, vì tên cột chỉ có ở dòng tiêu đề | Kết quả đọc tài liệu nhắc xét mỗi giá trị cùng tên cột của nó. Bảng Excel tối đa 12 dòng ghi kèm tên cột vào từng ô, như `MST (B)=0800796931` |
| Thư mục được đọc bằng hai lượt thì lượt đầu bị rút gọn ngay, model phải in lại nội dung tới 10 lượt | Tài liệu vừa đọc được giữ nguyên trong bốn lượt gọi tool tiếp theo, tới 32.000 ký tự, tính riêng với phần lịch sử còn lại |
| Gửi thư xong, biểu mẫu trả về trống nên model tưởng thư bị mất và gửi thêm một thư | Nêu rõ biểu mẫu trống là dành cho bản ghi tiếp theo. Lần gửi thứ hai chỉ khác phần nội dung dài thì bị giữ lại, trừ khi ghi `repeat=True` |
| Model đọc danh sách trong cửa sổ phần mềm từ ảnh chụp | Chép danh sách của cửa sổ thành chữ |
| Lượt rà soát mất vì bị cắt, HTTP 429 hoặc JSON sai dạng | Hỏi lại một lần, chờ hạn mức bằng thời gian còn dư, nhận cả mảng JSON trần |
| Bài web nhiều tệp hết giờ: in nội dung 24 tệp từng nhóm năm tệp, mở lại ảnh đã chép, đọc lại cùng một danh sách năm lần | Hiện đủ nội dung tệp tới 32.000 ký tự, ghi rõ khi hai model đọc giống nhau, chặn `web_get` trùng khi trang chưa đổi, soạn quy tắc song song với các lượt đầu |
| Thử tên trường của biểu mẫu nhiều lượt trước khi gửi được | Nêu đúng tên trường lấy từ biểu mẫu và mã của trang |
| Tạo đơn hàng mà không có dòng hàng, vì không thấy biểu mẫu thêm dòng ở trang trả về | `web_post` báo một lần khi trang trả về có loại biểu mẫu mới, kèm địa chỉ và tên trường |
| Làm thêm việc ngoài đề, như gửi báo giá cho thư hỏi giá | Bản quy tắc nêu nghĩa của câu “không thao tác nào khác”: bản ghi không thuộc trường hợp nào thì để nguyên |
| Phải cắt ảnh bằng nhiều lượt để xem một vùng nhỏ | `view_image` nhận `regions`: nhiều vùng của nhiều ảnh hoặc trang PDF, phóng to trong một lượt |
| Bản quy tắc chỉ áp dụng cách tính “theo ngày làm việc” cho thời hạn cuối câu, nên từ chối nhầm sản phẩm còn hạn | Lời dặn cho bản quy tắc: cách tính ghi ở cuối câu áp dụng cho mọi thời hạn trong câu |
| Lỗi `KeyError: '_page'` ở danh sách dài, vì chỉ vài dòng có sẵn trang chi tiết | Trang chi tiết tự được đọc khi code dùng tới; sai tên cột thì lỗi nêu các cột có sẵn |
| Import PIL, numpy, docx, fitz khi máy không có, mất một lượt mỗi lần | Tin nhắn đầu ghi các thư viện chưa cài |
| Bốn bài D5 song song chạm trần 200.000 token mỗi phút, có bài chờ 159 giây | Chạy ba bài song song |

**Phép thử đã làm.** Lời giải thứ hai bắt đúng cả 8 ô sai của `d2.cong-theo-thang.s0100` và không báo nhầm ở sáu bài D2 đã đúng. V Flash làm người giải thứ hai thì báo nhầm nên không dùng. Với phiếu viết tay, V Flash và V Swift sai ở những chỗ khác nhau, nên chỗ lệch chỉ ra đúng nơi cần xem lại.

Chạy lại riêng 13 bài sai hoặc chưa chắc của lô bằng V4.4: 11 bài đúng, `d3.ra-soat-du-lieu-ca-nhan.s0100` còn sai 1 trong 46 tệp, `d5.don-hang-b2b.s0100` chưa chắc vì đề đọc được theo hai cách. 13 bài mà V4.3 đã làm đúng vẫn đúng ở lượt mới nhất. Chưa chạy đủ 100 bài bằng V4.4.

Ba câu dặn thêm cho bản quy tắc đã thử và không giữ, vì mẫu mới không tốt hơn mẫu cũ: nghĩa của loại bản ghi mà đề chỉ nói không làm gì, nguồn của từng chỗ trống trong định dạng kết quả (3/8 so với 3/8 mẫu), và giữ đủ các điều kiện của ngoại lệ (bản cũ đã đúng 8/8 mẫu).

### V4.5 · Sẵn sàng cho vòng 2

Bộ chấm chính thức cho lô V4.3 ở trên 90,7 điểm. Hướng dẫn nộp vòng 2 (v1.0, 12/2026) đặt ra những điều kiện mà V4.4 chưa đáp ứng:

| Điều kiện ở vòng 2 | V4.4 gặp vấn đề gì | Cách sửa ở V4.5 |
|---|---|---|
| BTC gọi lớp trong `submission.json`, không có `--ak`. Model đầu danh sách là V Flash | Mọi tuỳ chọn đều tắt và chạy bằng V Flash | `potato.final:FinalPotato` bật sẵn bộ tuỳ chọn đã thử. Model được tìm theo phần cuối của tên trong `VNPTAI_MODELS`, không ghi tên đầy đủ trong mã |
| Mỗi task có tối đa 5 yêu cầu cùng lúc | Có lúc mở 6 yêu cầu, khi hai model cùng đọc nhiều bản quét | Cả lượt chạy dùng chung 4 chỗ. Yêu cầu đến sau xếp hàng, bản gửi lại chỉ đi khi còn chỗ trống |
| BTC không chạy lại task vì lỗi gateway | Gateway lỗi quá 12 giây là dừng bài | Chờ rồi hỏi lại, tới khi còn 20 giây |
| Harness dừng vì lỗi thì được 0 điểm | Lệnh shell treo quá 60 giây, tool gặp lỗi lạ hoặc bốn câu trả lời liền không có lệnh gọi tool đều làm dừng bài | Báo lỗi cho model để đi tiếp. Lỗi không cứu được thì kết thúc bình thường, giữ phần đã làm (`keep_work`) |
| Môi trường task không có mạng, kể cả PyPI | `openpyxl` được cài bằng `pip` | Hai gói `openpyxl` và `et_xmlfile` đi kèm harness, giải nén thẳng vào môi trường task. Prompt nói rõ không cài thêm được gì |

`round2/pack.py` dựng image, tự kiểm theo hướng dẫn, so từng tệp giữa image và ZIP rồi ghi hai tệp nộp. `round2/simulate.py` chạy harness bên trong image trên đề vòng 1, với đúng giới hạn của vòng 2.

Kết quả kiểm tra ngày 26/12/2026:

- Toàn bộ test ngoại tuyến đạt. Sáu bộ test chính đạt cả khi chạy bên trong image.
- Bước tự kiểm của BTC báo `OK 3.12.16 harbor 0.27.0`. Tệp `image.tar.gz` nặng 294,5 MB, `code.zip` nặng 0,5 MB, mã trong hai tệp giống hệt nhau.
- Sáu bài mẫu có chấm, mỗi nhóm D1–D6 một bài, chạy bên trong image: cả sáu đều được 1,0.
- Chín bài Public nặng (D2–D5, có hai bài màn hình, một bài thư và bốn bài nhiều ảnh quét), cũng chạy trong image: sáu bài tệp trùng với đáp án tự tính, ba bài còn lại trùng với bài của lô V4.3 đã kiểm tra tay.
- Cả 15 lượt chạy trong image mở nhiều nhất 4 yêu cầu cùng lúc, 14 yêu cầu và 125 nghìn token mỗi phút (hạn mức là 5, 30 và 300 nghìn, trong đó V Pro chỉ được 80 nghìn token mỗi phút). Nạp harness mất 3–5 giây. Chín lượt có đo bộ nhớ dùng nhiều nhất 323 MB trong 4 GB.

Lô Public-100 với đúng bản này, `v45-20261226-a`, chạy ngày 26/12/2026 trong 2 giờ 5 phút với `-n 3`. Bảng xếp hạng chính thức ghi **98,3 điểm** (nộp lúc 16:37 ngày 26/12/2026, bản tài liệu trước ghi nhầm 98,7), lô V4.3 được 90,7. Cả lô dùng 17,0 triệu token đầu vào và 1,6 triệu token đầu ra. Mã của lô là commit `b425cac`, gắn tag `v4.5-98.7` (tên tag giữ nguyên).

Khoản chờ do hết hạn mức trong các lượt chạy thử bên trong image đến từ việc chạy tới 6 bài cùng lúc trên một key, nên lô vẫn giữ `-n 3`. Từ 27/12/2026 cổng chặn theo từng model và cách chạy này không còn phù hợp, xem [V4.7](#v47--sửa-theo-lỗi-của-lô-chạy-bản-gui).

### V4.6 · Dạng bài mới và ba lần chạy giống nhau

Vòng 2 chấm 200 bài, gồm cả dạng chưa có ở Public, mỗi bài chạy ba lần: đúng 70%, ổn định 20%, token 10% ([thể lệ](https://vnptai.io/sovereign-intelligence-now)). Lô V4.5 chỉ còn rất ít bài sai, nên V4.6 nhắm vào thứ Public chưa có và vào lỗi lúc có lúc không.

| Điều có thể xảy ra | V4.5 | V4.6 |
|---|---|---|
| Một phần trợ giúp của harness gặp lỗi lạ | Lỗi có thể thoát ra Harbor, bài được 0 điểm | `safety.py`: chỉ mất phần trợ giúp đó, model được báo và làm tiếp. Trace ghi `harness_errors` |
| V Pro ngừng phục vụ hoặc bị từ chối | Hỏi lại V Pro tới gần hết giờ | Quá 45 giây thì V Flash làm thay, sau đó thử lại V Pro |
| Yêu cầu bị treo | Chờ 22–50 giây mới gửi bản khác | Quá 10 giây chưa có chữ đầu tiên thì gửi bản khác. Trong 1.328 lần gọi V Pro, chữ đầu tiên luôn đến trước mốc này. Ngày cổng chậm thì mốc tự tăng |
| Tệp thuộc dạng Public chưa có | Không đọc được hoặc đọc thiếu | Ảnh WebP, BMP, GIF, TIFF và ảnh có thông tin xoay. PDF có trang chữ lẫn trang ảnh. Chữ gạch ngang, phần sửa đang theo dõi và góp ý của Word. Ghi chú, dòng và cột ẩn của Excel. Thư `.eml`, tệp nén, SQLite, bản trình chiếu, văn bản không phải UTF-8 |
| Chữ nhỏ trong ảnh bị đọc nhầm dấu | Ảnh nhỏ chỉ phóng to khi cạnh dài tới 1.200 pixel, trang PDF cạnh dài 1.200 pixel | Ảnh nhỏ được phóng to tới 2 lần, trang PDF cạnh dài 1.600–2.000 pixel. Số đo ở bảng dưới |
| Hai lần chạy đọc cùng một ảnh ra hai bản chữ khác nhau | Hai model đọc ở nhiệt độ mặc định | Đọc ở nhiệt độ 0. V Pro giữ mặc định. Số đo ở bảng thứ hai bên dưới |
| Đáp án sai tên trường, kiểu giá trị hoặc lựa chọn | Chỉ kiểm tra tệp có mở được | `shape.py` so tệp đã ghi với mẫu trong đề. Trên 309 tệp kết quả đã lưu, bước này bắt đúng một lỗi thật và không báo nhầm |
| Trường phải ghi nguyên văn lại bị viết theo dạng khác | Không kiểm tra | `quotes.py` so với dữ liệu đầu vào, nêu chỗ khác dấu hoặc khác ký hiệu |
| Thư mục có nhiều bản quét | Lượt đầu chờ đọc xong hoặc model phải tự đọc | Đọc ở nền cạnh các lượt đầu, tới 80 tệp hoặc 120 trang. Lời giải thứ hai chờ đủ dữ liệu rồi mới viết code |
| Màn hình có ô chọn, công tắc, thẻ, menu, mục cần bấm đúp, bấm chuột phải hoặc kéo thả | Model tự đoán tọa độ, hoặc không làm được | Ô chọn và công tắc có số riêng kèm trạng thái. `look` có `all` để đánh số mọi chữ và biểu tượng. `act` có bấm đúp, chuột phải, kéo thả, nhấn phím nhiều lần |
| Ô ngày giờ và hộp thoại của trình duyệt | Gõ chữ không vào ô, hộp thoại chặn các bước sau | Nhập ngày giờ từng phần bằng phím (`dates.py`), trả lời được `alert`, `confirm`, `prompt` |
| Chương trình Tk có ô chưa gặp hoặc giao diện khác | Chỉ nhận ra ô nhập và nút của giao diện mặc định | Nhận ra danh sách chọn, ô số, ô nhiều dòng, danh sách còn một dòng, dòng của danh sách dạng cây, thanh menu và mục của menu đang mở, ở cả bốn giao diện `default`, `clam`, `alt`, `classic` |
| Bảng sửa ngay trong ô, ô còn trống nên không có số để bấm | Không bấm được | `column` ghép số của một dòng với số của tiêu đề cột. `fill` không kèm số thì gõ vào ô vừa mở |

**Cỡ ảnh khi đọc chữ.** Mỗi ô là tỷ lệ tên người, tên công ty và địa chỉ bị chép sai ít nhất một ký tự, đo trên ảnh tự tạo với chữ tiếng Việt ngẫu nhiên.

| Ảnh | Model | Cỡ cũ | Cỡ mới |
|---|---|---|---|
| Ảnh tài liệu, chữ cao 13 pixel | V Flash | 24,7% | 4,0% |
| Ảnh tài liệu, chữ cao 13 pixel | V Pro | 27,8% | 8,6% |
| Trang A4, chữ 11 pt | V Flash | 22,7% | 13,0% |
| Trang A4, chữ 11 pt | V Pro | 19,8% | 11,8% |

**Nhiệt độ khi đọc chữ.** Đo trên ảnh ở cỡ mới. Hai cột giữa là tỷ lệ tên và địa chỉ bị chép sai, cột cuối là số ảnh cho đúng một bản chữ sau bốn lần đọc.

| Model và nhiệt độ | Ảnh tài liệu | Trang A4 | Đọc giống hệt nhau |
|---|---|---|---|
| V Flash, mặc định | 4,7% | 11,6% | 2/12 |
| V Flash, 0 | 3,1% | 8,9% | 11/12 |
| V Swift, mặc định | 5,2% | 11,6% | 4/12 |
| V Swift, 0 | 4,5% | 9,5% | 10/12 |

Trên 32 ảnh thật của 20 bài Public, V Flash đọc hai lần giống hệt nhau ở 13 ảnh khi để mặc định và ở cả 32 ảnh khi đặt 0, không câu trả lời nào bị cắt. V Pro thì khác: cho viết lời giải của 24 bài, mỗi bài hai lần, số lời giải khớp với đáp án của lô V4.5 là 19/48 khi để mặc định và 16/48 khi đặt 0, chỗ sai giữa hai lần vẫn khác nhau. Vì vậy vòng lặp chính, bản quy tắc, lượt rà soát và lời giải thứ hai giữ nhiệt độ mặc định.

Mã, số tiền và ngày trên trang A4 vốn đã đúng 98,9% ở cỡ cũ và đạt 99,9% ở cỡ 1.600 pixel. Lô V4.3 có 4 trong 11 bài sai vì đọc nhầm chữ. Trong một lượt chạy thử V4.6 trước khi đổi cỡ, cả hai model đều đọc “Điện Biên Phủ” thành “Điện Biên Phù”, sau khi đổi thì đọc đúng.

**Chạy thử 8 bài khó.** Lô `l1` tối 26/12/2026, chạy 3 bài cùng lúc với commit `99241b8`, so với đáp án của lô V4.5. Đây là so sánh nội bộ, không phải điểm chính thức.

| Bài | So với V4.5 | Thời gian V4.5 → V4.6 | Nghìn token V4.5 → V4.6 |
|---|---|---|---|
| `d2.duyet-chi-quy.s0101` | Giống | 216 → 141 giây | 150 → 88 |
| `d2.duyet-don-nghi-phep.s0106` | Khác một mã lý do. V4.6 khớp với ba lần chạy khác, V4.5 thì không | 168 → 141 giây | 128 → 131 |
| `d3.ra-soat-du-lieu-ca-nhan.s0100` | Kém hơn: hết giờ khi đang sửa một mã số thuế bị tính nhầm là số điện thoại | 476 → 572 giây | 291 → 588 |
| `d3.ra-soat-du-lieu-ca-nhan.s0106` | Giống | 501 → 228 giây | 370 → 421 |
| `d4.hoa-don-viet-tay.s0102` | Giống | 86 → 53 giây | 81 → 83 |
| `d5.cap-nhat-thong-tin-khach.s0100` | Giống | 343 → 321 giây | 160 → 147 |
| `d5.cap-nhat-thong-tin-khach.s0102` | Giống | 228 → 351 giây | 153 → 170 |
| `d6.han-muc-cong-no.s0113` | Giống | 404 → 427 giây | 256 → 263 |

Bài hết giờ có lời giải thứ hai gọi V Pro 6 lần trong 261 giây, làm các lượt của vòng lặp chính phải chờ. Từ đó lời giải thứ hai có tối đa 200 giây, và khi đã có kết quả thì chỉ xem lại nếu một vòng dài như vòng trước còn vừa thời gian đó. Ước tính trên 79 lần chạy đã lưu, quy tắc này dừng sớm 5 lần, đều ở bài nhiều tệp. Chưa chạy lại bài này với model.

**Ghép với nhánh `fix/gui-and-audit-v46`.** Nhánh `wip/ghep-v46-gui` gộp V4.6 với commit `e7629ec`: đọc cả trang web bằng model thứ hai, rà soát cả bài màn hình, nhiều thẻ trình duyệt, gọi lại không streaming khi cổng từ chối. Khi ghép có ba chỗ khác với cả hai nhánh:

- Tài liệu trên màn hình vừa được cắt thành dải vừa được phóng to, tổng số pixel của mỗi ảnh không vượt mức của V4.6. Trang web giữ nguyên cỡ để không tốn thêm token.
- Trang cùng địa chỉ và cùng cỡ nhưng có trên 15% hàng chữ mới thì được đọc lại.
- Thanh tìm kiếm có nhiều ô, danh sách chọn hoặc ô ngày không bị coi là thay đổi dữ liệu.

Lúc ghép, bản này chỉ mới qua bộ test offline. V4.7 đi tiếp từ đây và đã chạy đủ Public-100.

### V4.7 · Sửa theo lỗi của lô chạy bản GUI

**Kết quả: 99,4 điểm**, cao nhất tới nay. Nhánh `potato-v4.7` đi tiếp từ bản ghép ở trên và đã được gộp vào `main` ngày 29/12/2026. Mã của lô 99,4 là commit `fa13fa1`. Hàm `version()` chưa đổi, nên trace vẫn ghi phiên bản 4.6.

| Lỗi đã gặp | V4.7 |
|---|---|
| `d6.cong-tac-phi.s0102` hết giờ sau 336 giây chờ hạn mức mỗi phút của V Pro | Khi còn dưới 180 giây sau lần chờ, V Flash làm các lượt cho đến hết phút đó |
| `d2.duyet-chi-quy.s0101` duyệt sai, rà soát ở cuối thì chương trình đã khóa phiếu | Rà soát trước quyết định đầu tiên trong chương trình X11 |
| Lượt rà soát bài màn hình chỉ thấy số của nút, không biết quyết định là gì | Người rà soát đọc cả ghi chú của model. Trong 12 lượt chạy X11 đã lưu, ghi chú luôn có đủ quyết định trước thay đổi đầu tiên |
| `d5.ho-so-du-thau.s0100` gửi `NOI_DUNG` thay cho `MOI[NOI_DUNG]`, thư bị trống | Form thiếu phần đầu của tên trường bị giữ lại một lần, kèm tên đầy đủ |
| `d5.ho-so-du-thau.s0100` gửi hai thư giống hệt nhau, vì trang của thư gốc không hiện thư trả lời | Biểu mẫu có đoạn văn đã được máy chủ nhận thì lần gửi lại y hệt bị giữ một lần, kèm lời nhắc xem mục đã gửi |
| `d3.ra-soat-du-lieu-ca-nhan.s0100` và `d4.hoa-don-viet-tay.s0100` đã lưu đáp án đúng, sau đó V Flash làm thay V Pro và làm hỏng | V Flash không làm thay sau khi rà soát giữ lại `finish`. `kept.py` chép kết quả ra và trả về nếu hết giờ khi đang làm lại dở dang |
| `d5.cap-nhat-thong-tin-khach.s0102` gửi thư tới địa chỉ bị chép sai | Địa chỉ hơi khác mọi địa chỉ đã thấy bị giữ lại một lần trước khi gửi |
| `d2.duyet-chi-quy.s0100` chọn dòng ở một lần gọi, bấm nút duyệt ở lần gọi sau, nên lượt rà soát không thấy quyết định | Harness nhớ dòng và lý do đã chọn từ lần gọi trước. Trên 41 lượt chạy X11 đã lưu, quy tắc này chỉ bắt đúng lỗi thật |
| Cổng trả HTTP 401 cho V Flash trong khoảng một phút, bốn bài dừng ngay | Coi là lỗi tạm thời: model kia làm thay rồi hỏi lại |
| Hết hạn mức ngày của V Pro thì mỗi đợt phải chờ 150 giây | Sau một phút mới mà vẫn bị từ chối thì V Flash làm thay. V Pro trả lời lại được thì bỏ ghi nhớ này |

Lô Public-100 `v47-20261228-a` chạy ngày 28/12/2026 trong 2 giờ 42 phút với `-n 3`, dùng 21,9 triệu token. Bảng xếp hạng chính thức ghi **96,8 điểm**, thấp hơn 98,3 của V4.5. Mã của lô là commit `3ae3951`.

So với đáp án của lô V4.5 (so sánh nội bộ, không phải điểm chính thức), 4 bài kém hơn rõ và 3 bài có vẻ tốt hơn. Ở `d3.ra-soat-du-lieu-ca-nhan.s0100` và `d4.hoa-don-viet-tay.s0100`, đáp án đã lưu đúng, sau đó V Flash làm thay V Pro và làm hỏng. Commit `261c22e` sửa lỗi này sau khi lô trên đã chạy.

Lô Public-100 `v47-fa13fa1-1229` chạy ngày 29/12/2026 từ 00:02 tới 05:27 với `-n 1`. Cả 100 bài kết thúc bình thường, không bài nào lỗi hoặc hết giờ. Bảng xếp hạng chính thức ghi **99,4 điểm** (nộp lúc 08:16 cùng ngày).

| | V4.6 bản GUI, `v46-e7629ec-1227c` | V4.7, `v47-20261228-a` | V4.7, `v47-fa13fa1-1229` |
|---|---|---|---|
| Commit | `e7629ec` | `3ae3951` | `fa13fa1` |
| Số bài chạy cùng lúc | 1 | 3 | 1 |
| Điểm chính thức | 96,8 | 96,8 | **99,4** |
| Thời gian cả lô | 5 giờ 29 phút | 2 giờ 42 phút | 5 giờ 25 phút |
| Tổng thời gian chờ hạn mức | 6.505 giây | 12.018 giây | 3.014 giây |
| Lượt V Flash làm thay | 11 lượt ở 2 bài | 112 lượt ở 27 bài | 19 lượt ở 6 bài |
| Tổng token | 22,3 triệu | 21,9 triệu | 21,3 triệu |

Lô thứ hai và lô thứ ba khác nhau cả về mã lẫn số bài chạy cùng lúc, nên không tách được phần nào của 2,6 điểm đến từ đâu. Hai lô `-n 1` thì chỉ khác mã. Mỗi bản mới chạy một lô nên chênh lệch này còn có phần may rủi.

**Hạn mức theo từng model.** Từ 27/12/2026 cổng chia token mỗi phút theo tỷ lệ 6:5:4: V Flash 80.000, V Swift 66.700, V Pro 53.300. V Pro làm gần hết việc nhưng có ít nhất. Khi chạy 3 bài cùng lúc, các bài giành nhau phần của V Pro và mất thời gian chờ trong hạn 570 giây. Vì vậy lô Public nên chạy `-n 1`. Ở vòng 2 mỗi task có hạn mức riêng, V Pro được 80.000.

**Còn lại.** `d5.ho-so-du-thau.s0100` lúc ghi mã loại hồ sơ (`GPKD`), lúc ghi mã tệp (`tl_100_01`) vào trường `hop_le`. Độ ổn định qua ba lần chạy chưa được đo ở bản này, trong khi phần đó chiếm 20 điểm ở vòng 2.

### Điểm chính thức của các lô Public-100

| Nộp lúc | Lô | Bản | Điểm | Ghi chú |
|---|---|---|---|---|
| 26/12 10:52 | `v43-20261226-c` | V4.3, `b50c0cc` | 90,7 | 4 bài cùng lúc |
| 26/12 16:37 | `v45-20261226-a` | V4.5, `b425cac` | 98,3 | `-n 3`, trước khi cổng chặn theo từng model |
| 27/12 13:41 | `v46-e7629ec-1227` | V4.6 bản GUI, `e7629ec` | 91,0 | `-n 3`, máy ngủ giữa chừng, 9 bài bị ngắt |
| 27/12 20:47 | `v46-e7629ec-1227c` | V4.6 bản GUI, `e7629ec` | 96,8 | `-n 1` |
| 28/12 11:33 | `v47-20261228-a` | V4.7, `3ae3951` | 96,8 | `-n 3` |
| 28/12 14:32 | `v46-20261228-a` | V4.6 | 92,2 | Chưa ghi lại mã commit và cách chạy |
| 29/12 08:16 | `v47-fa13fa1-1229` | V4.7, `fa13fa1` | **99,4** | `-n 1` |
| Chưa ghi giờ | Chưa ghi tên lô | `b5b9cdd`, nhánh `potato-v4.7` | 98,6 | Chưa ghi cách chạy |

Commit `b5b9cdd` thêm sáu thay đổi nhỏ sau bản 99,4 và không được gộp vào `main`. Mỗi bản chỉ chạy một lô, nên 0,8 điểm chênh lệch chưa cho biết bản nào tốt hơn.

### Chọn thay đổi theo dấu hiệu trong log

Chọn **một** dòng phù hợp. Nếu không gặp lỗi tương ứng, bỏ qua.

| Dấu hiệu | Thay đổi nhỏ nhất cần thử | Căn cứ và cách quyết định |
|---|---|---|
| HTML hoặc ảnh cũ bị gửi lại nhiều lần | Trong `context.py`, rút gọn nội dung tool cũ, giữ đề, dữ kiện đã xác minh và các cặp call/result. Giữ nguyên log đầy đủ. | [The Complexity Trap](https://arxiv.org/abs/2508.21433) ghi nhận chi phí giảm khoảng một nửa so với giữ nguyên lịch sử trên SWE-bench Verified. Đo token thực dùng trên VNPT. Giữ nếu tiết kiệm mà điểm và độ ổn định giữ được. |
| Hay nhầm cột hoặc sheet | Thử trả về tên sheet, vùng bảng, tiêu đề, tọa độ và vài dòng mẫu trước khi sửa. | [SheetCompass, bảng 1](https://arxiv.org/html/2608.14452v1) báo cáo 22,0% trên SpreadsheetBench Hard với GPT-5 cho cả hệ thống. Kiểm tra riêng ý tưởng biểu diễn bảng trên workbook mới. |
| Agent liên tục gọi tool không tồn tại hoặc sai cú pháp shell | Thêm đúng một tool chuyên biệt cho thao tác hay lỗi. | [Nghiên cứu 176 cấu hình](https://arxiv.org/html/2609.20804v1) cho thấy hiệu quả của bộ tool phụ thuộc model. So số lần lỗi và tỷ lệ hoàn thành với bản chỉ dùng shell trên cùng model. |
| Bài nhiều nguồn bị sót yêu cầu | Thử checklist ngắn các đầu ra còn thiếu trong cùng agent. | [Nghiên cứu về planning](https://arxiv.org/abs/2609.20804) cho thấy kết quả thay đổi theo model. Giữ nếu giảm bỏ sót hoặc giảm chi phí mà vẫn hoàn thành đúng. |

## Quy trình quyết định trước khi nộp

1. **Sàng lọc** — chạy lại bài từng lỗi và một bài đã đúng. Cố định model, prompt, dữ liệu và ngân sách, trừ yếu tố đang thử. Nếu không có cải thiện rõ, giữ bản đơn giản hơn.
2. **Kiểm tra bản ứng viên** — chạy 6 examples × 3 lượt độc lập. Ghi điểm trung bình, số bài đạt 1.0 cả 3 lần, tổng token chia cho số lượt đạt 1.0, thời gian và lỗi. Nếu chưa có lượt đạt, ghi chỉ số token trên lượt đạt là chưa xác định. Đây là chỉ số nội bộ. Mẫu nhỏ chỉ giúp phát hiện lỗi.
3. **Thử khả năng tổng quát** — để riêng một số bài Public khác dạng lúc phát triển. Kiểm tra đầu ra và log bằng yêu cầu đề bài. Public không có điểm local. Dùng kết quả batch để kiểm chứng.
4. **Chốt** — ưu tiên đúng, rồi ổn định, sau đó mới giảm token theo [trọng số vòng Private 70/20/10](https://vnptai.io/sovereign-intelligence-now). Không sửa task, kết quả hay log sau lượt chạy. Đóng gói theo `kit/README.md`.

Khi đã có `Potato` và đủ quota, lệnh sau chạy kiểm tra bản ứng viên từ `kit/`. Đây là 18 lượt thử có gọi model. Dùng tổng token của một vòng 6 bài nhân ba để ước lượng trước khi chạy.

```bash
track2 run -p tasks/examples -k 3 -n 1 --agent-import-path potato.agent:Potato
```

`-k 3` là ba lần thử mỗi bài, `-n 1` là chạy tuần tự. Chỉ dùng phép thử lặp này ở bước phát triển.

### Mẫu ghi một thí nghiệm ngoài thư mục job

| Bản | Thay đổi duy nhất | Model | Task và lượt | Điểm | Token | Giây | Lỗi đầu tiên | Giữ hay bỏ, vì sao |
|---|---|---|---|---|---|---|---|---|
| V1 | Vòng lặp shell | | D2 · 1 | | | | | |
