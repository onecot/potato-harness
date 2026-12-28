"""The desktop session against a Tk program drawn in memory. No Docker, network or model."""

import re
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

import cv2
import numpy as np
from fake_window import FakeWindow, Table, Widget, put_tk_box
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


class TableTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        hours = [["An", "8", "8", ""], ["Binh", "8", "", ""], ["Chi", "8", "8", ""]]
        self.table = Table("table", 60, 60, w=600, h=200, names=("Name", "01/12", "02/12", "03/12"), rows=hours)
        self.records = Widget("label", 8, 0, "Records", w=60)
        self.window = FakeWindow([self.records, self.table, Widget("button", 60, 320, "Save")])
        self.records.run = lambda: self.window.widgets.append(Widget("menu", 8, 30, "Check\nPrint\nClose", w=120, h=68))
        self.enterContext(patch("potato.desktop.run_program", self.window.run_program))
        self.desktop = Desktop("x11")
        self.first = (await self.desktop.run("look", {}, AsyncMock(), 60)).note

    async def act(self, *steps):
        reply = await self.desktop.run("act", {"steps": list(steps)}, AsyncMock(), 60)
        return reply if isinstance(reply, str) else reply.note

    async def heading(self, name: str) -> int:
        """The number of a heading with everything numbered."""
        await self.desktop.run("look", {"all": True}, AsyncMock(), 60)
        x, _, wide = self.table.place(0, self.table.names.index(name))
        return next(n for n, (_, t) in self.desktop.numbers.items() if t.kind == "text" and x < t.center[0] < x + wide and 60 < t.center[1] < 80)

    async def test_an_empty_cell_is_filled_by_row_and_column(self):
        self.assertIn("buttons: 4; list rows: 1-3", self.first)
        column = await self.heading("03/12")
        note = await self.act(
            {"action": "double_click", "mark": 2, "column": column}, {"action": "fill", "value": "7.5"},
            {"action": "key", "key": "Enter"},
        )
        self.assertIn(f"1. click twice 2 in the column of {column}: the window changed.", note)
        self.assertIn('2. fill = "7.5": filled.', note)
        self.assertEqual([row[3] for row in self.table.rows], ["", "7.5", ""])
        self.assertIn("Other texts and signs", note)
        self.assertEqual(await self.heading("03/12"), column)  # What has not changed keeps its number.
        self.assertIn("mark for its row and column for its column", await self.act({"action": "click", "column": column}))
        self.assertIn("uses number 99, which is not", await self.act({"action": "click", "mark": 1, "column": 99}))

    async def test_a_value_needs_a_place_that_the_step_before_has_opened(self):
        self.assertIn("Which field? Name its pink number (mark).", await self.act({"action": "fill", "value": "7"}))
        column = await self.heading("Name")
        note = await self.act({"action": "double_click", "mark": 1, "column": column}, {"action": "fill", "value": "7"})
        self.assertIn("NOT DONE. Nothing was entered: no input has the cursor.", note)

    async def test_the_number_of_a_row_does_not_pass_to_another_record(self):
        def unfold():
            self.table.rows[1:1] = [["An 1", "4", "4", ""], ["An 2", "4", "4", ""]]

        self.table.run = unfold
        await self.act({"action": "click", "mark": 2})
        note = await self.act({"action": "double_click", "mark": 1}, {"action": "click", "mark": 2})
        self.assertIn("There is no number 2 on the latest pictures", note)
        self.assertIn("list rows: 1, 5-8", note)
        self.assertEqual(self.table.chosen, 0)

    async def test_a_button_acts_on_the_row_that_an_earlier_call_has_chosen(self):
        save = SimpleNamespace(function_name="act", arguments={"steps": [{"action": "click", "mark": 4}]})
        self.assertFalse(self.desktop.is_mutating_call(save))
        await self.act({"action": "click", "mark": 2})
        self.assertTrue(self.desktop.is_mutating_call(save))
        await self.act({"action": "click", "mark": 4})
        self.assertEqual(self.window.log[-1], ("click", "Save"))
        self.assertFalse(self.desktop.is_mutating_call(save))
        await self.desktop.run("read_records", {"records": [1, 3]}, AsyncMock(), 60)
        self.assertTrue(self.desktop.is_mutating_call(save))

    async def test_the_entries_of_a_menu_have_numbers_at_once(self):
        await self.desktop.run("look", {"all": True}, AsyncMock(), 60)
        records = next(n for n, (_, t) in self.desktop.numbers.items() if t.contains(30, 16))
        note = await self.act({"action": "click", "mark": records})
        [first, last] = re.search(r"menu entries: (\d+)-(\d+)", note).groups()
        self.assertEqual(int(last) - int(first), 2)
        self.assertIn("is an entry of a menu, not an input", await self.act({"action": "fill", "mark": int(first), "value": "x"}))
        await self.act({"action": "click", "mark": int(first) + 1})
        self.assertEqual(self.window.log[-1], ("click", "Print"))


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
