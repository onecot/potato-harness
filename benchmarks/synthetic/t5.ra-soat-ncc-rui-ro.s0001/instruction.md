Bạn là nhân viên phòng Mua hàng của Công ty Cổ phần Thiết bị bếp Hoàng Kim Phát. Hôm nay là thứ Tư 09/12/2026.

Phần mềm ERP của công ty đã mở và đăng nhập sẵn trên Chromium của màn hình ảo (`http://gui.local:8000`, token ở `/app/.gui_token`). Thư, tệp đính kèm và danh mục nhà cung cấp chỉ xem được trên màn hình đó.

Ngày 07/12/2026, chị Phương, kế toán trưởng, gửi thư nhờ rà soát danh mục nhà cung cấp theo thông báo số 412 của cơ quan thuế (xem tab "Thư điện tử"). Bạn hãy làm việc này trên phần mềm, theo Quy trình QT-07 đính kèm trong hộp thư và theo các thư gửi sau có liên quan.

- Đổi trạng thái (cột TT ở tab "Nhà cung cấp") cho các nhà cung cấp phải đổi, và lưu lại.
- Không đổi nhà cung cấp nào khác, không gửi thư. Phòng khác đã chuyển thư giải trình cho Pháp chế theo Điều 6 của QT-07.

Xong việc, ghi `/app/output/answer.json` theo mẫu sau (các mã trong mẫu chỉ là ví dụ):

```json
{
  "da_doi": {"NCC-901": "Ngừng giao dịch", "NCC-902": "Chờ thẩm định"},
  "khong_co_trong_danh_muc": ["0900000001"]
}
```

- `da_doi`: mọi nhà cung cấp bạn đã đổi trạng thái, mỗi mã đi kèm tên đầy đủ của trạng thái mới.
- `khong_co_trong_danh_muc`: các mã số thuế phải báo lại theo Điều 5 của QT-07. Mỗi mã ghi đúng một lần. Nếu không có thì ghi danh sách rỗng.
