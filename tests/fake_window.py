"""A small Tk program drawn with OpenCV, in place of the program on the X11 screen of a task."""

from collections.abc import Callable
from dataclasses import dataclass, field

import cv2
import numpy as np
from potato.desktop_io import Result
from potato.targets import SELECTED

GROUND = 217
FONT = cv2.FONT_HERSHEY_SIMPLEX


def put_tk_box(image: np.ndarray, x: int, y: int, on: bool) -> None:
    """A checkbox as Tk's default theme draws it: a sunken box, filled when it is ticked."""
    image[y : y + 10, x : x + 10] = 255
    image[y, x : x + 10] = image[y : y + 10, x] = 130
    if on:
        image[y + 1 : y + 9, x + 1 : x + 9] = SELECTED


@dataclass
class Widget:
    kind: str  # button, check, panel, menu (an open one, an entry on each line) or label
    x: int
    y: int
    text: str = ""
    w: int = 100
    h: int = 28
    on: bool = False
    run: Callable | None = None  # What a click on it does.

    def draw(self, image: np.ndarray) -> None:
        x, y, w, h = self.x, self.y, self.w, self.h
        if self.kind == "check":
            put_tk_box(image, x, y + 9, self.on)
        elif self.kind in ("button", "menu", "panel"):
            light, dark = (130, 255) if self.kind == "panel" else (255, 130)
            image[y : y + h, x : x + w] = 255 if self.kind == "panel" else GROUND
            image[y, x : x + w] = image[y : y + h, x] = light
            image[y + h - 1, x : x + w] = image[y : y + h, x + w - 1] = dark
        left = {"button": 14, "check": 16, "menu": 6, "panel": 4}.get(self.kind, 0)
        for line, text in enumerate(self.text.split("\n")):
            down = 16 + 22 * line if self.kind == "menu" else 19 + 18 * line
            cv2.putText(image, text, (x + left, y + down), FONT, 0.45, (0, 0, 0), 1, cv2.LINE_AA)


@dataclass
class Table(Widget):
    """A list with headings. A double click opens a cell of it, Enter stores its new content."""

    names: tuple[str, ...] = ()
    rows: list[list[str]] = field(default_factory=list)
    chosen: int | None = None
    opened: tuple[int, int] | None = None

    def place(self, row: int, column: int) -> tuple[int, int, int]:
        wide = self.w // len(self.names)
        return self.x + column * wide, self.y + 20 + 20 * row, wide

    def draw(self, image: np.ndarray) -> None:
        image[self.y : self.y + self.h, self.x : self.x + self.w] = 255
        for column, name in enumerate(self.names):
            x, _, wide = self.place(0, column)
            image[self.y : self.y + 19, x : x + wide] = GROUND
            image[self.y, x : x + wide] = image[self.y : self.y + 19, x] = 255
            image[self.y + 19, x : x + wide] = image[self.y : self.y + 20, x + wide - 1] = 130
            cv2.putText(image, name, (x + 30, self.y + 14), FONT, 0.4, (0, 0, 0), 1, cv2.LINE_AA)
        for row, texts in enumerate(self.rows):
            if row == self.chosen:
                image[self.y + 20 + 20 * row : self.y + 40 + 20 * row, self.x : self.x + self.w] = SELECTED
            for column, text in enumerate(texts):
                x, y, wide = self.place(row, column)
                color = (255, 255, 255) if row == self.chosen else (0, 0, 0)
                if (row, column) == self.opened:
                    image[y : y + 20, x : x + wide], text, color = 0, self.text, (0, 0, 0)
                    image[y + 1 : y + 19, x + 1 : x + wide - 1] = 255
                cv2.putText(image, text, (x + 6, y + 14), FONT, 0.4, color, 1, cv2.LINE_AA)

    def click(self, x: int, y: int, times: int) -> None:
        row, column = (y - self.y - 20) // 20, (x - self.x) * len(self.names) // self.w
        self.chosen, self.opened = row, None
        if times == 2 and self.run:
            self.run()
        elif times == 2 and row < len(self.rows) and column:
            self.opened, self.text = (row, column), self.rows[row][column]

    def store(self) -> None:
        if self.opened:
            self.rows[self.opened[0]][self.opened[1]], self.opened = self.text, None


@dataclass
class FakeWindow:
    widgets: list[Widget]
    focus: Widget | None = None
    log: list = field(default_factory=list)

    async def run_program(self, kind, ops, environment, timeout_sec) -> Result:
        result = Result(ok=True)
        for op, *args in ops:
            if op == "act":
                self.act(*args[0])
                result.acknowledged += 1
            elif op == "shot":
                result.images.append(cv2.imencode(".png", self.screen())[1].tobytes())
        return result

    def act(self, action: str, *args: str) -> None:
        if action == "mousemove":
            times = int(args[args.index("--repeat") + 1]) if "--repeat" in args else 1
            assert args[-1] == "1"
            self.click(int(args[0]), int(args[1]), times)
        elif action == "type" and self.focus:
            self.focus.text = args[-1]
        elif isinstance(self.focus, Table) and args[-1] == "Return":
            self.focus.store()
        else:
            self.log.append((action, args[-1]))

    def click(self, x: int, y: int, times: int) -> None:
        for widget in reversed(self.widgets):
            if widget.x <= x < widget.x + widget.w and widget.y <= y < widget.y + widget.h:
                self.focus = widget
                self.log.append(("click" if times == 1 else "double", widget.text))
                if widget.kind == "check":
                    widget.on = not widget.on
                if isinstance(widget, Table):
                    return widget.click(x, y, times)
                if widget.kind == "menu":
                    self.widgets.remove(widget)
                    self.log[-1] = ("click", widget.text.split("\n")[(y - widget.y - 1) // 22])
                if widget.run:
                    widget.run()
                return

    def screen(self) -> np.ndarray:
        image = np.zeros((800, 1280, 3), np.uint8)
        image[:760, :1180] = GROUND
        for widget in self.widgets:
            widget.draw(image)
        return image
