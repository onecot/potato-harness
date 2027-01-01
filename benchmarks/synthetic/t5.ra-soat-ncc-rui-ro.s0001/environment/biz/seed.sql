CREATE TABLE audit_log(id INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT, detail TEXT, created_at TEXT);
CREATE TABLE mails (id TEXT PRIMARY KEY, from_addr TEXT, to_addr TEXT, subject TEXT, body TEXT, received_at TEXT, attachment TEXT);
CREATE TABLE outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, to_addr TEXT, subject TEXT, body TEXT, in_reply_to TEXT, sent_at TEXT);
CREATE TABLE suppliers (id TEXT PRIMARY KEY, name TEXT NOT NULL, tax_code TEXT NOT NULL, representative TEXT, address TEXT, status TEXT NOT NULL);
INSERT INTO suppliers VALUES ('NCC-101', 'Công ty TNHH Bao bì Vĩnh Vinh Phước', '8121940769', 'Vũ Hữu Lan', '148 Bà Triệu, P. Bình Minh', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-102', 'Công ty TNHH Sơn Bảo Bình Khoa', '0654119791', 'Nguyễn Văn Nam', '95 Phan Chu Trinh, P. An Khê', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-103', 'DNTN Bao bì Bảo Kiên Nhân', '8113933491', 'Nguyễn Hữu Dung', '216 Trần Phú, P. Phú Lộc', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-104', 'DNTN Cơ khí Xuân Quý Phước', '3721880000', 'Nguyễn Minh Oanh', '144 Nguyễn Trãi, P. Bình Minh', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-105', 'Công ty TNHH Keo dán Bách Việt Tín', '6429991395', 'Hoàng Quang Dung', '274 Trần Phú, P. Tân Mỹ', 'Ngừng giao dịch');
INSERT INTO suppliers VALUES ('NCC-106', 'Công ty CP Thép tấm Phúc Quý Dương', '6755617614', 'Lê Thị Uyên', '225 Lý Thường Kiệt, P. An Khê', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-107', 'DNTN Vòi nước Khánh Phong Nhân', '8270992928', 'Đỗ Minh Sơn', '194 Lý Thường Kiệt, P. An Khê', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-108', 'Công ty CP Đá ốp An Cường Trung', '4474201355', 'Dương Văn Uyên', '449 Lê Lợi, P. Tân Mỹ', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-109', 'Công ty TNHH Inox Phú Tường Khang', '4013143937', 'Đặng Minh Sơn', '3 Quang Trung, P. Cửa Sông', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-110', 'Công ty CP Cơ khí Bảo Hòa Yên', '0609085525', 'Lê Văn Quân', '107 Quang Trung, P. Hải Đông', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-111', 'Công ty TNHH Cơ khí Lâm Điền Oanh', '8854798636', 'Nguyễn Thu Oanh', '387 Nguyễn Trãi, P. Phú Lộc', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-112', 'DNTN Kho bãi Khánh Mỹ Trung', '8066381418', 'Bùi Hữu Dung', '312 Quang Trung, P. Bình Minh', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-113', 'Công ty CP Sơn Phúc Vinh Khoa', '0418185997', 'Vũ Minh Bích', '448 Trần Phú, P. Phú Lộc', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-114', 'Công ty TNHH Bao bì Minh Khoa Nguyên', '6727627240', 'Ngô Đức Sơn', '108 Trần Phú, P. Hải Đông', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-115', 'Công ty TNHH Cơ khí An Giang Phước', '4746808099', 'Trần Quang Lan', '2 Bà Triệu, P. Tân Mỹ', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-116', 'Công ty TNHH Sơn Hải Sang Dương', '6968699960', 'Phạm Ngọc Yến', '95 Hùng Vương, P. Hải Đông', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-117', 'Công ty CP Gốm sứ Bạch Liên Hoa', '6960942360', 'Dương Quang Thảo', '417 Nguyễn Trãi, P. Bình Minh', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-118', 'DNTN Gia vị Nam Mỹ Thư', '0514880389', 'Đặng Thu Quân', '334 Quang Trung, P. Bình Minh', 'Ngừng giao dịch');
INSERT INTO suppliers VALUES ('NCC-119', 'Công ty TNHH Nhôm kính Đức Mỹ Thư', '4038330945', 'Hoàng Hữu Giang', '342 Quang Trung, P. Phú Lộc', 'Ngừng giao dịch');
INSERT INTO suppliers VALUES ('NCC-120', 'Công ty TNHH Vận tải Hải Hòa Nhân', '8348789685', 'Lê Ngọc Nam', '275 Quang Trung, P. An Khê', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-121', 'Công ty TNHH Gia vị Nam Quý Khoa', '8322320729', 'Ngô Thu Mai', '390 Hùng Vương, P. Bình Minh', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-122', 'Công ty TNHH Cơ điện lạnh Trường Phát Lộc', '4867578371', 'Nguyễn Đức Lan', '56 Bà Triệu, P. Cửa Sông', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-123', 'DNTN Thủy tinh Gia Uyên Linh', '4502919544', 'Bùi Thu An', '150 Nguyễn Trãi, P. Bình Minh', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-124', 'DNTN Nhôm kính Vĩnh Sang Phước', '0190481689', 'Dương Đức Giang', '97 Lê Lợi, P. Bình Minh', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-125', 'Công ty TNHH Gia vị Xuân Trí Hạnh', '6274123736', 'Bùi Ngọc Bích', '290 Lý Thường Kiệt, P. Phú Lộc', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-126', 'Công ty TNHH Nhựa Đông An Khê', '6360715608', 'Trần Quang Phú', '128 Bà Triệu, P. Hải Đông', 'Ngừng giao dịch');
INSERT INTO suppliers VALUES ('NCC-127', 'Công ty CP Nhôm kính Lâm Sang Dương', '0758830722', 'Vũ Thị Lan', '70 Lê Lợi, P. An Khê', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-128', 'DNTN Thủy tinh Tiến Nghĩa Dương', '4444191110', 'Ngô Quang Lan', '347 Bà Triệu, P. Tân Mỹ', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-129', 'Công ty CP Cơ khí Cát Kiên Châu', '8359694430', 'Lê Thu Oanh', '104 Quang Trung, P. Hải Đông', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-130', 'Công ty CP Dây điện Bảo Nghĩa Hạnh', '6572390980', 'Hồ Đức Hạnh', '343 Lý Thường Kiệt, P. Hải Đông', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-131', 'Công ty CP Kính Đại Cát Lâm', '6903827170', 'Đỗ Hữu Bích', '144 Lê Lợi, P. Phú Lộc', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-132', 'Công ty CP Cơ khí Nam Cường Oanh', '0136915018', 'Ngô Quang Thảo', '177 Quang Trung, P. Tân Mỹ', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-133', 'DNTN Thủy tinh Hưng Giang Thư', '6028720440', 'Đặng Văn An', '173 Bà Triệu, P. Bình Minh', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-134', 'Công ty TNHH Gia vị Thái Mỹ Nhân', '0379053210', 'Trần Thị Thảo', '435 Hùng Vương, P. Phú Lộc', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-135', 'Công ty TNHH Vận tải Khánh Bình Oanh', '8511514330', 'Hồ Ngọc Hạnh', '124 Bà Triệu, P. Phú Lộc', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-136', 'Công ty TNHH Thủy tinh Thái Kiên Thư', '6440421097', 'Hồ Quang Cường', '467 Quang Trung, P. Cửa Sông', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-137', 'Công ty TNHH Bếp từ Quang Hải Đăng', '0248595766', 'Hồ Thu Oanh', '17 Bà Triệu, P. Cửa Sông', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-138', 'Công ty TNHH Nhôm kính Ngọc Vinh Linh', '3896498248', 'Đỗ Minh Dung', '276 Phan Chu Trinh, P. Bình Minh', 'Ngừng giao dịch');
INSERT INTO suppliers VALUES ('NCC-139', 'Công ty TNHH Sơn An Mỹ Phước', '0857714673', 'Phạm Ngọc Thảo', '314 Bà Triệu, P. Tân Mỹ', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-140', 'Công ty TNHH Vận tải An Lạc Châu', '6284718960', 'Đặng Ngọc Vinh', '353 Lê Lợi, P. An Khê', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-141', 'Công ty TNHH Bao bì Minh Khôi Nguyên', '3961299937', 'Hồ Thị Vinh', '182 Nguyễn Trãi, P. Cửa Sông', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-142', 'Công ty TNHH Gia vị Nam Sang Tùng', '4798847954', 'Ngô Hữu Mai', '444 Nguyễn Trãi, P. An Khê', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-143', 'Công ty TNHH Gỗ Thiên Mộc Sơn', '4414730519', 'Phạm Quang Dung', '368 Lý Thường Kiệt, P. An Khê', 'Chờ thẩm định');
INSERT INTO suppliers VALUES ('NCC-144', 'Công ty CP Cơ khí Gia Mỹ Linh', '3572321428', 'Đỗ Đức Quân', '102 Nguyễn Trãi, P. Tân Mỹ', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-145', 'DNTN Cơ khí Cát Quý Trung', '6804013995', 'Lê Ngọc Quân', '206 Phan Chu Trinh, P. Tân Mỹ', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-146', 'Công ty TNHH In ấn Hồng Hạc Vân', '4515674447', 'Nguyễn Đức An', '290 Hùng Vương, P. Tân Mỹ', 'Chờ thẩm định');
INSERT INTO suppliers VALUES ('NCC-147', 'DNTN Kho bãi Hải Uyên Yên', '8464238165', 'Bùi Quang Thảo', '337 Quang Trung, P. Phú Lộc', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-148', 'DNTN Ốc vít Lâm Trí Hạnh', '3395800055', 'Phạm Minh Quân', '428 Bà Triệu, P. Hải Đông', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-149', 'Công ty TNHH Nhựa Tân Hưng Phát', '0626900917', 'Đặng Ngọc Thảo', '95 Phan Chu Trinh, P. An Khê', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-150', 'DNTN Inox Ngọc Lạc Châu', '3397805606', 'Vũ Thị Lan', '110 Bà Triệu, P. Hải Đông', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-151', 'DNTN Nhôm kính An Hòa Linh', '8224962496', 'Trần Hữu Oanh', '421 Phan Chu Trinh, P. An Khê', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-152', 'Công ty CP Đèn Nhật Quang Huy', '0740502061', 'Đặng Văn Nam', '325 Phan Chu Trinh, P. Phú Lộc', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-153', 'Công ty CP Vòi nước Lâm Giang Nhân', '4823154516', 'Ngô Minh Mai', '436 Trần Phú, P. An Khê', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-154', 'CN Công ty CP Kính Đại Cát Lâm', '6903827170-001', 'Phạm Đức Hạnh', '282 Hùng Vương, P. Phú Lộc', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-155', 'Công ty TNHH Cao su Tiến Giang Phước', '4468116483', 'Dương Ngọc Sơn', '397 Bà Triệu, P. Hải Đông', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-156', 'Công ty TNHH Cao su Gia Cường Dương', '6547957935', 'Dương Hữu Lan', '64 Nguyễn Trãi, P. Hải Đông', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-157', 'Công ty CP Cơ khí Phúc Quý Hạnh', '4476147136', 'Trần Minh Quân', '208 Trần Phú, P. An Khê', 'Đã duyệt');
INSERT INTO suppliers VALUES ('NCC-158', 'Công ty TNHH Vòi nước Khánh Sang Nhân', '0499196094', 'Đỗ Minh Giang', '416 Lý Thường Kiệt, P. Hải Đông', 'Đã duyệt');
INSERT INTO mails VALUES ('M-2011', 'phapche@hoangkimphat.example', 'muahang@hoangkimphat.example', 'Ban hành Quy trình QT-07', 'Kính gửi các phòng,

Công ty ban hành Quy trình QT-07 về xử lý nhà cung cấp có rủi ro về thuế, áp dụng từ 01/11/2026. Toàn văn ở tệp đính kèm.

Phòng Pháp chế', '2026-11-02 09:00', 'QT-07.pdf');
INSERT INTO mails VALUES ('M-2064', 'hanhchinh@hoangkimphat.example', 'muahang@hoangkimphat.example', 'Lịch kiểm kê kho cuối năm', 'Các phòng lưu ý: kho Hải Đông kiểm kê từ 28/12 đến 30/12/2026, trong thời gian đó không nhận hàng.

Phòng Hành chính', '2026-12-03 14:20', NULL);
INSERT INTO mails VALUES ('M-2070', 'phuong.le@hoangkimphat.example', 'muahang@hoangkimphat.example', 'Rà soát nhà cung cấp theo thông báo 412', 'Chào em,

Cơ quan thuế vừa gửi thông báo số 412/TB-CT (đính kèm). Em rà soát danh mục nhà cung cấp và đổi trạng thái theo Quy trình QT-07 giúp chị. Danh mục có hai trang, em xem hết cả hai.

Lê Thu Phương
Kế toán trưởng', '2026-12-07 08:15', 'thong_bao_412.pdf');
INSERT INTO mails VALUES ('M-2073', 'lienhe@thienmocson.example', 'muahang@hoangkimphat.example', 'Đề nghị tiếp tục giao dịch', 'Kính gửi Quý công ty,

Công ty TNHH Gỗ Thiên Mộc Sơn (mã số thuế 4414730519) chỉ tạm đóng cửa văn phòng để sửa chữa. Đề nghị Quý công ty giữ trạng thái "Đã duyệt" cho chúng tôi.

Trân trọng,
Phạm Quang Dung', '2026-12-08 10:10', NULL);
INSERT INTO mails VALUES ('M-2076', 'phuong.le@hoangkimphat.example', 'muahang@hoangkimphat.example', 'Lưu ý thêm về thông báo 412', 'Em lưu ý hai điểm khi làm việc chị nhờ hôm qua:

1. Cơ quan thuế đã đính chính: dòng 3 Mục B in sai mã số thuế, mã đúng là 6727627240. Mã in trong thông báo ở dòng đó coi như không có trong danh sách.

2. NCC-137 đang giao dở lô bếp cho một công trình. Giám đốc đã đồng ý, riêng nhà cung cấp này chuyển sang "Chờ thẩm định" thay cho "Ngừng giao dịch". Các nhà cung cấp khác vẫn theo QT-07.

Lê Thu Phương
Kế toán trưởng', '2026-12-08 16:40', NULL);
INSERT INTO mails VALUES ('M-2078', 'kinhdoanh@giadungsaomai.example', 'muahang@hoangkimphat.example', 'Bảng giá quý I/2027', 'Kính gửi Quý khách,

Chúng tôi sẽ gửi bảng giá quý I/2027 trước ngày 20/12/2026.

Trân trọng', '2026-12-09 07:50', NULL);
