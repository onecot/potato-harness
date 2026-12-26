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
    kind: str  # button, check, panel or label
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
        elif self.kind in ("button", "panel"):
            light, dark = (255, 130) if self.kind == "button" else (130, 255)
            image[y : y + h, x : x + w] = GROUND if self.kind == "button" else 255
            image[y, x : x + w] = image[y : y + h, x] = light
            image[y + h - 1, x : x + w] = image[y : y + h, x + w - 1] = dark
        left = {"button": 14, "check": 16, "panel": 4}.get(self.kind, 0)
        for line, text in enumerate(self.text.split("\n")):
            cv2.putText(image, text, (x + left, y + 19 + 18 * line), FONT, 0.45, (0, 0, 0), 1, cv2.LINE_AA)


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
        elif action == "type":
            self.focus.text = args[-1]
        else:
            self.log.append((action, args[-1]))

    def click(self, x: int, y: int, times: int) -> None:
        for widget in self.widgets:
            if widget.x <= x < widget.x + widget.w and widget.y <= y < widget.y + widget.h:
                self.focus = widget
                self.log.append(("click" if times == 1 else "double", widget.text))
                if widget.kind == "check":
                    widget.on = not widget.on
                if widget.run:
                    widget.run()
                return

    def screen(self) -> np.ndarray:
        image = np.zeros((800, 1280, 3), np.uint8)
        image[:760, :1180] = GROUND
        for widget in self.widgets:
            widget.draw(image)
        return image
