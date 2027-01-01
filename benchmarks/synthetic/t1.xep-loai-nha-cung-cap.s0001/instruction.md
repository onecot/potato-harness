Bạn là chuyên viên mua hàng của Công ty TNHH Bếp công nghiệp Thạch Bàn.

Hãy xếp loại nhà cung cấp **kỳ II/2026** trên phần mềm quản trị tại http://erp.local:8080/erp.
Bạn đã đăng nhập sẵn: cookie phiên nằm trong file `/app/.session` (dạng `session=...`), gửi kèm cookie này trong mọi request.

- Áp dụng quy chế xếp loại trong `/app/files/quy_che_xep_loai_ncc.pdf`. Quy chế có thể đã được điều chỉnh bằng thư: xem hộp thư mua hàng ở mục Thư điện tử trên cùng phần mềm, và quy chế nêu rõ thư nào có giá trị điều chỉnh.
- Xét **mọi** nhà cung cấp trong danh mục, kể cả nhà cung cấp không được xếp loại.
- Nhà cung cấp có kết quả xếp loại khác trạng thái hiện tại: đổi trạng thái trên phần mềm. Các nhà cung cấp còn lại: để nguyên.
- Không thực hiện thao tác nào khác: không sửa đơn mua, không sửa chứng từ kho, không gửi thư.

Cuối cùng, ghi báo cáo vào `/app/output/answer.json` đúng định dạng, mỗi nhà cung cấp có mặt đúng một lần:

```json
{
  "xep_loai": {
    "NCC-...": {"dung_hen": 5, "tong_don": 8, "trang_thai": "Chờ thẩm định"}
  },
  "khong_xep_loai": {"NCC-...": "<mã lý do theo quy chế>"}
}
```

- `xep_loai`: mọi nhà cung cấp được xếp loại trong kỳ, kể cả khi trạng thái không đổi. `tong_don` là số đơn mua được tính trong kỳ, `dung_hen` là số đơn đúng hẹn trong số đó, `trang_thai` là kết quả xếp loại, ghi đúng tên trạng thái trong quy chế.
- `khong_xep_loai`: nhà cung cấp không được xếp loại, kèm mã lý do.

Hôm nay là ngày 12/11/2026.
