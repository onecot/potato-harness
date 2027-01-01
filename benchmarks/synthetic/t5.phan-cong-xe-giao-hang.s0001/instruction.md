Bạn là điều phối viên của Công ty TNHH Vận tải Lạnh Bạch Đằng.

Hãy lập kế hoạch phân công xe tối ưu cho các chuyến giao hàng ngày **15/10/2026** dựa trên các tệp trong `/app/files/`:

- `/app/files/doi_xe.csv`: danh sách xe và thông số tải trọng, nhiệt độ, đơn giá/km, phí xuất bãi, giới hạn thời gian và số chuyến;
- `/app/files/chuyen_hang.csv`: danh sách các chuyến giao hàng trong ngày;
- `/app/files/thong_bao_van_hanh.txt`: thông báo điều chỉnh vận hành ngày 15/10/2026;
- `/app/files/quy_che_phan_cong.pdf`: Quy chế số 09/QC-ĐH quy định toàn bộ ràng buộc cứng và hàm chi phí ngày cần cực tiểu hóa.

Hãy tìm một phương án phân công **hợp lệ mọi ràng buộc** và có **tổng chi phí ngày nhỏ nhất** (nếu có nhiều phương án cùng đạt chi phí nhỏ nhất, chỉ cần nộp một phương án). Ghi kết quả vào `/app/output/ke_hoach.json` (mã UTF-8) đúng định dạng:

```json
{
  "phan_cong": [
    {"ma_chuyen": "CH-01", "ma_xe": "XE-02"}
  ],
  "tong_chi_phi": 1234000,
  "xe_su_dung": 4
}
```

Trong đó:
- `phan_cong`: danh sách các cặp `ma_chuyen` – `ma_xe`, mỗi chuyến còn hiệu lực xuất hiện đúng một lần (thứ tự tùy ý);
- `tong_chi_phi`: tổng chi phí ngày của phương án nộp (số nguyên đồng);
- `xe_su_dung`: số xe khác nhau có ít nhất một chuyến được giao (số nguyên).

Không sửa, thêm hay xóa tệp trong `/app/files/`.

Hôm nay là ngày 14/10/2026.
