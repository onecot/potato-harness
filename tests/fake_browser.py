"""A small web browser drawn with OpenCV, in place of the programs that run in the container.

It looks like the maximized Chromium window as far as potato.screens and potato.targets care:
tabs, a scrollbar, underlined links, buttons, inputs, and a search bar that paints its matches.
"""

from dataclasses import dataclass, field

import cv2
import numpy as np
from potato.desktop_io import Result
from potato.screens import PAGE_BOTTOM, PAGE_TOP

WIDTH, HEIGHT = 1280, 720
VIEW = PAGE_BOTTOM - PAGE_TOP
FONT, SCALE = cv2.FONT_HERSHEY_SIMPLEX, 0.5
BLUE = (238, 0, 0)


def width_of(text: str) -> int:
    return cv2.getTextSize(text, FONT, SCALE, 1)[0][0]


def with_colored_edges(page: np.ndarray) -> np.ndarray:
    """Chromium's other way to draw letters: red and blue are a third of a pixel beside green."""
    wide = page.astype(np.int16)
    wide[:, 1:, 2] = (2 * wide[:, 1:, 2] + page[:, :-1, 2]) // 3
    wide[:, :-1, 0] = (2 * wide[:, :-1, 0] + page[:, 1:, 0]) // 3
    return wide.astype(np.uint8)


@dataclass
class Item:
    kind: str  # text, link, button, field or select
    x: int
    y: int  # Top of the item on its page.
    text: str = ""
    to: str = ""  # Page that a link or button opens.
    w: int = 0
    options: tuple[str, ...] = ()  # Of a drop-down list.

    @property
    def box(self) -> tuple[int, int, int, int]:
        if self.kind == "button":
            return self.x, self.y, self.w or width_of(self.text) + 28, 28
        if self.kind in ("field", "select"):
            return self.x, self.y, self.w or 220, 26
        return self.x, self.y, width_of(self.text), 18

    @property
    def text_at(self) -> tuple[int, int]:
        """Left end of the base line."""
        inside = {"button": 14, "field": 6, "select": 6}
        return self.x + inside.get(self.kind, 0), self.y + (18 if self.kind in inside else 14)


@dataclass
class FakePage:
    items: list[Item]
    height: int = VIEW
    document: bool = False  # Opens in a tab of its own, like a PDF.
    header: int = 0  # Rows at the top that stay in place while the page scrolls.


@dataclass
class FakeBrowser:
    pages: dict[str, FakePage]
    page: str = "start"
    offset: int = 0
    before: list[tuple[str, int]] = field(default_factory=list)
    after: list[tuple[str, int]] = field(default_factory=list)
    focus: Item | None = None
    unfolded: Item | None = None  # The drop-down list that is open.
    find: str | None = None  # Text in the search bar while it is open.
    match: int = 0
    log: list = field(default_factory=list)  # What the application was asked to do.
    programs: int = 0
    fail_after: int | None = None  # Lose the connection after this many actions.
    colors_when_typing: bool = False  # Draw letters in another way as soon as something is typed.
    colored: bool = False

    async def run_program(self, kind, ops, environment, timeout_sec) -> Result:
        result = Result()
        self.programs += 1
        for op, *args in ops:
            if op == "act":
                if self.fail_after is not None:
                    self.fail_after -= 1
                    if self.fail_after < 0:
                        return result
                getattr(self, "do_" + args[0]["type"])(args[0])
                result.acknowledged += 1
            elif op == "shot":
                result.images.append(cv2.imencode(".png", self.screen())[1].tobytes())
        result.ok = True
        return result

    # Actions

    @property
    def current(self) -> FakePage:
        return self.pages[self.page]

    @property
    def lowest(self) -> int:
        return max(0, self.current.height - VIEW)

    def open(self, name: str) -> None:
        self.before.append((self.page, self.offset))
        self.after.clear()
        self.page, self.offset, self.focus = name, 0, None
        self.log.append(("open", name))

    def do_click(self, action) -> None:
        x, y = action["x"], action["y"] - PAGE_TOP
        y += self.offset if y >= self.current.header else 0
        self.focus = None
        if self.unfolded:
            item, self.unfolded = self.unfolded, None
            left, top, w, h = item.box
            row = (y - top - h - 2) // 24
            if left <= x < left + w and 0 <= row < len(item.options):
                item.text = item.options[row]
                self.log.append(("choose", item.text))
            return
        for item in self.current.items:
            left, top, w, h = item.box
            if left <= x < left + w and top <= y < top + h:
                if item.kind == "field":
                    self.focus = item
                elif item.kind == "select":
                    self.unfolded = item
                elif item.to:
                    self.open(item.to)
                return

    def do_scroll(self, action) -> None:
        self.offset = min(self.lowest, max(0, self.offset + 120 * action["dy"]))

    def do_type(self, action) -> None:
        if self.find is not None:
            self.find, self.match = action["text"], 0
            self.show_match()
        elif self.focus:
            self.colored = self.colored or self.colors_when_typing
            self.focus.text = action["text"]
            self.log.append(("type", action["text"]))

    def do_key(self, action) -> None:
        keys = "+".join(action["keys"])
        if keys == "ctrl+f":
            self.find = ""
        elif keys == "Escape":
            self.find = self.unfolded = None
        elif keys == "Enter" and self.find is not None:
            self.match += 1
            self.show_match()
        elif keys == "ctrl+a" or keys == "Tab":
            pass
        elif keys in ("alt+Left", "ctrl+w"):
            if self.before:
                self.after.append((self.page, self.offset))
                self.page, self.offset = self.before.pop()
                self.focus = None
        elif keys == "alt+Right":
            if self.after:
                self.before.append((self.page, self.offset))
                self.page, self.offset = self.after.pop()
        else:
            self.log.append(("key", keys))

    def matches(self) -> list[tuple[int, int, int]]:
        """(x, top, width) of every match on the page."""
        found, wanted = [], (self.find or "").lower()
        for item in self.current.items:
            text = item.text.lower()
            at = text.find(wanted) if wanted and item.kind not in ("field", "select") else -1
            while at >= 0:
                x, base = item.text_at
                found.append((x + width_of(item.text[:at]), base - 13, width_of(item.text[at : at + len(wanted)])))
                at = text.find(wanted, at + 1)
        return sorted(found, key=lambda m: (m[1], m[0]))

    def show_match(self) -> None:
        found = self.matches()
        if found:
            top = found[self.match % len(found)][1]
            if not self.offset <= top <= self.offset + VIEW - 30:
                self.offset = min(self.lowest, max(0, top - VIEW // 2))

    # Drawing

    def screen(self) -> np.ndarray:
        image = np.full((HEIGHT, WIDTH, 3), 245, np.uint8)
        tabs = 1 + (1 if self.current.document else 0)
        plus = 292 + 238 * (tabs - 1)
        cv2.line(image, (plus - 6, 20), (plus + 6, 20), (60, 60, 60), 2)
        cv2.line(image, (plus, 14), (plus, 26), (60, 60, 60), 2)
        page = np.full((max(VIEW, self.current.height), WIDTH, 3), 255, np.uint8)
        if self.current.document:
            page[:] = 40
            page[56:, 200:1000] = 255
        for item in self.current.items:
            x, y, w, h = item.box
            if item.kind == "button":
                cv2.rectangle(page, (x, y), (x + w - 1, y + h - 1), (235, 99, 37), -1)
            elif item.kind in ("field", "select"):
                cv2.rectangle(page, (x, y), (x + w - 1, y + h - 1), (118, 118, 118), 1)
            if item.kind == "select":
                arrow = np.array([[x + w - 18, y + 11], [x + w - 14, y + 15], [x + w - 10, y + 11]])
                cv2.polylines(page, [arrow], False, (20, 20, 20), 2)
        found = self.matches() if self.find else []
        for number, (x, top, w) in enumerate(found):
            color = (50, 150, 250) if number == self.match % len(found) else (0, 255, 255)
            cv2.rectangle(page, (x, top), (x + w - 1, top + 16), color, -1)
        for item in self.current.items:
            color = {"link": BLUE, "button": (255, 255, 255)}.get(item.kind, (30, 30, 30))
            cv2.putText(page, item.text, item.text_at, FONT, SCALE, color, 1, cv2.LINE_AA)
            if item.kind == "link":
                x, base = item.text_at
                cv2.line(page, (x, base + 4), (x + width_of(item.text) - 1, base + 4), BLUE)
        if self.unfolded:
            x, y, w, h = self.unfolded.box
            y, rows = y + h + 1, len(self.unfolded.options)
            page[y : y + 24 * rows + 2, x : x + w] = 118
            page[y + 1 : y + 24 * rows + 1, x + 1 : x + w - 1] = 255
            for row, text in enumerate(self.unfolded.options):
                chosen = text == self.unfolded.text
                if chosen:
                    page[y + 1 + 24 * row : y + 25 + 24 * row, x + 1 : x + w - 1] = (210, 103, 25)
                color = (255, 255, 255) if chosen else (30, 30, 30)
                cv2.putText(page, text, (x + 8, y + 18 + 24 * row), FONT, SCALE, color, 1, cv2.LINE_AA)
        image[PAGE_TOP:PAGE_BOTTOM] = page[self.offset : self.offset + VIEW]
        image[PAGE_TOP : PAGE_TOP + self.current.header] = page[: self.current.header]
        if self.colored:
            image[PAGE_TOP:PAGE_BOTTOM] = with_colored_edges(image[PAGE_TOP:PAGE_BOTTOM])
        if self.current.document:
            image[PAGE_TOP : PAGE_TOP + 56] = 60
        if self.lowest:
            image[PAGE_TOP:PAGE_BOTTOM, 1265:] = 252
            image[[PAGE_TOP + 6, PAGE_BOTTOM - 7], 1268:1276] = 90  # The arrows.
            start, end = PAGE_TOP + 15, PAGE_BOTTOM - 15
            scale = (end - start) / self.current.height
            top = start + round(self.offset * scale)
            image[top : top + round(VIEW * scale), 1268:1276] = 130
        if self.find is not None:
            image[80:134, 823:1195] = 255
            cv2.putText(image, self.find, (840, 112), FONT, SCALE, (30, 30, 30), 1, cv2.LINE_AA)
        return image


def still(image: np.ndarray):
    """A run_program for a window that never changes."""

    async def run_program(kind, ops, environment, timeout_sec) -> Result:
        picture = cv2.imencode(".png", image)[1].tobytes()
        return Result(
            ok=True, acknowledged=sum(op[0] == "act" for op in ops), images=[picture for op in ops if op[0] == "shot"]
        )

    return run_program
