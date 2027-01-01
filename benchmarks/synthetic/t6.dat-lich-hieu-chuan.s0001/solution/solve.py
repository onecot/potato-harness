"""Lời giải mẫu: chỉ bấm chuột, gõ phím và xem màn hình qua gui.local, như agent."""
import json
import subprocess
import time
import urllib.request
from pathlib import Path

WIDTH = 1280
TOKEN = Path("/app/.gui_token").read_text().strip()


def call(path, body=None):
    request = urllib.request.Request(
        "http://gui.local:8000" + path, data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as reply:
        return reply.read()


def act(kind, **fields):
    call("/v1/action", {"type": kind, **fields})


def key(*keys):
    act("key", keys=list(keys))


def picture():
    """Ảnh màn hình, mỗi điểm ảnh ba byte."""
    return subprocess.run(["convert", "png:-", "-depth", "8", "rgb:-"], input=call("/v1/screenshot"),
                          capture_output=True, check=True).stdout


def steady():
    """Đợi đến khi hai ảnh liền nhau giống nhau rồi trả về ảnh cuối."""
    last = picture()
    for _ in range(40):
        time.sleep(0.25)
        now = picture()
        if now == last:
            break
        last = now
    return now


def is_colour(image, x, y, want):
    at = 3 * (y * WIDTH + x)
    return all(abs(a - b) <= 12 for a, b in zip(image[at:at + 3], want))


def click(x, y):
    act("click", x=x, y=y)


def select(x, at):
    click(x, 505)
    time.sleep(0.25)
    key("Home")
    for _ in range(at):
        key("Down")
    key("Return")


key("ctrl", "2")
steady()
day = 14
for code, slot in json.loads((Path(__file__).parent / "answer.json").read_text()).items():
    target = int(slot[8:10])
    index = ["08:00", "09:30", "13:30", "15:00"].index(slot[11:])
    select(285, ["DO-18", "DO-81", "DO-27", "DO-54"].index(code))
    click(372, 506)  # Ô ngày của Chromium, hiển thị tháng/ngày/năm.
    for _ in range(abs(target - day)):
        key("Up" if target > day else "Down")
    day = target
    select(594, index)
    click(670, 503)
    time.sleep(0.35)
    click(780, 432)
    time.sleep(0.35)
    # Kiểm tra màu nền của ô vừa ghi trong lịch tuần.
    if not is_colour(steady(), 300 + (day - 14) * 180, 266 + 39 * index, (206, 239, 235)):
        raise SystemExit(f"Không thấy lịch đã lưu cho {code}")
    print(code, slot, flush=True)
