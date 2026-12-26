"""Date fields, messages of a page, fields that take no text, and dragging, in a browser drawn in memory."""

from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from fake_browser import FakeBrowser, FakePage, Item
from potato.desktop import Desktop


class InputTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.date = Item("date", 200, 96)
        self.browser = FakeBrowser({
            "start": FakePage([
                Item("text", 60, 20, "Leave request of An, department of sales"), Item("text", 60, 60, "Number of days: 3"),
                Item("text", 60, 100, "First day"), self.date, Item("text", 60, 140, "Department"),
                Item("field", 200, 136, "KT-02", disabled=True), Item("text", 60, 180, "Kind"),
                Item("select", 200, 176, "Choose", options=("Choose", "- Paid -", "Holiday", "- Unpaid -", "Private")),
                Item("text", 60, 240, "Step one"), Item("text", 60, 280, "Step two"), Item("text", 60, 320, "Step three"),
                Item("button", 60, 380, "Send", "sent"), Item("button", 200, 380, "Delete", asks="confirm"),
                Item("button", 360, 380, "Reject", asks="prompt"),
            ]),
            "sent": FakePage([Item("text", 60, 60, "The request was sent")]),
        }, shows_arrow=True)
        self.enterContext(patch("potato.desktop.run_program", self.browser.run_program))
        self.desktop = Desktop("http")
        self.look = await self.desktop.run("look", {}, AsyncMock(), 60)

    async def act(self, *steps):
        reply = await self.desktop.run("act", {"steps": list(steps)}, AsyncMock(), 60)
        return reply if isinstance(reply, str) else reply.note

    async def test_a_date_is_entered_part_by_part(self):
        self.assertIn("date or time fields (fill with YYYY-MM-DD, HH:MM or both): 1;", self.look.note)
        note = await self.act({"action": "fill", "label": "First day", "value": "2027-02-13"})
        self.assertIn("The field has to read 02/13/2027 (month/day/year) now", note)
        self.assertEqual(self.date.parts, ["02", "13", "2027"])
        await self.act({"action": "fill", "mark": 1, "value": "31/12/2026"})
        self.assertEqual(self.date.parts, ["12", "31", "2026"])
        self.assertIn("can mean two days", await self.act({"action": "fill", "mark": 1, "value": "03/04/2027"}))
        self.assertIn("It takes YYYY-MM-DD", await self.act({"action": "fill", "mark": 1, "value": "soon"}))
        self.assertIn("Use fill with value", await self.act({"action": "choose", "mark": 1}))
        self.assertEqual(self.date.parts, ["12", "31", "2026"])
        self.assertIn("filled", await self.act({"action": "fill", "mark": 1, "value": ""}))
        self.assertEqual(self.date.parts, ["mm", "dd", "yyyy"])

    async def test_a_disabled_field_is_reported(self):
        self.assertIn("this place takes no text now", await self.act({"action": "fill", "label": "Department", "value": "KT-05"}))
        note = await self.act({"action": "fill", "label": "Department", "value": "03/04/2027"})
        self.assertIn("If this is a date field: 03/04/2027 can mean two days. Write it as YYYY-MM-DD", note)
        self.date.disabled = True
        self.assertIn("this field takes no input now", await self.act({"action": "fill", "mark": 1, "value": "2027-02-13"}))
        self.assertEqual(self.browser.log, [("key", "Delete")] * 2)  # Nothing was typed.

    async def test_a_message_of_the_page_waits_for_its_answer(self):
        note = await self.act({"action": "click", "label": "Delete"}, {"action": "click", "label": "Send"})
        self.assertIn("1. click \"Delete\": the browser shows a message", note)
        self.assertIn("NOT DONE. First answer the browser's message", note)
        await self.act({"action": "click", "label": "Cancel"})
        await self.act({"action": "click", "label": "Delete"}, {"action": "key", "key": "Enter"})
        self.assertEqual(self.browser.log, [("confirm", False), ("confirm", True)])

    async def test_a_message_with_an_input_line(self):
        self.assertIn("asks for a text", await self.act({"action": "click", "label": "Reject"}))
        note = await self.act({"action": "fill", "value": "Too many days"}, {"action": "key", "key": "Enter"})
        self.assertIn("entered in the message", note)
        await self.act(
            {"action": "click", "label": "Reject"}, {"action": "fill", "label": "Reject?", "value": "Late"},
            {"action": "click", "label": "OK"},
        )
        self.assertEqual(self.browser.log, [("prompt", True, "Too many days"), ("prompt", True, "Late")])
        self.assertIn("Nothing was entered", await self.act({"action": "fill", "value": "x"}))

    async def test_the_heading_of_a_group_is_not_chosen(self):
        await self.act({"action": "choose", "label": "Kind"})
        self.assertIn("Option 2 cannot be chosen", await self.act({"action": "choose", "label": "Kind", "option": 2}))
        self.assertIsNone(self.browser.unfolded)
        await self.act({"action": "choose", "label": "Kind", "option": 3})
        self.assertEqual(self.browser.log, [("choose", "Holiday")])

    async def test_dragging_and_the_right_button(self):
        note = await self.act({"action": "drag", "label": "Step one", "to": "Step three"})
        self.assertIn('drag "Step one" to Step three: the page changed in one place', note)
        await self.act({"action": "right_click", "label": "Step two"})
        self.assertEqual(self.browser.log, [("drag", "Step one", "Step three"), ("right click", "Step two")])
        self.assertIn('drag "Step one" to Step three', self.desktop.done())
        self.assertIn("needs to", await self.act({"action": "drag", "label": "Step one"}))

    async def test_a_cell_is_reached_by_its_row_and_column(self):
        self.browser.pages["start"].items = [
            Item("text", 60, 40, "Name"), Item("text", 300, 40, "Monday"), Item("text", 500, 40, "Tuesday"),
            Item("text", 60, 80, "An"), Item("text", 300, 80, "8"), Item("text", 60, 120, "Binh"), Item("field", 300, 200),
        ]
        await self.desktop.run("look", {"all": True}, AsyncMock(), 60)
        tuesday, binh = (max(n for n, (_, t) in self.desktop.numbers.items() if t.contains(x, y)) for x, y in ((520, 48), (70, 128)))
        note = await self.act({"action": "double_click", "mark": binh, "column": tuesday})
        self.assertIn(f"click twice {binh} in the column of {tuesday}", note)
        [_, x, y] = next(entry for entry in self.browser.log if entry[0] == "double click")
        self.assertTrue(500 < x < 560 and 115 < y < 140, (x, y))

    async def test_a_value_goes_to_the_input_with_the_cursor(self):
        field = Item("field", 300, 200)
        self.browser.pages["start"].items = [Item("text", 60, 40, "Hours of Binh"), field]
        await self.desktop.run("look", {}, AsyncMock(), 60)
        note = await self.act({"action": "click", "mark": max(self.desktop.numbers)}, {"action": "fill", "value": "7.5"})
        self.assertIn('2. fill = "7.5": filled.', note)
        self.assertEqual(field.text, "7.5")
        await self.act({"action": "look"})
        self.assertIn("Which field?", await self.act({"action": "fill", "value": "8"}))

    async def test_a_key_is_pressed_several_times(self):
        await self.act({"action": "key", "key": "Down", "amount": 3})
        self.assertEqual(self.browser.log, [("key", "Down")] * 3)
