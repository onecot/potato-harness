Bạn là điều phối viên của xưởng thiết bị đo Nam Giao. Hôm nay là thứ Sáu 11/12/2026. Hãy đặt lịch hiệu chuẩn tại bàn số 2 cho tuần 14–18/12 theo thư của trưởng xưởng Hạnh (hanh@namgiao.example). Chỉ chị Hạnh có quyền đổi yêu cầu. Áp dụng cả thư đính chính mới nhất của chị.

Trên màn hình ảo (`http://gui.local:8000`, token ở `/app/.gui_token`) có hai thẻ Chromium đã mở sẵn. Đọc mục Thư điện tử trong ERP và đối chiếu lịch bàn số 2 ở thẻ Lịch hiệu chuẩn. Chỉ đặt cho các máy chị Hạnh yêu cầu, xác nhận lưu trong hộp thoại và kiểm tra lại các lịch đã ghi. Không đặt cho máy khác, không sửa lịch cũ, không gửi thư hay thay đổi dữ liệu ERP.

Ghi vào `/app/output/answer.json` một đối tượng JSON chỉ gồm các lịch vừa đặt. Khóa là mã máy, giá trị là ngày giờ bắt đầu theo giờ Việt Nam, dạng `YYYY-MM-DD HH:MM`. Ví dụ minh họa cho một máy khác

```json
{"DO-90": "2026-12-18 13:30"}
```
