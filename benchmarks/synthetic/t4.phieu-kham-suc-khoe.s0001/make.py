# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy==2.5.5", "pillow==13.0.0"]
# ///
"""Generator of t4.phieu-kham-suc-khoe.s0001. Run: uv run make.py (needs Docker for Chromium, internet for the fonts)."""

import base64
import csv
import hashlib
import io
import json
import math
import random
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
NAME = "t4.phieu-kham-suc-khoe.s0001"
SEED = 5102026
ENV_BASE = "vnptaihackathon/track2-env-base@sha256:3737df3e0e3b27601753ce36c12c8a294d7f513aca2f153b4983cfc2410f2c41"
VERIFIER_BASE = "vnptaihackathon/track2-verifier-base@sha256:3e849538653f22ad62a3fa8a6d5ad44bafc24c1e001d19df48825a36159c2148"
rng = random.Random(SEED)

# Handwriting fonts (Open Font License), read at one fixed commit of github.com/google/fonts and never stored in the task.
FONT_URL = "https://raw.githubusercontent.com/google/fonts/d50d12f162efc7bde4ce60f64b03949c56c9f317/ofl/"
FONTS = {
    # name: (path, sha256, size on the form, letters are joined)
    "Mynerve": ("mynerve/Mynerve-Regular.ttf", "1844706b0020e74f1cc38810266f8c45741bd0d9b7beeb05a584caee11dbc63e", 40, False),
    "Mansalva": ("mansalva/Mansalva-Regular.ttf", "613ca294f0a364fd282a06d5e8a65db5d8f2bb8b834f8b21437a53cf70dafb8a", 37, False),
    "PatrickHand": ("patrickhand/PatrickHand-Regular.ttf", "0f173b3e6cb6d1af25babf7f0057c5ac4ee11f9992b0469bb817e967ef4ad0fc", 42, False),
    "SedgwickAve": ("sedgwickave/SedgwickAve-Regular.ttf", "9c3633e56a8a104e0d10debb70907b66bb3cf32b03137fae7d5392712b253efa", 37, False),
    "PlaywriteVN": ("playwritevn/PlaywriteVN%5Bwght%5D.ttf", "da510f64ce3e9844f169f7c742a9f1370ade81bcf9ad17c7409137ba3f3d604c", 27, True),
    "SquarePeg": ("squarepeg/SquarePeg-Regular.ttf", "eec103268e16f1f348482687964e5c1545c9c5888052cb48d1aa8dc9f27a37fc", 54, True),
}

# ---------------------------------------------------------------- data
COMPANY = "Công ty TNHH Gốm sứ Đồi Thông"
CLINIC = "Phòng khám Đa khoa Bến Cỏ Xanh"
PACKAGES = {"CO_BAN": "Cơ bản", "NANG_CAO": "Nâng cao", "TOAN_DIEN": "Toàn diện"}
EXTRAS = {"SIEU_AM": "Siêu âm bụng", "DIEN_TIM": "Đo điện tim", "DA_DAY": "Soi dạ dày", "LOANG_XUONG": "Đo loãng xương"}
DAYS = {date(2026, 10, d): f"{d}/10" for d in (19, 20, 21, 22)}
HALVES = {"SANG": "Sáng", "CHIEU": "Chiều"}
MISSING, NONE = "THIEU", "KHONG"
CLOSED, MOVED = (date(2026, 10, 21), "CHIEU"), date(2026, 10, 22)

DEPARTMENTS = ["Phòng Kế toán", "Phòng Kinh doanh", "Phòng Kỹ thuật", "Xưởng Tạo hình", "Xưởng Men", "Xưởng Nung", "Kho Thành phẩm", "Kho Nguyên liệu"]
STAFF = {
    # code: (name, department); the pairs that look alike are chosen by hand
    "NV1042": ("Lê Thị Bích Ngọc", "Phòng Kế toán"),
    "NV1046": ("Lê Thị Bích Ngà", "Phòng Kế toán"),
    "NV1165": ("Hoàng Minh Đức", "Xưởng Tạo hình"),
    "NV1169": ("Hoàng Minh Đạt", "Xưởng Tạo hình"),
    "NV1203": ("Đỗ Thị Thu Hiền", "Kho Thành phẩm"),
    "NV1230": ("Đỗ Thị Thu Hiên", "Kho Thành phẩm"),
    "NV1118": ("Nguyễn Văn Hùng", "Xưởng Nung"),
    "NV1181": ("Nguyễn Văn Hùng", "Xưởng Men"),
    "NV1188": ("Nguyễn Văn Hưng", "Xưởng Men"),
    "NV1278": ("Vũ Quang Huy", "Phòng Kỹ thuật"),
    "NV1287": ("Phạm Quốc Bảo", "Phòng Kỹ thuật"),
    "NV1091": ("Phan Thị Kim Oanh", "Phòng Kinh doanh"),
    "NV1019": ("Phan Thị Kim Anh", "Phòng Kinh doanh"),
}
taken_names = {n for n, _ in STAFF.values()}
while len(STAFF) < 42:
    man = rng.random() < 0.5
    first = rng.choice(["Trần", "Lê", "Phạm", "Bùi", "Đặng", "Ngô", "Dương", "Lý", "Trịnh", "Mai"])
    rest = rng.choice(["Văn Tài", "Đình Khôi", "Hữu Phước", "Quốc Việt", "Công Thành", "Bá Lộc", "Tiến Dũng", "Xuân Trường"] if man else ["Thị Mai", "Ngọc Lan", "Thị Hoa", "Thanh Trúc", "Thị Yến", "Mỹ Linh", "Thị Phượng", "Hoài Thu"])
    code, name = f"NV{rng.randrange(1001, 1299)}", f"{first} {rest}"
    if code not in STAFF and name not in taken_names:
        STAFF[code] = (name, rng.choice(DEPARTMENTS))
        taken_names.add(name)


def phone(digits: int = 10) -> str:
    """Random digits after a prefix that no Vietnamese network uses, so nobody owns the number."""
    return rng.choice(["095", "080", "073", "054"]) + "".join(str(rng.randrange(10)) for _ in range(digits - 3))


@dataclass
class Form:
    photo: str
    number: str
    code: str  # employee in STAFF
    code_written: str
    package: dict  # box: mark; x and v are marks, o a mark that was circled, f a circled box that was filled in
    extra: dict
    day: dict
    half: dict
    phone: str
    signed: date
    hand: str
    ink: str
    stamp: tuple  # x, y, angle of the round "received" stamp
    phone_struck: str = ""
    dept_struck: str = ""
    void: bool = False
    camera: dict = field(default_factory=dict)


def d(day: int) -> date:
    return date(2026, 10, day)


FORMS = [
    # a stamp lies over the phone number
    Form("IMG_4413.jpg", "PK-0107", "NV1042", "NV1042", {"NANG_CAO": "v"}, {"SIEU_AM": "v", "LOANG_XUONG": "v"}, {d(20): "v"}, {"SANG": "v"}, phone(), date(2026, 9, 25), "PlaywriteVN", "#1f3c93", (640, 505, -14),
         camera={"angle": -1.6, "tilt": (7, -4), "desk": "wood", "light": 25}),
    # the package was changed; this form is the older one, but the newer one is void
    Form("IMG_4420.jpg", "PK-0112", "NV1165", "NV1165", {"CO_BAN": "o", "TOAN_DIEN": "x"}, {"DIEN_TIM": "x"}, {d(22): "x"}, {"CHIEU": "x"}, phone(), date(2026, 9, 28), "Mansalva", "#23262e", (720, 1180, 9),
         camera={"angle": 2.4, "tilt": (-5, 6), "desk": "grey", "light": 160}),
    Form("IMG_4427.jpg", "PK-0121", "NV1165", "NV1165", {"NANG_CAO": "x"}, {"DIEN_TIM": "x", "SIEU_AM": "x"}, {d(20): "x"}, {"SANG": "x"}, phone(), date(2026, 9, 30), "Mansalva", "#1a2f7a", (735, 1165, -20), void=True,
         camera={"angle": -3.1, "tilt": (6, 5), "desk": "wood", "light": 200}),
    # photo upside down, phone number struck out and written again
    Form("IMG_4416.jpg", "PK-0115", "NV1203", "NV1203", {"CO_BAN": "x"}, {}, {d(21): "x"}, {"SANG": "x"}, phone(), date(2026, 9, 29), "Mynerve", "#1c3f9e", (700, 1175, 16), phone_struck=phone(),
         camera={"angle": 178.2, "tilt": (6, 3), "desk": "white", "light": 330}),
    # skewed; no employee code, department struck out and written again, one extra examination chosen again
    Form("IMG_4431.jpg", "PK-0118", "NV1181", "", {"NANG_CAO": "x"}, {"SIEU_AM": "x", "DA_DAY": "f"}, {d(19): "x"}, {"CHIEU": "x"}, phone(), date(2026, 9, 29), "SedgwickAve", "#20242b", (725, 1185, -8), dept_struck="Xưởng Nung",
         camera={"angle": 13.5, "tilt": (-9, 10), "desk": "wood", "light": 80}),
    # two forms of one person; the smaller number is the newer one
    Form("IMG_4408.jpg", "PK-0124", "NV1278", "NV1278", {"CO_BAN": "v"}, {"DIEN_TIM": "v"}, {d(20): "v"}, {"SANG": "v"}, phone(), date(2026, 9, 26), "PatrickHand", "#28348f", (715, 1170, 12),
         camera={"angle": 1.1, "tilt": (4, -6), "desk": "white", "light": 120}),
    Form("IMG_4433.jpg", "PK-0109", "NV1278", "NV1287", {"TOAN_DIEN": "v"}, {"SIEU_AM": "o", "DIEN_TIM": "v", "LOANG_XUONG": "v"}, {d(22): "v"}, {"SANG": "v"}, phone(9), date(2026, 10, 1), "PatrickHand", "#28348f", (730, 1180, -17),
         camera={"angle": -4.0, "tilt": (-6, -7), "desk": "grey", "light": 290}),
    # two packages are ticked; the clinic closed on the chosen afternoon
    Form("IMG_4424.jpg", "PK-0120", "NV1091", "NV1091", {"NANG_CAO": "x", "TOAN_DIEN": "x"}, {"LOANG_XUONG": "x"}, {d(21): "x"}, {"CHIEU": "x"}, phone(), date(2026, 9, 30), "SquarePeg", "#17306f", (710, 1190, 21),
         camera={"angle": 5.2, "tilt": (8, 7), "desk": "wood", "light": 240}),
    # Soi dạ dày written down for the afternoon of the closed day: the morning rule comes first, so the day stays
    Form("IMG_4439.jpg", "PK-0126", "NV1046", "NV1046", {"CO_BAN": "x"}, {"DA_DAY": "x", "LOANG_XUONG": "o"}, {d(21): "x"}, {"CHIEU": "x"}, phone(), date(2026, 10, 2), "PlaywriteVN", "#2a3a8c", (705, 1175, -11),
         camera={"angle": -0.8, "tilt": (-3, 5), "desk": "grey", "light": 40}),
    # everything ticked with the other tick
    Form("IMG_4436.jpg", "PK-0128", "NV1019", "NV1019", {"TOAN_DIEN": "v"}, {"SIEU_AM": "v", "DIEN_TIM": "v", "DA_DAY": "v", "LOANG_XUONG": "v"}, {d(22): "v"}, {"SANG": "v"}, phone(), date(2026, 10, 2), "Mansalva", "#1c2f78", (690, 1185, 6),
         camera={"angle": 0.4, "tilt": (5, -3), "desk": "white", "light": 200}),
]


# ---------------------------------------------------------------- rules
@dataclass(frozen=True)
class Policy:
    """The written rules. Each flag that is changed gives one realistic mistake."""

    circle_cancels: bool = True
    filled_counts: bool = True
    struck_is_void: bool = True
    skip_void: bool = True
    newest_by_date: bool = True
    one_row_each: bool = True
    code_from_list: bool = True
    look_at_department: bool = True
    two_is_missing: bool = True
    short_phone_is_missing: bool = True
    stomach_in_the_morning: bool = True
    closed: str = "chieu"  # "", "chieu" or "ca_ngay"


def chosen(boxes: dict, policy: Policy) -> list:
    good = {"x", "v"} | ({"f"} if policy.filled_counts else set()) | (set() if policy.circle_cancels else {"o"})
    return [box for box, mark in boxes.items() if mark in good]


def enter(policy: Policy = Policy()) -> list[dict]:
    """The rows of the list, one per employee, computed from the forms."""
    forms = [f for f in FORMS if not (f.void and policy.skip_void)]
    if policy.one_row_each:
        newest: dict[str, Form] = {}
        for f in sorted(forms, key=lambda f: (f.signed if policy.newest_by_date else f.number)):
            newest[f.code] = f
        forms = list(newest.values())
    rows = []
    for f in forms:
        def one(boxes: dict):
            picked = chosen(boxes, policy)
            return picked[0] if len(picked) == 1 or (picked and not policy.two_is_missing) else MISSING

        name, department = STAFF[f.code]
        if not policy.struck_is_void and f.dept_struck:
            department = f.dept_struck
        same = [c for c, (n, dep) in STAFF.items() if n == name and (dep == department or not policy.look_at_department)]
        number = f.phone_struck if f.phone_struck and not policy.struck_is_void else f.phone
        extras = [e for e in EXTRAS if e in chosen(f.extra, policy)]
        day, half = one(f.day), one(f.half)
        if "DA_DAY" in extras and half == "CHIEU" and policy.stomach_in_the_morning:
            half = "SANG"
        if day == CLOSED[0] and (half == CLOSED[1] and policy.closed or policy.closed == "ca_ngay"):
            day = MOVED
        rows.append({
            "ma_nv": same[0] if policy.code_from_list else f.code_written,
            "so_phieu": f.number,
            "goi_kham": one(f.package),
            "kham_them": ";".join(extras) or NONE,
            "ngay_kham": day.isoformat() if isinstance(day, date) else day,
            "buoi": half,
            "dien_thoai": number if len(number) == 10 or not policy.short_phone_is_missing else MISSING,
        })
    return sorted(rows, key=lambda r: r["ma_nv"])


# ---------------------------------------------------------------- the paper form
def docker(image: str, script: str, folder: Path) -> None:
    cmd = ["docker", "run", "--rm", "--network", "none", "--platform", "linux/amd64", "-v", f"{folder}:/w", "--entrypoint", "bash", image, "-c", script]
    done = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=300)
    if done.returncode:
        sys.exit(done.stdout + done.stderr)


def fonts() -> dict[str, bytes]:
    """Download the pinned fonts and check their hashes; nothing is kept between runs."""
    out = {}
    for name, (path, sha, *_) in FONTS.items():
        out[name] = urllib.request.urlopen(FONT_URL + path, timeout=60).read()
        if hashlib.sha256(out[name]).hexdigest() != sha:
            sys.exit(f"phông {name} không đúng bản đã ghim")
    return out


class Pen:
    """Writes text, ticks and corrections of one person with small random changes."""

    def __init__(self, form: Form):
        self.r = random.Random(form.number)
        _, _, self.size, self.joined = FONTS[form.hand]
        self.style = f"font-family:{form.hand};color:{form.ink};"
        self.ink = form.ink

    def write(self, text: str, scale: float = 1.0) -> str:
        out = []
        for word in text.split(" "):
            pieces = [word] if self.joined else list(word)
            shown = "".join(f'<i style="transform:translateY({self.r.uniform(-1.6, 1.6):.1f}px) rotate({self.r.uniform(-4, 4) / (3 if self.joined else 1):.1f}deg) scale({self.r.uniform(0.95, 1.06):.3f})">{p}</i>' for p in pieces)
            out.append(f'<span class="wd">{shown}</span>')
        return f'<span class="hw" style="{self.style}font-size:{self.size * scale:.0f}px;transform:rotate({self.r.uniform(-0.9, 0.5):.2f}deg)">{" ".join(out)}</span>'

    def struck(self, text: str) -> str:
        lines = "".join(f'<path d="M-3 {y + self.r.uniform(-4, 4):.1f} C 30 {y + self.r.uniform(-7, 7):.1f}, 66 {y + self.r.uniform(-7, 7):.1f}, 103 {y + self.r.uniform(-5, 5):.1f}"/>' for y in (45, 58))
        return f'<span class="struck">{self.write(text)}<svg viewBox="0 0 100 100" preserveAspectRatio="none" style="stroke:{self.ink}">{lines}</svg></span>'

    def j(self, v: float, by: float = 2.2) -> str:
        return f"{v + self.r.uniform(-by, by):.1f}"

    def mark(self, kind: str) -> str:
        """Drawn over a box of 30 x 30."""
        j, out = self.j, []
        if kind in "xof":
            out += [f'M{j(1)} {j(1)} Q{j(14)} {j(17)} {j(30)} {j(31)}', f'M{j(30)} {j(-1)} Q{j(16)} {j(13)} {j(0)} {j(30)}']
        if kind == "v":
            out += [f'M{j(3)} {j(14)} Q{j(9)} {j(20)} {j(12, 1)} {j(27, 1)} Q{j(20)} {j(8)} {j(37)} {j(-8)}']
        if kind in "of":
            points = []
            for n in range(45):
                a = -1.9 + n / 44 * 2 * math.pi * 1.08
                points.append(f"{15 + (27 + n / 14) * math.cos(a) + self.r.uniform(-0.4, 0.4):.1f} {15 + (24 + n / 16) * math.sin(a) + self.r.uniform(-0.4, 0.4):.1f}")
            out.append("M" + " L".join(points))
        strokes = "".join(f'<path d="{p}" stroke-width="{self.r.uniform(3.0, 3.6):.1f}"/>' for p in out)
        if kind == "f":
            zigzag = " L".join(f"{j(1.5 if n % 2 else 28.5, 1)} {1 + n * 28 / 15 + self.r.uniform(-0.6, 0.6):.1f}" for n in range(16))
            strokes += f'<path d="M{zigzag}" stroke-width="4.4"/>'
        return f'<svg class="mk" viewBox="0 0 30 30" style="stroke:{self.ink}">{strokes}</svg>'

    def signature(self, name: str) -> str:
        r, x, y, path = self.r, 0.0, 30.0, ["M0 30"]
        for n in range(9):
            x += r.uniform(9, 17)
            path.append(f"Q{x - r.uniform(4, 14):.1f} {y + r.uniform(-34, 26) * (1.4 if n < 2 else 0.7):.1f} {x:.1f} {y + r.uniform(-9, 9):.1f}")
        path.append(f"C{x + 20:.1f} 10 {x - 60:.1f} 62 {x - 118:.1f} {r.uniform(48, 58):.1f} S{x:.1f} 44 {x + 34:.1f} 36")
        return f'<svg class="sg" viewBox="-6 -14 200 84" style="stroke:{self.ink}"><path d="{" ".join(path)}"/></svg>'


CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{background:#fff;font-family:'Liberation Serif',serif;color:#1b1b1d}
.page{position:relative;width:1000px;height:1400px;padding:62px 66px;background:#fbf9f3;overflow:hidden;font-size:25px}
.org{font-size:20px;line-height:1.45}.no{position:absolute;right:66px;top:62px;font-size:23px}
.no b{color:#a11d1d;font-family:'Liberation Mono',monospace;font-size:27px;letter-spacing:1px}
h1{font-size:33px;text-align:center;margin:36px 0 6px}.sub{text-align:center;font-style:italic;font-size:22px;margin-bottom:22px}
.f{position:relative;height:66px;display:flex;align-items:flex-end;white-space:nowrap}
.f>em{flex:1;border-bottom:2px dotted #777;margin-left:10px;height:58px;display:flex;align-items:flex-end;gap:26px;padding-left:14px;font-style:normal}
.hw{display:inline-block;line-height:1;white-space:nowrap;filter:url(#wob);transform-origin:left bottom}.hw i{display:inline-block;font-style:normal}
.wd{display:inline-block;margin-right:.26em}
.struck{position:relative;display:inline-block}.struck>svg{position:absolute;left:0;top:0;width:100%;height:100%;overflow:visible;fill:none;stroke-width:3;stroke-linecap:round;filter:url(#wob)}
.struck path{vector-effect:non-scaling-stroke}
table{width:100%;border-collapse:collapse;margin-top:30px}td{border:1.6px solid #444;padding:19px 16px;vertical-align:middle}
td:first-child{width:252px;line-height:1.35}td small{font-size:19px;font-style:italic}
.o{display:inline-flex;align-items:center;gap:15px;margin:13px 30px 13px 12px;white-space:nowrap}
.bx{position:relative;width:30px;height:30px;border:2.2px solid #222;display:inline-block;background:#fffefa}
.mk{position:absolute;left:-2px;top:-2px;width:30px;height:30px;overflow:visible;fill:none;stroke-linecap:round;stroke-linejoin:round;filter:url(#wob)}
.lg{margin-top:20px;font-size:20px;display:flex;align-items:center;gap:14px}.lg svg{width:30px;height:30px;overflow:visible;margin-left:22px}
.end{position:absolute;right:80px;top:1092px;width:420px;text-align:center;line-height:1.3}.end .hw{margin:0 5px;vertical-align:-3px}
.sg{width:230px;height:98px;fill:none;stroke-width:2.6;stroke-linecap:round;margin-top:12px}
.st{position:absolute;mix-blend-mode:multiply;filter:url(#rub)}
"""


def boxes(options: dict, marks: dict, pen: Pen) -> str:
    return "".join(f'<span class="o"><span class="bx">{pen.mark(marks[key]) if key in marks else ""}</span>{label}</span>' for key, label in options.items())


def stamp(x: int, y: int, angle: int, uid: str) -> str:
    return f"""<svg class="st" style="left:{x - 105}px;top:{y - 105}px;transform:rotate({angle}deg);opacity:.72" width="210" height="210" viewBox="-105 -105 210 210" fill="none" stroke="#cf2b2f">
<circle r="98" stroke-width="5"/><circle r="66" stroke-width="2"/><path id="up{uid}" d="M-75 0 A75 75 0 0 1 75 0" stroke="none"/><path id="lo{uid}" d="M-88 0 A88 88 0 0 0 88 0" stroke="none"/>
<g fill="#cf2b2f" stroke="none" font-family="Liberation Sans" font-weight="bold" text-anchor="middle"><text font-size="17" letter-spacing="1"><textPath href="#up{uid}" startOffset="50%">GỐM SỨ ĐỒI THÔNG</textPath></text>
<text font-size="16" letter-spacing="1"><textPath href="#lo{uid}" startOffset="50%">PHÒNG NHÂN SỰ</textPath></text><text font-size="24" y="-4">ĐÃ</text><text font-size="21" y="22">TIẾP NHẬN</text></g></svg>"""


def page(f: Form, n: int) -> str:
    pen = Pen(f)
    name, department = STAFF[f.code]
    void = f'<svg class="st" style="left:420px;top:300px;transform:rotate(-17deg);opacity:.8" width="330" height="170" viewBox="0 0 330 170" fill="none" stroke="#c9252b"><rect x="8" y="8" width="314" height="154" rx="12" stroke-width="9"/><text x="165" y="124" font-size="112" font-weight="bold" font-family="Liberation Sans" text-anchor="middle" fill="#c9252b" stroke="none" letter-spacing="8">HỦY</text></svg>' if f.void else ""
    legend = """<div class="lg"><b>Cách đánh dấu:</b>
<svg viewBox="0 0 30 30" fill="none" stroke="#222" stroke-width="2.2"><rect x="1" y="1" width="28" height="28"/><path d="M4 4L26 26M26 4L4 26"/></svg>chọn
<svg viewBox="0 0 30 30" fill="none" stroke="#222" stroke-width="2.2"><rect x="4" y="4" width="22" height="22"/><path d="M6 6L24 24M24 6L6 24"/><circle cx="15" cy="15" r="19"/></svg>bỏ chọn
<svg viewBox="0 0 30 30" fill="#222" stroke="#222" stroke-width="2.2"><rect x="1" y="1" width="28" height="28"/></svg>chọn lại ô đã bỏ</div>"""
    return f"""<div class="page" id="p{n}"><div class="org"><b>{COMPANY.upper()}</b><br>Phòng Hành chính Nhân sự</div><div class="no">Số phiếu: <b>{f.number}</b></div>
<h1>PHIẾU ĐĂNG KÝ KHÁM SỨC KHỎE</h1><div class="sub">Đợt khám định kỳ tháng 10 năm 2026 (mỗi người một phiếu)</div>
<div class="f">Họ và tên:<em>{pen.write(name)}</em></div>
<div class="f">Bộ phận:<em>{pen.struck(f.dept_struck) if f.dept_struck else ""}{pen.write(department)}</em></div>
<div class="f">Mã nhân viên:<em>{pen.write(f.code_written) if f.code_written else ""}</em></div>
<div class="f">Số điện thoại:<em>{pen.struck(spaced(f.phone_struck)) if f.phone_struck else ""}{pen.write(spaced(f.phone))}</em></div>
<table><tr><td><b>1. Gói khám</b><br><small>(chọn một)</small></td><td>{boxes(PACKAGES, f.package, pen)}</td></tr>
<tr><td><b>2. Khám thêm</b><br><small>(chọn nhiều hoặc bỏ trống)</small></td><td>{boxes(EXTRAS, f.extra, pen)}</td></tr>
<tr><td><b>3. Ngày khám</b><br><small>(chọn một)</small></td><td>{boxes(DAYS, f.day, pen)}</td></tr>
<tr><td><b>4. Buổi khám</b><br><small>(chọn một)</small></td><td>{boxes(HALVES, f.half, pen)}</td></tr></table>{legend}
<div class="end">Ngày {pen.write(str(f.signed.day), 0.85)} tháng {pen.write(str(f.signed.month), 0.85)} năm 2026<br><b>Người đăng ký</b><br>{pen.signature(name)}</div>{stamp(*f.stamp, f"s{n}")}{void}</div>"""


def spaced(number: str) -> str:
    return f"{number[:4]} {number[4:7]} {number[7:]}"


def flat_pages() -> list[Image.Image]:
    faces = "".join(f"@font-face{{font-family:{n};src:url({n}.ttf)}}" for n in FONTS)
    filters = """<svg width="0" height="0" style="position:absolute"><filter id="wob" x="-20%" y="-20%" width="140%" height="140%"><feTurbulence type="fractalNoise" baseFrequency="0.045" numOctaves="2" seed="7"/><feDisplacementMap in="SourceGraphic" scale="3.2"/></filter>
<filter id="rub"><feTurbulence type="fractalNoise" baseFrequency="0.09" numOctaves="3" seed="4" result="n"/><feColorMatrix in="n" type="matrix" values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 -3.2 2.75" result="m"/><feComposite in="SourceGraphic" in2="m" operator="in"/></filter></svg>"""
    html = f'<!doctype html><meta charset="utf-8"><style>{faces}{CSS}</style>{filters}{"".join(page(f, n) for n, f in enumerate(FORMS))}'
    script = """cat > /tmp/s.py <<'P'
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(args=['--no-sandbox']); q=b.new_page(viewport={'width':1000,'height':1400},device_scale_factor=1.5)
    q.goto('file:///w/a.html'); q.evaluate('document.fonts.ready')
    for n in range(q.locator('.page').count()): q.locator(f'#p{n}').screenshot(path=f'/w/{n}.png')
    b.close()
P
python3 /tmp/s.py"""
    (Path.home() / ".cache").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=Path.home() / ".cache") as tmp:
        folder = Path(tmp).resolve()
        for name, data in fonts().items():
            (folder / f"{name}.ttf").write_bytes(data)
        (folder / "a.html").write_text(html, encoding="utf-8")
        docker(ENV_BASE, script, folder)
        return [Image.open(folder / f"{n}.png").convert("RGB") for n in range(len(FORMS))]


# ---------------------------------------------------------------- the photo
FRAME = (1200, 1600)


def cloud(g: np.random.Generator, size: tuple[int, int], cells: tuple[int, int]) -> np.ndarray:
    """Smooth random field between -1 and 1."""
    small = Image.fromarray((g.random(cells[::-1]) * 255).astype("uint8"))
    return np.asarray(small.resize(size, Image.Resampling.BICUBIC), dtype=float) / 127.5 - 1


def desk(kind: str, g: np.random.Generator) -> np.ndarray:
    w, h = FRAME
    if kind == "wood":
        base = np.array([134, 98, 66.0])
        tone = 0.10 * cloud(g, FRAME, (5, 90)) + 0.07 * cloud(g, FRAME, (14, 330)) + 0.05 * cloud(g, FRAME, (3, 4))
    elif kind == "grey":
        base = np.array([112, 114, 118.0])
        tone = 0.06 * cloud(g, FRAME, (150, 200)) + 0.05 * cloud(g, FRAME, (4, 5))
    else:
        base = np.array([196, 193, 186.0])
        tone = 0.03 * cloud(g, FRAME, (60, 80)) + 0.05 * cloud(g, FRAME, (3, 3))
    return base[None, None, :] * (1 + tone.reshape(h, w, 1))


def corners(size: tuple[int, int], cam: dict) -> list[tuple[float, float]]:
    """Where a camera above the desk sees the four corners of the paper."""
    w, h = size
    a, tx, ty = (math.radians(v) for v in (cam["angle"], *cam["tilt"]))
    out = []
    for x, y in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)):
        x, y = x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)
        z = y * math.sin(tx) + x * math.sin(ty)
        x, y = x * math.cos(ty), y * math.cos(tx)
        s = 2.6 * h / (2.6 * h + z)
        out.append((x * s, y * s))
    xs, ys = [p[0] for p in out], [p[1] for p in out]
    fit = min(FRAME[0] * 0.945 / (max(xs) - min(xs)), FRAME[1] * 0.945 / (max(ys) - min(ys)))
    mx, my = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    return [((x - mx) * fit + FRAME[0] / 2, (y - my) * fit + FRAME[1] / 2) for x, y in out]


def photograph(flat: Image.Image, f: Form) -> bytes:
    g = np.random.default_rng(int(re.sub(r"\D", "", f.photo)))
    w, h = flat.size
    paper = np.asarray(flat, dtype=float)
    fold = np.exp(-((np.arange(h) - h * g.uniform(0.48, 0.52)) / 5.0) ** 2)
    shade = 1 + 0.018 * cloud(g, flat.size, (4, 6)) - 0.10 * fold[:, None]
    flat = Image.fromarray(np.clip(paper * shade[:, :, None], 0, 255).astype("uint8"))
    target = corners((w, h), f.camera)
    rows, right = [], []
    for (x, y), (u, v) in zip(target, ((0, 0), (w, 0), (w, h), (0, h))):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        right += [u, v]
    coefficients = np.linalg.solve(np.array(rows, dtype=float), np.array(right, dtype=float)).tolist()
    seen = flat.transform(FRAME, Image.Transform.PERSPECTIVE, coefficients, Image.Resampling.BICUBIC)
    mask = Image.new("L", FRAME, 0)
    ImageDraw.Draw(mask).polygon(target, fill=255)
    soft = mask.filter(ImageFilter.GaussianBlur(1.0))
    under = Image.new("L", FRAME, 0)
    under.paste(mask, (9, 13))
    under = np.asarray(under.filter(ImageFilter.GaussianBlur(13)), dtype=float)[:, :, None] / 255
    alpha = np.asarray(soft, dtype=float)[:, :, None] / 255
    scene = desk(f.camera["desk"], g) * (1 - 0.5 * under) * (1 - alpha) + np.asarray(seen, dtype=float) * alpha
    yy, xx = np.mgrid[0 : FRAME[1], 0 : FRAME[0]]
    a = math.radians(f.camera["light"])
    ramp = ((xx / FRAME[0] - 0.5) * math.cos(a) + (yy / FRAME[1] - 0.5) * math.sin(a)) * 0.34
    light = 0.90 + ramp + 0.04 * cloud(g, FRAME, (3, 4))
    cast = np.array([1.02, 1.0, 0.95]) if f.camera["desk"] == "wood" else np.array([0.98, 1.0, 1.02])
    scene = Image.fromarray(np.clip(scene * light[:, :, None] * cast, 0, 255).astype("uint8")).filter(ImageFilter.GaussianBlur(0.75))
    grain = g.normal(0, 4.2, (FRAME[1], FRAME[0], 1)) + g.normal(0, 1.6, (FRAME[1], FRAME[0], 3))
    out = io.BytesIO()
    Image.fromarray(np.clip(np.asarray(scene, dtype=float) + grain, 0, 255).astype("uint8")).save(out, "JPEG", quality=80)
    return out.getvalue()


# ---------------------------------------------------------------- documents
COLUMNS = ["ma_nv", "so_phieu", "goi_kham", "kham_them", "ngay_kham", "buoi", "dien_thoai"]


def roster_csv() -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["ma_nv", "ho_ten", "bo_phan"])
    w.writerows([code, name, department] for code, (name, department) in sorted(STAFF.items()))
    return out.getvalue()


def policy_html() -> str:
    row = lambda cells, el="td": "<tr>" + "".join(f"<{el}>{c}</{el}>" for c in cells) + "</tr>"
    packages = "".join(row((f"<b>{k}</b>", v)) for k, v in PACKAGES.items())
    extras = "".join(row((f"<b>{k}</b>", v)) for k, v in EXTRAS.items())
    return f"""<!doctype html><html lang="vi"><head><meta charset="utf-8"><title>Quy định đăng ký khám sức khỏe định kỳ</title><style>
@page{{size:A4;margin:18mm 20mm 18mm 24mm}} body{{font-family:"Liberation Serif",serif;font-size:11.5pt;line-height:1.4;margin:0}}
h1{{font-size:14.5pt;text-align:center;margin:10pt 0 2pt}} h2{{font-size:12.5pt;margin:12pt 0 5pt}} .sub{{text-align:center;margin:0 0 10pt}}
p{{margin:0 0 6.5pt;text-align:justify}} .co{{font-weight:bold;margin:0}} .page{{break-before:page}} .sign{{margin-top:12pt;text-align:right}}
table{{border-collapse:collapse;width:100%;margin:2pt 0 8pt;font-size:10.8pt}} td,th{{border:0.7pt solid #555;padding:2.6pt 5pt;text-align:left;vertical-align:top}}
th{{background:#eee}} tr,.whole{{break-inside:avoid}}</style></head><body>
<p class="co">{COMPANY.upper()}</p><p>Số: 17/QĐ-HCNS</p>
<h1>QUY ĐỊNH ĐĂNG KÝ KHÁM SỨC KHỎE ĐỊNH KỲ THÁNG 10/2026</h1><p class="sub">Phòng Hành chính Nhân sự</p>
<p><b>Điều 1. Phạm vi.</b> Phòng Hành chính Nhân sự tổng hợp các phiếu đăng ký thành một bảng gửi {CLINIC}. Mỗi nhân viên có ít nhất một phiếu còn hiệu lực (Điều 4) thì có đúng một dòng trong bảng, nhân viên không có phiếu nào còn hiệu lực thì không có dòng. Các phiếu được chụp bằng điện thoại, ảnh có thể nghiêng hoặc bị lật ngược; các giá trị cần dùng đều đọc được trên ảnh.</p>
<p><b>Điều 2. Dấu đóng trên phiếu.</b> Dấu tròn đỏ "ĐÃ TIẾP NHẬN" của Phòng Nhân sự chỉ xác nhận đã nhận phiếu. Dấu có thể đóng đè lên chữ viết; phần chữ bên dưới vẫn là nội dung của phiếu.</p>
<p><b>Điều 3. Xác định nhân viên.</b> Nhân viên được xác định theo họ tên và bộ phận viết trên phiếu, đối chiếu với danh sách nhân viên. Mã nhân viên do người điền tự viết chỉ để tham khảo, có thể sai hoặc để trống; mã dùng trong bảng là mã ghi trong danh sách. Hai người trùng họ tên được phân biệt bằng bộ phận. Chữ bị gạch ngang là chữ đã hủy; chỉ lấy chữ viết lại ở cùng dòng.</p>
<p><b>Điều 4. Phiếu hủy và phiếu trùng.</b> Phiếu đóng dấu chữ "HỦY" màu đỏ không có hiệu lực. Nếu một nhân viên còn nhiều phiếu có hiệu lực thì chỉ tính phiếu có ngày ký (ghi ở cuối phiếu: "Ngày … tháng … năm 2026") muộn nhất; số phiếu không dùng để so thứ tự. Mọi giá trị lấy từ đúng phiếu đó, không bổ sung từ phiếu khác.</p>
<p><b>Điều 5. Ô lựa chọn.</b> Cách đánh dấu in ở cuối phiếu: dấu ✗ hoặc dấu ✓ trong ô là chọn; ô đã có dấu ✗ và được khoanh tròn bên ngoài là bỏ chọn (coi như không đánh dấu); ô đã bỏ chọn rồi được tô kín lại là chọn. Với mục ghi "chọn một" (gói khám, ngày khám, buổi khám): đúng một ô được chọn thì lấy ô đó, không có ô nào hoặc từ hai ô trở lên được chọn thì ghi <b>THIEU</b>. Với mục "khám thêm": lấy mọi ô được chọn, không có ô nào thì ghi <b>KHONG</b>.</p>
<p><b>Điều 6. Số điện thoại.</b> Ghi 10 chữ số liền nhau, không có dấu cách. Số nào không đủ 10 chữ số thì ghi <b>THIEU</b>. Số bị gạch bỏ thì lấy số viết lại.</p>
<p><b>Điều 7. Soi dạ dày.</b> Soi dạ dày chỉ thực hiện vào buổi sáng vì người khám phải nhịn ăn. Phiếu chọn Soi dạ dày mà buổi khám là buổi chiều thì ghi buổi <b>SANG</b>, ngày khám giữ nguyên. Nếu buổi khám là THIEU thì giữ THIEU.</p>
<p><b>Điều 8. Lịch của phòng khám.</b> Thực hiện theo Thông báo số 05/TB-PK của {CLINIC} kèm theo quy định này (sau Điều 7).</p>
<p><b>Điều 9. Mẫu bảng tổng hợp.</b> Các cột và giá trị ghi như sau.</p>
<table>{row(("Cột", "Giá trị"), "th")}
{row(("<b>ma_nv</b>", "mã nhân viên theo danh sách"))}{row(("<b>so_phieu</b>", "số phiếu (in màu đỏ ở góc trên bên phải) của phiếu được tính, ví dụ PK-0107"))}
{row(("<b>goi_kham</b>", "mã gói khám ở Phụ lục, hoặc THIEU"))}{row(("<b>kham_them</b>", "các mã khám thêm ở Phụ lục, cách nhau bằng dấu chấm phẩy, theo đúng thứ tự trong Phụ lục; KHONG nếu không có"))}
{row(("<b>ngay_kham</b>", "ngày dạng năm-tháng-ngày, ví dụ 2026-10-20, hoặc THIEU"))}{row(("<b>buoi</b>", "SANG hoặc CHIEU, hoặc THIEU"))}
{row(("<b>dien_thoai</b>", "10 chữ số hoặc THIEU"))}</table>
<h2>Phụ lục. Mã gói khám và khám thêm</h2>
<table>{row(("Mã gói khám", "Tên trên phiếu"), "th")}{packages}</table>
<table>{row(("Mã khám thêm (theo thứ tự ghi)", "Tên trên phiếu"), "th")}{extras}</table>
<p class="sign"><b>TRƯỞNG PHÒNG HÀNH CHÍNH NHÂN SỰ</b><br>(đã ký)<br>Tạ Thị Hồng Nhung</p>
<p class="co page">{CLINIC.upper()}</p><p>Số: 05/TB-PK</p>
<h1>THÔNG BÁO</h1><p class="sub">Về lịch khám sức khỏe định kỳ của {COMPANY}<br>Ngày 07/10/2026</p>
<p>Do thay đổi lịch của bác sĩ, phòng khám <b>nghỉ buổi chiều ngày 21/10/2026</b>. Buổi sáng ngày 21/10/2026 và các buổi khác vẫn khám như kế hoạch. Người đã đăng ký khám buổi chiều ngày 21/10/2026 được chuyển sang <b>buổi chiều ngày 22/10/2026</b>. Các ngày và buổi khác không thay đổi.</p>
<p class="sign"><b>GIÁM ĐỐC PHÒNG KHÁM</b><br>(đã ký)<br>Vương Đình Khoa</p>
</body></html>"""


def html_to_pdf(html: str) -> bytes:
    script = """from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox"]); g = b.new_page(); g.goto("file:///w/a.html")
    g.pdf(path="/w/a.pdf", prefer_css_page_size=True, print_background=True); b.close()
"""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        (root / "a.html").write_text(html, encoding="utf-8")
        (root / "a.py").write_text(script, encoding="utf-8")
        docker(ENV_BASE, "python3 /w/a.py", root)
        return re.sub(rb"D:\d{14}\+00'00'", b"D:20261007000000+00'00'", (root / "a.pdf").read_bytes())


# ---------------------------------------------------------------- output
def write_output(folder: Path, policy: Policy = Policy()) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(COLUMNS)
    w.writerows([r[c] for c in COLUMNS] for r in enter(policy))
    (folder / "dang_ky_kham.csv").write_text(out.getvalue(), encoding="utf-8")


def gold() -> dict:
    return {"nhan_vien": {r["ma_nv"]: {c: r[c] for c in COLUMNS[1:]} for r in enter()}}


def sha_of(folder: Path) -> dict[str, str]:
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file()}


TASK_TOML = f"""schema_version = "1.4"

artifacts = [
  {{ source = "/app/output" }},
  {{ source = "/app/files" }},
]

[task]
name = "potato/{NAME}"
version = "0.1.0"

[agent]
timeout_sec = 600.0

[environment]
build_timeout_sec = 600.0
network_mode = "allowlist"
allowed_hosts = ["pypi.org", "files.pythonhosted.org", "deb.debian.org"]

[verifier]
timeout_sec = 120.0
environment_mode = "separate"
network_mode = "no-network"
"""


def main() -> None:
    files = HERE / "environment/files"
    shutil.rmtree(files, ignore_errors=True)
    (files / "phieu").mkdir(parents=True)
    for f, flat in zip(FORMS, flat_pages()):
        (files / "phieu" / f.photo).write_bytes(photograph(flat, f))
    (files / "danh_sach_nhan_vien.csv").write_text(roster_csv(), encoding="utf-8")
    (files / "quy_dinh_dang_ky_kham.pdf").write_bytes(html_to_pdf(policy_html()))
    write_output(HERE / "solution/ket_qua")
    (HERE / "tests").mkdir(exist_ok=True)
    (HERE / "tests/gold.json").write_text(json.dumps(gold(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (HERE / "tests/files.json").write_text(json.dumps(sha_of(files), indent=1) + "\n", encoding="utf-8")
    (HERE / "task.toml").write_text(TASK_TOML, encoding="utf-8")
    (HERE / "environment/Dockerfile").write_text(f"FROM {ENV_BASE}\nCOPY files/ /app/files/\nRUN mkdir -p /app/output\n", encoding="utf-8")
    (HERE / "tests/Dockerfile").write_text(f"FROM {VERIFIER_BASE}\nCOPY . /tests/\n", encoding="utf-8")
    (HERE / "tests/test.sh").write_text("#!/bin/bash\npython3 /tests/grade.py\n", encoding="utf-8")
    (HERE / "solution/solve.sh").write_text('#!/bin/bash\nset -euo pipefail\nmkdir -p /app/output\ncp /solution/ket_qua/dang_ky_kham.csv /app/output/\n', encoding="utf-8")
    print("đã tạo", NAME)


if __name__ == "__main__":
    main()
