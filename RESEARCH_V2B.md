# Potato V2b.1 · Ba vấn đề trước khi làm V2b.2

Nghiên cứu dùng hai lượt chạy Public đã có, một biểu mẫu tự tạo trên desktop tách biệt và các kết quả công bố bên dưới. Không chạy lại V Swift. Hai bài Public không có bộ chấm local. Tỷ lệ định vị, số ảnh lặp và trạng thái giao diện là ba phép đo riêng.

## 1. D4 · Chọn đúng ô nhập

**Đo trực tiếp.** Trên ảnh 1280 × 800 của `v2b1-x11-d4`, sáu lần gọi `click` đều có x = 873. Ba ô nhập nằm trong dải x = 1000–1255. Điểm (873, 731) chạm nút lưu. Trong ảnh cuối, tỷ suất và số hiệu báo cáo cùng nằm ở ô đầu, hai ô khác trống. Nếu thử đổi các điểm theo thang 0–1000 thì vẫn không điểm nào vào ô thứ hai hoặc thứ ba. Chưa có bằng chứng V Swift dùng hệ tọa độ nào khác.

**Thử nghiệm ngoại tuyến.** Tìm các vùng sáng liền nhau trên toàn ảnh theo bốn hướng. Mỗi kênh RGB phải từ 245 trở lên. Giữ khung rộng ít nhất 80 px, cao 14–60 px, tỷ lệ rộng/cao từ 3 và diện tích sáng chiếm ít nhất 65%. Các ngưỡng do đội chọn sau khi xem giao diện. Chỉ dùng tọa độ gán nhãn để chấm tâm vùng sau khi phát hiện.

| Dữ liệu | Quan sát | Giới hạn |
|---|---|---|
| D4, 14 ảnh, 12 tệp ảnh khác nhau | Tìm đủ ba ô trên cả 14 ảnh. Trên 12 ảnh khác nhau có 36/36 tâm đúng vùng, không có vùng thừa | Một bố cục duy nhất. Chưa đo model chọn đúng ô hay nhập đúng dữ liệu |
| D1, ảnh đầu | 25 vùng, gồm ô tìm kiếm và nhiều ô của bảng | Không thể coi mọi vùng sáng là ô nhập |
| Biểu mẫu HTTP tự tạo, ảnh đầu | Một vùng, tâm (359,5 px theo trục x và 350 px theo trục y) nằm trong ô nhập | Chỉ một trang thử |

**Nghiên cứu liên quan.** [OmniParser, bảng 1](https://arxiv.org/html/2408.00203v1#S4) đo khả năng GPT-4V gắn đúng ID với biểu tượng. Bổ sung chữ và mô tả cục bộ nâng tỷ lệ đúng từ 70,5% lên 93,8%. [OSWorld, bảng 5](https://arxiv.org/html/2404.07972v2#S4) cho thấy gắn số lên màn hình có thể làm giảm kết quả tùy model. Với Gemini-ProV, điểm hoàn thành khi chỉ có ảnh là 5,80%, còn Set-of-Mark đạt 1,06%.

Khi khó phân biệt các ô, có thể thử phóng to vùng liên quan. [RegionFocus, ICCV 2025, bảng 1](https://openaccess.thecvf.com/content/ICCV2025/papers/Luo_Visual_Test-time_Scaling_for_GUI_Agent_Grounding_ICCV_2025_paper.pdf) tăng độ chính xác của Qwen2.5-VL-7B từ 26,8% lên 32,1% trên ScreenSpot-Pro. [ZoomClick, bảng 2](https://arxiv.org/html/2512.05941v1#S4) báo cáo Qwen3-VL-32B tăng từ 54,0% lên 72,1% trên cùng benchmark. Đây là các mô hình khác, bài đo định vị ảnh tĩnh và có thêm bước suy luận.

**Đề xuất kiểm chứng.** Trước khi gửi click, cho model chọn một vùng kèm nhãn gần nó. Harness quy đổi ID thành tâm ô theo đúng khung hình. Nếu không có vùng phù hợp, cho phép xem ảnh phóng to. So với click pixel trên các biểu mẫu chưa dùng để chọn ngưỡng. Đo riêng số lần chọn đúng ô, số lần nhập nhầm, trạng thái sau lưu và số token. Không cố định tọa độ D4 trong harness.

## 2. D1 · Tool thành công nhưng không tiến triển

**Đo trực tiếp.** Trong `v2b1-http-d1`, các ảnh từ `step-3.png` đến `step-22.png` giống nhau cả dữ liệu PNG lẫn pixel đã giải mã. Không có pixel nào thay đổi trong 19 cặp ảnh liên tiếp. Agent chỉ gọi `screenshot`. D4 cũng có ba ảnh liên tiếp giống nhau ở bước 12–14, dù các thao tác khác nhau.

Ba lượt đầu D1 dùng 6.548 token, tổng 20 lượt dùng 111.889. Phần từ lượt 4 đến 20 là 105.341 token. Đó là chi phí ghi nhận trong log cũ. Chưa thử nghiệm trực tiếp việc tiết kiệm quota bằng chính sách mới.

**Bằng chứng có cả hai chiều.** [VLAA-GUI, hình 3 và bảng 11](https://arxiv.org/html/2604.21375v3) đo trên OSWorld với Gemini 3 Flash. Ở ngân sách 100 bước, tỷ lệ bước lãng phí do lặp giảm từ 4,9% xuống 2,8%. Nhưng hiệu quả lên tỷ lệ hoàn thành phụ thuộc ngân sách.

| Ngân sách | Không có Loop Breaker | Có Loop Breaker | Chênh lệch điểm phần trăm |
|---|---:|---:|---:|
| 15 bước | 49,30% | 43,15% | −6,15 |
| 50 bước | 58,90% | 63,14% | +4,24 |
| 100 bước | 66,95% | 68,77% | +1,82 |

**Đề xuất kiểm chứng.** So sánh ảnh sau khi giải mã và loại thao tác vừa thực hiện. Khi cùng màn hình xuất hiện ba lần không tiến triển, nhắc đổi cách ngay trong phản hồi tool. Với bài bắt buộc sửa dữ liệu, nếu giao diện chỉ cho xem và không có thao tác hợp lệ để tiến tiếp, báo thiếu khả năng và dừng. Nếu có thể đang chờ tải, cho kiểm tra lại. Ba lần là ngưỡng chuyển hướng trong nghiên cứu, chưa phải bằng chứng nên dừng mọi bài ở lượt ba. So sánh với bản cũ theo số lần lặp, dừng nhầm, chi phí và kết quả thực tế.

## 3. HTTP · Đặc tả đã kiểm chứng

**Nguồn trực tiếp.** Dùng image desktop trong [compose D1](kit/tasks/public/d1.duyet-phieu-chi-gui.s0104/environment/docker-compose.yaml) có digest `sha256:555266862c2a2291fb9d9e7d0d26290309a4fa482238f463eaa139b390af3fcc`. Container thử dùng mạng cô lập, biểu mẫu và token giả, không có backend nghiệp vụ. Kiểm tra giao diện trước và sau, ngoài việc kiểm tra mã HTTP. Đây là kiểm thử giao thức, chưa phải bài thi trọn quy trình.

Đối chiếu cấu hình của cả 11 đề Public dùng HTTP desktop cho thấy tất cả đều trỏ tới đúng digest trên. Hai lần thử chỉ kiểm tra dịch vụ desktop với biểu mẫu giả. Chưa đo khả năng giải 11 đề của V Swift.

`GET /v1/screenshot` với Bearer hợp lệ trả PNG 1280 × 720. Các ví dụ sau gửi từng JSON đến `POST /v1/action`.

| JSON thử trên biểu mẫu | Kết quả quan sát |
|---|---|
| `{"type":"click","x":200,"y":266}` | Bộ đếm nút tăng từ 0 lên 1 |
| `{"type":"click","x":350,"y":347}` rồi `{"type":"type","text":"Xin chào Việt Nam"}` | Ô nhập nhận đúng chữ và dấu |
| `{"type":"key","keys":["Tab"]}` | Biểu mẫu ghi nhận phím Tab |
| `{"type":"scroll","x":600,"y":450,"dy":5}` | Trang cuộn xuống, scrollY từ 0 lên 600 trên trang thử |

**Thử bổ sung trên ô văn bản nhiều dòng.** Cả 11 lệnh POST và 10 lần chụp ảnh đều trả HTTP 200. Các kết quả sau dựa trên sự kiện và nội dung hiển thị trong biểu mẫu.

| Thao tác gửi đến API | Hiệu ứng quan sát |
|---|---|
| `{"type":"type","text":"Xin chào\nViệt Nam"}` | Đủ dấu, hai dòng |
| `{"type":"key","keys":["ctrl","a"]}` rồi nhập `Đã thay thế` | Chọn cả hai dòng, sau đó chỉ còn dòng mới |
| `{"type":"key","keys":["Return"]}` rồi gõ thêm, sau đó thử `["Enter"]` tương tự | Cả hai tên phím đều xuống dòng trong ô nhiều dòng |
| `{"type":"scroll","x":640,"y":560,"dy":2}` rồi đổi thành `"dy":-1` | Cuộn xuống hai nấc rồi lên một nấc. Trang thử ghi nhận scrollY lần lượt bằng 0, 240 và 120 |

**Hệ quả cho Potato.** `frame_id` dùng nội bộ. `press_key` cần chuyển sang mảng `keys`. Tool `scroll(direction, steps)` còn thiếu vị trí con trỏ. Đề xuất thêm `frame_id, x, y` để xác định đúng vùng cuộn, dùng `dy = steps` khi cuộn xuống và `dy = -steps` khi cuộn lên. Không suy ra một nấc luôn bằng 120 pixel. Hàm kiểm tra chung đang giới hạn văn bản một dòng. Cần tách khả năng nhập nhiều dòng của HTTP khỏi X11 nếu muốn tận dụng nó. Chưa kiểm chứng kéo thả hay nhấp đúp.

## Thứ tự kiểm chứng đề xuất

| Bước | Thay đổi duy nhất | Đo gì | Khi nào cần xem lại |
|---|---|---|---|
| 1 | Ánh xạ các lệnh HTTP đã kiểm chứng | So sánh thao tác với sự kiện thực trên form giả, đọc lại sau mỗi lệnh | HTTP trả thành công nhưng sai ô, sai chữ hoặc sai hướng cuộn |
| 2 | Nhắc đổi cách khi thao tác lặp và ảnh không đổi | So sánh trên chuỗi ảnh D1, D4, rồi thử trường hợp trang tải chậm | Dừng nhầm khi màn hình chưa kịp cập nhật hoặc đang nhập liệu |
| 3 | Cho chọn ID ô theo ảnh, kèm nhãn | Giữ nguyên model và ngân sách. So với click pixel trên bố cục mới, theo dõi click nhầm nút lưu | Tăng tỷ lệ nhận vùng nhưng không tăng số ô nhập đúng hoặc làm tăng thay đổi ngoài yêu cầu |
| 4 | Thử phóng to theo vùng khi bước 3 chưa xác định được mục tiêu | Tính thêm chi phí ảnh và lượt suy luận cho mỗi click đúng | Hiệu quả chỉ xuất hiện trên một bố cục hoặc tốn nhiều lượt hơn mức cho phép |

Giữ nguyên dữ liệu đề và kết quả cũ. Đánh giá việc lưu bằng nội dung thực từng trường. Việc ứng dụng hiện thông báo lưu thành công chỉ xác nhận thao tác lưu đã xảy ra.

<a id="v2b3"></a>

## V2b.3 · Kiểm tra tác dụng của thao tác trước khi làm tiếp

**Câu hỏi.** Với 20 lượt model, có thể giúp Potato nhận ra đang gõ sai ô hoặc click mãi mà chưa mở được mục cần chọn ngay trong lượt kế tiếp không?

### Dấu hiệu có thể kiểm tra trên log V2b.2

- **D1** — trong `v2b2-http-d1`, bốn lần click ở bước 4–7 đều được API chấp nhận. Ba cặp ảnh liên tiếp từ bước 4 đến 7 chỉ khác 400, 400 và 488 pixel quanh con trỏ chuột. Nếu chỉ so toàn bộ ảnh bằng hash, cả ba cặp đều bị coi là có thay đổi. Lần gọi model sau đó timeout, chưa biết agent có tự thoát được không.
- **D4** — trong `v2b2-x11-d4`, cả sáu yêu cầu click đều dùng x = 873, nằm bên trái các ô nhập bắt đầu ở x ≈ 1000. Hai yêu cầu bị từ chối. Ảnh bước 7 và 8 giống nhau sau click. Ở bước 9, ô đầu thành `51,52BC-518/TK`. Đây là ví dụ để kiểm tra cảnh báo trước lần gõ tiếp theo và khả năng sửa sau khi gõ nhầm. Các tọa độ chỉ dùng để phân tích log.
- **Phản hồi hiện tại** — [tool](kit/potato/tools.py#L299) gửi ảnh, mã khung và kích thước. [Agent](kit/potato/agent.py#L294) đếm lỗi desktop dạng văn bản lặp lại. Một click trả được ảnh dù sai vị trí vẫn đi qua cơ chế này.

### Bằng chứng từ các paper

1. [Evidence-First Reflection (EFR), bảng 1–3 và mục 5.5](https://arxiv.org/html/2608.24015v1#S5) tách việc mô tả thay đổi trên ảnh trước và sau khỏi việc đánh giá thao tác có đạt mục tiêu. Trên 361 bài OSWorld-Verified, trung bình ba lần chạy mỗi cấu hình, cả bốn model đều cải thiện, trung bình +5,94 điểm phần trăm. Chi phí token tăng 14,9%. Trong thí nghiệm tách thành phần riêng với GUI-Owl-32B, bản gốc đạt 37,86%, chỉ đánh dấu vùng thay đổi đạt 38,13%, chỉ kiểm tra hai bước đạt 42,11%, kết hợp đạt 44,83%. Tác giả dùng thêm lượt gọi model. Chưa có kết quả cho phiên bản rút gọn trên V Swift.
2. [VLAA-GUI, bảng 11](https://arxiv.org/pdf/2604.21375#page=25) cho thấy hiệu quả của việc ép đổi cách phụ thuộc vào số bước. Với Gemini 3 Flash trên OSWorld, ở 50 bước tỷ lệ hoàn thành tăng 4,24 điểm phần trăm, ở 15 bước giảm 6,15 điểm. Với Sonnet 4.6 ở 15 bước lại tăng 1,43 điểm. Số bước trong paper và số lượt gọi model của Potato không tương đương. Chưa có căn cứ chọn ngưỡng dừng cứng ở 20 lượt.
3. [RegionFocus, ICCV 2025, bảng 2 và mục Runtime Analysis](https://openaccess.thecvf.com/content/ICCV2025/papers/Luo_Visual_Test-time_Scaling_for_GUI_Agent_Grounding_ICCV_2025_paper.pdf) thử trên các website tương tác của WebVoyager. Qwen2.5-VL-7B đạt 32,5% khi chạy gốc và 41,1% khi dùng RegionFocus. Mỗi lần kích hoạt cần sáu lượt suy luận để chọn vùng, đề xuất và tổng hợp hành động. Để dành cho trường hợp đã biết click trượt nhưng vẫn không xác định được đúng vị trí.

### Thử nghiệm điều hướng HTTP

Trên một trang HTML tự tạo trong container dùng cùng image desktop với D1, bốn tổ hợp sau đều nhận HTTP 200. Đã đối chiếu ảnh trước và sau. Môi trường thử dùng mạng riêng và token giả.

| Dữ liệu `keys` | Thay đổi quan sát được |
|---|---|
| `["alt", "Left"]` | Quay từ trang 2 về trang 1 trong cùng tab |
| `["ctrl", "w"]` | Đóng tab mới mở, trở về tab biểu mẫu còn lại |
| `["shift", "Tab"]` | Tiêu điểm chuyển về nút đánh dấu trang của trình duyệt |
| `["Page_Down"]` | Trang cuộn xuống, vị trí thanh cuộn thay đổi |
| `["Down"]`, `["Up"]`, `["Enter"]` | Đổi mục trong hộp chọn `<select>` từ `CD` sang `DD` |
| `["End"]`, `["BackSpace"]`, `["Home"]`, `["Delete"]`, `["Left"]`, `["Right"]`, `["space"]` | Chỉnh sửa trực tiếp nội dung `<input>` từ `abc` thành `b ` |
| `["Escape"]`, `["Page_Up"]`, `["ctrl", "s"]` | Trang HTML ghi nhận đúng sự kiện phím `Escape`, `PageUp` và `Ctrl+s` |

Chỉ dùng Ctrl+W khi vẫn nhìn thấy tab gốc. Cần kiểm tra nơi nhận bàn phím sau khi bấm Tab hoặc Shift+Tab.

### Kiểm tra ngoại tuyến trên V2b.4

Chạy `VisualFeedback(True)` trên PNG gốc từ hai job V2b.2. Ở D1, cả năm ảnh đều có mục tiêu cho ô tìm kiếm, liên kết quy chế và liên kết mở phiếu. Ở D4, cả 17 ảnh có đủ ba ô nhập, nút chuyển trang và nút lưu. Nhiều ảnh cùng một bố cục nên đây là phép thử hồi quy. Khi đổi bố cục, [kiểm thử ảnh tự tạo](tests/test_targets.py) kiểm tra thêm tâm ô sau khi điền, khung bảng nhạt và nhiễu màu ở viền chữ.

Trong job `v2b4-http-d1-plan`, ảnh bước 11 gom nút xác nhận và liên kết quay lại thành một liên kết duy nhất. Vì vậy cảnh báo dựa trên nút bấm đã bỏ sót thao tác lặp. Sau khi tách nền màu đặc khỏi chữ liên kết, phát lại ảnh ở bước 11, 12, 14 và 15 đã nhận diện được hai mục riêng và báo nguy cơ gửi trùng ở vị trí cũ. Ảnh lưu trong job này đã có nhãn. Phép thử đó không thay thế kiểm tra log của lần chạy mới.

### Thiết kế thử nghiệm cho Potato

**Bản đầu.** Giữ ảnh gốc sau thao tác. Dùng code so với ảnh ngay trước đó ở cùng kích thước và cùng phiên desktop. Gửi thêm vùng thay đổi quan sát được và thao tác đã thực thi trong phản hồi tool. Khi ảnh cũ mất hiệu lực hoặc lệnh bị từ chối, báo thiếu dữ liệu hoặc chưa thực thi. Không tính đó là một lần click vô hiệu.

Trong lượt model kế tiếp, yêu cầu xác định thứ thực sự thay đổi trước khi đối chiếu với mục tiêu. Ví dụ, nếu vừa nhập số hiệu mà chữ mới xuất hiện ở ô tỷ suất, cần sửa ô bị ghi nhầm rồi chọn lại ô số hiệu. Chỉ thay nội dung khi đã xác nhận đúng ô và biết giá trị cần khôi phục. Tọa độ vùng thay đổi tự nó không cho biết tên trường.

**Khi nghi lặp.** Nếu hai thao tác tương tự liên tiếp không tạo thay đổi liên quan, nhắc kiểm tra lại vị trí hoặc thử cách khác. Hai lần là ngưỡng thử. Giữ khả năng chờ trang tải. Di chuyển chuột, đồng hồ và dấu nháy có thể gây nhiễu, còn một thay đổi rất nhỏ vẫn có thể là dấu hiệu chuyển ô. Không tự gửi lại lệnh lưu, duyệt hoặc tự kết thúc bài vì ảnh giống nhau.

**Cách kiểm chứng.** Phát lại ảnh cũ trước để đo cảnh báo đúng và nhầm. Dùng thêm biểu mẫu mới có đổi vị trí ô, tải chậm, con trỏ nháy và thao tác gõ nối hợp lệ. Phát lại chỉ kiểm tra tín hiệu cảnh báo. Muốn đo khả năng tự sửa, so sánh V2b.2 với bản thêm phản hồi ảnh, sau đó mới bật thêm nhắc đổi cách. Giữ cùng V Swift, cấu hình và giới hạn 20 lượt, chạy lặp theo cặp nếu quota cho phép. Đếm số trường lưu đúng, lần sửa thành công, thao tác lặp vô ích, cảnh báo nhầm, token và thời gian. Báo riêng timeout. Chỉ giữ thay đổi nếu giúp hoàn thành đúng hơn hoặc giảm lặp mà vẫn giữ kết quả và không tăng thao tác sai.
