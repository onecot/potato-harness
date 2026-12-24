# Kế hoạch Potato V4.4

Giúp Potato chuyển dữ liệu đã đọc thành quyết định có căn cứ và lưu được kết quả. D3 và D5 cho thấy điểm nghẽn, còn đề khác quy trình sẽ giúp kiểm tra khả năng tổng quát.

## Phạm vi

- D3 cần chọn đúng nhóm tài liệu, sao chép tệp và đối chiếu báo cáo với đầu ra. D5 cần ghép chứng từ theo từng phiếu, xác minh quyết định, rồi lưu và đọc lại trạng thái.
- Quy tắc nghiệp vụ và dữ liệu lấy từ đề của lượt chạy. Đo tính đúng, kết quả thực sự đã lưu và thay đổi ngoài phạm vi.
- Đề xuất giữ V4.3 làm đối chứng, dùng cùng model và trần 30 lượt để đo riêng ảnh hưởng của thay đổi.

## Bằng chứng và hướng thử

D3 đã có bảng dữ liệu theo tệp nhưng chưa chốt nhóm để sao chép. D5 đã đọc ảnh đơn mua và tìm thấy form ghi, nhưng chưa ghép đủ chứng từ để ra quyết định. [Kết quả V4.3](ROADMAP.md)

Đề xuất thử một bước nhỏ bằng `run_python`: lưu một dòng cho mỗi nhóm tài liệu hoặc phiếu, ghi nguồn đã đọc và dữ kiện còn thiếu. Khi một nhóm hoặc phiếu đủ căn cứ, dùng công cụ hiện có để lưu và đọc lại. Cách này thử được giá trị của luồng dữ liệu trước khi mở rộng bộ công cụ.

### Kết quả tìm hiểu

- Phiên `run_python` đã giữ biến giữa các lượt. `read_pdf` và `web_get` trả đường dẫn dữ liệu có thể đọc lại. `copy_files` trả kết quả từng tệp để hỗ trợ đối chiếu sau khi ghi. [Phiên Python](kit/potato/python_session.py) · [Công cụ đọc và ghi](kit/potato/tools.py)
- Một dòng có thể ghi mã phiếu, giá trị đã trích, nguồn của từng giá trị và các trường cần bổ sung. Phân biệt trường đã tìm nhưng thiếu với trường chưa đọc được hoặc đọc còn mơ hồ. Dòng đủ bằng chứng vẫn cần áp quy tắc của đề trước khi ghi.
- Với một phiếu đã có đơn mua, phiếu kho và sổ phân bổ nhưng chưa xác minh được trường cần thiết trong XML hóa đơn, giữ các dữ kiện đã trích và chỉ quay lại tệp XML để bổ sung. Sau khi áp quy tắc và xác minh trạng thái đã lưu, mới đưa kết quả vào báo cáo.

### Đề xuất kiểm chứng

- Dùng hai đề có điểm local để phát hiện hồi quy về xử lý dữ liệu và ghi đầu ra. [Chuyển dữ liệu cũ](kit/tasks/examples/d3.chuyen-du-lieu-cu.s0004/instruction.md) · [Xếp lịch phỏng vấn](kit/tasks/examples/d5.xep-lich-phong-van.s0001/instruction.md)
- Ứng viên giữ riêng để kiểm tra chuyển sang quy trình khác là [khôi phục bản sao lưu](kit/tasks/public/d3.khoi-phuc-sao-luu.s0100/instruction.md) và [chuẩn bị hồ sơ dự thầu từ hộp thư và tệp local](kit/tasks/public/d5.ho-so-du-thau.s0101/instruction.md). Biến thể khác của đề đối chiếu ba bên dùng để kiểm tra cùng mẫu, còn hai ứng viên trên đổi quy trình.

## Hai thử nghiệm đã chọn

- **A · Dùng phiên Python hiện có.** Agent lưu dữ kiện từng mục trong phiên làm việc, tiếp tục dùng công cụ đọc và ghi hiện tại.
- **B · Dùng công cụ quản lý bằng chứng.** Agent cập nhật hoặc truy vấn nhiều mục trong một lần gọi. Công cụ giữ dữ kiện và nguồn trong phạm vi một lượt chạy; các thao tác ghi kết quả dùng đường hiện có.
- Mỗi phương án nằm trong worktree riêng trên cùng mã V4.3. Sau khi kiểm thử ngoại tuyến, đo trên cùng đề D3 và D5, cùng model và trần 30 lượt. So kết quả đã lưu, phạm vi thay đổi, thời điểm ghi và token.
- Nếu vòng đầu có phương án đáng giữ, dùng đề khác quy trình và đề có chấm local để kiểm chứng trước khi chọn bản tiếp theo.

Hai bản thử đã qua kiểm thử ngoại tuyến. A bật `evidence_rows=true` và qua 174 test. B bật `evidence_tool=true` và qua 176 test. Chạy A rồi B với một lượt mỗi đề để tránh hai job cạnh tranh tài nguyên.

## Kết quả vòng đầu

| Phương án | D3 | D5 | Token | Thời gian job |
|---|---|---|---:|---:|
| A | Hết 30 lượt, thiếu báo cáo và tệp sao chép | Hết 30 lượt, thiếu báo cáo, không có thay đổi DB | 584.530 | 6 phút 10 giây |
| B | Hết 30 lượt, thiếu báo cáo và tệp sao chép | Hết 30 lượt, thiếu báo cáo, không có thay đổi DB | 584.247 | 3 phút 52 giây |

Trace A chưa cho thấy agent lưu bảng bằng chứng. B mở công cụ nhưng agent gọi 0 lần. Cả hai giữ nguyên các tệp nguồn đã đối chiếu. Các số đo thời gian và token thuộc các lượt chưa hoàn thành. [Job A](kit/jobs/v44a-public-ab/result.json) · [Job B](kit/jobs/v44b-public-ab/result.json)

Lần khởi chạy đầu dừng trước khi gọi model vì Docker tắt. Hai job ở bảng trên chạy sau khi Docker hoạt động. Cả hai bản thử nằm ở worktree riêng. Chưa có ứng viên để đánh giá trên các đề giữ riêng.
