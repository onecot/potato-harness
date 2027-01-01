"""Lời giải thứ hai, viết từ đề bài và quy định, không dùng make.py.

Dữ liệu dưới đây được đọc bằng mắt từ ảnh chụp phần mềm (1280x800): danh sách bên phải của
tab Bảng công, phần Chú giải sau khi kéo thanh cuộn xuống cuối, và tab Đơn nghỉ phép.
"""

LEGEND = {"N": 1.0, "D": 1.5, "Đ": 1.3, "TR": 1.75, "TC": 1.2}
DATES = ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05"]
SATURDAY = "2026-12-05"
KHO_LANH = {
    "Phạm Văn Toàn": "Đ N N Đ TR N",
    "Phạm Văn Toản": "N D Đ N TR N",
    "Lê Thị Hồng Nhung": "N TC N N N D",
    "Trương Gia Hân": "TC N TR N N Đ",
}
LEAVE = [  # Các đơn của người nhóm Kho lạnh.
    ("Lê Thị Hồng Nhung", "2026-12-01", "2026-12-02", "Đã duyệt"),
    ("Trương Gia Hân", "2026-11-30", "2026-11-30", "Đã từ chối"),
    ("Phạm Văn Toản", "2026-12-08", "2026-12-09", "Đã duyệt"),
    ("Trương Gia Hân", "2026-12-02", "2026-12-02", "Chờ xử lý"),
]


def solve():
    lines = {}
    for name, week in KHO_LANH.items():
        for day, sign in zip(DATES, week.split()):
            if sign == "N":
                continue  # Điều 2: để trống.
            on_leave = [1 for who, a, b, state in LEAVE if who == name and state == "Đã duyệt" and a <= day <= b]
            if on_leave:
                value = 1.0  # Điều 3.
            else:
                value = LEGEND[sign]  # Điều 1.
                if sign == "Đ" and day >= "2026-12-03":
                    value = 1.4  # Thông báo 18/TB-NS, mục 1.
                if (name, day, sign) == ("Phạm Văn Toản", "2026-12-04", "TR"):
                    value = 2.0  # Thông báo 18/TB-NS, mục 2.
                if day == SATURDAY:
                    value += 0.25  # Điều 4.
            lines[name, day] = round(value, 4)
    return lines, {"so_dong": len(lines), "tong_cong": round(sum(lines.values()), 4)}


if __name__ == "__main__":
    lines, answer = solve()
    for key, value in lines.items():
        print(*key, value)
    print(answer)
