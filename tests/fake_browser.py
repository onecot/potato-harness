"""A small web browser drawn with OpenCV, in place of the programs that run in the container.

It looks like the maximized Chromium window as far as potato.screens and potato.targets care:
tabs, a scrollbar, underlined links, buttons, inputs, and a search bar that paints its matches.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

import cv2
import numpy as np
from potato.desktop_io import Result
from potato.screens import MARKED, PAGE_BOTTOM, PAGE_TOP
from potato.targets import DATE_SIGNS

WIDTH, HEIGHT = 1280, 720
VIEW = PAGE_BOTTOM - PAGE_TOP
FONT, SCALE = cv2.FONT_HERSHEY_SIMPLEX, 0.5
BLUE, PURPLE, YELLOW = (238, 0, 0), (139, 26, 85), (150, 240, 255)
DATE_PARTS = ("mm", "dd", "yyyy")  # What an empty date field shows.


def width_of(text: str) -> int:
    return cv2.getTextSize(text, FONT, SCALE, 1)[0][0]


def with_colored_edges(page: np.ndarray) -> np.ndarray:
    """Chromium's other way to draw letters: red and blue are a third of a pixel beside green."""
    wide = page.astype(np.int16)
    wide[:, 1:, 2] = (2 * wide[:, 1:, 2] + page[:, :-1, 2]) // 3
    wide[:, :-1, 0] = (2 * wide[:, :-1, 0] + page[:, 1:, 0]) // 3
    return wide.astype(np.uint8)


def put_line(image: np.ndarray, text: str, x: int, y: int, w: int, h: int) -> None:
    """Black text of exactly this size."""
    canvas = np.full((60, 900), 255, np.uint8)
    cv2.putText(canvas, text, (10, 40), FONT, 1, 0, 2, cv2.LINE_AA)
    left, top, wide, high = cv2.boundingRect((canvas < 128).astype(np.uint8))
    line = cv2.resize(canvas[top : top + high, left : left + wide], (w, h), interpolation=cv2.INTER_AREA)
    image[y : y + h, x : x + w] = np.where(line < 170, 20, 255)[:, :, None]


# Rows 2 to 10 of a ticked box in Chromium: how white each pixel is, from 0 to f.
TICK = """
000000000b400 000000009fe00 00000006ff300 0001003ff6000 006e21efa0000 00dfedfd00000 001dffe100000 0001df4000000 0000160000000
"""


def _disc(size: int, radius: float) -> np.ndarray:
    """How much of each pixel lies inside a circle."""
    points = (np.arange(8 * size) + 0.5) / 8 - size / 2
    inside = np.hypot(points[:, None], points) < radius
    return inside.reshape(size, 8, size, 8).mean(axis=(1, 3))[:, :, None]


def put_check(page: np.ndarray, x: int, y: int, on: bool, round_: bool = False) -> None:
    """A checkbox or a round option as Chromium draws it."""
    size = 13
    place = page[y : y + size, x : x + size]
    rim, white = np.array((255, 117, 0) if on else (118, 118, 118)), np.array((255, 255, 255))
    if round_:
        whole, inner, dot = _disc(size, 6.5), _disc(size, 5.5), _disc(size, 3.6 if on else 0)
        drawn = (place * (1 - whole) + rim * whole) * (1 - inner) + white * inner
        place[:] = drawn * (1 - dot) + rim * dot
        return
    corners = [(0, 0), (0, size - 1), (size - 1, 0), (size - 1, size - 1)]
    behind = [place[corner].copy() for corner in corners]
    place[:] = rim
    if on:
        share = np.array([[int(digit, 16) / 15 for digit in row] for row in TICK.split()])[:, :, None]
        place[2:11] = rim * (1 - share) + white * share
    else:
        place[1:-1, 1:-1] = white
    for corner, color in zip(corners, behind):
        place[corner] = color


def put_arrow(screen: np.ndarray, x: int, y: int) -> None:
    """The mouse pointer. Its tip is at this point."""
    shape = np.array([[0, 0], [0, 16], [4, 12], [7, 18], [9, 17], [6, 11], [11, 11]]) + (x, y)
    cv2.fillPoly(screen, [shape], (0, 0, 0))
    cv2.polylines(screen, [shape], True, (255, 255, 255), 1)


@dataclass
class Item:
    kind: str  # text, link, button, field, date, select, check, option or area, a yellow cell below other items
    x: int
    y: int  # Top of the item on its page.
    text: str = ""
    to: str = ""  # Page that a link or button opens.
    w: int = 0
    options: tuple[str, ...] = ()  # Of a drop-down list. "- Name -" is the heading of a group.
    asks: str = ""  # A button that shows a message of the page: alert, confirm or prompt.
    parts: list[str] = field(default_factory=lambda: list(DATE_PARTS))  # Of a date field.
    at: int = 0  # The part with the cursor, and the digits typed there so far.
    typed: str = ""
    address: bool = False  # A link that is drawn as a button. The browser shows where it leads.
    visited: bool = False  # A link in another color, because it was opened before.
    on: bool = False  # A ticked checkbox or the chosen one of the round options.
    disabled: bool = False

    @property
    def box(self) -> tuple[int, int, int, int]:
        if self.kind == "area":
            return self.x, self.y, self.w, 40
        if self.kind == "button":
            return self.x, self.y, self.w or width_of(self.text) + 28, 28
        if self.kind in ("field", "date", "select"):
            return self.x, self.y, self.w or 220, 26
        if self.kind in ("check", "option"):  # The text beside it does nothing.
            return self.x, self.y, 13, 13
        return self.x, self.y, width_of(self.text), 18

    @property
    def text_at(self) -> tuple[int, int]:
        """Left end of the base line."""
        if self.kind in ("check", "option"):
            return self.x + 18, self.y + 11
        inside = {"button": 14, "field": 6, "date": 6, "select": 6}
        return self.x + inside.get(self.kind, 0), self.y + (18 if self.kind in inside else 14)


@dataclass
class FakePage:
    items: list[Item]
    height: int = VIEW
    document: bool = False  # Opens in a tab of its own, like a PDF.
    header: int = 0  # Rows at the top that stay in place while the page scrolls.
    side: int = 0  # Columns at the left that stay in place.
    guarded: bool = False  # Asks before it is left with input. Back fills the form in again.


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
    shows_visited: bool = False
    pointed: bool = False  # The pointer is on a link, whose address is shown in the lower left corner.
    shows_arrow: bool = False
    arrow: tuple[int, int] = (640, 360)
    unsaved: bool = False  # The form of the current page has input that was not sent.
    question: Callable | None = None  # "Leave site?" is on the screen. This happens after the answer Leave.
    asked: int = 0
    message: Item | None = None  # The button whose message is on the screen.
    entry: str = ""  # In the input line of the message.
    touched: Item | None = None  # A disabled field that was clicked.
    selected: Item | None = None  # The one whose text Ctrl+A has selected.
    tabs: list[str] = field(default_factory=list)  # Optional multi-tab session; empty = single-tab legacy mode.
    active_tab: int = 0
    blank_shots: int = 0  # Blank white loading frames before a newly opened page/document paints.
    document_blank_shots: int = 0  # Automatically set blank_shots when opening a document page.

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

    def leave(self, then: Callable) -> None:
        if self.current.guarded and self.unsaved:
            self.question, self.asked = then, self.asked + 1
        else:
            then()

    def answer(self, leave: bool) -> None:
        then, self.question = self.question, None
        if leave:
            self.unsaved = False
            then()

    def go(self, places: list, others: list) -> None:
        """Back or forward. Chromium fills in the form of a page again."""
        others.append((self.page, self.offset))
        self.page, self.offset = places.pop()
        if self.tabs and not self.current.document:
            self.tabs[self.active_tab] = self.page
        self.focus, self.unsaved = None, self.current.guarded

    def open(self, name: str) -> None:
        self.before.append((self.page, self.offset))
        self.after.clear()
        self.page, self.offset, self.focus = name, 0, None
        if self.tabs and not self.current.document:
            self.tabs[self.active_tab] = name
        if self.current.document and self.document_blank_shots:
            self.blank_shots = self.document_blank_shots
        self.log.append(("open", name))

    def do_click(self, action) -> None:
        x, y = action["x"], action["y"] - PAGE_TOP
        self.arrow = action["x"], action["y"]
        if self.question:
            if 84 <= y < 122 and 674 <= x < 842:
                self.answer(x >= 763)
            return
        if self.message:
            if 150 <= y < 188 and 763 <= x < 842:
                self.reply(True)
            return
        y += self.offset if y >= self.current.header and x >= self.current.side else 0
        self.focus, self.pointed, self.touched, self.selected = None, False, None, None
        if action.get("button") == "right":
            self.log.append(("right click", self.at_place(x, y)))
            return
        if self.unfolded:
            item, self.unfolded = self.unfolded, None
            left, top, w, h = item.box
            row = (y - top - h - 2) // 24
            if left <= x < left + w and 0 <= row < len(item.options):
                if item.options[row].startswith("-"):
                    self.unfolded = item  # A heading does nothing.
                    return
                item.text = item.options[row]
                self.log.append(("choose", item.text))
            return
        for item in self.current.items:
            left, top, w, h = item.box
            if left <= x < left + w and top <= y < top + h:
                if item.kind in ("field", "date"):
                    self.focus, self.touched = (None, item) if item.disabled else (item, None)
                    item.at, item.typed = 0, ""
                elif item.asks:
                    self.message, self.entry = item, ""
                elif item.kind == "select":
                    self.unfolded = item
                elif item.kind in ("check", "option") and not item.disabled:
                    self.log.append((item.kind, item.text))
                    for other in self.current.items if item.kind == "option" else ():
                        other.on = other.on and other.kind != "option"
                    item.on = item.kind == "option" or not item.on
                elif item.to and item.kind == "button":
                    self.unsaved = False  # The form is sent.
                    self.open(item.to)
                elif item.to:
                    self.leave(lambda: self.open(item.to))
                    self.visit(item.to)
                return

    def do_double_click(self, action) -> None:
        self.log.append(("double click", action["x"], action["y"] - PAGE_TOP + self.offset))
        self.do_click(action)

    def do_drag(self, action) -> None:
        self.arrow = action["to_x"], action["to_y"]
        start, end = (
            self.at_place(action[x], action[y] - PAGE_TOP + self.offset) for x, y in (("x", "y"), ("to_x", "to_y"))
        )
        self.log.append(("drag", start, end))
        for item in self.current.items:  # It moves below the place where it was dropped.
            if item.text == start:
                item.x, item.y = action["to_x"], action["to_y"] - PAGE_TOP + self.offset + 30

    def at_place(self, x: int, y: int) -> str:
        boxes = [(item.text, *item.box) for item in self.current.items]
        return next((text for text, left, top, w, h in boxes if left <= x < left + w and top <= y < top + h), "")

    def reply(self, yes: bool) -> None:
        """Answer the message of the page."""
        self.log.append((self.message.asks, yes, self.entry) if self.message.asks == "prompt" else (self.message.asks, yes))
        self.message = None

    def visit(self, name: str) -> None:
        """Every link to this page has another color now."""
        for item in (item for page in self.pages.values() for item in page.items):
            item.visited |= self.shows_visited and item.kind == "link" and item.to == name

    def do_scroll(self, action) -> None:
        assert action["dy"]  # The real desktop does not accept 0.
        self.arrow = action["x"], action["y"]
        if self.question:
            return
        self.offset = min(self.lowest, max(0, self.offset + 120 * action["dy"]))
        x, y = action["x"], action["y"] - PAGE_TOP + self.offset
        boxes = [item.box for item in self.current.items if item.address or item.kind == "link"]
        self.pointed = any(left <= x < left + w and top <= y < top + h for left, top, w, h in boxes)

    def do_type(self, action) -> None:
        if self.question:
            return
        if self.message:
            self.entry = action["text"] if self.message.asks == "prompt" else ""
        elif self.find is not None:
            self.find, self.match = action["text"], 0
            self.show_match()
        elif self.focus and self.focus.kind == "date":
            pass  # Chromium's date fields take keys, but no text at once.
        elif self.focus:
            self.colored = self.colored or self.colors_when_typing
            self.focus.text, self.unsaved = action["text"], True
            self.log.append(("type", action["text"]))

    def do_key(self, action) -> None:
        keys = "+".join(action["keys"])
        if self.question:
            if keys in ("Enter", "Escape"):
                self.answer(keys == "Enter" and self.asked == 1)  # Later, Cancel has the focus.
        elif self.message:
            if keys in ("Enter", "Escape"):
                self.reply(keys == "Enter")
        elif self.focus and self.focus.kind == "date" and (keys.isdigit() or keys in ("Delete", "Right")):
            self.press_in_date(self.focus, keys)
        elif keys == "ctrl+a" and self.touched:
            self.selected = self.touched
        elif keys == "ctrl+f":
            self.find = ""
        elif keys == "Escape":
            self.find = self.unfolded = None
        elif keys == "Enter" and self.find is not None:
            self.match += 1
            self.show_match()
        elif keys == "ctrl+a" or keys == "Tab":
            pass
        elif keys in ("ctrl+Tab", "ctrl+shift+Tab") and self.tabs:
            delta = -1 if "shift" in keys else 1
            self.active_tab = (self.active_tab + delta) % len(self.tabs)
            self.page, self.offset, self.focus = self.tabs[self.active_tab], 0, None
            self.log.append(("tab", self.active_tab + 1))
        elif keys.startswith("ctrl+") and keys[5:].isdigit() and self.tabs:
            idx = int(keys[5:]) - 1
            if 0 <= idx < len(self.tabs):
                self.active_tab = idx
                self.page, self.offset, self.focus = self.tabs[self.active_tab], 0, None
                self.log.append(("tab", self.active_tab + 1))
        elif keys == "ctrl+w" and self.tabs and not self.current.document:
            if len(self.tabs) > 1:
                self.tabs.pop(self.active_tab)
                self.active_tab = max(0, self.active_tab - 1)
                self.page, self.offset, self.focus = self.tabs[self.active_tab], 0, None
                self.log.append(("close_tab", len(self.tabs)))
        elif keys in ("alt+Left", "ctrl+w"):
            if self.before:
                self.leave(lambda: self.go(self.before, self.after))
        elif keys == "alt+Right":
            if self.after:
                self.leave(lambda: self.go(self.after, self.before))
        else:
            self.log.append(("key", keys))

    @staticmethod
    def press_in_date(item: Item, key: str) -> None:
        if key == "Delete":
            item.parts[item.at], item.typed = DATE_PARTS[item.at], ""
        elif key == "Right":
            item.at, item.typed = min(2, item.at + 1), ""
        else:
            item.typed += key
            item.parts[item.at] = item.typed.zfill(len(DATE_PARTS[item.at]))
            # The cursor goes on when no further digit fits.
            if item.at < 2 and (len(item.typed) == 2 or 10 * int(item.typed) > (12, 31)[item.at]):
                item.at, item.typed = item.at + 1, ""

    def matches(self) -> list[tuple[int, int, int]]:
        """(x, top, width) of every match on the page."""
        found, wanted = [], (self.find or "").lower()
        for item in self.current.items:
            text = item.text.lower()
            at = text.find(wanted) if wanted and item.kind not in ("field", "date", "select") else -1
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
        base = len(self.tabs) if self.tabs else 1
        tabs = base + (1 if self.current.document else 0)
        if self.tabs:
            image[0:42, :] = (253, 227, 211)
            active = tabs - 1 if self.current.document else self.active_tab
            x0 = 40 + 238 * active
            image[8:42, x0 : x0 + 232] = 255
            for idx, name in enumerate(self.tabs):
                cv2.putText(image, name[:18], (58 + 238 * idx, 25), FONT, 0.45, (30, 30, 30), 1, cv2.LINE_AA)
        plus = 292 + 238 * (tabs - 1)
        cv2.line(image, (plus - 6, 20), (plus + 6, 20), (60, 60, 60), 2)
        cv2.line(image, (plus, 14), (plus, 26), (60, 60, 60), 2)
        if self.blank_shots > 0:
            self.blank_shots -= 1
            image[PAGE_TOP:PAGE_BOTTOM] = 255
            return image
        page = np.full((max(VIEW, self.current.height), WIDTH, 3), 255, np.uint8)
        if self.current.document:
            page[:] = 40
            page[56:, 200:1000] = 255
        for item in sorted(self.current.items, key=lambda i: i.kind != "area"):
            x, y, w, h = item.box
            if item.kind == "area":
                page[y : y + h, x : x + w] = YELLOW
            elif item.kind == "button":
                cv2.rectangle(page, (x, y), (x + w - 1, y + h - 1), (235, 99, 37), -1)
            elif item.kind in ("field", "date", "select"):
                cv2.rectangle(page, (x, y), (x + w - 1, y + h - 1), (118, 118, 118), 1)
            elif item.kind in ("check", "option"):
                put_check(page, x, y, item.on, item.kind == "option")
            if item.kind == "select":
                arrow = np.array([[x + w - 18, y + 11], [x + w - 14, y + 15], [x + w - 10, y + 11]])
                cv2.polylines(page, [arrow], False, (20, 20, 20), 2)
        found = self.matches() if self.find else []
        for number, (x, top, w) in enumerate(found):
            color = (50, 150, 250) if number == self.match % len(found) else (0, 255, 255)
            cv2.rectangle(page, (x, top), (x + w - 1, top + 16), color, -1)
        for item in (item for item in self.current.items if item.kind == "date"):
            self.draw_date(page, item)
        if self.selected:
            x, y = self.selected.text_at
            page[y - 14 : y + 5, x : x + width_of(self.selected.text)] = MARKED
        for item in self.current.items:
            blue = PURPLE if item.visited else BLUE
            color = {"link": blue, "button": (255, 255, 255)}.get(item.kind, (30, 30, 30))
            cv2.putText(page, item.text, item.text_at, FONT, SCALE, color, 1, cv2.LINE_AA)
            if item.kind == "link":  # The line leaves out a bracket at the end.
                x, base = item.text_at
                cv2.line(page, (x, base + 4), (x + width_of(item.text.removesuffix(")")) - 1, base + 4), blue)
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
        image[PAGE_TOP:PAGE_BOTTOM, : self.current.side] = page[:VIEW, : self.current.side]
        if self.colored:
            image[PAGE_TOP:PAGE_BOTTOM] = with_colored_edges(image[PAGE_TOP:PAGE_BOTTOM])
        if self.pointed:
            image[PAGE_BOTTOM - 24 : PAGE_BOTTOM, :300] = (230, 225, 222)
        if self.current.document:
            image[PAGE_TOP : PAGE_TOP + 56] = 60
        if self.lowest:
            image[PAGE_TOP:PAGE_BOTTOM, 1265:] = 252
            image[[PAGE_TOP + 6, PAGE_BOTTOM - 7], 1268:1276] = 90  # The arrows.
            start, end = PAGE_TOP + 15, PAGE_BOTTOM - 15
            scale = (end - start) / self.current.height
            for _, row, _ in found:
                image[start + round((row + 8) * scale), 1265:1280] = (0, 255, 255)
            top = start + round(self.offset * scale)
            image[top : top + round(VIEW * scale), 1268:1276] = 130
        if self.find is not None:
            image[80:134, 823:1195] = 255
            cv2.putText(image, self.find, (840, 112), FONT, SCALE, (30, 30, 30), 1, cv2.LINE_AA)
        if self.question:
            image = (image * 0.4).astype(np.uint8)
            image[80:229, 415:865] = 255
            put_line(image, "Leave site?", 438, PAGE_TOP + 20, 90, 14)
            put_line(image, "Changes you made may not be saved.", 437, PAGE_TOP + 53, 267, 10)
            image[PAGE_TOP + 84 : PAGE_TOP + 122, 674:755] = (253, 227, 211)
            image[PAGE_TOP + 84 : PAGE_TOP + 122, 763:842] = (208, 87, 11)
        if self.message:
            image[PAGE_TOP:] = (image[PAGE_TOP:] * 0.4).astype(np.uint8)
            image[82:290, 415:865] = 255
            put_line(image, "erp.local says", 438, PAGE_TOP + 20, 120, 14)
            cv2.putText(image, self.message.text + "?", (438, PAGE_TOP + 65), FONT, SCALE, (30, 30, 30), 1, cv2.LINE_AA)
            if self.message.asks == "prompt":
                cv2.rectangle(image, (437, PAGE_TOP + 86), (843, PAGE_TOP + 124), (208, 87, 11), 2)
                cv2.putText(image, self.entry, (447, PAGE_TOP + 110), FONT, SCALE, (30, 30, 30), 1, cv2.LINE_AA)
            image[PAGE_TOP + 150 : PAGE_TOP + 188, 763:842] = (208, 87, 11)
        if self.shows_arrow:
            put_arrow(image, *self.arrow)
        return image

    def draw_date(self, page: np.ndarray, item: Item) -> None:
        x, base = item.text_at
        for number, part in enumerate(item.parts):
            wide, chosen = width_of(part), item is self.focus and number == item.at
            if chosen:
                page[base - 14 : base + 5, x : x + wide] = MARKED
            cv2.putText(page, part, (x, base), FONT, SCALE, (255, 255, 255) if chosen else (30, 30, 30), 1, cv2.LINE_AA)
            x += wide
            if number < 2:
                cv2.putText(page, "/", (x, base), FONT, SCALE, (30, 30, 30), 1, cv2.LINE_AA)
                x += width_of("/")
        left, top, w, _ = item.box
        sign = np.array([[int(digit, 16) for digit in row] for row in DATE_SIGNS["date"].split()]) / 15
        page[top + 6 : top + 20, left + w - 22 : left + w - 8] = (255 * (1 - sign))[:, :, None]


def still(image: np.ndarray):
    """A run_program for a window that never changes."""

    async def run_program(kind, ops, environment, timeout_sec) -> Result:
        picture = cv2.imencode(".png", image)[1].tobytes()
        return Result(
            ok=True, acknowledged=sum(op[0] == "act" for op in ops), images=[picture for op in ops if op[0] == "shot"]
        )

    return run_program
