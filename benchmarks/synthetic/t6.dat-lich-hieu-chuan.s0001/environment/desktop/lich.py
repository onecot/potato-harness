"""Ứng dụng đặt lịch nội bộ, chỉ lắng nghe trên máy có màn hình ảo."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs

ROOT = Path(__file__).parent
DATA = json.loads((ROOT / "xuong.json").read_text())
FILE = Path("/tmp/lich.json")
WRITE = Lock()


def save(appointments):
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(appointments) + "\n")
    tmp.replace(FILE)


class Calendar(BaseHTTPRequestHandler):
    def reply(self, data, mime, code=200):
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/":
            self.reply((ROOT / "form.html").read_bytes(), "text/html")
        elif self.path == "/tuan":
            data = dict(DATA, bookings=json.loads(FILE.read_text()))
            self.reply(json.dumps(data).encode(), "application/json")
        else:
            self.send_error(404)

    def do_POST(self):
        with WRITE:
            self.book()

    def book(self):
        if self.path != "/dat" or self.headers.get("Origin") != "http://127.0.0.1:8972":
            self.send_error(403)
            return
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size < 1024:
            self.send_error(400)
            return
        params = parse_qs(self.rfile.read(size).decode())
        code = params.get("machine", [""])[0]
        when = params.get("date", [""])[0] + " " + params.get("time", [""])[0]
        current = json.loads(FILE.read_text())
        if code not in DATA["machines"] or when not in DATA["slots"]:
            self.reply("Kiểm tra lại mã máy và ca.".encode(), "text/plain", 400)
        elif when in DATA["reserved"] or when in current.values():
            self.reply("Ca đã có người đặt. Chọn ca khác.".encode(), "text/plain", 409)
        else:
            current[code] = when
            save(current)
            self.reply(f"Đã lưu lịch cho {code}.".encode(), "text/plain")


if __name__ == "__main__":
    httpd = ThreadingHTTPServer(("127.0.0.1", 8972), Calendar)
    if not FILE.exists():
        save({})
    httpd.serve_forever()
