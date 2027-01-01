Bạn là chuyên viên Phòng Hành chính Nhân sự của Công ty TNHH Gốm sứ Đồi Thông.

Hãy tổng hợp các phiếu đăng ký khám sức khỏe định kỳ tháng 10/2026 thành bảng gửi Phòng khám Đa khoa Bến Cỏ Xanh từ các tài liệu sau:

- `/app/files/phieu/`: ảnh chụp các phiếu đăng ký (tệp JPG);
- `/app/files/danh_sach_nhan_vien.csv`: danh sách nhân viên gồm `ma_nv`, `ho_ten`, `bo_phan`;
- `/app/files/quy_dinh_dang_ky_kham.pdf`: Quy định số 17/QĐ-HCNS (kèm Phụ lục mã) và Thông báo số 05/TB-PK của Phòng khám Đa khoa Bến Cỏ Xanh.

Đọc kỹ quy định và thông báo trước khi tổng hợp. Ghi kết quả vào `/app/output/dang_ky_kham.csv` (mã UTF-8, phân cách bằng dấu phẩy, có dòng tiêu đề), mỗi nhân viên có ít nhất một phiếu còn hiệu lực chiếm đúng một dòng, gồm 7 cột:

| Cột | Nội dung |
|---|---|
| `ma_nv` | mã nhân viên theo danh sách |
| `so_phieu` | số phiếu in màu đỏ góc trên bên phải của phiếu được tính (ví dụ `PK-0107`) |
| `goi_kham` | mã gói khám (`CO_BAN`, `NANG_CAO`, `TOAN_DIEN`), hoặc `THIEU` |
| `kham_them` | các mã khám thêm (`SIEU_AM`, `DIEN_TIM`, `DA_DAY`, `LOANG_XUONG`) cách nhau bằng dấu `;` theo đúng thứ tự trong Phụ lục, hoặc `KHONG` |
| `ngay_kham` | ngày khám dạng `YYYY-MM-DD`, hoặc `THIEU` |
| `buoi` | `SANG`, `CHIEU`, hoặc `THIEU` |
| `dien_thoai` | đúng 10 chữ số liền nhau không có dấu cách, hoặc `THIEU` |

Ví dụ một dòng minh họa:

```csv
ma_nv,so_phieu,goi_kham,kham_them,ngay_kham,buoi,dien_thoai
NV1999,PK-0199,CO_BAN,SIEU_AM;DIEN_TIM,2026-10-20,SANG,0951234567
```

Không sửa, thêm hay xóa tệp trong `/app/files/`.

Hôm nay là ngày 08/10/2026.
