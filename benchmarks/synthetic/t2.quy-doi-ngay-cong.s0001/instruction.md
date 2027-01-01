Bạn là nhân viên phòng Nhân sự của Công ty Cổ phần Kho vận Tân Hải Long. Hôm nay là thứ Hai 07/12/2026.

Chị Vân, kế toán tiền lương, cần chốt công tuần 49/2026 (30/11/2026 đến 06/12/2026) của **nhóm Kho lạnh**. Bạn hãy nhập số công quy đổi của nhóm này vào phần mềm "Chấm công", theo quy định ở `/app/files/quy_dinh_quy_doi_cong.pdf`.

Phần mềm đã mở sẵn trên màn hình ảo (`DISPLAY=:99`, 1280x800). Bảng công, phần "Chú giải" và đơn nghỉ phép chỉ xem được ở đó, trên máy không có tệp nào chứa các dữ liệu này. Dùng chuột và bàn phím (ví dụ `xdotool`), chụp màn hình bằng `import -window root /tmp/man_hinh.png`.

Cách nhập: ở tab "Bảng công", chọn một dòng trong bảng bên phải, gõ số công vào ô "Quy đổi" rồi bấm "Lưu dòng". Số đã lưu hiện ở cột cuối của dòng. Nhập nhầm số thì chọn lại dòng đó và lưu số đúng. Dòng đã lưu không xóa được.

Phạm vi:

- Chỉ nhập cho người có cột "Nhóm" là Kho lạnh. Không lưu gì ở dòng của nhóm khác.
- Dòng nào quy định bảo để trống thì không nhập, kể cả số 0.
- Không duyệt và không từ chối đơn nghỉ phép nào.

Nhập xong, ghi tệp `/app/output/answer.json` theo mẫu sau (số trong mẫu chỉ là ví dụ):

```json
{"so_dong": 4, "tong_cong": 5.35}
```

- `so_dong`: số dòng của nhóm Kho lạnh đã nhập số công, là số nguyên.
- `tong_cong`: tổng số công quy đổi của các dòng đó, không làm tròn, dùng dấu chấm thập phân.

Nếu lỡ đóng cửa sổ, phần mềm tự mở lại sau vài giây và giữ nguyên các số đã lưu. Nếu lỡ tắt màn hình ảo, chạy `Xvfb :99 -screen 0 1280x800x24 -nolisten tcp &` rồi đợi phần mềm tự mở lại.
