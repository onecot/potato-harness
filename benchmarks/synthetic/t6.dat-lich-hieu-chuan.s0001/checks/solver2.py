"""Tính lại theo dữ liệu đọc trên màn hình ERP và sổ ca, không nhập make.py."""
from datetime import datetime, timedelta


def solve():
    # Thư HC-714 nêu thứ tự, HC-718 cho giờ nhận, HC-721 sửa riêng cân bàn.
    earliest = {"DO-18": (15, 930), "DO-81": (14, 800), "DO-54": (16, 800)}
    earliest["DO-81"] = (15, 930)
    used = {(14, 800), (15, 930), (16, 800), (17, 1500)}
    plan = {}
    for device in ("DO-81", "DO-18", "DO-54"):
        day, hhmm = earliest[device]
        cursor = datetime(2026, 12, day, hhmm // 100, hhmm % 100)
        while cursor.day <= 18:
            clock = cursor.hour * 100 + cursor.minute
            if (clock in (800, 930, 1330, 1500) and (cursor.day, clock) not in used
                    and (device != "DO-54" or clock >= 1330)):
                plan[device] = cursor.strftime("%Y-%m-%d %H:%M")
                used.add((cursor.day, clock))
                break
            cursor += timedelta(minutes=30)
    return plan
