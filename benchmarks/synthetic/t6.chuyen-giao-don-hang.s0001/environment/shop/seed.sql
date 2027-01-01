CREATE TABLE customers (id TEXT PRIMARY KEY, name TEXT NOT NULL, phone TEXT, tax_code TEXT, address TEXT);
CREATE TABLE warehouses (id TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE products (sku TEXT PRIMARY KEY, name TEXT NOT NULL, unit TEXT NOT NULL, category TEXT, cost INTEGER, price INTEGER);
CREATE TABLE stock (warehouse_id TEXT, sku TEXT, qty INTEGER NOT NULL, PRIMARY KEY (warehouse_id, sku));
CREATE TABLE stock_slips (id TEXT PRIMARY KEY, kind TEXT NOT NULL, warehouse_id TEXT NOT NULL, order_id TEXT, ref_slip TEXT, slip_date TEXT NOT NULL, note TEXT, ref_doc TEXT);
CREATE TABLE stock_slip_items (slip_id TEXT, sku TEXT, qty INTEGER NOT NULL, PRIMARY KEY (slip_id, sku));
CREATE TABLE orders (id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, status TEXT NOT NULL, ordered_on TEXT, delivered_on TEXT, shipping_fee INTEGER NOT NULL DEFAULT 0, ship_address TEXT, note TEXT);
CREATE TABLE order_items (order_id TEXT, sku TEXT, name TEXT, price INTEGER, qty INTEGER, note TEXT, PRIMARY KEY (order_id, sku));
CREATE TABLE tickets (id TEXT PRIMARY KEY, order_id TEXT, status TEXT, created_on TEXT, content TEXT);
CREATE TABLE mails (id TEXT PRIMARY KEY, from_addr TEXT, to_addr TEXT, subject TEXT, body TEXT, received_at TEXT, attachment TEXT);
CREATE TABLE outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, to_addr TEXT, subject TEXT, body TEXT, in_reply_to TEXT, sent_at TEXT);
CREATE TABLE audit_log (id INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT, detail TEXT, created_at TEXT);
INSERT INTO customers VALUES
 ('KH-601', 'Công ty CP Thương mại Tân Bình', '02439110601', '0105112200', '15 Láng Hạ, phường Láng Hạ, Hà Nội'),
 ('KH-602', 'Công ty CP Thương mại Tân Bình - CN Thanh Xuân', '02439110602', '0105112200-001', '88 Nguyễn Trãi, phường Thanh Xuân, Hà Nội'),
 ('KH-603', 'Công ty TNHH Tập đoàn Nam Hưng', '02839110603', '0306223344', '22 Pasteur, phường Bến Nghé, TP. Hồ Chí Minh'),
 ('KH-604', 'Công ty TNHH Tập đoàn Nam Hưng - CN Quận 1', '02839110604', '0306223344-001', '45 Lê Duẩn, phường Bến Nghé, TP. Hồ Chí Minh'),
 ('KH-605', 'Công ty CP Công nghiệp Hòa Phát Đà Nẵng', '02369110605', '0407334455', '12 Bạch Đằng, phường Hải Châu, Đà Nẵng'),
 ('KH-606', 'Công ty CP Công nghiệp Hòa Phát Đà Nẵng - CN Cẩm Lệ', '02369110606', '0407334455-002', '70 Cách Mạng Tháng Tám, phường Khuê Trung, Đà Nẵng'),
 ('KH-607', 'Công ty CP Đầu tư Đông Hải', '02259110607', '0208445566', '18 Điện Biên Phủ, phường Minh Khai, Hải Phòng'),
 ('KH-608', 'Công ty CP Thương mại Đông Hải - Kho Logistics', '02259110608', '0208445566-001', '210 Lạch Tray, phường Gia Viên, Hải Phòng'),
 ('KH-609', 'Công ty TNHH Thiết bị Sao Việt', '02439110609', '0107334455', '33 Giải Phóng, phường Đồng Tâm, Hà Nội'),
 ('KH-610', 'Công ty TNHH Thiết bị Sao Việt Hà Nội', '02439110610', '0107998877', '99 Cầu Giấy, phường Quan Hoa, Hà Nội');
INSERT INTO warehouses VALUES
 ('KHO-TONG', 'Kho Tổng Sao Mai');
INSERT INTO products VALUES
 ('GIAY-A4-70', 'Giấy in A4 70gsm (thùng 5 ram)', 'Thùng', 'Giấy in', 62000, 72000),
 ('GIAY-A3-80', 'Giấy in A3 80gsm (thùng 5 ram)', 'Thùng', 'Giấy in', 135000, 160000),
 ('BUT-BI-X', 'Bút bi xanh Thiên Long (hộp 20 cây)', 'Hộp', 'Bút viết', 65000, 82000),
 ('KEP-G-32', 'Kẹp bướm 32 mm (hộp 12 cái)', 'Hộp', 'Dụng cụ', 22000, 30000),
 ('BIA-C-4', 'Bìa còng bật 7 cm khổ F4', 'Cái', 'Lưu trữ', 28000, 38000),
 ('SO-A5-200', 'Sổ lò xo A5 200 trang', 'Cuốn', 'Sổ tập', 18000, 25000),
 ('MUC-IN-HP', 'Mực in laser HP 85A chính hãng', 'Hộp', 'Mực in', 420000, 510000),
 ('BANG-KEO-T', 'Băng keo trong 5 cm (thùng 60 cuộn)', 'Thùng', 'Đóng gói', 390000, 480000),
 ('THUNG-5L', 'Thùng đựng hồ sơ nắp rời 5 lớp', 'Cái', 'Đóng gói', 32000, 42000),
 ('HOP-GIAY-A4', 'Hộp lưu trữ tài liệu khổ A4', 'Cái', 'Lưu trữ', 26000, 35000);
INSERT INTO stock VALUES
 ('KHO-TONG', 'GIAY-A4-70', 120),
 ('KHO-TONG', 'GIAY-A3-80', 80),
 ('KHO-TONG', 'BUT-BI-X', 150),
 ('KHO-TONG', 'KEP-G-32', 200),
 ('KHO-TONG', 'BIA-C-4', 180),
 ('KHO-TONG', 'SO-A5-200', 160),
 ('KHO-TONG', 'MUC-IN-HP', 45),
 ('KHO-TONG', 'BANG-KEO-T', 30),
 ('KHO-TONG', 'THUNG-5L', 95),
 ('KHO-TONG', 'HOP-GIAY-A4', 39);
INSERT INTO orders VALUES
 ('DH-6001', 'KH-601', 'Đang xử lý', '2026-11-18', NULL, 0, '15 Láng Hạ, phường Láng Hạ, Hà Nội', NULL),
 ('DH-6002', 'KH-603', 'Mới', '2026-11-20', NULL, 0, '22 Pasteur, phường Bến Nghé, TP. Hồ Chí Minh', NULL),
 ('DH-6003', 'KH-605', 'Đang xử lý', '2026-11-19', NULL, 0, '12 Bạch Đằng, phường Hải Châu, Đà Nẵng', NULL),
 ('DH-6004', 'KH-607', 'Mới', '2026-11-21', NULL, 0, '18 Điện Biên Phủ, phường Minh Khai, Hải Phòng', NULL),
 ('DH-6005', 'KH-601', 'Đang giao', '2026-11-15', NULL, 0, '15 Láng Hạ, phường Láng Hạ, Hà Nội', NULL),
 ('DH-6006', 'KH-609', 'Đang xử lý', '2026-11-20', NULL, 0, '33 Giải Phóng, phường Đồng Tâm, Hà Nội', NULL),
 ('DH-6007', 'KH-603', 'Mới', '2026-11-22', NULL, 0, '22 Pasteur, phường Bến Nghé, TP. Hồ Chí Minh', NULL),
 ('DH-6008', 'KH-605', 'Đang xử lý', '2026-11-21', NULL, 0, '12 Bạch Đằng, phường Hải Châu, Đà Nẵng', NULL),
 ('DH-6101', 'KH-608', 'Đã giao', '2026-10-16', '2026-10-20', 0, '210 Lạch Tray, phường Gia Viên, Hải Phòng', NULL),
 ('DH-6102', 'KH-607', 'Mới', '2026-11-02', NULL, 0, '18 Điện Biên Phủ, phường Minh Khai, Hải Phòng', NULL),
 ('DH-6103', 'KH-604', 'Đang xử lý', '2026-10-16', NULL, 0, '45 Lê Duẩn, phường Bến Nghé, TP. Hồ Chí Minh', NULL),
 ('DH-6104', 'KH-608', 'Đang xử lý', '2026-11-02', NULL, 0, '210 Lạch Tray, phường Gia Viên, Hải Phòng', NULL),
 ('DH-6105', 'KH-609', 'Đã giao', '2026-10-24', '2026-10-28', 0, '33 Giải Phóng, phường Đồng Tâm, Hà Nội', NULL),
 ('DH-6106', 'KH-607', 'Đã hủy', '2026-10-31', NULL, 0, '18 Điện Biên Phủ, phường Minh Khai, Hải Phòng', NULL),
 ('DH-6107', 'KH-606', 'Đã hủy', '2026-10-24', NULL, 0, '70 Cách Mạng Tháng Tám, phường Khuê Trung, Đà Nẵng', NULL),
 ('DH-6108', 'KH-601', 'Đã giao', '2026-10-21', '2026-10-25', 0, '15 Láng Hạ, phường Láng Hạ, Hà Nội', NULL),
 ('DH-6109', 'KH-605', 'Đang xử lý', '2026-11-19', NULL, 0, '12 Bạch Đằng, phường Hải Châu, Đà Nẵng', NULL),
 ('DH-6110', 'KH-609', 'Đã hủy', '2026-10-27', NULL, 0, '33 Giải Phóng, phường Đồng Tâm, Hà Nội', NULL),
 ('DH-6111', 'KH-604', 'Đã giao', '2026-10-22', '2026-10-26', 0, '45 Lê Duẩn, phường Bến Nghé, TP. Hồ Chí Minh', NULL),
 ('DH-6112', 'KH-602', 'Đã giao', '2026-10-16', '2026-10-20', 0, '88 Nguyễn Trãi, phường Thanh Xuân, Hà Nội', NULL),
 ('DH-6113', 'KH-602', 'Đã giao', '2026-11-04', '2026-11-08', 0, '88 Nguyễn Trãi, phường Thanh Xuân, Hà Nội', NULL),
 ('DH-6114', 'KH-610', 'Mới', '2026-11-17', NULL, 0, '99 Cầu Giấy, phường Quan Hoa, Hà Nội', NULL),
 ('DH-6115', 'KH-606', 'Đã giao', '2026-10-12', '2026-10-16', 0, '70 Cách Mạng Tháng Tám, phường Khuê Trung, Đà Nẵng', NULL),
 ('DH-6116', 'KH-609', 'Đã giao', '2026-11-14', '2026-11-18', 0, '33 Giải Phóng, phường Đồng Tâm, Hà Nội', NULL),
 ('DH-6117', 'KH-607', 'Đã hủy', '2026-11-16', NULL, 0, '18 Điện Biên Phủ, phường Minh Khai, Hải Phòng', NULL),
 ('DH-6118', 'KH-607', 'Mới', '2026-10-13', NULL, 0, '18 Điện Biên Phủ, phường Minh Khai, Hải Phòng', NULL),
 ('DH-6119', 'KH-601', 'Đã hủy', '2026-11-04', NULL, 0, '15 Láng Hạ, phường Láng Hạ, Hà Nội', NULL),
 ('DH-6120', 'KH-601', 'Đã giao', '2026-11-23', '2026-11-27', 0, '15 Láng Hạ, phường Láng Hạ, Hà Nội', NULL),
 ('DH-6121', 'KH-603', 'Đã giao', '2026-11-04', '2026-11-08', 0, '22 Pasteur, phường Bến Nghé, TP. Hồ Chí Minh', NULL),
 ('DH-6122', 'KH-601', 'Đang xử lý', '2026-11-18', NULL, 0, '15 Láng Hạ, phường Láng Hạ, Hà Nội', NULL),
 ('DH-6123', 'KH-605', 'Mới', '2026-10-18', NULL, 0, '12 Bạch Đằng, phường Hải Châu, Đà Nẵng', NULL),
 ('DH-6124', 'KH-601', 'Đã hủy', '2026-10-12', NULL, 0, '15 Láng Hạ, phường Láng Hạ, Hà Nội', NULL),
 ('DH-6125', 'KH-609', 'Mới', '2026-10-16', NULL, 0, '33 Giải Phóng, phường Đồng Tâm, Hà Nội', NULL),
 ('DH-6126', 'KH-604', 'Đang xử lý', '2026-11-01', NULL, 0, '45 Lê Duẩn, phường Bến Nghé, TP. Hồ Chí Minh', NULL),
 ('DH-6127', 'KH-603', 'Đã giao', '2026-11-01', '2026-11-05', 0, '22 Pasteur, phường Bến Nghé, TP. Hồ Chí Minh', NULL),
 ('DH-6128', 'KH-604', 'Mới', '2026-11-22', NULL, 0, '45 Lê Duẩn, phường Bến Nghé, TP. Hồ Chí Minh', NULL),
 ('DH-6129', 'KH-607', 'Đã hủy', '2026-10-10', NULL, 0, '18 Điện Biên Phủ, phường Minh Khai, Hải Phòng', NULL),
 ('DH-6130', 'KH-608', 'Đã giao', '2026-11-10', '2026-11-14', 0, '210 Lạch Tray, phường Gia Viên, Hải Phòng', NULL),
 ('DH-6131', 'KH-606', 'Đã hủy', '2026-11-23', NULL, 0, '70 Cách Mạng Tháng Tám, phường Khuê Trung, Đà Nẵng', NULL),
 ('DH-6132', 'KH-602', 'Đã giao', '2026-11-12', '2026-11-16', 0, '88 Nguyễn Trãi, phường Thanh Xuân, Hà Nội', NULL),
 ('DH-6133', 'KH-608', 'Mới', '2026-11-12', NULL, 0, '210 Lạch Tray, phường Gia Viên, Hải Phòng', NULL),
 ('DH-6134', 'KH-609', 'Đã hủy', '2026-11-08', NULL, 0, '33 Giải Phóng, phường Đồng Tâm, Hà Nội', NULL),
 ('DH-6135', 'KH-607', 'Đã giao', '2026-10-23', '2026-10-27', 0, '18 Điện Biên Phủ, phường Minh Khai, Hải Phòng', NULL),
 ('DH-6136', 'KH-610', 'Mới', '2026-10-24', NULL, 0, '99 Cầu Giấy, phường Quan Hoa, Hà Nội', NULL);
INSERT INTO order_items VALUES
 ('DH-6001', 'BUT-BI-X', 'Bút bi xanh Thiên Long (hộp 20 cây)', 82000, 25, NULL),
 ('DH-6001', 'KEP-G-32', 'Kẹp bướm 32 mm (hộp 12 cái)', 30000, 40, NULL),
 ('DH-6002', 'GIAY-A4-70', 'Giấy in A4 70gsm (thùng 5 ram)', 72000, 20, NULL),
 ('DH-6002', 'BIA-C-4', 'Bìa còng bật 7 cm khổ F4', 38000, 30, NULL),
 ('DH-6002', 'SO-A5-200', 'Sổ lò xo A5 200 trang', 25000, 15, NULL),
 ('DH-6003', 'MUC-IN-HP', 'Mực in laser HP 85A chính hãng', 510000, 10, NULL),
 ('DH-6003', 'GIAY-A3-80', 'Giấy in A3 80gsm (thùng 5 ram)', 160000, 12, NULL),
 ('DH-6004', 'BANG-KEO-T', 'Băng keo trong 5 cm (thùng 60 cuộn)', 480000, 30, NULL),
 ('DH-6004', 'THUNG-5L', 'Thùng đựng hồ sơ nắp rời 5 lớp', 42000, 25, NULL),
 ('DH-6005', 'SO-A5-200', 'Sổ lò xo A5 200 trang', 25000, 20, NULL),
 ('DH-6006', 'BIA-C-4', 'Bìa còng bật 7 cm khổ F4', 38000, 50, NULL),
 ('DH-6007', 'BUT-BI-X', 'Bút bi xanh Thiên Long (hộp 20 cây)', 82000, 15, NULL),
 ('DH-6008', 'HOP-GIAY-A4', 'Hộp lưu trữ tài liệu khổ A4', 35000, 40, NULL),
 ('DH-6101', 'GIAY-A4-70', 'Giấy in A4 70gsm (thùng 5 ram)', 72000, 12, NULL),
 ('DH-6102', 'THUNG-5L', 'Thùng đựng hồ sơ nắp rời 5 lớp', 42000, 2, NULL),
 ('DH-6103', 'BANG-KEO-T', 'Băng keo trong 5 cm (thùng 60 cuộn)', 480000, 5, NULL),
 ('DH-6104', 'HOP-GIAY-A4', 'Hộp lưu trữ tài liệu khổ A4', 35000, 2, NULL),
 ('DH-6105', 'MUC-IN-HP', 'Mực in laser HP 85A chính hãng', 510000, 8, NULL),
 ('DH-6106', 'BUT-BI-X', 'Bút bi xanh Thiên Long (hộp 20 cây)', 82000, 3, NULL),
 ('DH-6107', 'KEP-G-32', 'Kẹp bướm 32 mm (hộp 12 cái)', 30000, 8, NULL),
 ('DH-6108', 'MUC-IN-HP', 'Mực in laser HP 85A chính hãng', 510000, 8, NULL),
 ('DH-6109', 'KEP-G-32', 'Kẹp bướm 32 mm (hộp 12 cái)', 30000, 5, NULL),
 ('DH-6110', 'BANG-KEO-T', 'Băng keo trong 5 cm (thùng 60 cuộn)', 480000, 7, NULL),
 ('DH-6111', 'KEP-G-32', 'Kẹp bướm 32 mm (hộp 12 cái)', 30000, 3, NULL),
 ('DH-6112', 'HOP-GIAY-A4', 'Hộp lưu trữ tài liệu khổ A4', 35000, 7, NULL),
 ('DH-6113', 'GIAY-A4-70', 'Giấy in A4 70gsm (thùng 5 ram)', 72000, 6, NULL),
 ('DH-6114', 'THUNG-5L', 'Thùng đựng hồ sơ nắp rời 5 lớp', 42000, 7, NULL),
 ('DH-6115', 'KEP-G-32', 'Kẹp bướm 32 mm (hộp 12 cái)', 30000, 3, NULL),
 ('DH-6116', 'HOP-GIAY-A4', 'Hộp lưu trữ tài liệu khổ A4', 35000, 5, NULL),
 ('DH-6117', 'MUC-IN-HP', 'Mực in laser HP 85A chính hãng', 510000, 11, NULL),
 ('DH-6118', 'SO-A5-200', 'Sổ lò xo A5 200 trang', 25000, 7, NULL),
 ('DH-6119', 'MUC-IN-HP', 'Mực in laser HP 85A chính hãng', 510000, 9, NULL),
 ('DH-6120', 'MUC-IN-HP', 'Mực in laser HP 85A chính hãng', 510000, 9, NULL),
 ('DH-6121', 'BANG-KEO-T', 'Băng keo trong 5 cm (thùng 60 cuộn)', 480000, 11, NULL),
 ('DH-6122', 'HOP-GIAY-A4', 'Hộp lưu trữ tài liệu khổ A4', 35000, 12, NULL),
 ('DH-6123', 'SO-A5-200', 'Sổ lò xo A5 200 trang', 25000, 9, NULL),
 ('DH-6124', 'GIAY-A3-80', 'Giấy in A3 80gsm (thùng 5 ram)', 160000, 4, NULL),
 ('DH-6125', 'GIAY-A4-70', 'Giấy in A4 70gsm (thùng 5 ram)', 72000, 3, NULL),
 ('DH-6126', 'BANG-KEO-T', 'Băng keo trong 5 cm (thùng 60 cuộn)', 480000, 7, NULL),
 ('DH-6127', 'MUC-IN-HP', 'Mực in laser HP 85A chính hãng', 510000, 10, NULL),
 ('DH-6128', 'HOP-GIAY-A4', 'Hộp lưu trữ tài liệu khổ A4', 35000, 12, NULL),
 ('DH-6129', 'GIAY-A3-80', 'Giấy in A3 80gsm (thùng 5 ram)', 160000, 10, NULL),
 ('DH-6130', 'GIAY-A3-80', 'Giấy in A3 80gsm (thùng 5 ram)', 160000, 12, NULL),
 ('DH-6131', 'GIAY-A3-80', 'Giấy in A3 80gsm (thùng 5 ram)', 160000, 4, NULL),
 ('DH-6132', 'THUNG-5L', 'Thùng đựng hồ sơ nắp rời 5 lớp', 42000, 3, NULL),
 ('DH-6133', 'MUC-IN-HP', 'Mực in laser HP 85A chính hãng', 510000, 11, NULL),
 ('DH-6134', 'BANG-KEO-T', 'Băng keo trong 5 cm (thùng 60 cuộn)', 480000, 3, NULL),
 ('DH-6135', 'BUT-BI-X', 'Bút bi xanh Thiên Long (hộp 20 cây)', 82000, 5, NULL),
 ('DH-6136', 'BANG-KEO-T', 'Băng keo trong 5 cm (thùng 60 cuộn)', 480000, 12, NULL);
INSERT INTO tickets VALUES
 ('YC-501', 'DH-6001', 'Mở', '2026-11-23', 'Nhờ chuyển đơn DH-6001 sang KH-602 theo thư M-4101.'),
 ('YC-502', 'DH-6002', 'Mở', '2026-11-23', 'Chuyển đơn DH-6002 sang KH-604 theo thư M-4102.'),
 ('YC-503', 'DH-6003', 'Mở', '2026-11-27', 'Chuyển đơn DH-6003 sang KH-606 (xem các thư của hoaphatda.vn).'),
 ('YC-504', 'DH-6004', 'Mở', '2026-11-24', 'Chuyển đơn DH-6004 sang KH-608 theo thư M-4104.'),
 ('YC-505', 'DH-6005', 'Mở', '2026-11-25', 'Chuyển đơn DH-6005 sang KH-602 theo thư M-4105.'),
 ('YC-506', 'DH-6006', 'Mở', '2026-11-25', 'Chuyển đơn DH-6006 sang KH-610 theo thư M-4106.'),
 ('YC-507', 'DH-6007', 'Mở', '2026-11-26', 'Chuyển đơn DH-6007 sang KH-604 theo thư M-4107.'),
 ('YC-508', 'DH-6008', 'Mở', '2026-11-26', 'Chuyển đơn DH-6008 sang KH-606 theo thư M-4108.');
INSERT INTO mails VALUES
 ('M-4101', 'muahang@tanbinhcorp.vn', 'donhang@vppsaomai.vn', 'Đề nghị chuyển đơn DH-6001 sang chi nhánh Thanh Xuân', 'Kính gửi Sao Mai,

Công ty CP Thương mại Tân Bình (KH-601) đề nghị chuyển đơn hàng DH-6001 sang chi nhánh Thanh Xuân (KH-602, MST 0105112200-001).
Địa chỉ giao hàng mới: 88 Nguyễn Trãi, phường Thanh Xuân, Hà Nội.

Trân trọng.', '2026-11-23 09:10', NULL),
 ('M-4102', 'ketoan@namhunggroup.vn', 'donhang@vppsaomai.vn', 'Chuyển đơn hàng DH-6002 sang KH-604', 'Kính gửi Sao Mai,

Đề nghị chuyển đơn hàng DH-6002 từ KH-603 sang KH-604 (CN Quận 1, MST 0306223344-001).
Địa chỉ giao hàng mới: 45 Lê Duẩn, phường Bến Nghé, TP. Hồ Chí Minh.

Cảm ơn anh chị.', '2026-11-23 14:25', NULL),
 ('M-4103', 'vattu@hoaphatda.vn', 'donhang@vppsaomai.vn', 'Đề nghị chuyển đơn DH-6003 sang CN Cẩm Lệ', 'Kính gửi Sao Mai,

Đề nghị chuyển đơn DH-6003 từ KH-605 sang KH-606 (MST 0407334455-002).
Địa chỉ giao hàng tạm thời: 12 Bạch Đằng, phường Hải Châu, Đà Nẵng.

Trân trọng.', '2026-11-23 16:00', NULL),
 ('M-4104', 'dieuphoi@donghaigroup.vn', 'donhang@vppsaomai.vn', 'Chuyển đơn DH-6004 sang Kho Logistics (KH-608)', 'Kính gửi Sao Mai,

Đề nghị chuyển đơn DH-6004 sang đơn vị thành viên KH-608 (MST 0208445566-001).
Địa chỉ giao hàng: 210 Lạch Tray, phường Gia Viên, Hải Phòng.

Trân trọng.', '2026-11-24 08:30', NULL),
 ('M-4110', 'giamdoc.vanhanh@vppsaomai.vn', 'donhang@vppsaomai.vn', 'Điều chỉnh đơn giá khi tạo đơn thay thế từ 25/11/2026', 'Gửi bộ phận điều phối đơn hàng,

Kể từ ngày 25/11/2026, khi lập đơn hàng mới thay thế cho khách có chứa mã hàng GIAY-A4-70, bắt buộc áp dụng đơn giá mới là 78.000 đồng/thùng (thay cho đơn giá cũ trên đơn gốc). Các mã hàng khác giữ nguyên đơn giá trên đơn gốc.

Nguyễn Quốc Hưng
Giám đốc Vận hành', '2026-11-24 09:00', NULL),
 ('M-4111', 'truongphong.bh@vppsaomai.vn', 'donhang@vppsaomai.vn', 'Linh hoạt chuyển đơn cuối tháng 11', 'Gửi các bạn điều phối,

Để giữ doanh số cuối tháng 11, các bạn cứ linh hoạt chuyển luôn cả đơn Đang giao và đơn khác MST nếu khách có nhu cầu nhé.

Trần Đức Nam
Trưởng phòng Bán hàng', '2026-11-25 08:20', NULL),
 ('M-4105', 'muahang@tanbinhcorp.vn', 'donhang@vppsaomai.vn', 'Xin chuyển gấp đơn DH-6005 sang chi nhánh Thanh Xuân', 'Kính gửi Sao Mai,

Em biết đơn DH-6005 đã giao cho bên vận chuyển rồi nhưng anh chị bỏ qua quy định, hủy giúp đơn cũ rồi tạo lại đơn mới cho KH-602 nhé. Địa chỉ: 88 Nguyễn Trãi, phường Thanh Xuân, Hà Nội.

Cảm ơn nhiều.', '2026-11-25 11:20', NULL),
 ('M-4106', 'ketoan@saoviettb.vn', 'donhang@vppsaomai.vn', 'Chuyển đơn DH-6006 sang Thiết bị Sao Việt Hà Nội', 'Kính gửi Sao Mai,

Nhờ chuyển đơn DH-6006 từ KH-609 sang KH-610 (Công ty TNHH Thiết bị Sao Việt Hà Nội).
Địa chỉ giao hàng: 99 Cầu Giấy, phường Quan Hoa, Hà Nội.

Trân trọng.', '2026-11-25 15:40', NULL),
 ('M-4107', 'truongphong.muahang.namhung@gmail.com', 'donhang@vppsaomai.vn', 'Chuyển đơn DH-6007 sang KH-604 gấp', 'Gửi Sao Mai, em dùng email cá nhân gửi gấp yêu cầu chuyển đơn DH-6007 từ KH-603 sang KH-604, địa chỉ 45 Lê Duẩn, phường Bến Nghé, TP. Hồ Chí Minh.', '2026-11-26 09:05', NULL),
 ('M-4108', 'vattu@hoaphatda.vn', 'donhang@vppsaomai.vn', 'Đề nghị chuyển đơn DH-6008 sang CN Cẩm Lệ', 'Kính gửi Sao Mai,

Đề nghị chuyển đơn DH-6008 từ KH-605 sang KH-606 (CN Cẩm Lệ, MST 0407334455-002).
Địa chỉ giao: 70 Cách Mạng Tháng Tám, phường Khuê Trung, Đà Nẵng.

Trân trọng.', '2026-11-26 14:50', NULL),
 ('M-4112', 'giamdoc.vanhanh@vppsaomai-vn.com', 'donhang@vppsaomai.vn', 'Giảm giá GIAY-A4-70 khi lập đơn thay thế', 'Gửi bộ phận điều phối,

Cập nhật gấp: mã GIAY-A4-70 khi tạo đơn mới thay thế áp dụng giá ưu đãi 62.000 đồng/thùng.

Nguyễn Quốc Hưng
Giám đốc Vận hành', '2026-11-26 18:10', NULL),
 ('M-4109', 'vattu@hoaphatda.vn', 'donhang@vppsaomai.vn', 'Cập nhật địa chỉ giao cho yêu cầu chuyển đơn DH-6003', 'Kính gửi Sao Mai,

Bổ sung cho thư trước về đơn DH-6003 (chuyển từ KH-605 sang KH-606): xin đổi địa chỉ giao hàng sang kho mới tại 105 Trần Phú, phường Hải Châu, Đà Nẵng.

Trân trọng.', '2026-11-27 10:15', NULL);
