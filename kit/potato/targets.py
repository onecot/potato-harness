"""Lightweight visual target proposals for common desktop controls."""

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class Target:
    kind: str
    x: int
    y: int
    w: int
    h: int

    @property
    def center(self) -> tuple[int, int]:
        return self.x + self.w // 2, self.y + self.h // 2


def _rectangles(image: np.ndarray) -> list[tuple[int, int, int, int]]:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 35, 115)
    # Connect the horizontal and vertical strokes of lightly raised widget borders.
    close = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(close, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    _, w = gray.shape
    boxes = []
    for c in contours:
        x, y, bw, bh = cv2.boundingRect(c)
        if bw < 38 or bh < 16 or bw > w * 0.75 or bh > 48 or bw / max(bh, 1) < 1.5:
            continue
        if cv2.contourArea(c) < bw * bh * 0.85:
            continue
        boxes.append((x, y, bw, bh))
    return boxes


def detect(image: np.ndarray) -> list[Target]:
    """Propose input fields, buttons, and blue links from a BGR screenshot."""
    if not isinstance(image, np.ndarray) or image.ndim != 3 or image.shape[2] != 3:
        raise ValueError("image must be a BGR color array")
    if image.dtype != np.uint8:
        raise ValueError("image must use uint8 pixels")
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    boxes = _rectangles(image)
    targets: list[Target] = []

    for x, y, w, h in boxes:
        core = hsv[y + 3 : y + h - 3, x + 3 : x + w - 3]
        value = np.median(core[:, :, 2])
        saturation = np.median(core[:, :, 1])
        if value >= 232 and saturation < 45:
            # A high-contrast border separates inputs, selects and light buttons from table grids.
            border = hsv[max(0, y - 3) : y + 3, x : x + w, 2]
            if np.median(border.min(axis=0)) < 205:
                kind = "button" if value < 252 and w < 150 else "field"
                targets.append(Target(kind, x, y, w, h))
        elif saturation >= 65 or (145 <= value < 232 and w <= 350):
            # A nearby hyperlink can merge with a filled button's contour.
            # Limit the hit area to columns with a solid colored background.
            if saturation >= 65:
                filled = np.mean(core[:, :, 1] >= 65, axis=0) > 0.55
                columns = np.flatnonzero(filled)
                if len(columns) >= 24 and len(columns) < 0.85 * len(filled):
                    x += int(columns[0]) + 3
                    w = int(columns[-1] - columns[0]) + 1
            targets.append(Target("button", x, y, w, h))

    # Isolate solid controls before joining glyphs. Otherwise a blue button
    # next to a blue navigation link may become one target with the wrong center.
    solid = cv2.inRange(hsv, (0, 100, 95), (179, 255, 255))
    solid = cv2.morphologyEx(solid, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    filled_buttons = []
    for contour in cv2.findContours(solid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = cv2.boundingRect(contour)
        if 18 <= h <= 48 and h * 1.4 <= w <= 350 and cv2.contourArea(contour) > w * h * .8:
            filled_buttons.append(Target("button", x, y, w, h))
    targets.extend(filled_buttons)

    # Join the glyphs of link text before taking the bounding box. Exclude
    # dark navigation panels, solid blue buttons and isolated fragments.
    blue = cv2.inRange(image, (185, 0, 0), (255, 110, 75))
    # Browsers commonly turn visited links purple. Preserve their positions
    # so following a link does not shift all the IDs in the list on return.
    purple = cv2.inRange(hsv, (128, 120, 110), (150, 255, 235))
    ink = cv2.bitwise_or(blue, purple)
    # Smaller navigation links may consist mostly of antialiased glyphs.
    # Use an unbroken blue underline to recover them without marking body text.
    b, g, r = cv2.split(image)
    pale = cv2.inRange(cv2.subtract(b, r), 85, 255) & cv2.inRange(cv2.subtract(b, g), 45, 255)
    for button in filled_buttons:
        ys = slice(button.y, button.y + button.h)
        xs = slice(button.x, button.x + button.w)
        ink[ys, xs] = 0
        pale[ys, xs] = 0
    lines = cv2.morphologyEx(pale, cv2.MORPH_OPEN, np.ones((1, 25), np.uint8))
    lines = cv2.morphologyEx(lines, cv2.MORPH_CLOSE, np.ones((1, 9), np.uint8))
    for contour in cv2.findContours(lines, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = cv2.boundingRect(contour)
        if 1 <= h <= 3 and y > 12 and w < image.shape[1] // 2:
            above = pale[y - 12 : y, x : x + w]
            if 0.05 < cv2.countNonZero(above) / above.size < 0.55:
                targets.append(Target("link", x, y - 12, w, 13))
    runs = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((3, 7), np.uint8))
    contours, _ = cv2.findContours(runs, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        # Ignore isolated icons and the sparse blue fringes of subpixel-rendered text.
        if (
            0 < x and x + w < image.shape[1]
            and max(15, h * 1.8) <= w <= image.shape[1] // 2
            and 7 <= h <= 28
            and 0.075 <= cv2.countNonZero(ink[y : y + h, x : x + w]) / (w * h) < 0.7
        ):
            targets.append(Target("link", x, y, w, h))

    # Canny may return both the inside and outside of a widget border.
    result: list[Target] = []
    for t in sorted(targets, key=lambda t: -t.w * t.h):
        cx, cy = t.center
        if not any(p.x <= cx < p.x + p.w and p.y <= cy < p.y + p.h for p in result):
            result.append(t)
            if len(result) >= 100:
                break
    return sorted(result, key=lambda t: (t.y, t.x))
