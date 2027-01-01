"""Lời giải mẫu: chỉ bấm chuột, gõ phím và xem màn hình qua gui.local, như agent."""
import json
import subprocess
import time
import urllib.request
from pathlib import Path

WIDTH = 1280
TOKEN = Path("/app/.gui_token").read_text().strip()
OPTIONS = ["Đã duyệt", "Chờ thẩm định", "Ngừng giao dịch"]  # Thứ tự trong danh sách chọn: DD, CT, NG.
YELLOW, GREEN = (254, 243, 176), (232, 245, 233)  # Màu ô đã sửa và màu dải báo "Đã lưu".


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


def open_page(address):
    key("ctrl", "l")
    act("type", text=address)
    key("Delete")  # Bỏ phần địa chỉ mà trình duyệt tự điền thêm.
    key("Return")
    time.sleep(0.5)
    return steady()


def change(code, status):
    """Lọc đúng một nhà cung cấp, chọn trạng thái, lưu. Trả về True khi thấy phần mềm báo đã lưu."""
    open_page(f"erp.local:8080/erp?m=ncc&loc={code}")
    act("click", x=1185, y=350)
    time.sleep(0.3)
    key("Home")
    for _ in range(OPTIONS.index(status)):
        key("Down")
    key("Return")
    if not is_colour(steady(), 1235, 349, YELLOW):
        return False
    key("ctrl", "s")
    time.sleep(0.5)
    return is_colour(steady(), 700, 229, GREEN)


steady()
for code, status in json.loads((Path(__file__).parent / "answer.json").read_text())["da_doi"].items():
    if not any(change(code, status) for _ in range(3)):
        raise SystemExit(f"không đổi được {code}")
    print("đã đổi", code, status, flush=True)
