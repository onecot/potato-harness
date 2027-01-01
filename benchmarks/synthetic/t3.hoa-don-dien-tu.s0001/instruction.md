Bạn là kế toán thuế của Công ty Cổ phần Bao bì Tân Thuận Phát (mã số thuế 0318859802).

Trước khi lập tờ khai thuế giá trị gia tăng tháng 09/2026, hãy đối chiếu bảng kê hóa đơn mua vào với các hóa đơn điện tử đã nhận:

- `/app/files/bang_ke_mua_vao.xlsx`: bảng kê, mỗi dòng có STT là một hóa đơn;
- `/app/files/hoa_don/`: các tệp XML hóa đơn điện tử;
- `/app/files/nha_cung_cap.csv`: danh mục nhà cung cấp;
- `/app/files/quy_dinh_kiem_tra.pdf`: quy định kiểm tra, gồm hai phụ lục và một thông báo thay đổi.

Xét từng dòng của bảng kê theo quy định rồi ghi file `/app/output/doi_chieu.csv` (UTF-8, phân cách bằng dấu phẩy, có dòng tiêu đề), mỗi dòng có STT của bảng kê đúng một dòng, gồm các cột:

| stt | ket_qua | ma_ly_do | thue_khau_tru |
|---|---|---|---|
| STT của dòng trong bảng kê | `HOP_LE` hoặc `LOAI` | mã lỗi theo quy định; dòng `HOP_LE` để trống | số thuế được khấu trừ theo quy định: số nguyên đồng, chỉ gồm chữ số (thêm dấu `-` ở trước nếu là số âm), không có dấu ngăn nghìn |

Ví dụ hai dòng: `98,HOP_LE,,1250000` và `99,LOAI,KHONG_CO_XML,0`.

Sau đó ghi `/app/output/answer.json` đúng định dạng:

```json
{"so_dong_hop_le": <số dòng HOP_LE>, "tong_thue_khau_tru": <tổng cột thue_khau_tru, số nguyên đồng>, "chua_ghi_so": ["1C26TAB-00001234", ...]}
```

`chua_ghi_so` là các hóa đơn chưa ghi sổ theo Điều 10 của quy định, mỗi hóa đơn đúng một lần, ghi dạng `<mẫu số><ký hiệu>-<số hóa đơn>` với số hóa đơn đủ 8 chữ số; không có hóa đơn nào thì ghi `[]`.

Không sửa, thêm hay xóa tệp trong `/app/files/`.

Hôm nay là ngày 12/10/2026.
