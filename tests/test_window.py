"""The desktop session against a Tk program drawn in memory. No Docker, network or model."""

from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

import cv2
import numpy as np
from fake_window import FakeWindow, Widget, put_tk_box
from potato import screens, targets
from potato.desktop import Desktop


class WindowTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.menu = Widget("label", 8, 0, "Records", w=60)
        self.entry = Widget("label", 8, 34, "Print the report", w=120)
        self.note = Widget("panel", 60, 200, w=300, h=90)
        self.window = FakeWindow([
            self.menu, Widget("check", 60, 80, "Compared", on=True), Widget("check", 60, 110, "With invoice"),
            self.note, Widget("button", 60, 320, "Save"), Widget("label", 500, 90, "Year 2026"), Widget("label", 520, 120, "Quarter 1"),
        ])
        self.menu.run = lambda: self.window.widgets.append(self.entry)
        self.enterContext(patch("potato.desktop.run_program", self.window.run_program))
        self.desktop = Desktop("x11")

    async def look(self, **args):
        return await self.desktop.run("look", args, AsyncMock(), 60)

    async def act(self, *steps):
        return await self.desktop.run("act", {"steps": list(steps)}, AsyncMock(), 60)

    def number(self, widget: Widget) -> int:
        """The latest number at this place."""
        inside = lambda t: widget.x - 4 <= t.x and t.x + t.w <= widget.x + widget.w + 4 and abs(t.center[1] - widget.y - widget.h // 2) < 9
        return max(n for n, (_, t) in self.desktop.numbers.items() if inside(t))

    async def test_boxes_keep_their_numbers_and_tell_their_state(self):
        reply = await self.look()
        self.assertIn("checkboxes and round options: 1-2 (ticked: 1); buttons: 3", reply.note)
        reply = await self.act({"action": "click", "mark": 1}, {"action": "click", "mark": 2}, {"action": "click", "mark": 3})
        self.assertIn("1. click 1: not ticked now.", reply.note)
        self.assertIn("2. click 2: ticked now.", reply.note)
        self.assertIn("1-2 (ticked: 2)", reply.note)
        self.assertIn("click 1 (not ticked now), click 2 (ticked now)", ", ".join(self.desktop.entered))

    async def test_a_menu_is_reached_with_the_numbers_of_all_texts(self):
        reply = await self.look()
        self.assertIn("use look with all = true", reply.note)
        reply = await self.look(all=True)
        self.assertIn("Other texts and signs", reply.note)
        self.assertEqual(len(reply.pictures), 1)
        await self.act({"action": "click", "mark": self.number(self.menu)})
        await self.look(all=True)
        await self.act({"action": "click", "mark": self.number(self.entry)})
        self.assertEqual(self.window.log, [("click", "Records"), ("click", "Print the report")])

    async def test_the_number_of_a_text_ends_when_the_text_changes(self):
        await self.look()
        await self.look(all=True)
        year, quarter = self.window.widgets[-2:]
        old, other = self.number(year), self.number(quarter)
        year.text = "Year 2027"
        reply = await self.act({"action": "click", "mark": old})
        self.assertIn(f"There is no number {old}", reply if isinstance(reply, str) else reply.note)
        await self.act({"action": "double_click", "mark": other})
        self.assertEqual(self.window.log, [("double", "Quarter 1")])

    async def test_a_panel_takes_several_lines_of_text(self):
        await self.look()
        await self.look(all=True)
        reply = await self.act({"action": "fill", "mark": self.number(self.note), "value": "first line\nsecond line"})
        self.assertIn("filled", reply.note)
        self.assertEqual(self.note.text, "first line\nsecond line")


class TkControlsTest(TestCase):
    def test_boxes_in_all_states(self):
        image = np.full((80, 200, 3), 217, np.uint8)
        put_tk_box(image, 20, 20, False)
        put_tk_box(image, 60, 20, True)
        image[12:38, 92:128] = 236  # The pointer is on it.
        put_tk_box(image, 99, 20, False)
        put_tk_box(image, 140, 20, False)
        for x, y in ((142, 24), (143, 25), (144, 26), (145, 25), (146, 24), (147, 23)):  # The black tick of classic Tk.
            image[y : y + 2, x] = 0
        found = targets.find(image, "x11")
        self.assertEqual([(t.kind, t.x, t.w) for t in found], [("check", x, 10) for x in (20, 60, 99, 140)])
        self.assertEqual([targets.ticked(image, t) for t in found], [False, True, False, True])

    def test_tabs_beside_each_other(self):
        image = np.full((60, 400, 3), 217, np.uint8)
        for x in (100, 180):
            image[10:34, x : x + 78] = 195
            image[10:34, x + 78] = 130
            cv2.putText(image, "Settings", (x + 8, 27), 0, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
        self.assertEqual([t.kind for t in targets.find(image, "x11")], ["button", "button"])

    def test_a_slider_is_no_scrollbar(self):
        image = np.full((100, 400, 3), 217, np.uint8)
        image[40:57, 50:250] = 179
        image[40, 50:250] = image[40:57, 50] = 130
        image[41:56, 52:80] = 217
        self.assertEqual(screens.tk_scrollbars(image), [])
