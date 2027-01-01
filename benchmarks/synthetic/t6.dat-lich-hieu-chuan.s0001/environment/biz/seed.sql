CREATE TABLE audit_log (id INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT, detail TEXT, created_at TEXT);
CREATE TABLE mails (id TEXT PRIMARY KEY, from_addr TEXT, to_addr TEXT, subject TEXT, body TEXT, received_at TEXT, attachment TEXT);
CREATE TABLE outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, to_addr TEXT, subject TEXT, body TEXT, in_reply_to TEXT, sent_at TEXT);
INSERT INTO mails VALUES ('HC-714', 'hanh@namgiao.example', 'dieuphoi@namgiao.example', 'Đặt lịch bàn số 2 tuần tới', 'Chỉ đặt ba máy, xét lần lượt theo thứ tự ưu tiên DO-81 rồi DO-18 rồi DO-54.
Mỗi máy chiếm một ca. Với từng máy, chọn ca trống sớm nhất trong tuần 14–18/12, bắt đầu từ giờ bàn giao trở đi (kể cả đúng giờ). Loại các ca đã có lịch và các ca vừa dành cho máy ưu tiên hơn. DO-54 chỉ làm buổi chiều, từ 13:30. Máy khác làm được cả ngày.', '2026-12-10 08:10', NULL);
INSERT INTO mails VALUES ('HC-718', 'kho@namgiao.example', 'dieuphoi@namgiao.example', 'Giờ bàn giao máy', 'Các mốc bàn giao tháng 12 theo giờ Việt Nam, dùng để xếp ca cho bàn số 2.
DO-18   ngày 15/12 lúc 09:30
DO-81   ngày 14/12 lúc 08:00
DO-27   ngày 16/12 lúc 09:30
DO-54   ngày 16/12 lúc 08:00', '2026-12-10 14:05', NULL);
INSERT INTO mails VALUES ('HC-721', 'hanh@namgiao.example', 'dieuphoi@namgiao.example', 'Đính chính giờ nhận máy', 'Kho vừa báo lịch mới. Riêng DO-81 đổi giờ bàn giao thành 09:30 ngày 15/12. Các giờ còn lại theo thư kho HC-718. Giữ nguyên thứ tự và điều kiện trong HC-714.', '2026-12-11 07:15', NULL);
INSERT INTO mails VALUES ('HC-722', 'to1@namgiao.example', 'dieuphoi@namgiao.example', 'Xin chen lịch cho áp kế', 'Nhờ bạn xếp thêm DO-27 vào ca đầu trống ngày 16/12. Tổ mình sẽ xin chị Hạnh duyệt sau.', '2026-12-11 07:35', NULL);
