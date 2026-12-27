"""Reads facts from screenshots: what moved, scrollbars, search highlights, joined pages.

Only pixels are used. Nothing here decides whether a task is done.
"""

import struct
import zlib
from dataclasses import dataclass, field

import cv2
import numpy as np

# The page area of the maximized Chromium window on the 1280x720 HTTP desktop.
PAGE_TOP, PAGE_BOTTOM = 87, 691
TOOLBAR = (60, 60, 60)  # Chromium's PDF viewer.
DARK = (14, 14, 14)  # Chromium shows a single image on this background.
MARKED = (209, 103, 51)  # Selected text in Chromium (BGR).
MAX_FIXED = 120  # Largest bar that stays at the top while a page scrolls.
TILE = 64  # Width of the pieces of a row that are compared when text has moved.
MAX_MOVE = 300
LETTERS = 14  # Width of the pieces of a link that are compared: one or two letters.
_WEIGHTS = np.random.default_rng(0).integers(1, 1 << 30, (4096, 3), dtype=np.int64)

Box = tuple[int, int, int, int]  # x, y, width, height


def decode(data: bytes) -> np.ndarray:
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Not an image")
    return image


def encode(image: np.ndarray) -> bytes:
    """A PNG with at most 256 colors: 2 to 3 times smaller, and letters keep their look."""
    packed = image[:, :, 2].astype(np.uint32) << 16 | image[:, :, 1].astype(np.uint32) << 8 | image[:, :, 0]
    colors, counts = np.unique(packed, return_counts=True)
    table = colors
    if len(colors) > 256:
        # The most frequent colors stay exact. The soft edges of letters get the nearest color.
        table = colors[np.argsort(-counts)[:224]]
        steps = ((colors >> 16, 3, 16), (colors >> 8 & 255, 5, 8), (colors & 255, 2, 0))
        rough = np.unique(
            sum(np.rint(np.rint(c / 255 * (n - 1)) * 255 / (n - 1)).astype(np.uint32) << shift for c, n, shift in steps)
        )
        table = np.concatenate([table, rough[~np.isin(rough, table)]])

    def channels(values: np.ndarray) -> np.ndarray:
        return np.stack([values >> 16, values >> 8 & 255, values & 255], axis=1).astype(np.int32)

    palette = channels(table)
    nearest = [
        ((part[:, None] - palette[None]) ** 2).sum(axis=2).argmin(axis=1)
        for part in np.array_split(channels(colors), len(colors) // 2000 + 1)
    ]
    index = np.concatenate(nearest)[np.searchsorted(colors, packed)].astype(np.uint8)
    rows = np.pad(index, ((0, 0), (1, 0)))  # Each row starts with its filter type, 0.

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    height, width = index.shape
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 3, 0, 0, 0))
        + chunk(b"PLTE", palette.astype(np.uint8).tobytes())
        + chunk(b"IDAT", zlib.compress(rows.tobytes(), 9))
        + chunk(b"IEND", b"")
    )


def brightest(picture: np.ndarray) -> np.ndarray:
    """The largest of the three colors of every pixel. Many times faster than max(axis=2)."""
    return np.maximum(np.maximum(picture[..., 0], picture[..., 1]), picture[..., 2])


def darkest(picture: np.ndarray) -> np.ndarray:
    return np.minimum(np.minimum(picture[..., 0], picture[..., 1]), picture[..., 2])


def differs(before: np.ndarray, after: np.ndarray) -> np.ndarray:
    return brightest(cv2.absdiff(before, after)) > 8


def drawn_differently(before: np.ndarray, after: np.ndarray) -> bool:
    """Whether letters have colored edges in one picture and gray ones in the other.

    Chromium changes between the two ways while a page stays open, for example when it scrolls.
    """
    changed = differs(before, after)
    fewer, more = sorted(np.count_nonzero(_colored_edges(picture) & changed) for picture in (before, after))
    return more > 300 and more > 4 * fewer and more > 0.1 * np.count_nonzero(changed)


def _colored_edges(picture: np.ndarray) -> np.ndarray:
    """Pixels with more red than blue that have the opposite within four pixels to the right.

    The two sides of a letter drawn with colors look like this. A yellow cell has only the first of them.
    """
    more_red = picture[:, :, 2].astype(np.int16) - picture[:, :, 0]
    warm, cold = more_red > 24, more_red < -24
    near = np.zeros_like(cold)
    for step in range(1, 5):
        near[:, :-step] |= cold[:, step:]
    return warm & near


def other_content(before: np.ndarray, after: np.ndarray) -> np.ndarray:
    """Like differs, for pictures whose letters are drawn differently."""
    old, new = (
        cv2.blur(cv2.transform(picture, np.full((1, 3), 1 / 3, np.float32)), (3, 1)) for picture in (before, after)
    )
    return cv2.absdiff(old, new) > 36


def changes(before: np.ndarray, after: np.ndarray) -> np.ndarray:
    return (other_content if drawn_differently(before, after) else differs)(before, after)


def bounds(mask: np.ndarray) -> Box | None:
    rows, columns = np.flatnonzero(mask.any(axis=1)), np.flatnonzero(mask.any(axis=0))
    if not len(rows):
        return None
    x, y = int(columns[0]), int(rows[0])
    return x, y, int(columns[-1]) + 1 - x, int(rows[-1]) + 1 - y


def without_pointer(mask: np.ndarray, points: list[tuple[int, int]]) -> np.ndarray:
    """The arrow, hand or text cursor is part of the screenshot. Its places are not a change."""
    mask = mask.copy()
    for x, y in points:
        mask[max(0, y - 12) : max(0, y + 26), max(0, x - 9) : max(0, x + 20)] = False
    return mask


def without_specks(mask: np.ndarray) -> np.ndarray:
    """Drop single pixels, which change when the browser draws the same letters again."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    large = stats[:, cv2.CC_STAT_AREA] >= 8
    large[0] = False
    return large[labels] if count > 1 else mask


def _signatures(area: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """One number per row, and which rows tell something: they differ from the row above."""
    rows = (area.astype(np.int64) * _WEIGHTS[: area.shape[1]]).sum(axis=(1, 2))
    telling = np.zeros(len(rows), bool)
    telling[1:] = rows[1:] != rows[:-1]
    return rows, telling


def _match(old: np.ndarray, new: np.ndarray, telling: np.ndarray) -> tuple[int, int]:
    """How well rows agree: equal telling rows minus different ones. 0 if they do not match.

    A bar that stays at the top while the page scrolls may hide the first rows. Also returns
    how many rows it hides.
    """
    equal = (old == new) & telling
    if equal.sum() < 6:
        return 0, 0
    total = np.cumsum(np.where(equal, 1, np.where(telling, -1, 0)))
    lowest = int(total[:MAX_FIXED].argmin())
    if total[lowest] >= 0:
        return max(0, int(total[-1])), 0
    return max(0, int(total[-1] - total[lowest])), lowest + 1


def _text_cells(picture: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """One number for each row of every 64 pixels, and which of them are a part of letters."""
    height, count = len(picture), picture.shape[1] // TILE
    tiles = picture[:, : count * TILE].reshape(height, count, TILE, 3)
    numbers = (tiles.astype(np.int64) * _WEIGHTS[:TILE]).sum(axis=(2, 3))
    letters = np.ptp(tiles.min(axis=3).astype(np.int16), axis=2) > 60
    letters[1:] &= numbers[1:] != numbers[:-1]
    return numbers, letters


def moved_text(
    before: np.ndarray,
    after: np.ndarray,
    inputs: list[Box],
    pointers: list[tuple[int, int]] = (),
) -> tuple[int, np.ndarray]:
    """How far text moved down (up if negative) because rows came or went above it, and where it was.

    Such text has left its place and stands where something else was before. The content of inputs,
    mouse pointer positions, and pure background/color recoloring (such as CSS tr:hover) do not count.
    The second result has one column for every 64 pixels.
    """
    (old, letters), (new, _) = _text_cells(before), _text_cells(after)
    height, count = len(before), before.shape[1] // TILE
    gray_b = cv2.cvtColor(before[:, : count * TILE], cv2.COLOR_BGR2GRAY).astype(np.int16).reshape(height, count, TILE)
    gray_a = cv2.cvtColor(after[:, : count * TILE], cv2.COLOR_BGR2GRAY).astype(np.int16).reshape(height, count, TILE)
    contrast_b = np.abs(gray_b - np.median(gray_b, axis=2, keepdims=True))
    contrast_a = np.abs(gray_a - np.median(gray_a, axis=2, keepdims=True))
    shape_changed = np.count_nonzero(np.abs(contrast_b - contrast_a) > 40, axis=2) >= 3
    changed = (old != new) & shape_changed
    gone = changed & letters
    pointer_tiles = np.zeros_like(gone)
    for x, y, w, h in inputs:
        gone[max(0, y) : y + h, max(0, x) // TILE : (x + w - 1) // TILE + 1] = False
    for px, py in pointers:
        if px + 22 <= 0 or py + 28 <= 0:
            continue
        rows_slice = slice(max(0, py - 14), max(0, py + 28))
        cols_slice = slice(max(0, px - 10) // TILE, max(0, px + 22) // TILE + 1)
        gone[rows_slice, cols_slice] = False
        pointer_tiles[rows_slice, cols_slice] = True
    best, count_best, place = 0, 19, np.zeros_like(gone)
    rows = np.flatnonzero(gone.any(axis=1))
    if not len(rows):
        return best, place
    old, gone = old[rows], gone[rows]
    for step in range(-MAX_MOVE, MAX_MOVE + 1):
        there = rows + step
        fits = (there >= 0) & (there < len(new))
        if not step or not fits.any():
            continue
        same = gone[fits] & changed[there[fits]] & ~pointer_tiles[there[fits]] & (old[fits] == new[there[fits]])
        found = np.count_nonzero(same)
        if found > count_best:
            best, count_best = step, found
            place[:] = False
            place[rows[fits]] = same
    return best, place


def moved_by(
    before: np.ndarray, after: np.ndarray, expected: int, *, slack: int | None = None, hide: slice | None = None,
    least: float = 0,
) -> tuple[int, int] | None:
    """How many rows the content moved up, and how many rows at the top a fixed bar hides.

    Both images show the same part of the screen. slack limits the search around the expected
    distance. hide: columns with the mouse pointer. least: the smallest share of equal minus
    different rows. None if nothing matches.
    """
    if hide is not None:
        before, after = before.copy(), after.copy()
        before[:, hide] = after[:, hide] = 0
    old, _ = _signatures(before)
    new, telling = _signatures(after)
    size = len(old)
    low, high = (1, size - 8) if slack is None else (expected - slack, expected + slack)
    best, score, exact = None, 0, None
    for step in range(max(0, low), min(size - 8, high) + 1):
        found, hidden = _match(old[step:], new[: size - step], telling[: size - step])
        if not found:
            continue
        away, share = abs(step - expected), found / np.count_nonzero(telling[hidden : size - step])
        # Prefer the expected distance when several fit equally well.
        if share >= least and (found > score or found == score and away < abs(best[0] - expected)):
            best, score = (step, hidden), found
        # The rows of a list look so much alike that a wrong distance with more rows in common can
        # have more equal ones. At the right distance, all of them are equal.
        if found >= 16 and share >= 0.9 and (exact is None or away < abs(exact[0] - expected)):
            exact = step, hidden
    return exact or best


def _page_step(
    before: np.ndarray, after: np.ndarray, box: Box, expected: int, pointer: int, bars: tuple, height: int
) -> tuple[int, int] | None:
    """moved_by for two screens of a page, checked against its scrollbar. The changed part is in the box."""
    x, y, w, h = box
    old, new = before[y : y + h, x : x + w], after[y : y + h, x : x + w]
    hide = slice(max(0, pointer - 9 - x), max(0, pointer + 20 - x))
    told = bars[1].offset(height) - bars[0].offset(height) if all(bars) else 0
    found = moved_by(old, new, told if told > 0 else expected, hide=hide)
    if told <= 0:
        return found
    slack = 12 + told // 12 + 3 * bars[0].content(height) // height
    if found is None or abs(found[0] - told) > slack:
        found = moved_by(old, new, told, slack=slack, hide=hide, least=0.4)
        if found is None and np.count_nonzero(_signatures(new[: max(0, h - told - 24)])[1]) < 40:
            return told, 0  # There is almost nothing to compare, as at the end of a PDF page.
    return found


@dataclass(frozen=True)
class Scrollbar:
    """A scrollbar with hidden content. All positions are along its axis."""

    axis: str  # "y" or "x"
    center: int  # Position across the axis.
    start: int
    end: int  # The track between the arrows.
    thumb: tuple[int, int]

    @property
    def before(self) -> bool:
        return self.thumb[0] - self.start > 3

    @property
    def after(self) -> bool:
        return self.end - self.thumb[1] > 3

    def content(self, visible: int) -> int:
        """Length of the whole content when this much of it is visible."""
        return round(visible * (self.end - self.start) / max(1, self.thumb[1] - self.thumb[0]))

    def offset(self, visible: int) -> int:
        part = (self.thumb[0] - self.start) / max(1, self.end - self.start)
        return round(part * self.content(visible))


def _runs(line: np.ndarray) -> list[tuple[int, int]]:
    edges = np.flatnonzero(np.diff(np.concatenate(([0], line.astype(np.int8), [0]))))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist()))


def browser_scrollbar(screen: np.ndarray) -> Scrollbar | None:
    """The tallest scrollbar of a Chromium page: a gray thumb on a light track."""
    page = screen[PAGE_TOP:PAGE_BOTTOM].astype(np.int16)
    gray = page[:, :, 0]
    flat = brightest(page) - darkest(page) <= 3
    thumb = flat & (gray >= 100) & (gray <= 150)
    found = []
    for x in np.flatnonzero(thumb.sum(axis=0) >= 24):
        if x < 8 or x + 5 >= page.shape[1]:
            continue
        for start, end in _runs(thumb[:, x]):
            if end - start < 24:
                continue
            track = flat[:, x - 6 : x + 1] & (gray[:, x - 6 : x + 1] >= 235)
            if track[start:end, 0].mean() < 0.9 or not thumb[start + 2 : end - 2, x - 2 : x + 3].all():
                continue
            # The light track continues to an arrow at each end.
            top, bottom = start, end
            while top > 0 and track[top - 1, 6]:
                top -= 1
            while bottom < len(page) and track[bottom, 6]:
                bottom += 1
            if bottom - top >= 60:
                found.append((bottom - top, int(x), top + 7, bottom - 6, start, end))
    if not found:
        return None
    _, x, top, bottom, start, end = max(found)
    return Scrollbar("y", x, PAGE_TOP + top, PAGE_TOP + bottom, (PAGE_TOP + start, PAGE_TOP + end))


def tk_scrollbars(screen: np.ndarray) -> list[Scrollbar]:
    """Classic Tk scrollbars that can still move, found by the dark trough beside the thumb."""
    trough = cv2.inRange(screen, (176, 176, 176), (182, 182, 182))
    edge = cv2.inRange(screen, (124, 124, 124), (136, 136, 136)) > 0
    found: dict[tuple[str, int], list[tuple[int, int, bool]]] = {}
    ends: dict[tuple[str, int], list[tuple[int, int]]] = {}
    count, _, stats, _ = cv2.connectedComponentsWithStats(trough, connectivity=4)
    for x, y, w, h, area in stats[1:count].tolist():
        if area < 0.9 * w * h:
            continue
        if 8 <= w <= 18 and h >= 4 and x > 0:
            axis, center, low, high, line = "y", x + w // 2, y, y + h, edge[:, x - 1]
        elif 8 <= h <= 18 and w >= 4 and y > 0:
            axis, center, low, high, line = "x", y + h // 2, x, x + w, edge[y - 1]
        else:
            continue
        # The dark outer edge runs along the whole bar, arrows included.
        run = next((r for r in _runs(line) if r[0] <= low < r[1]), None)
        if run is None or run[1] - run[0] < 60:
            continue
        key = axis, center // 4
        # Between the trough and the end is an arrow. A slider has none, and a click there would change its value.
        after = 6 <= run[1] - high <= 18
        if not after and not 6 <= low - run[0] <= 18:
            continue
        found.setdefault(key, []).append((low, high, after))
        ends.setdefault(key, []).append((center, run[0], run[1]))
    bars = []
    for key, parts in found.items():
        center, first, last = ends[key][0]
        start, end = first + 12, last - 12
        thumb = [start, end]
        for low, high, after in parts:
            if after:
                end, thumb[1] = high, low
            else:
                start, thumb[0] = low, high
        if thumb[1] - thumb[0] >= 6:
            bars.append(Scrollbar(key[0], center, start, end, (thumb[0], thumb[1])))
    return bars


def ink(area: np.ndarray) -> np.ndarray:
    """Pixels that stand out from the usual background of this area."""
    gray = cv2.cvtColor(area, cv2.COLOR_BGR2GRAY).astype(np.int16)
    return np.abs(gray - int(np.median(gray))) > 30


def similar(before: np.ndarray, after: np.ndarray) -> float:
    """Overlap of the drawn shapes, from 0 to 1. Colors may change, as in a selected row."""
    if before.shape != after.shape or not before.size:
        return 0.0
    old, new = ink(before), ink(after)
    union = np.count_nonzero(old | new)
    if not union:
        return 1.0 if np.abs(before.astype(int) - after).mean() < 12 else 0.0
    return np.count_nonzero(old & new) / union


def recolored(before: np.ndarray, after: np.ndarray) -> np.ndarray:
    """The columns of a line of text that show the same shapes, whatever their color. A visited link has another one."""
    same = np.zeros(before.shape[1], bool)
    for left in range(0, before.shape[1], LETTERS):
        part = slice(None), slice(left, left + LETTERS)
        same[part[1]] = similar(before[part], after[part]) >= 0.65
    return same


def same_letters(one: np.ndarray, other: np.ndarray) -> bool:
    """Whether two links that begin at the same column have the same text to the last digit, whatever their color.

    What is around the letters must be the same: a search paints its matches.
    """
    if one.shape != other.shape or not one.size:
        return False
    dark = [255 - cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float32) for image in (one, other)]
    around = np.abs(dark[0] - np.median(dark[0])) < 2
    if (brightest(np.abs(one.astype(np.int16) - other)) > 8)[around].sum() > 2:
        return False
    first, second = (image / max(1, image.max()) for image in dark)
    return np.count_nonzero(np.abs(first - second) > 0.3) <= 2


def same_row(one: np.ndarray, other: np.ndarray) -> bool:
    """Whether a row of a list has the same text to the last digit. When it is selected, its colors are others."""
    if one.shape != other.shape or min(one.shape[:2]) < 12:
        return False
    away = [cv2.cvtColor(image[3:-2, 6:-6], cv2.COLOR_BGR2GRAY).astype(np.float32) for image in (one, other)]
    first, second = (np.abs(gray - np.median(gray)) for gray in away)
    return np.count_nonzero(np.abs(first / max(1, first.max()) - second / max(1, second.max())) > 0.4) <= 6


def same_words(one: np.ndarray, other: np.ndarray) -> bool:
    """Whether two buttons of the same size have the same text up to the last letter. "N1" and "N7" do not."""
    h, w = min(one.shape[0], other.shape[0]), min(one.shape[1], other.shape[1])
    if min(h, w) < 12:
        return True
    middle = one[4 : h - 4, 4 : w - 4]
    best = 0.0
    for y in range(3, 6):
        for x in range(3, 6):  # The text can start a pixel further on.
            moved = other[y : y + h - 8, x : x + w - 8]
            parts = [slice(left, left + 7) for left in range(0, w - 8, 7)]
            best = max(best, min(similar(middle[:, part], moved[:, part]) for part in parts))
    return best >= 0.6


def same_frame(before: np.ndarray, after: np.ndarray, x: int, y: int, w: int, h: int) -> bool:
    """Whether the outline of a control is still there, even if its content has changed."""
    old, new = (image[y : y + h, x : x + w] for image in (before, after))
    if old.shape != new.shape or min(old.shape[:2]) < 8:
        return False
    same = ~differs(old, new)
    edge = np.concatenate([same[:2].ravel(), same[-2:].ravel(), same[2:-2, :2].ravel(), same[2:-2, -2:].ravel()])
    return bool(edge.mean() >= 0.9)


def same_text(before: np.ndarray, after: np.ndarray) -> bool:
    """Whether a button still has its text, even if its color or its width has changed."""
    box = bounds(ink(before[4:-4, 4:-4])) if min(before.shape[:2]) > 12 else None
    if box is None or before.shape != after.shape:
        return False
    x, y, w, h = box
    part = slice(y + 4, y + 4 + h), slice(x + 4, x + 4 + w)
    return similar(before[part], after[part]) >= 0.6


def dialog(screen: np.ndarray) -> Box | None:
    """A message box of the browser itself.

    "Leave site?" darkens the whole window, the address bar too. A message of the application, such as
    "Delete this record?", darkens only the page.
    """
    # The box is centered at the top. Its margins stay white from top to bottom.
    margins = np.concatenate([screen[: PAGE_BOTTOM, 419:429], screen[: PAGE_BOTTOM, 851:861]], axis=1)
    top, bottom = max(_runs((darkest(margins) >= 250).all(axis=1)), key=lambda r: r[1] - r[0], default=(0, 0))
    if bottom - top < 60:
        return None
    if np.median(screen[50:76, 300:1000]) > 160:
        beside = np.concatenate([screen[PAGE_TOP + 2 : bottom, 393:409], screen[PAGE_TOP + 2 : bottom, 871:887]], axis=1)
        if top >= PAGE_TOP - 1 or np.mean(beside.max(axis=2) <= 112) < 0.94:  # It begins above the page.
            return None
    return 415, top, 450, bottom - top


def _blue(screen: np.ndarray, box: Box) -> np.ndarray:
    x, y, w, h = box
    return cv2.inRange(screen[y : y + h, x : x + w], (150, 60, 0), (230, 110, 40))


def blue_button(screen: np.ndarray, box: Box) -> tuple[int, int] | None:
    """Center of the blue button in a message box of the browser: OK or Leave."""
    count, _, stats, centers = cv2.connectedComponentsWithStats(_blue(screen, box), connectivity=8)
    found = [  # The frame of an input line is blue, too, but it is empty inside.
        (area, *centers[i]) for i, (_, _, w, h, area) in enumerate(stats[:count].tolist()) if i and area > max(800, 0.4 * w * h)
    ]
    return (box[0] + round(max(found)[1]), box[1] + round(max(found)[2])) if found else None


def asks_for_text(screen: np.ndarray, box: Box) -> bool:
    """Whether a message box of the browser has an input line. Its frame is blue, because it has the cursor."""
    lines = np.count_nonzero(_blue(screen, box), axis=1) > 0.75 * box[2]
    return len(_runs(lines)) >= 2


def marked(area: np.ndarray) -> np.ndarray:
    """The pixels behind selected text in Chromium."""
    return cv2.inRange(area, tuple(c - 6 for c in MARKED), tuple(c + 6 for c in MARKED)) > 0


def asks_to_leave(screen: np.ndarray, box: Box) -> bool:
    """Whether a message box of the browser says "Leave site? Changes you made may not be saved."

    The two lines are told by their widths. A message of the application starts with its address.
    """
    x, y, w, h = box
    area = screen[y : y + h, x + 4 : x + w - 4].astype(np.int16)
    letters = (brightest(area) < 110) & (brightest(area) - darkest(area) < 40)
    widths = [
        int(np.ptp(np.flatnonzero(letters[top:bottom].any(axis=0)))) + 1
        for top, bottom in _runs(letters.any(axis=1)) if bottom - top >= 8
    ]
    return len(widths) >= 2 and abs(widths[0] - 90) <= 4 and abs(widths[1] - 267) <= 8


def highlights(screen: np.ndarray) -> tuple[Box | None, list[Box]]:
    """Chromium's page search paints the current match orange and the other ones yellow."""
    page = screen[PAGE_TOP:PAGE_BOTTOM]

    def boxes(low, high) -> list[Box]:
        mask = cv2.inRange(page, low, high)
        mask[:, max(0, page.shape[1] - 16) :] = 0  # Ticks beside the scrollbar.
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        count, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        return [
            (x, y + PAGE_TOP, w, h)
            for x, y, w, h, area in stats[1:count].tolist()
            if area >= 24 and w >= 4 and h >= 8
        ]

    current = boxes((40, 140, 245), (60, 160, 255))
    others = boxes((0, 245, 245), (12, 255, 255))
    # A match may be split over two lines. The larger part is the better place to click.
    return max(current, key=lambda box: box[2] * box[3], default=None), others


def browser_tabs(screen: np.ndarray) -> tuple[int, int, int] | None:
    """Count open Chromium tabs, 1-based active tab index, and the '+' button x center.

    Returns None if no new-tab '+' cross is visible in the top tab strip.
    """
    if screen.shape[0] < 42 or screen.shape[1] < 400:
        return None
    strip = screen[0:42, :]
    gray = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY).astype(np.int16)
    bg = int(np.median(gray[10:32, min(600, screen.shape[1] - 100) : min(1150, screen.shape[1] - 10)]))
    dark = (bg - gray) > 35
    # Locate the rightmost symmetric '+' cross in the tab strip (works on Chromium and FakeBrowser).
    right_limit = min(1190, screen.shape[1] - 90)
    n, _, stats, _ = cv2.connectedComponentsWithStats(dark[8:34, 150:right_limit].astype(np.uint8), connectivity=8)
    plus_x = None
    for i in range(1, n):
        x, y, w, h, area = stats[i].tolist()
        if not (8 <= w <= 16 and 8 <= h <= 16 and abs(w - h) <= 2):
            continue
        if not (0.20 * w * h <= area <= 0.65 * w * h):
            continue
        patch = dark[8 + y : 8 + y + h, 150 + x : 150 + x + w]
        cy, cx = h // 2, w // 2
        if not (patch[cy, :].all() and patch[:, cx].all()):
            continue
        # Corners of a '+' are empty; corners of an 'x' or square are filled.
        if patch[0, 0] or patch[0, -1] or patch[-1, 0] or patch[-1, -1]:
            continue
        center_x = 150 + x + w // 2
        if plus_x is None or center_x > plus_x:
            plus_x = center_x
    if plus_x is None:
        return None
    # Active tab has a solid bright-white body extending into the lower half of the tab strip.
    white_col = (strip[16:38, 36 : min(plus_x, right_limit), :].min(axis=2) >= 245).mean(axis=0) > 0.7
    runs = [r for r in _runs(white_col) if r[1] - r[0] >= 36]
    active_run = max(runs, key=lambda r: r[1] - r[0]) if runs else None
    if plus_x < 1050:
        count = 1 + max(0, round((plus_x - 292) / 238))
    elif active_run is not None:
        tab_w = max(40, (active_run[1] - active_run[0]) + 6)
        count = max(1, round((plus_x - 52) / tab_w))
    else:
        count = 1 + max(0, round((plus_x - 292) / 238))
    active = 1
    if active_run is not None and count > 1:
        active_center = 36 + (active_run[0] + active_run[1]) / 2
        tab_w = max(1.0, (plus_x - 52) / count)
        active = max(1, min(count, int((active_center - 40) // tab_w) + 1))
    return count, active, plus_x


def searches(screen: np.ndarray) -> bool:
    """Whether the browser's search bar is open. It covers the line between the address bar and the page."""
    return bool(screen[PAGE_TOP - 3 : PAGE_TOP + 2, 840:1180].min() >= 250)


def none_outside(screen: np.ndarray, lines: int) -> bool:
    """Whether the browser's search has no match besides those in this many lines of text.

    Chromium draws a tick on the scrollbar for every line with a match, hidden ones included.
    """
    clean = screen.copy()
    track = clean[PAGE_TOP:PAGE_BOTTOM, -18:]
    ticks = cv2.inRange(track, (0, 200, 200), (90, 255, 255)) > 0
    track[ticks] = 250
    bar = browser_scrollbar(clean)
    if bar is None:
        return True
    if bar.center < screen.shape[1] - 18 or bar.content(PAGE_BOTTOM - PAGE_TOP) > 10 * (PAGE_BOTTOM - PAGE_TOP):
        return False  # An inner list has no ticks. On a long page those of neighboring lines can fall together.
    return 0 < np.count_nonzero(np.count_nonzero(ticks, axis=1) >= 5) <= lines


def _icon_before(screen: np.ndarray, box: Box, reach: int) -> int:
    """Width of the one symbol before the text, such as an arrow or the picture of a menu item. Else 0."""
    x, y, _, h = box
    columns = ink(screen[y : y + h, max(0, x - 3 * h) : max(0, x - 1)]).any(axis=0)[::-1]
    dark = np.flatnonzero(columns)
    if not len(dark) or dark[0] > reach:
        return 0
    gaps = np.flatnonzero(np.diff(dark) >= reach)
    last = dark[gaps[0]] if len(gaps) else dark[-1]
    return int(last) + 1 if last - dark[0] <= 1.3 * h and last + reach < len(columns) else 0


def stands_alone(screen: np.ndarray, box: Box, icon: bool = False) -> bool:
    """No letters right before or after the match, so the search text is the whole label.

    icon: one symbol before the text does not count."""
    x, y, w, h = box
    reach = max(7, round(0.5 * h))
    if icon and (wide := _icon_before(screen, box, reach)):
        x, w = x - wide - 1, w + wide + 1
    for side in (screen[y : y + h, max(0, x - reach) : max(0, x - 1)], screen[y : y + h, x + w + 1 : x + w + reach]):
        if side.size:
            letters = ink(side)
            letters[:, letters.all(axis=0)] = False  # The line of a table or a frame.
            if np.count_nonzero(letters) > 2:
                return False
    return True


def busy(area: np.ndarray) -> bool:
    """Whether the area shows more than an empty page or a loading sign."""
    gray = cv2.cvtColor(area, cv2.COLOR_BGR2GRAY)
    return cv2.countNonZero(cv2.Canny(gray, 50, 130)) > gray.size * 0.001


def is_document(screen: np.ndarray) -> str | None:
    """'pdf' or 'image' when Chromium shows a file instead of a page of the application."""
    bar = screen[PAGE_TOP + 4 : PAGE_TOP + 8, 4:1200].reshape(-1, 3)
    if np.abs(bar.astype(int) - TOOLBAR).max() <= 4:
        return "pdf"
    edges = np.concatenate(
        [screen[PAGE_TOP + 1 : PAGE_BOTTOM - 1, 1].reshape(-1, 3), screen[PAGE_TOP + 1 : PAGE_BOTTOM - 1, 1250].reshape(-1, 3)]
    )
    return "image" if np.mean(np.abs(edges.astype(int) - DARK).max(axis=1) <= 4) > 0.9 else None


@dataclass
class Page:
    """Everything one page or window showed, joined from several screens.

    A point (x, y) of the screen is at (x - left, y - top + offset) of the picture.
    """

    picture: np.ndarray
    top: int = 0
    left: int = 0
    columns: tuple[int, int] | None = None  # The part of the picture that scrolls.
    fixed: int = 0  # Rows at the top of the view that do not scroll.
    targets: dict = field(default_factory=dict)  # Number -> targets.Target
    links: list = field(default_factory=list)  # targets.Target, not numbered
    pointers: list = field(default_factory=list)  # Where the mouse pointer covers the picture.
    clicked: list = field(default_factory=list)  # Targets that keep a selection or focus frame.
    complete: bool = True
    parent: "Page | None" = None  # The page before this one in the browser's history.
    way: tuple | None = None  # The link that opened it: targets.Target and its picture.
    address: np.ndarray | None = None  # The browser's address bar.
    names_files: bool = False  # Names a file in plain text, such as the attachment of a record.
    walked: bool = False  # Was scrolled through once more, for a text that is not there.
    fits: bool = False  # The whole page was visible at once when it was read.

    def view(self, screen: np.ndarray, height: int) -> np.ndarray:
        return screen[self.top : self.top + height, self.left : self.left + self.picture.shape[1]]

    def offset_of(self, screen: np.ndarray, height: int) -> int | None:
        """Where this screen is on the page, or None if it shows something else."""
        view = self.view(screen, height)[self.fixed :]
        first, last = self.columns or (0, self.picture.shape[1])
        old, _ = _signatures(self.picture[self.fixed :, first:last])
        new, telling = _signatures(view[:, first:last])
        shown = min(len(new), len(old))
        best, score = None, 0
        for offset in range(0, max(1, len(old) - shown + 1)):
            found, _ = _match(old[offset : offset + shown], new[:shown], telling[:shown])
            if found > score:
                best, score = offset, found
        if best is None and self.top == PAGE_TOP:
            best = self._with_visited_links(screen, height)
            if best is None:
                best = self._drawn_again(screen, height)
        return best

    def _near(self, screen: np.ndarray, height: int) -> range:
        """The offsets that fit to the scrollbar of this screen."""
        bar = browser_scrollbar(screen)
        last = len(self.picture) - min(len(self.view(screen, height)), len(self.picture))
        near, reach = min(bar.offset(height) if bar else 0, last), 3 + 2 * len(self.picture) // height
        return range(max(0, near - reach), min(last, near + reach) + 1)

    def _with_visited_links(self, screen: np.ndarray, height: int) -> int | None:
        """Where this screen is on the page if many links have only got the color of visited ones.

        In a short list of records that were all opened, no row of text is as before. The picture takes over the new colors.
        """
        view = self.view(screen, height)
        new, telling = _signatures(view[self.fixed :])
        for offset in self._near(screen, height):
            old = self.picture[offset : offset + len(view)].copy()
            shown = [(slice(t.y - offset, t.y - offset + t.h), slice(t.x, t.x + t.w)) for t in self.links]
            visited = [
                place for place in shown
                if 0 <= place[0].start and place[0].stop <= len(old)
                and (old[place] != view[place]).any() and same_letters(old[place], view[place])
            ]
            for place in visited:
                old[place] = view[place]
            if visited:
                rows = min(len(old) - self.fixed, len(new))
                if _match(_signatures(old[self.fixed :])[0][:rows], new[:rows], telling[:rows])[0]:
                    for place in visited:
                        self.picture[offset : offset + len(view)][place] = view[place]
                    return offset
        return None

    def _drawn_again(self, screen: np.ndarray, height: int) -> int | None:
        """Where this screen is on the page if the browser has only drawn the letters differently.

        The picture takes over the new drawing, so that later comparisons are exact again.
        """
        view = self.view(screen, height)
        rows = min(len(view), len(self.picture))
        best, least = None, rows
        for offset in self._near(screen, height):
            first, last = self.columns if self.columns and offset else (0, self.picture.shape[1])
            part = slice(self.fixed if offset else 0, rows), slice(first, last)
            old, new = self.picture[offset : offset + rows][part], view[part]
            if best is None and not drawn_differently(old, new):
                return None
            mask = other_content(old, new)
            written = np.ptp(darkest(new).astype(np.int16), axis=1) > 60
            changed = int(mask.any(axis=1).sum())
            if written.sum() >= 40 and changed < min(least, 0.4 * written.sum()):
                best, least = (offset, part, mask), changed
        if best is None:
            return None
        offset, part, mask = best
        same = cv2.dilate(mask.astype(np.uint8), np.ones((9, 9), np.uint8)) == 0
        self.picture[offset : offset + rows][part][same] = view[part][same]
        return offset

    def paste(self, screen: np.ndarray, height: int, offset: int) -> None:
        """Keep the picture up to date after a small change."""
        view = self.view(screen, height)
        first, last = self.columns if self.columns and offset else (0, self.picture.shape[1])
        top, rows = self.fixed if offset else 0, min(len(view), len(self.picture) - offset)
        self.picture[offset + top : offset + rows, first:last] = view[top:rows, first:last]


def _with_repeated_columns(old: np.ndarray, new: np.ndarray, box: Box, step: int, pointer: tuple[int, int]) -> tuple[int, int]:
    """First and last column of the part that scrolled.

    A table column with the same text in every row looks unchanged after some distances. It belongs
    to the scrolled part if its text is where scrolling would put it. A menu does not fit that.
    """
    x, y, w, h = box
    if h - step < 20:
        return x, x + w
    before, after = old[y + step : y + h], new[y : y + h - step]
    same = ~differs(before, after)
    for top in (pointer[1] - y - step, pointer[1] - y):  # Where the pointer was erased.
        same[max(0, top - 12) : max(0, top + 26), pointer[0] - 9 : pointer[0] + 20] = True
    moved = same.all(axis=0)
    drawn = np.ptp(after.astype(np.int16), axis=0).max(axis=1) > 24
    left, right = x, x + w
    first, last = left, right
    while first > 0 and moved[first - 1]:
        first -= 1
        left = first if drawn[first] else left
    while last < len(moved) and moved[last]:
        last += 1
        right = last if drawn[last - 1] else right
    return left, right


def join_down(
    screens: list[np.ndarray], expected: int, *, top: int, bottom: int, right: int, pointer: tuple[int, int]
) -> Page:
    """Join screens of one page, each scrolled down from the one before."""
    first = screens[0][top:bottom, :right]
    page = Page(first.copy(), top=top, pointers=[(pointer[0], pointer[1] - top)])
    height = bottom - top
    offset = 0
    for before, after in zip(screens, screens[1:]):
        old, new = before[top:bottom, :right].copy(), after[top:bottom, :right].copy()
        px, py = pointer[0], pointer[1] - top
        for view in (old, new):
            view[py - 12 : py + 26, px - 9 : px + 20] = 0
        box = bounds(differs(old, new))
        if box is None:
            break
        x, y, w, h = box
        bars = browser_scrollbar(before), browser_scrollbar(after)
        step, hidden = _page_step(old, new, box, expected, px, bars, height) or (None, 0)
        if not step or step < 0:
            page.complete = False
            break
        page.fixed = max(page.fixed, y + hidden if hidden or y > 20 else 0)
        x, right_end = _with_repeated_columns(old, new, box, step, (px, py))
        w = right_end - x
        offset += step
        page.pointers.append((pointer[0], pointer[1] - top + offset))
        low, high = page.columns or (x, x + w)
        page.columns = min(low, x), max(high, x + w)
        extra = offset + height - len(page.picture)
        if extra > 0:
            # Menus beside the content do not move. Repeat only their background.
            blank = np.median(page.picture[-12:], axis=0, keepdims=True).astype(np.uint8)
            page.picture = np.vstack([page.picture, np.repeat(blank, extra, axis=0)])
        fresh = max(y + h - step, y + hidden)
        page.picture[offset + fresh : offset + height, x : x + w] = after[top + fresh : bottom, x : x + w]
    return page


def trim_document(picture: np.ndarray) -> np.ndarray:
    """Cut the viewer's thumbnails, the dark margins and the empty end of a document."""
    light = (darkest(picture) > 90).mean(axis=0) > 0.25
    # Page thumbnails are narrower than the document itself.
    runs = [r for r in _runs(light) if r[1] - r[0] >= 40]
    if not runs:
        return picture
    start, end = max(runs, key=lambda r: r[1] - r[0])
    sheet = picture[:, max(0, start - 4) : end + 4]
    drawn = np.flatnonzero(np.ptp(sheet[:, 12:-24].astype(np.int16), axis=1).max(axis=1) > 30)
    return sheet[: int(drawn[-1]) + 24] if len(drawn) else sheet


def _step_along(before: np.ndarray, after: np.ndarray, bars: tuple[Scrollbar, Scrollbar] | None, size: int) -> int:
    """Distance between two screens of a Tk panel, checked against its scrollbar."""
    expected = 0
    if bars:
        old, new = bars
        expected = max(0, new.offset(size) - old.offset(size))
    found = moved_by(before, after, expected, slack=max(40, expected // 5) if expected else None)
    return expected if found is None else found[0]


def join_tiles(
    tiles: list[list[np.ndarray]], down: Scrollbar | None, across: Scrollbar | None
) -> tuple[np.ndarray, Box] | None:
    """Join screens of a panel scrolled in both directions. tiles[column][row].

    Returns the picture and the part of the screen that moved.
    """
    first = tiles[0][0]
    moved = np.zeros(first.shape[:2], bool)
    for tile in (t for column in tiles for t in column):
        moved |= differs(first, tile)
    # The scrollbars move too, but are not part of the document.
    if down:
        moved[:, down.center - 8 :] = False
    if across:
        moved[across.center - 8 :] = False
    # A blinking cursor elsewhere in the window does not belong to the document.
    near = cv2.dilate(moved.astype(np.uint8), np.ones((45, 45), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(near)
    if count < 2:
        return None
    box = bounds(moved & (labels == 1 + int(stats[1:, cv2.CC_STAT_AREA].argmax())))
    x, y, w, h = box

    def crop(screen: np.ndarray) -> np.ndarray:
        return screen[y : y + h, x : x + w]

    def bar_of(screen: np.ndarray, like: Scrollbar) -> Scrollbar:
        return next(
            (b for b in tk_scrollbars(screen) if b.axis == like.axis and abs(b.center - like.center) <= 3),
            Scrollbar(like.axis, like.center, like.start, like.end, (like.start, like.end)),
        )

    places, left = [], 0
    for index, column in enumerate(tiles):
        if index:
            before, after = crop(tiles[index - 1][0]).transpose(1, 0, 2), crop(column[0]).transpose(1, 0, 2)
            left += _step_along(before, after, (bar_of(tiles[index - 1][0], across), bar_of(column[0], across)), w)
        top = 0
        for row, tile in enumerate(column):
            if row:
                top += _step_along(crop(column[row - 1]), crop(tile), (bar_of(column[row - 1], down), bar_of(tile, down)), h)
            places.append((left, top, crop(tile)))
    height, width = max(p[1] for p in places) + h, max(p[0] for p in places) + w
    picture = np.empty((height, width, 3), np.uint8)
    picture[:] = np.median(crop(first).reshape(-1, 3), axis=0).astype(np.uint8)
    for left, top, tile in places:
        picture[top : top + h, left : left + w] = tile
    return cv2.copyMakeBorder(picture, 6, 6, 10, 10, cv2.BORDER_REPLICATE), box
