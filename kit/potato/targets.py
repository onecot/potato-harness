"""Finds controls on a screenshot and draws their numbers beside them."""

from dataclasses import dataclass

import cv2
import numpy as np

from .screens import MARKED, brightest, darkest, marked

PINK = (120, 0, 210)
MAX_TARGETS = 160  # Numbered controls of one page. Links are found by their text.
SELECTED = (132, 105, 74)  # Selected row in Tk's default theme (BGR).
WINDOW = 217  # Gray of a Tk window.
POINTED = 236  # Its gray under the pointer.
TK_EDGES = (130, 255), ((145, 154, 158), (200, 205, 207))  # Upper and lower edge of small Tk boxes in two themes.
BUTTON_FACE = 239  # Gray of Chromium's own buttons.
WIDEST = 900  # Controls are not wider than this.
# The signs at the right end of Chromium's own date and time fields: how dark each pixel is, from 0 to f.
DATE_SIGNS = {
    "date": """
        00461000016400 15bb766667bb51 5ceeeddddefec5 8effffffffffe8 8c9888888889c8 89311111111398 89200000000298
        89200000000298 89200000000298 89200000000298 89200000000298 8a3111111113a8 7ba99999999ab6 26777777777751""",
    "time": """
        00026bdda62000 015cfdbbdfc510 05dd732137dd40 2cd40143005ec2 7f7001a60018f6 cd3002a71003da eb1002a71002cd
        eb10019b5102bd bd300027b823db 6f7100014748f6 2ce41000015ec2 05dd731137ed40 015cfdbbdfc410 00026beda62000""",
}
_SIGNS = {
    kind: np.array([[int(digit, 16) for digit in row] for row in text.split()], np.float32)
    for kind, text in DATE_SIGNS.items()
}


@dataclass(frozen=True)
class Target:
    kind: str  # field, date, select, check, button, link, row, menu or text, any other sign that marks() has found
    x: int
    y: int
    w: int
    h: int

    @property
    def center(self) -> tuple[int, int]:
        return self.x + self.w // 2, self.y + self.h // 2

    def contains(self, x: float, y: float) -> bool:
        return self.x <= x < self.x + self.w and self.y <= y < self.y + self.h


def _runs(mask: np.ndarray, shortest: int) -> np.ndarray:
    """All horizontal runs as rows of (y, x0, x1)."""
    padded = np.zeros((mask.shape[0], mask.shape[1] + 2), np.int8)
    padded[:, 1:-1] = mask
    step = np.diff(padded, axis=1)
    y, start = np.nonzero(step == 1)
    _, end = np.nonzero(step == -1)
    keep = end - start >= shortest
    return np.stack([y[keep], start[keep], end[keep]], axis=1)


def _gap(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return brightest(cv2.absdiff(a, b))


def _lines(image: np.ndarray, shortest: int) -> np.ndarray:
    """Horizontal lines of one color, one or two pixels thick, that stand out on both sides."""
    along = np.zeros(image.shape[:2], bool)
    along[:, :-1] = _gap(image[:, :-1], image[:, 1:]) <= 3
    along[:, 1:] |= along[:, :-1]
    line = np.zeros(image.shape[:2], bool)
    above = _gap(image[1:-2], image[:-3]) >= 5
    below = _gap(image[1:-2], image[2:-1])
    second = _gap(image[1:-2], image[3:]) >= 5
    line[1:-2] = above & ((below >= 5) | ((below <= 3) & second))
    return _runs(line & along, shortest)


def _side(image: np.ndarray, color: np.ndarray, columns: range, top: int, bottom: int) -> int | None:
    """The first of these columns that has a vertical border of this color between two rows."""
    inset = min(10, (bottom - top) // 3)
    columns = [x for x in columns if 0 <= x < image.shape[1]]
    if not columns or bottom - inset < top + inset:
        return None
    first, last = min(columns), max(columns)
    part = image[top + inset : bottom - inset + 1, first : last + 1].astype(np.int16)
    drawn = np.count_nonzero(brightest(np.abs(part - color)) <= 14, axis=0) >= 0.9 * len(part)
    return next((x for x in columns if drawn[x - first]), None)


def _ink(area: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(area, cv2.COLOR_BGR2GRAY).astype(np.int16)
    return np.abs(gray - np.median(gray)) > 45


def date_sign(image: np.ndarray, t: Target) -> str | None:
    """"date" or "time" if this is one of Chromium's own date and time fields, told by the sign at its right end."""
    if not (15 <= t.h <= 60 and t.w >= 60):
        return None
    inside = cv2.cvtColor(image[t.y + 3 : t.y + t.h - 3, t.x + 3 : t.x + t.w - 3], cv2.COLOR_BGR2GRAY).astype(np.float32)
    dark = np.abs(inside - np.median(inside))
    columns = np.flatnonzero((dark > 60).any(axis=0))
    breaks = np.flatnonzero(np.diff(columns) > 3)
    if not len(breaks):
        return None
    sign = dark[:, columns[breaks[-1] + 1] : columns[-1] + 1]
    rows = np.flatnonzero((sign > 60).any(axis=1))
    sign = sign[rows[0] : rows[-1] + 1]
    h, w = sign.shape
    if not (8 <= w <= 30 and 0.8 <= h / w <= 1.3):
        return None
    sign = cv2.resize(sign, (14, 14), interpolation=cv2.INTER_AREA if min(h, w) >= 14 else cv2.INTER_LINEAR)

    def alike(other: np.ndarray) -> float:
        a, b = sign - sign.mean(), other - other.mean()
        return float((a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum() + 1e-6))

    best = max(_SIGNS, key=lambda kind: alike(_SIGNS[kind]))
    return best if alike(_SIGNS[best]) >= 0.75 else None


def date_part(image: np.ndarray, t: Target, arrow: int | None = None) -> tuple[str, bool] | None:
    """What a date or time field asks for first, and whether a time follows the date.

    The first part has to be empty and marked. Its look tells what belongs there: "month" (mm), "day" (dd),
    "name" of a month, "week" or "time" (two dashes). None if nothing is marked in this field.
    arrow: the mouse pointer hides the text from this column of the field on.
    """
    area = image[max(0, t.y + 2) : t.y + t.h - 2, max(0, t.x + 2) : t.x + t.w - 2]
    blue = marked(area)
    if np.count_nonzero(blue) < 40:
        return None
    rows, columns = np.flatnonzero(blue.any(axis=1)), np.flatnonzero(blue.any(axis=0))
    top, bottom, left, right = rows[0], rows[-1] + 1, columns[0], columns[-1] + 1
    height, width = bottom - top, right - left
    white = area[top : top + round(0.8 * height), left : min(right, arrow or right)].min(axis=2) >= 170
    if np.count_nonzero(white.any(axis=1)) <= max(3, 0.2 * height):  # Dashes.
        if width > 1.6 * height:
            return "name", False
        return ("week" if left > 1.5 * height else "time"), False
    inside = cv2.cvtColor(area[4:-4, :-4], cv2.COLOR_BGR2GRAY).astype(np.int16)  # Without the frame.
    drawn = np.flatnonzero((np.abs(inside - np.median(inside)) > 60).any(axis=0))
    drawn = drawn[drawn >= left]
    wide = np.flatnonzero(np.diff(drawn) > 10)  # The space before the sign at the right end.
    length = (drawn[wide[-1]] if len(wide) else drawn[-1]) + 1 - left
    return ("month", bool(length > 4.2 * width)) if width >= 1.3 * height else ("day", bool(length > 5.7 * width))


def uncover(image: np.ndarray, x: int, y: int) -> None:
    """Draw the background over the mouse pointer, so that the lines of a control below it are whole again."""
    for left, right, top, bottom in ((5, 6, 12, 13), (1, 14, 1, 21)):  # The text cursor, then the arrow.
        rows = slice(max(0, y - top), max(0, y + bottom))
        if left < x < image.shape[1]:
            image[rows, x - left : x + right] = image[rows, x - left - 1 : x - left]


def _control_kind(image: np.ndarray, x: int, y: int, w: int, h: int) -> str:
    """Tell an input from a light button or a drop-down list by where its text is."""
    if date_sign(image, Target("field", x, y, w, h)):
        return "date"
    drawn = _ink(image[y + 3 : y + h - 3, x + 3 : x + w - 3])
    columns = np.flatnonzero(drawn.any(axis=0))
    if not len(columns) or h > 60:
        return "field"
    # A drop-down arrow is a small wide mark near the right edge, apart from the text.
    breaks = np.flatnonzero(np.diff(columns) > 3)
    last = columns[breaks[-1] + 1] if len(breaks) else columns[0]
    width = columns[-1] + 1 - last
    rows = np.flatnonzero(drawn[:, last : columns[-1] + 1].any(axis=1))
    if 6 <= width <= 12 and rows[-1] - rows[0] + 1 <= 8 and w - 6 - columns[-1] <= 14 and len(breaks):
        return "select"
    left, right = columns[0], w - 6 - 1 - columns[-1]
    if abs(int(left) - int(right)) > 5 or left < 3 or w > 320:
        return "field"
    if w >= 40 or h > 22:
        return "button"
    fill = np.median(image[y + 2 : y + h - 2, x + 2 : x + w - 2], axis=(0, 1))
    return "button" if np.abs(fill - BUTTON_FACE).max() <= 1 else "badge"


def _outlined(image: np.ndarray) -> list[Target]:
    """Inputs, drop-down lists and light buttons: a closed border of one color."""
    lines = _lines(image, 14)
    if len(lines) > 6000:
        return []
    colors = image[lines[:, 0], (lines[:, 1] + lines[:, 2]) // 2].astype(np.int16)
    found: list[Target] = []
    by_ends: dict[tuple[int, int], list[int]] = {}
    for index, (_, start, end) in enumerate(lines.tolist()):
        by_ends.setdefault((start // 4, end // 4), []).append(index)
    for index, (top, start, end) in enumerate(lines.tolist()):
        near = [
            i for a in (-1, 0, 1) for b in (-1, 0, 1)
            for i in by_ends.get((start // 4 + a, end // 4 + b), ()) if i > index
        ]
        lined = False
        for other in sorted(near):
            bottom, first, last = lines[other].tolist()
            if not 13 <= bottom - top <= 330 or abs(first - start) > 2 or abs(last - end) > 2:
                continue
            color = colors[index]
            if np.abs(colors[other] - color).max() > 12:
                continue
            left = _side(image, color, range(start + 1, start - 12, -1), top, bottom)
            right = _side(image, color, range(end - 2, end + 11), top, bottom)
            if left is None or right is None:
                continue
            # The border of a table cell goes on past its corner.
            above, below = (
                any(
                    len(part) and np.abs(part - color).max() <= 14
                    for part in (image[rows, x].astype(np.int16) for x in (left, right))
                )
                for rows in (slice(max(0, top - 6), top - 1), slice(bottom + 3, bottom + 8))
            )
            if above:
                break  # So does that of the higher boxes from this line on.
            if below:
                lined = True
                continue
            box = left, top, right - left + 1, bottom - top + 1
            if box[3] > 60 and np.median(image[top + 2 : bottom - 1, left + 2 : right - 1], axis=(0, 1)).min() < 250:
                break  # A picture, not a large input.
            # A box with lines from side to side is a column of a table.
            found.append(Target("column" if lined else _control_kind(image, *box), *box))
            break
    # Boxes that share a side are the headings or columns of a table.
    return [
        t for t in found
        if t.w <= WIDEST and t.kind != "column" and not any(
            t is not o and abs(t.y - o.y) <= 1 and abs(t.h - o.h) <= 2
            and (abs(t.x + t.w - o.x) <= 2 or abs(o.x + o.w - t.x) <= 2)
            for o in found
        )
    ]


def _focused(image: np.ndarray) -> list[Target]:
    """Inputs with the cursor: a white box inside a thick dark or colored frame."""
    white = cv2.inRange(image, (252, 252, 252), (255, 255, 255))
    count, _, stats, _ = cv2.connectedComponentsWithStats(white, connectivity=4)
    found = []
    for x, y, w, h, area in stats[1:count].tolist():
        if w < 24 or not 12 <= h <= 330 or w > WIDEST or area < 0.55 * w * h or min(x, y) < 3:
            continue
        if x + w + 3 > image.shape[1] or y + h + 3 > image.shape[0]:
            continue
        inset_x, inset_y = min(8, w // 4), min(6, h // 4)
        across, down = slice(x + inset_x, x + w - inset_x), slice(y + inset_y, y + h - inset_y)
        # Two pixels on each side have to belong to the frame.
        sides = [
            image[y - 2 : y, across], image[y + h : y + h + 2, across],
            image[down, x - 2 : x], image[down, x + w : x + w + 2],
        ]
        if h > 60:  # A large input has a thin frame. A box on a page that is darkened has none.
            around = image[max(0, y - 7) : max(0, y - 5), across], image[y + h + 5 : y + h + 7, across]
            if all(part.size and np.abs(np.median(part, axis=(0, 1)) - np.median(side, axis=(0, 1))).max() <= 12
                   for part, side in zip(around, sides)):
                continue
        colors = [np.median(side.reshape(-1, 3), axis=0) for side in sides]
        if all(255 - c.min() >= 60 for c in colors) and max(np.abs(c - colors[0]).max() for c in colors) <= 40:
            if all(np.mean(255 - side.min(axis=2) >= 50) >= 0.95 for side in sides):
                found.append(Target(_control_kind(image, x - 2, y - 2, w + 4, h + 4), x - 2, y - 2, w + 4, h + 4))
    return found


def _around_link(image: np.ndarray, t: Target) -> bool:
    """Whether this frame is the one of a selected link: in an input, the text has a margin."""
    columns = np.flatnonzero((image[t.y : t.y + t.h, t.x : t.x + t.w] == MARKED).all(axis=2).any(axis=0))
    return len(columns) > 0 and columns[0] <= 2 and t.w - columns[-1] <= 3


def _plain(area: np.ndarray, spread: int = 10) -> bool:
    return bool(area.size) and np.ptp(area.reshape(-1, 3), axis=0).max() <= spread


def _is_tick(mark: np.ndarray) -> bool:
    """Whether a drawn sign goes down from its left end and then up to the right, like a tick."""
    count, _, stats, _ = cv2.connectedComponentsWithStats(mark.astype(np.uint8), connectivity=8)
    if count < 2 or not 0.05 <= mark.mean() <= 0.5 or stats[1:, cv2.CC_STAT_AREA].max() < 0.8 * mark.sum():
        return False
    rows, columns = np.nonzero(mark)
    height, width = mark.shape
    left, right = rows[columns == columns.min()].mean(), rows[columns == columns.max()].mean()
    lowest = columns[rows == rows.max()].mean()
    return (
        np.ptp(columns) >= 0.4 * width and right < 0.45 * height
        and 0.35 * height < left < 0.85 * height and lowest < 0.55 * width
    )


def ticked(image: np.ndarray, t: Target) -> bool | None:
    """The state of a checkbox, a round option or a switch. None if this place looks like none of them."""
    crop = image[t.y : t.y + t.h, t.x : t.x + t.w].astype(np.int16)
    h, w = crop.shape[:2]
    if min(h, w) < 9:
        return None
    middle = slice(w // 2 - 1, w // 2 + 1)
    for above, below in TK_EDGES:
        if np.abs(crop[0, middle] - above).max() <= 12 and np.abs(crop[-1, middle] - below).max() <= 5:
            return _tk_ticked(crop)
    if min(h, w) < 11:
        return None
    if w > 1.4 * h:
        return _switched(crop)

    def color(area: np.ndarray) -> np.ndarray:
        return np.median(area.reshape(-1, 3), axis=0)

    def far(area: np.ndarray, other: np.ndarray) -> np.ndarray:
        return np.abs(area - other).max(axis=-1)

    cut = max(3, round(0.3 * min(h, w)))
    sides = np.concatenate([crop[0, cut:-cut], crop[-1, cut:-cut], crop[cut:-cut, 0], crop[cut:-cut, -1]])
    if far(sides, color(sides)).max() <= 14:  # A box.
        inside = crop[3:-3, 3:-3]
        if _plain(inside):
            return None if far(color(inside), color(sides)) < 24 else False
        inside = crop[2:-2, 2:-2]
        sign = far(inside, color(inside))
        return sign.max() >= 24 and _is_tick(sign >= 0.4 * sign.max()) or None
    # A ring looks the same from all sides. A letter O does not.
    turned = np.abs(crop - np.rot90(crop)).max(axis=2) if h == w else np.full(1, 255)
    if turned.max() > 90 or turned.mean() > 12:
        return None
    away = np.hypot(*(np.indices((h, w)) - (h - 1) / 2)) / (h / 2)
    ring, dot = color(crop[(away > 0.86) & (away < 0.95)]), crop[away < 0.35]
    if _plain(crop[away < 0.66]):  # Empty, unless it is a colored dot with a soft edge.
        return False if far(color(dot), ring) >= 24 and far(color(dot), crop[0, 0]) < far(ring, crop[0, 0]) else None
    bands = [color(band) for start in (0.5, 0.6, 0.7, 0.8) if (band := crop[(away > start) & (away < start + 0.1)]).size]
    apart = [float(far(band, color(dot))) for band in bands]
    # A gap between the dot and the ring, or a light dot on a dark ground. The dot of a status has neither.
    gap = max(apart) >= 24 and far(ring, color(dot)) + 12 < max(apart)
    return _plain(dot, 24) and (gap or min(apart[:3]) >= 60) or None


def _tk_ticked(crop: np.ndarray) -> bool | None:
    """The state of a sunken box, diamond or circle of Tk: filled or with a black sign when it is ticked."""
    inside = crop[3:-3, 3:-3].reshape(-1, 3)
    if inside.min() >= 250:
        return False
    if np.mean(np.abs(inside - SELECTED).max(axis=1) <= 6) > 0.9:
        return True
    black = inside.max(axis=1) <= 40
    return True if 0.1 <= black.mean() <= 0.9 and np.all(black | (inside.min(axis=1) >= 250)) else None


def _switched(crop: np.ndarray) -> bool | None:
    """The state of a switch: a bar with round ends and a light round knob at one of them."""
    h, w = crop.shape[:2]
    light = crop.min(axis=2) >= 235
    middle = light[h // 2]
    knob = np.flatnonzero(middle[2:-2]) + 2
    if not 0.5 * h <= len(knob) <= h or np.ptp(knob) != len(knob) - 1:
        return None
    bar = np.delete(crop[h // 2 - 2 : h // 2 + 3], np.arange(max(0, knob[0] - 3), min(w, knob[-1] + 4)), axis=1)[:, 2:-2]
    left, right = knob[0], w - 1 - knob[-1]
    if not _plain(bar, 16) or not bar.size or min(left, right) > 0.3 * h or max(left, right) < 0.45 * h:
        return None
    return bool(left > right)


def _checks(image: np.ndarray, least: int = 11, contrast: int = 24) -> list[Target]:
    """Checkboxes, round options and switches: small figures apart from all text."""
    edges = cv2.morphologyEx(image, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    edges = brightest(edges) > contrast
    count, _, stats, _ = cv2.connectedComponentsWithStats(edges.astype(np.uint8), connectivity=8)
    found = []
    for x, y, w, h, _ in stats[1:count].tolist():
        # The edge takes in one more pixel on each side.
        t = Target("check", x + 1, y + 1, w - 2, h - 2)
        if not (least <= t.h <= 28 and (abs(t.w - t.h) <= 1 and t.w <= 26 or 1.4 * t.h < t.w <= 2.6 * t.h)):
            continue
        around = image[max(0, t.y - 2) : t.y + t.h + 2, max(0, t.x - 2) : t.x + t.w + 2]
        if around.shape[:2] != (t.h + 4, t.w + 4):
            continue
        beside = np.concatenate([around[:2].reshape(-1, 3), around[-2:].reshape(-1, 3), around[:, :2].reshape(-1, 3), around[:, -2:].reshape(-1, 3)])
        if _plain(beside, 16) and ticked(image, t) is not None:
            found.append(t)
    return found


def _raised(image: np.ndarray) -> list[Target]:
    """Tk buttons and drop-down lists: light edges on one side, dark edges on the other."""
    lines = _lines(image, 26)
    if len(lines) > 6000:
        return []
    middle = (lines[:, 1] + lines[:, 2]) // 2
    shade = image[lines[:, 0], middle].min(axis=1)
    light = [tuple(line) for line, s in zip(lines.tolist(), shade) if s >= 250]
    dark = [tuple(line) for line, s in zip(lines.tolist(), shade) if 100 <= s <= 150]
    found = []
    for upper, lower, kind in ((light, dark, "button"), (dark, light, "select")):
        for top, start, end in upper:
            for bottom, first, last in lower:
                if not 18 <= bottom - top <= 48 or abs(first - start) > 3 or abs(last - end) > 3:
                    continue
                if end - start > 420:
                    continue
                core = image[top + 2 : bottom - 1, start + 2 : end - 2]
                fill = np.median(core.reshape(-1, 3), axis=0)
                plain = np.abs(core.astype(np.int16) - fill).max(axis=2) <= 6
                if kind == "select":  # The text of the chosen option can be selected.
                    plain |= np.abs(core.astype(np.int16) - SELECTED).max(axis=2) <= 6
                if np.mean(plain) < 0.5:
                    continue
                if kind == "button" and bottom - top < 21:
                    continue  # A column heading.
                if kind == "select" and fill.min() >= 250:
                    continue  # An input, found by its white area.
                box = start, top, end - start, bottom - top + 1
                if kind == "select" and _arrows(image, *box) != 1:
                    if fill.max() < 210:
                        continue  # A tab.
                    kind = "field"  # It takes no text now.
                found.append(Target(kind, *box))
                break
    return found


def _menus(image: np.ndarray) -> list[Target]:
    """Entries of open Tk menus: a gray box, white above and on the left, dark below and on the right."""
    white, dark = (cv2.inRange(image, (low,) * 3, (high,) * 3) // 255 for low, high in ((250, 255), (122, 138)))
    above = np.vstack([np.zeros((1, image.shape[1]), np.int32), white.cumsum(axis=0, dtype=np.int32)])
    gray, found = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.int16), []
    for right, top, bottom in _runs(dark.T > 0, 34)[:400].tolist():
        start = max(0, right - 700)
        full = np.flatnonzero((above[bottom - 1] - above[top + 1])[start : max(start, right - 40)] >= 0.97 * (bottom - top - 2))
        if bottom - top > 700 or not len(full):
            continue
        left = start + int(full[-1])
        columns = slice(left + 4, right - 3)
        edges = white[max(0, top - 3) : top + 3, columns], dark[bottom - 3 : bottom + 2, columns]
        if min(edge.mean(axis=1).max() for edge in edges) < 0.9:
            continue
        box = gray[top + 2 : bottom - 2, columns]
        plain = np.mean((np.abs(box - WINDOW) <= 2) | (np.abs(box - POINTED) <= 2)) > 0.6
        if not plain or cv2.erode(white[top + 2 : bottom - 2, columns], np.ones((6, 12), np.uint8), borderValue=0).any():
            continue  # A panel with inputs.
        written = np.abs(box - np.median(box, axis=1, keepdims=True)) > 60  # A line between two entries is not.
        rows = cv2.morphologyEx(written.any(axis=1).astype(np.uint8)[None], cv2.MORPH_CLOSE, np.ones((1, 3), np.uint8))
        entries = [(a, b) for _, a, b in _runs(rows > 0, 5).tolist()]
        if len(entries) > 1 and all(b - a <= 20 and np.flatnonzero(written[a:b].any(axis=0))[0] <= 40 for a, b in entries):
            found += [Target("menu", left + 1, top - 8 + (a + b) // 2, right - left - 2, 20) for a, b in entries]
    return found


def _bar(image: np.ndarray) -> list[Target]:
    """The names in the menu bar of a Tk window: a raised strip along its upper edge."""
    along = lambda y, near: np.mean(near(image[y].astype(np.int16)))
    top = next((y for y in range(min(6, len(image))) if along(y, lambda row: row.min(axis=1) >= 250) > 0.8), None)
    if top is None:
        return []
    rows = range(top + 18, min(top + 42, len(image)))
    bottom = next((y for y in rows if along(y, lambda row: np.abs(row - 130).max(axis=1) <= 8) > 0.6), None)
    if bottom is None:
        return []
    strip = cv2.cvtColor(image[top + 3 : bottom - 2, 2:-5], cv2.COLOR_BGR2GRAY).astype(np.int16)
    if np.mean(np.abs(strip - WINDOW) <= 2) < 0.7:
        return []
    upright = (np.abs(strip - WINDOW) > 25).all(axis=0)
    # The name of the open menu has a light ground and edges. A list has lines between its headings.
    light = (np.abs(strip - POINTED) <= 2).mean(axis=0) > 0.5
    if (upright & (cv2.dilate(light.astype(np.uint8)[None], np.ones((1, 7), np.uint8))[0] == 0)).any():
        return []
    strip[:, upright] = WINDOW
    names = cv2.morphologyEx((np.abs(strip - WINDOW) > 60).any(axis=0).astype(np.uint8)[None], cv2.MORPH_CLOSE, np.ones((1, 9), np.uint8))
    found = [Target("menu", max(0, a - 4), top + 3, b - a + 12, bottom - top - 5) for _, a, b in _runs(names > 0, 8).tolist()]
    return found if all(t.w <= 260 for t in found) else []


def _tabs(image: np.ndarray) -> list[Target]:
    """Tabs of a Tk window that are not in front: a darker gray with text."""
    fill = cv2.inRange(image, (165, 175, 175), (200, 200, 200))
    count, _, stats, _ = cv2.connectedComponentsWithStats(fill, connectivity=4)
    found = []
    for x, y, w, h, area in stats[1:count].tolist():
        if not (24 <= w <= 260 and 15 <= h <= 36) or area < 0.5 * w * h:
            continue
        letters = image[y + 2 : y + h - 2, x + 2 : x + w - 2].max(axis=2) < 90
        if 0.02 < letters.mean() < 0.4:
            found.append(Target("button", x, y, w, h))
    return found


def _arrows(image: np.ndarray, x: int, y: int, w: int, h: int) -> int:
    """How many black arrows are at the right end: 1 in a drop-down list, 2 in an input with a number to turn up and down."""
    black = image[y + 2 : y + h - 2, max(0, x + w - 18) : x + w - 2].max(axis=2) <= 40
    count, labels, stats, _ = cv2.connectedComponentsWithStats(black.astype(np.uint8), connectivity=8)
    found = 0
    for number, (left, top, width, height, _) in enumerate(stats[:count].tolist()):
        if number and 5 <= width <= 11 and 3 <= height <= 7:  # Pieces of digits have this size too, but not this shape.
            rows = np.count_nonzero(labels[top : top + height, left : left + width] == number, axis=1)
            steps = np.diff(rows) * (1 if rows[0] < rows[-1] else -1)
            found += rows.max() == width and steps.min() >= 1 and steps.max() <= 3
    return int(found)


def _framed(image: np.ndarray) -> list[Target]:
    """Buttons and drop-down lists of other Tk themes: a frame of one color on the gray of the window."""
    found = []
    for t in _outlined(image):
        fill = np.median(image[t.y + 2 : t.y + t.h - 2, t.x + 2 : t.x + t.w - 2], axis=(0, 1))
        ground = np.median(image[max(0, t.y - 6) : max(1, t.y - 2), t.x : t.x + t.w], axis=(0, 1))
        if t.w < 30 or t.h > 48 or ground.min() >= 245 or np.ptp(fill) > 10 or np.abs(fill - ground).max() > 24:
            continue  # An input, or a cell of a drawing.
        if _arrows(image, t.x, t.y, t.w + 14, t.h) == 1:  # The arrow has a frame of its own.
            t = Target("select", t.x, t.y, t.w + 14, t.h)
        found.append(t)
    return found


def _boxes(image: np.ndarray) -> list[Target]:
    """White inputs of a Tk window, for one or several lines of text."""
    white = cv2.inRange(image, (253, 253, 253), (255, 255, 255))
    count, _, stats, _ = cv2.connectedComponentsWithStats(white, connectivity=4)
    dark = darkest(image)
    found = []
    for x, y, w, h, _ in stats[1:count].tolist():
        if not 24 <= w <= WIDEST or not 12 <= h <= 200 or h > 48 and w < 60:
            continue
        if min(x, y) < 8 or x + w + 8 > image.shape[1] or y + h + 8 > image.shape[0]:
            continue
        box = white[y : y + h, x : x + w] > 0
        if min(box[0].mean(), box[-1].mean(), box[:, 0].mean()) < 0.9:
            continue
        # Small buttons with arrows can be inside the white area or right behind it.
        inside, behind = (_arrows(image, x, y - 2, end, h + 4) if h <= 48 else 0 for end in (w, w + 20))
        if box[:, -1].mean() < 0.9 and not inside:
            continue
        # An input lies on the gray of the window. A box inside a document lies on white.
        grounds = dark[y - 8 : y - 4, x : x + w], dark[y + h + 4 : y + h + 8, x : x + w], dark[y : y + h, x - 8 : x - 4]
        if any(np.median(ground) >= 250 for ground in grounds):
            continue
        if h > 48 and np.mean(box[1:15]) < 0.5:
            continue  # A list with headings.
        kind = "select" if 1 in (inside, behind) else "field"
        found.append(Target(kind, x - 2, y - 2, w + 4 + 16 * (behind > inside), h + 4))
    return found


def _lone_row(image: np.ndarray) -> list[Target]:
    """The row of a list with headings that has only one. It is too little for _rows()."""
    paper = cv2.inRange(image, (253, 253, 253), (255, 255, 255))
    paper |= cv2.inRange(image, tuple(c - 6 for c in SELECTED), tuple(c + 6 for c in SELECTED))
    solid = cv2.morphologyEx(paper, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))  # Without the light edges of controls.
    count, _, stats, _ = cv2.connectedComponentsWithStats(solid, connectivity=4)
    found = []
    for x, y, w, h, _ in stats[1:count].tolist():
        if w < 100 or h < 24 or min(solid[y + 1 : y + h - 1, x + 2].mean(), solid[y + h - 2, x + 2 : x + w - 2].mean()) < 230:
            continue
        # The frame around a list with the focus takes in its headings.
        gray = np.mean(solid[y : y + 45, x + 4 : x + w - 4] == 0, axis=1) > 0.5
        frame = int(np.argmax(gray))
        height = int(np.argmin(np.append(gray[frame:], False)))
        top = y + frame + height if gray.any() and frame <= 4 and 12 <= height <= 34 else y
        heads = image[max(0, top - 16) : top - 2, x + 4 : x + w - 4].astype(np.int16)
        if len(heads) < 10 or np.mean(np.abs(heads - WINDOW).max(axis=2) <= 2) < 0.6:
            continue
        drawn = (image[top : y + h - 3, x + 3 : x + w - 3].min(axis=2) < 160).any(axis=1)
        lines = _runs(np.pad(drawn, (0, 1))[None], 4)
        if len(lines) == 1 and lines[0][1] <= 12 and lines[0][2] - lines[0][1] <= 24:
            found.append(Target("row", x, max(top, top + int(lines[0][1] + lines[0][2]) // 2 - 10), w, 20))
    return found


def _ringed(image: np.ndarray) -> list[Target]:
    """The Tk input or drop-down list with the focus: a thin frame in the color of a selected row."""
    ring = cv2.inRange(image, tuple(c - 4 for c in SELECTED), tuple(c + 4 for c in SELECTED))
    count, _, stats, _ = cv2.connectedComponentsWithStats(ring, connectivity=8)
    found = []
    for x, y, w, h, _ in stats[1:count].tolist():
        if w < 40 or not 16 <= h <= 48:
            continue
        box = ring[y : y + h, x : x + w] > 0
        if min(box[0].mean(), box[-1].mean(), box[:, 0].mean(), box[:, -1].mean()) < 0.95 or box.mean() > 0.8:
            continue
        arrow = _arrows(image, x, y, w, h) == 1
        inner = np.concatenate([box[3, 3:-3], box[-4, 3:-3], box[3:-3, 3], box[3:-3, -4]])
        if not arrow and inner.mean() > 0.5:
            continue  # Selected text.
        found.append(Target("select" if arrow else "field", x, y, w, h))
    return found


def is_input(image: np.ndarray, t: Target) -> bool:
    """Whether there is still a white box with a frame at this place. Its text may fill the whole width."""
    inside = image[t.y + 3 : t.y + t.h - 3, t.x + 3 : t.x + t.w - 3]
    if not inside.size or np.median(inside) < 250:
        return False
    dark = darkest(image)
    across, down = slice(t.x + 4, t.x + t.w - 4), slice(t.y + 4, t.y + t.h - 4)
    sides = [
        dark[max(0, t.y - 2) : t.y + 3, across].min(axis=0), dark[t.y + t.h - 3 : t.y + t.h + 2, across].min(axis=0),
        dark[down, max(0, t.x - 2) : t.x + 3].min(axis=1), dark[down, t.x + t.w - 3 : t.x + t.w + 2].min(axis=1),
    ]
    return all(side.size and np.mean(side < 240) >= 0.9 for side in sides)


def _filled(image: np.ndarray) -> list[Target]:
    """Solid colored buttons, white inputs of old toolkits and inactive tabs."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    found = []
    # Light widgets need the borders joined. Solid ones must not merge with a nearby link.
    solid = cv2.inRange(hsv, (0, 100, 70), (179, 255, 255)) | cv2.inRange(hsv, (0, 0, 80), (179, 99, 140))
    solid = cv2.morphologyEx(solid, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    # Also those in a white box on a page that is darkened behind it.
    for contour in cv2.findContours(solid, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = cv2.boundingRect(contour)
        if not (18 <= h <= 48 and h * 1.3 <= w <= 350) or cv2.contourArea(contour) < w * h * 0.8:
            continue
        core = gray[y + 3 : y + h - 3, x + 3 : x + w - 3].astype(np.int16)
        fill = np.median(core)
        if np.mean((image[y + 3 : y + h - 3, x + 3 : x + w - 3] == MARKED).all(axis=2)) > 0.3:
            continue  # Selected text.
        if 0.02 < np.mean(core > fill + 60) < 0.5:  # Light letters on the fill.
            found.append(Target("button", x, y, w, h))
    edges = cv2.morphologyEx(cv2.Canny(gray, 35, 115), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    for contour in cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = cv2.boundingRect(contour)
        if w < 38 or not 16 <= h <= 48 or w > image.shape[1] * 0.75 or w < 1.5 * h:
            continue
        if cv2.contourArea(contour) < w * h * 0.85:
            continue
        core = hsv[y + 3 : y + h - 3, x + 3 : x + w - 3]
        value, saturation = np.median(core[:, :, 2]), np.median(core[:, :, 1])
        if value >= 250 and saturation < 10:
            border = hsv[max(0, y - 3) : y + 3, x : x + w, 2]
            outside = hsv[max(0, y - 8) : max(1, y - 3), x : x + w, 2]
            # An input of a Tk form lies on gray. A box inside a document lies on white.
            if np.median(border.min(axis=0)) < 205 and np.median(outside) < 245:
                found.append(Target("field", x, y, w, h))
        elif 185 <= value <= 205 and saturation < 10 and w <= 260 and h <= 32:
            found.append(Target("button", x, y, w, h))  # An inactive tab.
    return found


def _links(image: np.ndarray) -> list[Target]:
    """Colored underlined text."""
    lines = _lines(image, 5)
    pieces: list[list] = []
    for y, start, end in sorted(lines.tolist()):
        color = image[y, (start + end) // 2].astype(np.int16)
        if color.max() - color.min() < 60:
            continue
        # An underline has gaps at letters such as g and y. They are drawn in the same color.
        if pieces and pieces[-1][0] == y and start - pieces[-1][2] <= 26 and np.abs(pieces[-1][3] - color).max() <= 12:
            between = image[max(0, y - 13) : y + 4, pieces[-1][2] : start].astype(np.int16)
            if np.mean((np.abs(between - color).max(axis=2) <= 70).any(axis=0)) >= 0.4:
                pieces[-1][2] = end
                continue
        pieces.append([y, start, end, color])
    found: list[Target] = []
    for y, start, end, color in pieces:
        if end - start < 5 or y < 16 or end - start > image.shape[1] // 2:
            continue
        text = image[y - 13 : y - 1, start:end].astype(np.int16)
        near = np.abs(text - color).max(axis=2) <= 70
        if not 0.04 < near.mean() < 0.6:
            continue
        if end - start < 7:
            # Short 5-6px runs are often horizontal letter bars (e.g. '4', 'T', '_') inside a wider word;
            # accept them only as standalone underlines with no same-colored ink right beside or below.
            below = image[y + 2 : min(image.shape[0], y + 6), max(0, start - 2) : min(image.shape[1], end + 2)].astype(np.int16)
            left = image[max(0, y - 13) : y + 1, max(0, start - 5) : start].astype(np.int16)
            right = image[max(0, y - 13) : y + 1, end : min(image.shape[1], end + 5)].astype(np.int16)
            if any(
                patch.size and (np.abs(patch - color).max(axis=2) <= 70).any()
                for patch in (below, left, right)
            ):
                continue
        link = Target("link", start, y - 14, end - start, 16)
        above = next((t for t in reversed(found[-12:]) if abs(t.x - link.x) <= 3 and 0 < link.y - t.y <= 21), None)
        if above:  # One link on two lines.
            found.remove(above)
            link = Target("link", link.x, above.y, max(link.w, above.w), link.y + link.h - above.y)
        found.append(link)
    return found


def _headed(image: np.ndarray, x: int, y: int, w: int) -> bool:
    """Whether the names of the columns of a Tk list stand above this place: a raised strip of one color."""
    if y < 16:
        return False
    strip = image[max(0, y - 40) : y, x + 4 : x + w - 4].mean(axis=2)
    rows = np.median(strip, axis=1)
    for end in range(len(rows) - 1, len(rows) - 6, -1):  # Below the strip are one or two dark lines.
        ground, start = rows[end - 1], end - 1
        while start and abs(rows[start - 1] - ground) <= 2:
            start -= 1
        if 12 <= end - start <= 30:
            raised = start and 180 <= ground <= 235 and rows[start - 1] > ground + 8 and rows[end] < ground - 8
            return bool(raised and (strip[start:end] < 110).any())
    return False


def _rows(image: np.ndarray) -> list[Target]:
    """Rows of a Tk list or of an open drop-down list: evenly spaced text on white."""
    paper = cv2.inRange(image, (250, 250, 250), (255, 255, 255))
    chosen = cv2.inRange(image, tuple(c - 6 for c in SELECTED), tuple(c + 6 for c in SELECTED))
    paper |= chosen | cv2.inRange(image, (193, 193, 193), (197, 197, 197))
    for t in _tabs(image):  # They can have the color of a selected row, and stand close above a list.
        around = image[max(0, t.y - 5) : max(0, t.y - 2), t.x : t.x + t.w], image[t.y + t.h + 2 : t.y + t.h + 5, t.x : t.x + t.w]
        if not any(area.size and np.median(area) >= 250 for area in around):  # A selected row lies on white.
            paper[t.y : t.y + t.h + 2, t.x : t.x + t.w] = 0
    # Drop thin highlights of borders, then bridge the lines of text.
    solid = cv2.morphologyEx(paper, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    closed = cv2.morphologyEx(solid, cv2.MORPH_CLOSE, np.ones((19, 1), np.uint8))
    count, _, stats, _ = cv2.connectedComponentsWithStats(closed, connectivity=4)
    found = []
    for x, y, w, h, area in stats[1:count].tolist():
        if w < 70 or h < 30 or area < 0.85 * w * h:
            continue
        panel = cv2.cvtColor(image[y : y + h, x : x + w], cv2.COLOR_BGR2GRAY).astype(np.int16)
        base = np.median(panel[:, 1 : max(2, w - 1)], axis=1, keepdims=True)
        drawn = np.abs(panel - base) > 60
        drawn[:, :2] = drawn[:, -2:] = False
        lines, start = [], None
        for row, busy in enumerate([*drawn.any(axis=1).tolist(), False]):
            if busy and start is None:
                start = row
            elif not busy and start is not None:
                lines.append((start, row))
                start = None
        lines = [line for line in lines if 6 <= line[1] - line[0] <= 20]
        if len(lines) < 2:
            continue
        # Accents and descenders shift the middle of a line, so measure the spacing overall.
        middles = np.array([(a + b) / 2 for a, b in lines])
        pitch = float(np.median(np.diff(middles)))
        if not 13 <= pitch <= 30 or lines[0][0] > pitch:
            continue
        # Text of a list starts at the edge, in a tree only the signs of the groups. A document has a margin.
        first = np.array([int(np.flatnonzero(drawn[a:b].any(axis=0))[0]) for a, b in lines])
        steps = (first - first.min()) % 20
        tree = first.min() <= 12 and np.ptp(first) <= 120 and np.diff(first).max() <= 36  # One level more at a time.
        tree &= ((steps <= 3) | (steps >= 17) | (np.abs(steps - 12) <= 3)).all()
        if np.median(first) > 12 and not tree and not _headed(image, x, y, w):
            continue
        index = np.round((middles - middles[0]) / pitch)
        fit = np.polyfit(index, middles, 1) if len(lines) > 2 else (pitch, middles[0])
        if np.abs(np.polyval(fit, index) - middles).max() > 4:
            continue
        for number in sorted(set(index.astype(int).tolist())):
            top = round(float(np.polyval(fit, number) - fit[0] / 2))
            found.append(Target("row", x, y + max(0, top), w, round(float(fit[0]))))
    return found


def _vertical(line: np.ndarray) -> list[tuple[int, int]]:
    return [(start, end) for _, start, end in _runs(line[None], 1).tolist()]


def _tk_options(screen: np.ndarray, control: Target) -> list[Target]:
    """A Tk list opens right below or above its control and has a black border, in the clam theme a gray one."""
    black, boxes = brightest(screen) <= 8, []
    for x in range(max(0, control.x - 6), control.x + 7):
        for top, bottom in _vertical(black[:, x]):
            if bottom - top < 16 or not (
                abs(top - control.y - control.h) <= 14 or abs(bottom - control.y) <= 14
            ):
                continue
            right = next((end for start, end in _vertical(black[top]) if start <= x < end), x)
            if right - x >= 40:
                boxes.append((x, top, right, bottom))
    if not boxes:  # The gray one has round corners.
        gray = brightest(np.abs(screen.astype(np.int16) - TK_EDGES[1][0])) <= 5
        for x in range(max(0, control.x - 2), control.x + 3):
            for top, bottom in _vertical(gray[:, x]):
                right = x + control.w - 1
                if bottom - top < 16 or min(abs(top - control.y - control.h), abs(bottom - control.y)) > 4:
                    continue
                if gray[top + 1 : bottom - 1, right - 2 : right + 3].all(axis=0).any():
                    boxes.append((x, top - 1, right + 1, bottom + 1))
    if not boxes:
        return []
    x, top, right, bottom = boxes[0]
    rows = _rows(screen[top + 1 : bottom - 1, x + 1 : right - 1])
    if rows:
        return [Target("row", t.x + x + 1, t.y + top + 1, t.w, t.h) for t in rows]
    count = max(1, round((bottom - top - 2) / 18))
    height = (bottom - top - 2) / count
    return [Target("row", x + 1, top + 1 + round(i * height), right - x - 2, round(height)) for i in range(count)]


def options(screen: np.ndarray, control: Target, desktop: str) -> list[Target]:
    """Rows of the drop-down list that this control has just opened, on the full screen."""
    if desktop == "x11":
        return _tk_options(screen, control)
    # Chromium draws a gray frame of one pixel right below or above the control.
    frame = brightest(np.abs(screen.astype(np.int16) - 118)) <= 3
    chosen = brightest(np.abs(screen.astype(np.int16) - (210, 103, 25))) <= 4
    low, high = control.y, control.y + control.h
    for x in range(max(0, control.x - 5), control.x + 6):
        for top, bottom in _vertical(frame[:, x]):
            if bottom - top < 18 or not (abs(top - high) <= 6 or abs(bottom - low) <= 6):
                continue
            right = next((end for start, end in _vertical(frame[top]) if start <= x < end), x)
            if right - x < 20:
                continue
            inside = [end - start for start, end in _vertical(chosen[top:bottom, x + 2]) if 14 <= end - start <= 40]
            pitch = inside[0] if inside else 24
            count = max(1, round((bottom - top - 2) / pitch))
            return [Target("row", x + 1, top + 1 + i * pitch, right - x - 2, pitch) for i in range(count)]
    return []


def find(image: np.ndarray, desktop: str) -> list[Target]:
    """Controls in reading order. desktop is "http" for the browser and "x11" for Tk programs."""
    if desktop == "x11":
        # A Tk box under the pointer has a light edge on a light ground.
        groups = [
            _menus(image), _checks(image, 9, 12), _rows(image), _lone_row(image), _ringed(image), _raised(image),
            _tabs(image), _boxes(image), _filled(image), _framed(image),
        ]
    else:
        outlined, focused = (
            [t for t in group if t.kind != "field" or not _around_link(image, t)]
            for group in (_outlined(image), _focused(image))
        )
        boxes = [*outlined, *focused]
        # The sign at the right end of an input, such as a calendar, belongs to the input.
        checks = [
            c for c in _checks(image)
            if not any(t.contains(*c.center) and t.w > 3 * c.w and t.h <= 48 and t.x + t.w - c.x < 40 for t in boxes)
        ]
        groups = [checks, outlined, focused, [t for t in _filled(image) if t.kind == "button"], _links(image)]
    result: list[Target] = []
    for group in groups:
        # Links never nest other links, whereas underscores/letter bars inside a link can produce narrower runs;
        # keep the widest link first so internal fragments never shadow the real link.
        order = sorted(group, key=(lambda t: -t.w * t.h) if group and group[0].kind == "link" else (lambda t: t.w * t.h))
        for target in order:
            x, y = target.center
            if any(other.contains(x, y) or target.contains(*other.center) for other in result):
                continue
            result.append(target)
    if desktop == "x11" and (bar := _bar(image)) and not any(t.y < bar[0].y + bar[0].h for t in result):
        result += bar
    # The rows of one list stay together.
    tops = {(t.x, t.w): t.y for t in reversed(sorted(result, key=lambda t: t.y)) if t.kind == "row"}
    order = sorted(result, key=lambda t: ((tops[t.x, t.w] if t.kind == "row" else t.y) // 8, t.x, t.y))
    return [t for t in order if t.kind != "badge"]


def marks(image: np.ndarray, known: list[Target], desktop: str) -> list[Target]:
    """Every text, sign and empty panel that is no known control, for controls of a kind that find() misses."""
    edges = cv2.morphologyEx(image, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    edges = (brightest(edges) > 48).astype(np.uint8)
    for shape in ((1, 45), (45, 1)):  # Lines of tables and frames.
        edges[cv2.dilate(cv2.morphologyEx(edges, cv2.MORPH_OPEN, np.ones(shape, np.uint8)), np.ones((3, 3), np.uint8)) > 0] = 0
    for k in known:
        edges[max(0, k.y - 2) : k.y + k.h + 2, max(0, k.x - 2) : k.x + k.w + 2] = 0
    joined = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((3, 9), np.uint8))
    count, _, stats, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    found = [Target("text", x, y, w, h) for x, y, w, h, area in stats[1:count].tolist() if min(w, h) >= 5 and max(w, h) >= 7 and h <= 90]
    # An accent or a dot can stand apart from its line.
    found = [t for t in found if t.h >= 8 or not any(o is not t and o.x <= t.center[0] < o.x + o.w and -4 <= o.y - t.y <= 9 for o in found)]
    if desktop == "x11":  # A panel can be an input for several lines of text.
        white = cv2.inRange(image, (250, 250, 250), (255, 255, 255))
        for change, size in ((cv2.MORPH_OPEN, 5), (cv2.MORPH_CLOSE, 15)):  # Drop the light edges of controls, bridge letters.
            white = cv2.morphologyEx(white, change, np.ones((size, size), np.uint8))
        count, _, stats, _ = cv2.connectedComponentsWithStats(white)
        found += [
            Target("text", x, y, w, h) for x, y, w, h, area in stats[1:count].tolist()
            if w >= 60 and 49 <= h <= 400 and area > 0.9 * w * h
        ]
    return sorted(found, key=lambda t: (t.y // 8, t.x))[:MAX_TARGETS]


def _badge_size(number: int) -> tuple[int, int]:
    return 8 * len(str(number)) + 6, 15


def _blank(image: np.ndarray, x: int, y: int, w: int, h: int) -> bool:
    if x < 0 or y < 0:
        return False
    patch = image[y : y + h, x : x + w]
    return patch.shape[:2] == (h, w) and np.ptp(patch, axis=(0, 1)).max() < 40


def _drawn(image: np.ndarray, x: int, y: int, w: int, h: int) -> float:
    """How much a number here would hide."""
    patch = image[max(0, y) : max(0, y + h), max(0, x) : max(0, x + w)]
    return float(_ink(patch).mean()) if min(x, y) >= 0 and patch.shape[:2] == (h, w) else 1.0


def _only_lines(image: np.ndarray, x: int, y: int, w: int, h: int) -> bool:
    """Whether a number here would hide nothing but straight lines, such as the border of a table or a tab."""
    if x < 0 or y < 0 or x + w > image.shape[1] or y + h > image.shape[0]:
        return False
    ink = _ink(image[y : y + h, x : x + w])
    return not ink[ink.mean(axis=1) < 0.9][:, ink.mean(axis=0) < 0.9].any()


def _row_column(image: np.ndarray, rows: list[Target], width: int) -> int | None:
    """An x position with free space in every row of a list, the rightmost one."""
    x, w = rows[0].x, rows[0].w
    free = np.ones(w, bool)
    for row in rows:
        gray = cv2.cvtColor(image[row.y + 2 : row.y + row.h - 1, x : x + w], cv2.COLOR_BGR2GRAY).astype(np.int16)
        if gray.size:
            free &= np.ptp(gray, axis=0) < 40
    spans = [(b - a, a, b) for _, a, b in _runs(free[None], width).tolist()]
    # Stay close to the text: skip a wide empty right part of the list.
    return x + min((b - width - 1 if b - a < 60 else a + 4 for _, a, b in spans), key=lambda p: -p) if spans else None


def draw(image: np.ndarray, numbered: dict[int, Target]) -> np.ndarray:
    """A copy with a pink number beside each control. Text of the page stays readable."""
    picture = image.copy()
    lists: dict[tuple[int, int], list[Target]] = {}
    for target in numbered.values():
        if target.kind == "row":
            lists.setdefault((target.x, target.w), []).append(target)
    widest = max((_badge_size(n)[0] for n in numbered), default=14)
    columns = {key: _row_column(image, rows, widest) for key, rows in lists.items()}
    for number, target in numbered.items():
        x, y, w, h = target.x, target.y, target.w, target.h
        if target.kind == "check":  # A little room, so that its state stays visible.
            x, y, w, h = x - 1, y - 1, w + 2, h + 2
        bw, bh = _badge_size(number)
        middle = y + h // 2 - bh // 2
        if target.kind == "row":
            column = columns[target.x, target.w]
            place = (column if column is not None else x + w - bw, middle)
        else:
            sides = [(x - bw - 2, middle), (x + w + 2, middle)]
            options = [
                # An entry of a menu has room at its right end, a name in the menu bar only below it.
                *([(x + w - bw - 3, middle) if h <= 20 else (x + w // 2 - bw // 2, y + h - 7)] if target.kind == "menu" else []),
                *(sides if target.kind not in ("button", "menu") else sides[::-1]),
                (x + w // 2 - bw // 2, y - bh - 1), (x + w // 2 - bw // 2, y + h + 1),
                (x, y + h + 1), (x + w - bw, y + h + 1), (x, y - bh - 1),
            ]
            if target.kind in ("field", "date") and w > 50:
                sign = 24 if target.kind == "date" else 0
                options.insert(0, (x + w - bw - 3 - sign, y + min(h - bh, max(2, h // 2 - bh // 2)) if h < 60 else y + 3))
            others = [  # Without the rows of a list and a panel around this one.
                t for t in numbered.values()
                if t is not target and t.kind != "row" and not (t.contains(x, y) and t.contains(x + w - 1, y + h - 1))
            ]
            options = [
                p for p in options if not any(
                    p[0] < t.x + t.w and t.x < p[0] + bw and p[1] < t.y + t.h and t.y < p[1] + bh for t in others
                )
            ]
            place = next((p for p in options if _blank(picture, *p, bw, bh)), None)
            if place is None and target.kind in ("check", "text", "menu") and options:
                place = min(options, key=lambda p: _drawn(picture, *p, bw, bh))
            if place is None and target.kind == "select" and w > 70 and _blank(picture, x + w - bw - 20, middle, bw, bh):
                place = x + w - bw - 20, middle  # Beside the arrow.
            place = place or next((p for p in options if _only_lines(picture, *p, bw, bh)), None)
            place = place or (x + w - min(bw, 14), middle)
            cv2.rectangle(picture, (x - 1, y - 1), (x + w, y + h), PINK, 1)
        left = min(max(0, place[0]), picture.shape[1] - bw)
        top = min(max(0, place[1]), picture.shape[0] - bh)
        cv2.rectangle(picture, (left, top), (left + bw - 1, top + bh - 1), PINK, -1)
        cv2.putText(picture, str(number), (left + 3, top + 12), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (255, 255, 255), 1, cv2.LINE_AA)
    return picture
