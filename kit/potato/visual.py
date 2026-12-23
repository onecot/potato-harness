"""Local evidence about the effect of an action. Never infer task success from pixels."""

from typing import TYPE_CHECKING

import cv2
import numpy as np

if TYPE_CHECKING:
    from .targets import Target


def changes(before: np.ndarray, after: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Join adjacent glyphs into regions. Bound work on dense, noisy frames."""
    mask = cv2.bitwise_not(cv2.inRange(cv2.absdiff(before, after), (0, 0, 0), (8, 8, 8)))
    if not cv2.countNonZero(mask):
        return []
    # Closing joins letters without expanding the outside edge of the change.
    joined = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 9), np.uint8))
    contours, _ = cv2.findContours(joined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if len(contours) > 100:
        return [cv2.boundingRect(mask)]
    return sorted(map(cv2.boundingRect, contours), key=lambda box: -box[2] * box[3])


def near_pointer(box, point) -> bool:
    x, y, w, h = box
    px, py = point
    return w <= 40 and h <= 54 and x - 16 <= px <= x + w + 16 and y - 16 <= py <= y + h + 16


def link_column(targets: list["Target"]) -> bool:
    """Three or more aligned rows suggest a list, such as search results."""
    links = [t for t in targets if t.kind == "link"]
    return any(
        len({row.y for row in links if row.x <= link.center[0] < row.x + row.w}) >= 3
        for link in links
    )


def scroll_track_below(image: np.ndarray) -> bool:
    """Look for a tall gray scroll thumb with a light track continuing below it."""
    height, width = image.shape[:2]
    strip = image[:, -max(16, width // 40):]
    gray = cv2.inRange(strip, (90, 90, 90), (210, 210, 210))
    gray[np.ptp(strip, axis=2) > 12] = 0
    for contour in cv2.findContours(gray, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = cv2.boundingRect(contour)
        if 4 <= w <= 20 and h >= max(6 * w, height // 10):
            gap = max(16, height // 12)
            below = strip[y + h : y + h + gap, x : x + w]
            if len(below) == gap and np.mean(below > 225) > 0.9:
                return True
    return False


class VisualFeedback:
    """One bounded, session-local history of raw frames, never annotated frames."""

    def __init__(self, use_targets: bool):
        self.use_targets = use_targets
        self.previous = None
        self.pointer = None
        self.streak = 0
        self.last_action = None
        self.recent_clicks = []
        self.last_button = None
        self.button_disappeared = False
        self.unseen_form = False
        self.returned_to_button = False
        self.targets: list[Target] = []
        self.note = ""

    def reset(self):
        self.previous = self.pointer = self.last_action = None
        self.targets = []
        self.recent_clicks.clear()
        self.last_button = None
        self.button_disappeared = False
        self.unseen_form = False
        self.returned_to_button = False
        self.streak = 0
        self.note = ""

    def replay_risk(self, x: int, y: int) -> bool:
        """A browser Back can restore a completed confirmation form."""
        if not self.returned_to_button or self.last_button is None:
            return False
        button, _ = self.last_button
        return button.x <= x < button.x + button.w and button.y <= y < button.y + button.h

    @staticmethod
    def looks_empty(raw: bytes) -> bool:
        """A document viewer may have rendered only its toolbar and background."""
        gray = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            return False
        h, w = gray.shape
        if w < 320 or h < 240:
            return False
        area = gray[h // 4 : 7 * h // 8, w // 3 : 7 * w // 8]
        return cv2.countNonZero(cv2.Canny(area, 50, 130)) < area.size * 0.001

    def update(self, raw: bytes, name: str, args: dict) -> bytes:
        # Desktop.decode_screen bounds bytes and dimensions before this point.
        try:
            return self._analyze(raw, name, args)
        except cv2.error:
            # An action may already have changed the application. A failed
            # annotation must never trigger another click or reuse old IDs.
            self.reset()
            self.note = "Image analysis unavailable. Inspect the unmarked screenshot."
            return raw

    def _analyze(self, raw: bytes, name: str, args: dict) -> bytes:
        image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            self.reset()
            return raw
        self.button_disappeared = False
        self.note = self.describe(image, name, args)
        from_list = name == "click" and link_column(self.targets)
        clicked_button = False
        if name == "click":
            for target in self.targets:
                if (
                    target.kind == "button"
                    and target.x <= args["x"] < target.x + target.w
                    and target.y <= args["y"] < target.y + target.h
                ):
                    self.last_button = target, self.previous
                    clicked_button = True
                    break
        self.previous = image
        self.targets = []
        if self.use_targets:
            from .targets import detect

            marked = image.copy()
            labels = []
            candidates = detect(image)
            if from_list:
                kinds = {t.kind for t in candidates}
                self.unseen_form = (
                    {"button", "field"} <= kinds
                    and not link_column(candidates)
                    and scroll_track_below(image)
                )
            elif (
                (name == "scroll" and args["direction"] == "down")
                or (name == "press_key" and args["key"] == "PageDown")
                or not any(t.kind == "button" for t in candidates)
            ):
                self.unseen_form = False
            # A form may have been replaced by a receipt, an error, or a
            # loading page. Preserve the evidence without claiming success.
            self.button_disappeared = (
                clicked_button
                and not any(t.kind in ("field", "button") for t in candidates)
                and not link_column(candidates)
            )
            for target in candidates:
                number = len(labels) + 1
                if mark(marked, target, number):
                    self.targets.append(target)
                    labels.append(f"{number}:{target.kind}")
                    if number == 40:
                        break
            if labels:
                ok, encoded = cv2.imencode(".png", marked)
                if ok and encoded.size <= 4 * 1024 * 1024:
                    self.note += " Pink IDs for click_target (candidates only): " + " ".join(labels)
                    return encoded.tobytes()
                self.targets = []
        return raw

    def describe(self, image: np.ndarray, name: str, args: dict) -> str:
        if self.previous is None or self.previous.shape != image.shape:
            self.reset()
            return ""
        boxes = changes(self.previous, image)
        check_return = (
            name == "press_key" and args.get("key") == "Alt+Left"
        ) or (name == "screenshot" and self.returned_to_button)
        self.returned_to_button = False
        if name in ("click", "scroll"):
            point = args["x"], args["y"]
            points = [point] + ([self.pointer] if self.pointer else [])
            self.pointer = point
            content = [b for b in boxes if not any(near_pointer(b, p) for p in points)]
        else:
            content = boxes
        if not boxes:
            note = "No visible change."
        elif not content:
            note = "Only small changes near the pointer. Check focus or loading."
        else:
            note = "Changed regions (x,y,w,h): " + " ".join(map(str, content[:4]))
            if len(content) > 4:
                note += f" and {len(content) - 4} more."
        if name == "type_text":
            for number, field in enumerate(self.targets, 1):
                if field.kind == "field" and any(
                    field.x <= x and x + w <= field.x + field.w
                    and field.y <= y and y + h <= field.y + field.h
                    for x, y, w, h in content
                ):
                    note += f" Change inside previous field ID {number}."
            note += " Check the changed field against its label before typing more."
        key = (name, args.get("direction"))
        if not content and name in ("click", "screenshot", "scroll"):
            self.streak = self.streak + 1 if key == self.last_action else 1
        else:
            self.streak = 0
        self.last_action = key
        if self.streak >= 2:
            note += (
                f" {self.streak} similar actions without clear progress. Check for loading, "
                "then change target or method. Never repeat a submission without checking."
            )
        if name == "click":
            # A popup can toggle on and off. Consecutive frames differ but
            # the same click returns to a recently observed screen.
            thumb = cv2.resize(image, (48, 32), interpolation=cv2.INTER_AREA)
            if content and any(
                abs(px - point[0]) <= 8 and abs(py - point[1]) <= 8
                and max(cv2.mean(cv2.absdiff(prior, thumb))) < 1.5
                for (px, py), prior in self.recent_clicks
            ):
                note += (
                    " This click returned to a recent screen. Check for a toggling popup. "
                    "Use a different method instead of clicking the same location again."
                )
            self.recent_clicks = [*self.recent_clicks[-3:], (point, thumb)]
        elif name != "screenshot":
            self.recent_clicks.clear()
        if check_return and self.last_button:
            _, before_click = self.last_button
            if cv2.norm(before_click, image, cv2.NORM_L1) / image.size < 0.15:
                self.returned_to_button = True
                note += (
                    " Browser Back restored a form you already acted on. Do not submit twice. "
                    "Return to the list and check the saved state."
                )
        return note


def mark(image: np.ndarray, target: "Target", number: int) -> bool:
    """Place badges in blank space without covering document text or other badges."""
    x, y, w, h = target.x, target.y, target.w, target.h
    color = (120, 0, 210)
    mid = y + h // 2 - 9
    for left, top in (
        (x - 25, mid),
        (x + w + 2, mid),
        (x + w // 2 - 11, y - 20),
        (x + w // 2 - 11, y + h + 2),
        (x + w - 23, y + h + 2),
        (x, y + h + 2),
        *([(x + w - 28, mid)] if target.kind == "field" and w > 80 and h >= 22 else []),
    ):
        if left < 0 or top < 0:
            continue
        patch = image[top : top + 18, left : left + 23]
        if patch.shape[:2] == (18, 23) and np.ptp(patch, axis=(0, 1)).max() < 55:
            break
    else:
        return False
    cv2.rectangle(image, (x - 1, y - 1), (x + w, y + h), color, 1)
    cv2.rectangle(image, (left, top), (left + 22, top + 17), color, -1)
    cv2.putText(
        image,
        str(number),
        (left + 2, top + 13),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.48,
        (255, 255, 255),
        1,
        cv2.LINE_AA,
    )
    return True
