"""The desktop session against a browser drawn in memory. No Docker, network or model."""

import json
import shlex
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

import cv2
import numpy as np
from fake_browser import VIEW, FakeBrowser, FakePage, Item
from harbor.environments.base import ExecResult
from potato.desktop import Desktop, Reply, _ranges, desktop_for


def site() -> FakeBrowser:
    """A list of 30 records on a long page, a record page with a form, and a policy document."""
    rows = [Item("link", 60, 200 + 40 * i, f"PC-{4400 + i}", "record") for i in range(30)]
    rows += [Item("text", 200, 200 + 40 * i, f"Row {i} of department {i % 3}") for i in range(30)]
    return FakeBrowser(
        {
            "start": FakePage(
                [
                    Item("text", 60, 20, "Vouchers"),
                    Item("text", 60, 80, "Search"),
                    Item("field", 160, 76),
                    Item("button", 420, 75, "Filter", "start"),
                    Item("link", 60, 130, "Rules for vouchers", "rules"),
                    *rows,
                    Item("text", 60, 1420, "Page: 1"),
                    Item("link", 150, 1420, "2", "second"),
                    Item("link", 180, 1420, "3", "third"),
                ],
                height=1500,
            ),
            "record": FakePage(
                [
                    Item("link", 60, 20, "All vouchers", "start"),
                    Item("text", 60, 60, "Voucher of the sales department, 16.500.000"),
                    Item("text", 60, 140, "Reason code"),
                    Item("field", 200, 136),
                    Item("button", 60, 200, "Reject", "saved"),
                    Item("button", 260, 200, "Approve", "saved"),
                ]
            ),
            "saved": FakePage([Item("text", 60, 60, "The voucher was saved"), Item("link", 60, 20, "All vouchers", "start")]),
            "second": FakePage([Item("text", 60, 60, "This is the second part of the list")]),
            "third": FakePage([Item("text", 60, 60, "This is the third part of the list")]),
            "rules": FakePage(
                [Item("text", 260, 100 + 30 * i, f"Rule {i}: compare the amount with limit {i}") for i in range(30)],
                height=1300,
                document=True,
            ),
        }
    )


class BrowserTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.browser = site()
        self.enterContext(patch("potato.desktop.run_program", self.browser.run_program))
        self.desktop = Desktop("http", report=True)
        self.env = AsyncMock()

    async def act(self, *steps):
        return await self.desktop.run("act", {"steps": list(steps)}, self.env, 60)

    def size(self, reply: Reply, index: int = 0) -> tuple[int, int]:
        image = cv2.imdecode(np.frombuffer(reply.pictures[index][1], np.uint8), 1)
        return image.shape[1], image.shape[0]

    async def test_look_returns_the_whole_page_with_numbers(self):
        reply = await self.desktop.run("look", {}, self.env, 60)
        self.assertIn("input fields: 1; buttons: 2", reply.note)
        self.assertEqual(len(reply.pictures), 1)
        self.assertGreater(self.size(reply)[1], 1450)

    async def test_text_below_the_visible_part_is_found_and_clicked(self):
        await self.desktop.run("look", {}, self.env, 60)
        reply = await self.act({"action": "click", "label": "PC-4425"})
        self.assertIn('click "PC-4425": a new page', reply.note)
        self.assertEqual(self.browser.log, [("open", "record")])

    async def test_first_call_needs_no_look(self):
        reply = await self.act({"action": "click", "label": "PC-4400"})
        self.assertIn("a new page", reply.note)

    async def test_a_page_number_is_found_among_many_equal_digits(self):
        await self.desktop.run("look", {}, self.env, 60)
        await self.act({"action": "click", "label": "2"})
        self.assertEqual(self.browser.log, [("open", "second")])

    async def test_part_of_several_texts_is_refused(self):
        await self.desktop.run("look", {}, self.env, 60)
        reply = await self.act({"action": "click", "label": "PC-44"})
        self.assertIn("only a part of", reply.note)
        self.assertEqual(self.browser.log, [])

    async def test_a_wrong_text_brings_numbers_for_all_links(self):
        await self.desktop.run("look", {}, self.env, 60)
        reply = await self.act({"action": "click", "label": "PC-4041"})
        self.assertIn('No text "PC-4041" on this page', reply.note)
        self.assertIn("links: ", reply.note)
        page = self.desktop.page
        number = next(n for n, t in page.targets.items() if t.kind == "link" and abs(t.y - 240) < 12 and t.x < 80)
        await self.act({"action": "click", "mark": number})
        self.assertEqual(self.browser.log, [("open", "record")])

    async def test_form_is_filled_by_label_and_sent_in_one_call(self):
        await self.act({"action": "click", "label": "PC-4401"})
        reply = await self.act(
            {"action": "fill", "label": "Reason code", "value": "VUOT_HAN_MUC"},
            {"action": "click", "label": "Reject"},
        )
        self.assertEqual(self.browser.log[1:], [("type", "VUOT_HAN_MUC"), ("open", "saved")])
        self.assertIn("1. fill", reply.note)
        self.assertIn("2. click", reply.note)

    async def test_document_is_returned_whole_and_closed(self):
        await self.desktop.run("look", {}, self.env, 60)
        reply = await self.act({"action": "click", "label": "Rules for vouchers"})
        self.assertTrue(reply.document)
        self.assertIn("Document that this step opened", reply.pictures[0][0])
        self.assertGreater(self.size(reply)[1], 900)
        self.assertEqual(self.browser.page, "start")

    async def test_back_makes_the_old_numbers_valid_again(self):
        first = await self.desktop.run("look", {}, self.env, 60)
        reply = await self.act({"action": "click", "label": "PC-4402"}, {"action": "back"})
        self.assertIn("already seen", reply.note)
        self.assertEqual(first.note, reply.note.splitlines()[-1])
        reply = await self.act({"action": "fill", "mark": 1, "value": "PC-4402"})
        self.assertEqual(self.browser.log[-1], ("type", "PC-4402"))

    def options(self, *more: Item) -> None:
        """Rows with a checkbox and no text beside it, and a form with round options."""
        self.browser.shows_arrow = True
        rows = [Item("check", 40, 104 + 40 * i, "", on=i == 1) for i in range(3)]
        rows += [Item("link", 100, 100 + 40 * i, f"DH-{310 + i}", "record") for i in range(3)]
        form = [
            Item("text", 40, 20, "Orders"), Item("option", 40, 304, "Paid"), Item("option", 140, 304, "Unpaid"),
            Item("check", 40, 344, "Checked twice"), Item("button", 40, 400, "Send", "saved"),
        ]
        self.browser.pages["start"] = FakePage([*rows, *form, *more], height=max(604, *(item.y + 200 for item in [*form, *more])))

    async def test_boxes_are_ticked_by_number_and_by_the_text_beside_them(self):
        self.options()
        reply = await self.desktop.run("look", {}, self.env, 60)
        self.assertIn("checkboxes and round options: 1-6 (ticked: 2); buttons: 7", reply.note)
        reply = await self.act(
            {"action": "click", "mark": 1}, {"action": "click", "mark": 2}, {"action": "click", "label": "Unpaid"},
            {"action": "click", "label": "Checked twice"},
        )
        self.assertIn("1. click 1: ticked now.", reply.note)
        self.assertIn("2. click 2: not ticked now.", reply.note)
        self.assertIn('3. click "Unpaid": ticked now.', reply.note)
        self.assertIn('4. click "Checked twice": ticked now.', reply.note)
        self.assertIn("(ticked: 1, 5-6)", reply.note)
        self.assertEqual([entry[0] for entry in self.browser.log], ["check", "check", "option", "check"])
        reply = await self.act({"action": "click", "label": "Paid"})
        self.assertIn("(ticked: 1, 4, 6)", reply.note)
        reply = await self.act({"action": "click", "label": "Send"})
        self.assertIn('click 1 (ticked now), click 2 (not ticked now), click "Unpaid" (ticked now)', self.desktop.done())

    async def test_numbers_of_a_long_list_are_short(self):
        self.assertEqual(_ranges([*range(2, 121, 2)]), "2, 4 ... 120")
        self.assertEqual(_ranges([1, 2, 3, 7, 9, 14]), "1-3, 7, 9, 14")

    async def test_a_box_that_does_not_change_is_reported(self):
        self.options()
        self.browser.pages["start"].items[0].disabled = True
        await self.desktop.run("look", {}, self.env, 60)
        reply = await self.act({"action": "click", "mark": 1})
        self.assertIn("did not change. This one is not ticked, it may be disabled", reply.note)
        reply = await self.act({"action": "fill", "mark": 1, "value": "x"})
        self.assertIn("is a checkbox", reply)
        self.assertEqual(self.browser.log, [])

    async def test_boxes_below_the_visible_part_do_not_disturb_the_search(self):
        self.options(Item("check", 40, 900, "Last one"), Item("link", 100, 980, "Terms of delivery", "record"))
        await self.desktop.run("look", {}, self.env, 60)
        reply = await self.act({"action": "click", "label": "Send"})
        self.assertIn("a new page", reply.note)

    async def test_the_same_text_at_two_options_is_not_guessed(self):
        self.options(Item("option", 340, 304, "Paid"), Item("check", 340, 344, "Send"))
        await self.desktop.run("look", {}, self.env, 60)
        reply = await self.act({"action": "click", "label": "Paid"})
        self.assertIn("2 options have this text", reply)
        reply = await self.act({"action": "click", "label": "Send"})
        self.assertIn("and also an option", reply)
        self.assertEqual(self.browser.log, [])

    async def test_a_record_is_not_ticked_when_it_is_read(self):
        self.options()
        await self.desktop.run("look", {}, self.env, 60)
        reply = await self.desktop.run("read_records", {"records": ["DH-310", "Checked twice", "1"]}, self.env, 60)
        self.assertEqual(self.browser.log, [("open", "record")])
        self.assertEqual(reply.note.count("This is a checkbox or an option, not a record"), 2)

    async def test_a_sign_without_a_number_is_reached_with_the_numbers_of_everything(self):
        self.browser.pages["start"] = FakePage(
            [Item("text", 60, 60, "Voucher PC-1"), Item("text", 400, 60, "X", "record"), Item("field", 60, 120)]
        )
        await self.desktop.run("look", {}, self.env, 60)
        reply = await self.desktop.run("look", {"all": True}, self.env, 60)
        self.assertIn("input fields: 1. Click links by their text. Other texts and signs, only until they change: 2-3.", reply.note)
        self.assertEqual([title for title, _ in reply.pictures], ["The part in view, everything numbered"])
        reply = await self.act({"action": "double_click", "mark": 2}, {"action": "click", "mark": 3})
        self.assertIn("1. click twice 2: the screen did not change.", reply.note)
        self.assertEqual(self.browser.log[0][0], "double click")
        self.assertEqual(self.browser.log[-1], ("open", "record"))
        reply = await self.act({"action": "click", "mark": 3})
        self.assertIn("is on an older picture", reply)

    async def test_only_the_part_in_view_is_numbered_completely(self):
        reply = await self.desktop.run("look", {"all": "true"}, self.env, 60)
        self.assertIn("Other texts and signs", reply.note)
        self.assertGreater(self.size(reply)[1], 1450)
        self.assertLess(self.size(reply, 1)[1], 700)
        before = set(self.desktop.others)
        await self.desktop.run("look", {"all": True}, self.env, 60)
        self.assertEqual(self.desktop.others, before)  # What has not changed keeps its number.

    async def test_a_form_that_comes_back_with_another_choice_is_shown_again(self):
        self.options()
        await self.desktop.run("look", {}, self.env, 60)
        await self.act({"action": "click", "label": "DH-310"})
        self.browser.pages["start"].items[7].on = True
        reply = await self.act({"action": "back"})
        self.assertIn("(ticked: 2, 4)", reply.note)
        self.assertIn("checkboxes and round options: 1-6", reply.note)

    def lists(self) -> None:
        """Two search forms above a list. Each search shows other rows."""
        def rows(*names):
            form = [
                Item("text", 60, 20, "Invoices"), Item("text", 60, 80, "Search"), Item("field", 200, 76),
                Item("button", 440, 75, "Filter", "all"), Item("text", 60, 120, "Customer"),
                Item("field", 200, 116), Item("button", 440, 115, "Filter", "found"),
            ]
            for i, (name, amount) in enumerate(names):
                form += [Item("link", 60, 200 + 40 * i, name, "customer"), Item("text", 300, 200 + 40 * i, amount)]
            return FakePage(form, height=max(604, 240 + 40 * len(names)))

        every = [(f"Agent {n} (KH-{n})", f"Invoice of {n * 1000} for {n}") for n in (41, 41, 52, *range(60, 80))]
        self.browser.pages |= {
            "start": rows(*every), "all": rows(*every[1:]), "found": rows(every[2]),
            "customer": FakePage([
                Item("text", 60, 20, "Customer with a limit of 250.000.000"),
                Item("link", 60, 80, "Invoices of this customer", "invoices"),
                Item("link", 320, 80, "Payments of this customer", "payments"),
                Item("button", 60, 140, "Lock customer", "saved"),
            ]),
            "invoices": FakePage([Item("text", 60, 60, "Invoice HD-1 of 16.500.000 is open")]),
            "payments": FakePage([Item("text", 60, 60, "Payment PT-1 of 1.500.000 was received")]),
        }

    async def test_a_search_form_keeps_its_numbers_for_the_next_search(self):
        self.lists()
        await self.desktop.run("look", {}, self.env, 60)
        page = self.desktop.page
        field, button = (next(n for n, t in page.targets.items() if t.kind == k and t.y > 100) for k in ("field", "button"))
        reply = await self.act(
            {"action": "fill", "mark": field, "value": "KH-52"}, {"action": "click", "mark": button},
            {"action": "fill", "mark": field, "value": "KH-63"}, {"action": "click", "mark": button},
        )
        self.assertNotIn("NOT DONE", reply.note)
        self.assertEqual(
            self.browser.log, [("type", "KH-52"), ("open", "found"), ("type", "KH-63"), ("open", "found")]
        )
        self.assertIsNot(self.desktop.page, page)

    async def test_the_button_beside_the_filled_field_is_meant(self):
        self.lists()
        await self.desktop.run("look", {}, self.env, 60)
        reply = await self.act({"action": "click", "label": "Filter"})
        self.assertIn("2 buttons have this text", reply if isinstance(reply, str) else reply.note)
        self.assertEqual(self.browser.log, [])
        await self.act({"action": "fill", "label": "Customer", "value": "KH-52"}, {"action": "click", "label": "Filter"})
        self.assertEqual(self.browser.log, [("type", "KH-52"), ("open", "found")])

    async def test_links_inside_a_record_are_opened_with_it(self):
        self.lists()
        await self.desktop.run("look", {}, self.env, 60)
        links = ["Invoices of this customer", "Payments of this customer", "Lock customer", "Contracts"]
        reply = await self.desktop.run("read_records", {"records": ["KH-41", "KH-52"], "links": links}, self.env, 90)
        opened = [name for what, name in self.browser.log if what == "open"]
        self.assertEqual(opened, ["customer", "invoices", "payments"] * 2)
        self.assertEqual(self.browser.page, "start")
        self.assertIn('"Contracts": NOT opened. There is no such link', reply.note)
        self.assertIn('"Lock customer": NOT opened. This is a button', reply.note)
        titles = [title for title, _ in reply.pictures]
        self.assertIn("Record KH-41, Payments of this customer: Current page", titles)

    async def test_links_that_look_like_buttons_are_opened_and_the_menu_is_not(self):
        menu = [Item("link", 500, 20, "Invoices", "all"), Item("link", 640, 20, "Payments", "all")]
        inside = [
            Item("button", 700, 90, "Invoices", "invoices", address=True),
            Item("button", 820, 90, "Payments", "payments", address=True),
            Item("button", 960, 90, "Lock", "locked"),
        ]
        self.browser.pages |= {
            "start": FakePage([*menu, Item("link", 60, 100, "KH-41", "customer")]),
            "customer": FakePage([*menu, Item("text", 60, 60, "Customer page"), *inside]),
            "invoices": FakePage([*menu, Item("text", 60, 60, "Invoices of this customer: 2")]),
            "payments": FakePage([*menu, Item("text", 60, 60, "Payments of this customer: 3")]),
        }
        await self.desktop.run("look", {}, self.env, 60)
        reply = await self.desktop.run(
            "read_records", {"records": ["KH-41"], "links": ["Invoices", "Payments", "Lock"]}, self.env, 90
        )
        opened = [name for what, name in self.browser.log if what == "open"]
        self.assertEqual(opened, ["customer", "invoices", "payments"])
        self.assertIn('"Lock": NOT opened. This is a button', reply.note)
        self.assertEqual(self.browser.page, "start")

    def mails(self):
        """A mailbox. The form of a mail asks before it is left with input that was not sent."""
        def mail(number):
            return FakePage([
                Item("text", 60, 40, f"Mail M-{number} from customer {number}"), Item("link", 60, 80, "Mailbox", "start"),
                Item("text", 60, 183, "Answer"), Item("field", 200, 180, w=400),
                Item("button", 60, 240, "Send", f"sent{number}"), Item("text", 60, 320, "Text of the mail " * 4),
            ], guarded=True)

        self.browser.pages |= {
            "start": FakePage([
                Item("text", 60, 30, "Mailbox"), *(Item("text", 200, 100 + 40 * i, "customer of ours") for i in range(6)),
                *(Item("link", 60, 100 + 40 * i, f"M-{n}", f"mail{n}") for i, n in enumerate((61, 62, 73, 84, 95, 96))),
            ]),
            "mail61": mail(61), "mail62": mail(62), "sent61": FakePage([Item("text", 60, 200, "The answer was sent.")]),
        }

    async def test_a_form_that_was_sent_is_left_without_a_question(self):
        self.mails()
        steps = [
            {"action": "click", "label": "M-61"}, {"action": "fill", "label": "Answer", "value": "yes"},
            {"action": "click", "label": "Send"}, {"action": "click", "label": "M-62"},
        ]
        reply = await self.desktop.run("act", {"steps": steps}, self.env, 90)
        self.assertEqual(self.browser.asked, 1)
        self.assertEqual(self.browser.page, "mail62")
        self.assertIn('4. click "M-62": went back to the list first, then a new page.', reply.note)

    async def test_input_that_was_not_sent_is_not_lost(self):
        self.mails()
        steps = [{"action": "click", "label": "M-61"}, {"action": "fill", "label": "Answer", "value": "yes"}]
        await self.desktop.run("act", {"steps": steps}, self.env, 90)
        reply = await self.desktop.run("act", {"steps": [{"action": "click", "label": "M-62"}]}, self.env, 90)
        self.assertIn("is not saved", reply)
        self.assertEqual(self.browser.page, "mail61")
        self.assertIsNone(self.browser.question)
        for key, page in (("Escape", "mail61"), ("Enter", "start")):  # Enter works although Cancel has the focus.
            reply = await self.desktop.run("act", {"steps": [{"action": "back"}]}, self.env, 90)
            self.assertIn("the browser shows a message", reply.note)
            looked = await self.desktop.run("look", {}, self.env, 60)
            self.assertIn("The browser shows a message", looked.note)
            await self.desktop.run("act", {"steps": [{"action": "key", "key": key}]}, self.env, 90)
            self.assertEqual(self.browser.page, page)
        self.assertEqual(self.browser.asked, 3)

    async def test_letters_drawn_in_another_way_are_not_a_new_page(self):
        await self.desktop.run("look", {}, self.env, 60)
        page = self.desktop.page
        self.browser.colors_when_typing = True
        reply = await self.act({"action": "fill", "mark": 1, "value": "PC-4402"})
        self.assertTrue(self.browser.colored)
        self.assertIn("filled", reply.note)
        self.assertIs(self.desktop.page, page)
        reply = await self.act({"action": "click", "label": "PC-4425"}, {"action": "back"})
        self.assertIn("already seen", reply.note)

    async def test_yellow_cells_do_not_hide_that_letters_are_drawn_in_another_way(self):
        self.browser.pages["start"].items += [Item("area", 900, 190 + 40 * i, w=300) for i in range(12)]
        await self.desktop.run("look", {}, self.env, 60)
        page, number = self.desktop.page, self.desktop.last_number
        self.browser.colors_when_typing = True
        reply = await self.act({"action": "fill", "mark": 1, "value": "PC-4402"})
        self.assertIn("filled", reply.note)
        self.assertIs(self.desktop.page, page)
        self.assertEqual(self.desktop.last_number, number)

    async def test_a_record_keeps_its_numbers_when_it_is_opened_again_after_typing(self):
        await self.act({"action": "click", "label": "PC-4401"})
        field = next(n for n, t in self.desktop.page.targets.items() if t.kind == "field")
        buttons = [n for n, t in self.desktop.page.targets.items() if t.kind == "button"]
        await self.act({"action": "fill", "mark": field, "value": "THIEU_HOA_DON"}, {"action": "back"})
        self.browser.pages["record"].items[3].text = ""  # The browser does not fill it in again.
        reply = await self.act(
            {"action": "click", "label": "PC-4401"}, {"action": "fill", "mark": field, "value": "SAI_SO_TIEN"},
            {"action": "click", "mark": buttons[0]},
        )
        self.assertIn('1. click "PC-4401": a new page.', reply.note)  # It has other input, so it is shown.
        self.assertNotIn("NOT DONE", reply.note)
        self.assertEqual(self.browser.log[-2:], [("type", "SAI_SO_TIEN"), ("open", "saved")])

    async def test_a_form_at_another_address_gets_other_numbers(self):
        await self.act({"action": "click", "label": "PC-4401"})
        field = next(n for n, t in self.desktop.page.targets.items() if t.kind == "field")
        await self.act({"action": "fill", "mark": field, "value": "THIEU_HOA_DON"}, {"action": "back"})
        self.browser.pages["record"].items[3].text = ""
        self.desktop.known[-2 if self.desktop.known[-1] is self.desktop.page else -1].address[:] = 0
        reply = await self.act({"action": "click", "label": "PC-4401"}, {"action": "fill", "mark": field, "value": "A"})
        self.assertIn("older picture", reply.note)

    async def test_a_link_with_the_color_of_visited_ones_is_not_a_new_page(self):
        self.browser.shows_visited = True
        self.browser.pages["record"].items += [
            Item("link", 60, 300, "Phuc Loc (KH-4139)", "dealer"), Item("text", 500, 300, "Debt 12.000.000"),
        ]
        self.browser.pages["dealer"] = FakePage([
            Item("link", 60, 20, "All vouchers", "start"),
            *[Item("text", 60, 100 + 24 * n, f"Invoice {n} of this dealer") for n in range(20)],
        ])
        await self.act({"action": "click", "label": "PC-4401"})
        page = self.desktop.page
        await self.act({"action": "click", "label": "Phuc Loc (KH-4139)"}, {"action": "click", "label": "All vouchers"})
        self.desktop._forget()  # Now the record has to be read again.
        reply = await self.act({"action": "click", "label": "PC-4401"})
        self.assertTrue(self.browser.pages["record"].items[-2].visited)
        self.assertIn("already seen", reply.note)
        self.assertIs(self.desktop.page, page)
        self.browser.pages["record"].items[-2].text = "Phuc Loc (KH-4133)"
        self.desktop._forget()
        reply = await self.act({"action": "back"}, {"action": "click", "label": "PC-4401"})
        self.assertIsNot(self.desktop.page, page)

    async def test_filling_in_a_button_does_not_press_it(self):
        await self.desktop.run("look", {}, self.env, 60)
        button = next(n for n, t in self.desktop.page.targets.items() if t.kind == "button")
        reply = await self.act({"action": "fill", "mark": button, "value": "PC-4402"})
        self.assertIn("is a button, not an input", reply if isinstance(reply, str) else reply.note)
        self.assertEqual(self.browser.log, [])

    def test_capital_letters_with_accents_are_sent_with_shift(self):
        ops = Desktop("x11")._type_ops("NHÀ Ở ÂU")
        self.assertEqual([op[1][-1] for op in ops], ["NH", "shift+Agrave", " Ở ", "shift+Acircumflex", "U"])
        self.assertEqual([op[1][0] for op in ops], ["type", "key", "type", "key", "type"])
        self.assertEqual(len(self.desktop._type_ops("NHÀ Ở ÂU")), 1)

    async def test_a_sent_form_is_not_sent_again_after_back(self):
        await self.act({"action": "click", "label": "PC-4401"})
        await self.act({"action": "click", "label": "Approve"})
        reply = await self.act({"action": "back"}, {"action": "click", "label": "Approve"})
        self.assertIn("already pressed", reply.note)
        self.assertEqual([name for _, name in self.browser.log].count("saved"), 1)

    async def test_number_of_another_page_is_refused(self):
        await self.desktop.run("look", {}, self.env, 60)
        await self.act({"action": "click", "label": "PC-4401"})
        reply = await self.act({"action": "click", "mark": 2})
        self.assertIn("older picture", reply)
        reply = await self.act({"action": "click", "mark": 99})
        self.assertIn("not on the latest pictures", reply)

    async def test_steps_stop_at_the_first_problem(self):
        reply = await self.act(
            {"action": "click", "label": "PC-4401"},
            {"action": "click", "label": "Missing"},
            {"action": "click", "label": "Approve"},
        )
        self.assertIn("2. click \"Missing\": NOT DONE", reply.note)
        self.assertIn("Steps 3-3 were not done", reply.note)
        self.assertEqual(self.browser.page, "record")

    async def test_lost_connection_is_reported_and_nothing_is_repeated(self):
        await self.act({"action": "click", "label": "PC-4401"})
        programs, self.browser.fail_after = self.browser.programs, 3
        reply = await self.act({"action": "click", "label": "Approve"})
        self.assertIn("may or may not have been applied", reply)
        self.assertLessEqual(self.browser.programs - programs, 2)

    async def test_step_name_works_like_a_tool(self):
        await self.desktop.run("look", {}, self.env, 60)
        self.assertTrue(self.desktop.accepts("click"))
        reply = await self.desktop.run("click", {"label": "PC-4400"}, self.env, 60)
        self.assertIn("a new page", reply.note)

    async def test_a_single_step_needs_no_list(self):
        reply = await self.desktop.run("act", {"action": "click", "label": "PC-4400", "plan": "p"}, self.env, 60)
        self.assertIn("a new page", reply.note)
        self.assertEqual(
            self.desktop.tidy("act", {"action": "fill", "mark": 3, "value": "x", "plan": "p"}),
            ("act", {"steps": [{"action": "fill", "mark": 3, "value": "x"}], "plan": "p"}),
        )
        self.assertEqual(self.desktop.tidy("click", {"mark": 3}), ("act", {"steps": [{"action": "click", "mark": 3}]}))
        same = {"steps": [{"action": "back"}], "plan": "p"}
        self.assertEqual(self.desktop.tidy("act", same), ("act", same))

    async def test_a_step_without_an_action_is_understood_by_its_fields(self):
        await self.act({"label": "PC-4401"}, {"label": "Reason code", "value": "VUOT_HAN_MUC"}, {"label": "Reject"})
        self.assertEqual(self.browser.log, [("open", "record"), ("type", "VUOT_HAN_MUC"), ("open", "saved")])

    async def test_a_single_filled_field_brings_a_reminder(self):
        await self.act({"action": "click", "label": "PC-4401"})
        fill = {"action": "fill", "label": "Reason code", "value": "A"}
        self.assertIn("send all other fields and the button together", (await self.act(fill)).note)
        self.assertNotIn("send all other", (await self.act(fill, {"action": "click", "label": "Reject"})).note)

    async def test_invalid_steps_do_nothing(self):
        await self.desktop.run("look", {}, self.env, 60)
        programs = self.browser.programs
        for steps, problem in (
            ([], "1-20 steps"),
            ([{"action": "open"}], "needs an action"),
            ([{"action": "click"}], "needs mark or label"),
            ([{"action": "fill", "mark": 1}], "needs value"),
            ([{"action": "key", "key": "F5"}], "needs key"),
            ([{"action": "scroll"}], "needs direction"),
            ([{"action": "fill", "mark": 1, "value": "a\x07"}], "special characters"),
        ):
            with self.subTest(steps=steps):
                self.assertIn(problem, await self.desktop.run("act", {"steps": steps}, self.env, 60))
        self.assertEqual(self.browser.programs, programs)

    async def test_numbers_of_a_list_stay_valid_after_a_change(self):
        await self.desktop.run("look", {}, self.env, 60)
        await self.act({"action": "click", "label": "PC-4401"}, {"action": "click", "label": "Approve"})
        reply = await self.act(
            {"action": "click", "label": "All vouchers"}, {"action": "fill", "mark": 1, "value": "PC-4402"}
        )
        self.assertIn("Its numbers are valid again", reply.note)
        self.assertEqual(self.browser.log[-1], ("type", "PC-4402"))

    async def test_numbers_move_with_the_form_when_a_row_comes_above_it(self):
        def mailbox(sent: int) -> FakePage:
            top = 170 + 24 * sent
            return FakePage(
                [
                    Item("text", 60, 20, "Inbox of the sales department"),
                    *[Item("link", 60, 50 + 24 * i, f"M-{101 + i}", "mail") for i in range(3)],
                    Item("text", 60, 140, "Mails sent so far"),
                    *[Item("text", 60, 165 + 24 * i, f"{i + 1}  reply to M-{101 + i}  customer{i}") for i in range(sent)],
                    Item("text", 60, top, "Write a new mail here"),
                    Item("text", 60, top + 36, "To"),
                    Item("field", 100, top + 30),
                    Item("text", 360, top + 36, "Answer to"),
                    Item("field", 460, top + 30),
                    Item("button", 720, top + 29, "Send", f"mail{sent + 1}"),
                ]
            )

        self.browser.pages.update({f"mail{sent}": mailbox(sent) for sent in range(4)}, mail=FakePage([Item("text", 60, 60, "Mail")]))
        self.browser.page = "mail0"
        look = await self.desktop.run("look", {}, self.env, 60)
        self.assertIn("input fields: 2-3; buttons: 1.", look.note)
        reply = [
            {"action": "fill", "mark": 2, "value": "an@a.vn"},
            {"action": "fill", "mark": 3, "value": "M-101"},
            {"action": "click", "mark": 1},
        ]
        after = await self.act(*reply, *reply, *reply)
        self.assertIn("9. click 1: the page changed in one place.", after.note)
        self.assertIn("input fields: 2-3; buttons: 1.", after.note)  # No second set of numbers.
        self.assertEqual(self.browser.page, "mail3")
        self.assertEqual(sum(event == ("type", "an@a.vn") for event in self.browser.log), 3)
        self.assertEqual(sum(event == ("type", "M-101") for event in self.browser.log), 3)

    async def test_a_menu_that_stays_in_place_is_not_a_new_page(self):
        """The page beside it scrolls by a few rows only, so all of its texts stand at other rows of the picture."""
        names = "Overview", "Customers", "Credit limits", "Orders", "Reports", "Settings"
        self.browser.pages["start"] = FakePage(
            [
                *[Item("link", 30, 40 + 44 * i, name, "third") for i, name in enumerate(names)],
                Item("text", 300, 30, "Credit limit of the customer KH-17"),
                *[Item("text", 300, 80 + 40 * i, f"Line {i} of the file, amount {13 + 7 * i}") for i in range(9)],
                Item("text", 300, 480, "New limit"), Item("field", 420, 476),
                Item("text", 300, 530, "Reason"), Item("field", 420, 526),
                Item("button", 420, 580, "Save", "saved"),
            ],
            height=VIEW + 13, side=240,
        )
        await self.desktop.run("look", {}, self.env, 60)
        self.browser.offset = 13
        reply = await self.act(
            {"action": "fill", "label": "New limit", "value": "5000"},
            {"action": "fill", "label": "Reason", "value": "Paid on time"},
            {"action": "click", "label": "Save"},
        )
        self.assertNotIn("a new page", reply.note.split("3. click")[0])
        self.assertEqual(self.browser.log, [("type", "5000"), ("type", "Paid on time"), ("open", "saved")])

    async def test_a_button_that_only_gets_a_longer_text_keeps_its_number(self):
        def form(text: str) -> FakePage:
            return FakePage([
                Item("text", 60, 20, "Edit the rows, then save them"), Item("button", 60, 60, text, "same"),
                Item("text", 60, 140, "Reason"), Item("field", 200, 136),
            ])

        self.browser.pages.update(form=form("Save"), same=form("Save (4)"), other=form("Undo"))
        for after, kept in (("same", True), ("other", False)):
            with self.subTest(after=after):
                self.browser.page = "form"
                self.browser.pages["form"].items[1].to = after
                await self.desktop.run("look", {}, self.env, 60)
                number = next(n for n, t in self.desktop.page.targets.items() if t.kind == "button")
                reply = await self.act({"action": "click", "mark": number})
                self.assertIn("the page changed in one place", reply.note)
                buttons = [n for n, t in self.desktop.page.targets.items() if t.kind == "button"]
                self.assertEqual(len(buttons), 1)
                self.assertEqual(buttons == [number], kept)

    async def test_a_number_never_goes_over_to_another_record(self):
        def inbox(ids) -> FakePage:
            items = [Item("text", 60, 20, "Requests that wait for a decision")]
            for row, number in enumerate(ids):
                items.append(Item("text", 60, 66 + 30 * row, f"PC-{number}  department {number % 7}  {number * 317}.000"))
                items.append(Item("button", 500, 60 + 30 * row, "OK", f"without{number}"))
            return FakePage(items)

        ids = [11, 12, 13, 14]
        self.browser.pages["list"] = inbox(ids)
        self.browser.pages.update({f"without{n}": inbox([i for i in ids if i != n]) for n in ids})
        self.browser.page = "list"
        await self.desktop.run("look", {}, self.env, 60)
        self.assertEqual(sorted(self.desktop.page.targets), [1, 2, 3, 4])
        after = await self.act({"action": "click", "mark": 2})
        numbers = {n: t.y for n, t in self.desktop.page.targets.items()}
        self.assertNotIn(2, numbers, after.note)
        self.assertEqual((numbers[1], numbers[3], numbers[4]), (60, 90, 120))

    async def test_every_pressed_button_is_logged_with_its_record(self):
        await self.act(
            {"action": "click", "label": "PC-4401"},
            {"action": "fill", "label": "Reason code", "value": "VUOT_HAN_MUC"},
            {"action": "click", "label": "Reject"},
            {"action": "click", "label": "All vouchers"},
            {"action": "click", "label": "PC-4402"},
            {"action": "click", "label": "Approve"},
        )
        self.assertEqual(
            self.desktop.done().splitlines(),
            [
                '1) PC-4401: fill "Reason code" = "VUOT_HAN_MUC", click "Reject"',
                '2) PC-4402: click "Approve"',
            ],
        )

    async def test_a_button_on_an_almost_empty_page_is_recognized_by_its_text(self):
        self.browser.pages["record"] = FakePage([Item("text", 60, 20, "Sure?"), Item("button", 60, 80, "Approve", "saved")])
        await self.act({"action": "click", "label": "PC-4401"})
        await self.act({"action": "click", "label": "Approve"})
        self.assertEqual(self.desktop.done(), '1) PC-4401: click "Approve"')

    async def test_the_same_error_again_adds_a_hint(self):
        first = await self.act({"action": "click", "mark": 99})
        second = await self.act({"action": "click", "mark": 99})
        self.assertNotIn("same error again", first)
        self.assertIn("same error again", second)

    async def test_multi_tab_switching_and_back_keeps_initial_tabs(self):
        self.browser.pages["calendar"] = FakePage([
            Item("text", 60, 20, "Calibration schedule"),
            Item("button", 60, 120, "Book slot", "saved"),
        ])
        self.browser.tabs = ["start", "calendar"]
        self.browser.active_tab = 0
        look = await self.desktop.run("look", {}, self.env, 60)
        self.assertEqual((self.desktop.tabs, self.desktop.base_tabs, self.desktop.active_tab), (2, 2, 1))
        self.assertIn("Browser tabs: 2 open (tab 1 active", look.note)
        self.assertTrue(any("Browser tabs" in label for label, _ in look.pictures))
        # Going back on Tab 1 must use Alt+Left, never closing Tab 1 with Ctrl+W.
        await self.act({"action": "click", "label": "PC-4401"}, {"action": "back"})
        self.assertEqual(len(self.browser.tabs), 2)
        self.assertEqual(self.browser.page, "start")
        # NotFound on Tab 1 hints about other open tabs and attaches tab strip.
        missing = await self.act({"action": "click", "label": "Book slot"})
        self.assertIn("Browser has 2 open tabs", missing.note)
        self.assertTrue(any("Browser tabs" in label for label, _ in missing.pictures))
        # Switch to Tab 2 via action="tab" and back via Ctrl+1 / Ctrl+Tab.
        tab2 = await self.act({"action": "tab", "tab": 2})
        self.assertEqual((self.browser.page, self.desktop.active_tab), ("calendar", 2))
        self.assertIn("tab 2 active", tab2.note)
        tab1 = await self.act({"action": "key", "key": "Ctrl+1"})
        self.assertEqual((self.browser.page, self.desktop.active_tab), ("start", 1))
        self.assertIn("already seen", tab1.note)
        await self.act({"action": "tab"})  # Omit tab -> next tab (Ctrl+Tab).
        self.assertEqual((self.browser.page, self.desktop.active_tab), ("calendar", 2))
        # Reject invalid tab indices cleanly.
        self.assertIn("between 1 and 8", await self.act({"action": "tab", "tab": 9}))

    async def test_delayed_pdf_viewer_in_new_tab_is_detected_and_closed(self):
        self.browser.document_blank_shots = 2
        await self.desktop.run("look", {}, self.env, 60)
        reply = await self.act({"action": "click", "label": "Rules for vouchers"})
        self.assertTrue(reply.document)
        self.assertIn("opened a document, now closed", reply.note)
        self.assertEqual(self.browser.page, "start")
        self.assertEqual(self.desktop.tabs, 1)

    async def test_key_aliases_and_extended_scroll_amount_are_accepted(self):
        await self.desktop.run("look", {}, self.env, 60)
        reply = await self.act(
            {"action": "key", "key": "Next"},
            {"action": "key", "key": "Prior"},
            {"action": "key", "key": "return"},
            {"action": "scroll", "direction": "down", "amount": 14},
        )
        self.assertNotIn("NOT DONE", reply.note)
        self.assertIn("1. key PageDown", reply.note)
        self.assertIn("2. key PageUp", reply.note)
        self.assertIn("3. key Enter", reply.note)
        self.assertEqual(self.browser.offset, self.browser.lowest)

    async def test_single_digit_pagination_link_not_confused_with_record_ids(self):
        rows = [Item("link", 40, 120 + 32 * i, f"NCC-15{i + 1}", "record") for i in range(6)]
        self.browser.pages["page2"] = FakePage([
            Item("text", 40, 20, "Suppliers"),
            *rows,
            Item("text", 40, 360, "Page"),
            Item("link", 90, 360, "1", "start"),
            Item("button", 120, 355, "2", "page2"),
        ])
        self.browser.page = "page2"
        await self.desktop.run("look", {}, self.env, 60)
        reply = await self.act({"action": "click", "label": "1"})
        self.assertEqual(self.browser.log[-1], ("open", "start"))
        self.assertIn('1. click "1": a new page', reply.note)


class RecordsTest(IsolatedAsyncioTestCase):
    """Reading several records in one call, drop-down lists and a header that stays in place."""

    async def asyncSetUp(self):
        self.status = [
            Item("select", 200, 136, "Waiting", options=("Waiting", "Approved", "Rejected")),
            Item("select", 200, 136, "Approved", options=("Approved", "Rejected")),
        ]
        records = {
            f"r{i}": FakePage(
                [
                    Item("link", 60, 20, "All vouchers", "start"),
                    Item("text", 60, 60, f"Voucher {i} of the {name} department"),
                    Item("text", 60, 140, "Status"),
                    status,
                    *[Item("text", 60, 240 + 40 * n, f"Entry {n} of {name}") for n in range(30)],
                ],
                height=1500, header=50,
            )
            for i, (name, status) in enumerate(zip(("sales", "finance"), self.status))
        }
        start = FakePage(
            [
                Item("button", 420, 20, "Filter", "start"),
                *[Item("link", 60, 100 + 40 * i, f"PC-{i}00", f"r{i}") for i in range(2)],
            ]
        )
        self.browser = FakeBrowser({"start": start, **records})
        self.enterContext(patch("potato.desktop.run_program", self.browser.run_program))
        self.desktop = Desktop("http")
        self.env = AsyncMock()

    async def act(self, *steps):
        return await self.desktop.run("act", {"steps": list(steps)}, self.env, 60)

    async def test_all_records_come_back_in_one_call(self):
        await self.desktop.run("look", {}, self.env, 60)
        reply = await self.desktop.run("read_records", {"records": ["PC-000", "PC-100"]}, self.env, 60)
        titles = [title for title, _ in reply.pictures]
        self.assertTrue(any(title.startswith("Record PC-000") for title in titles))
        self.assertTrue(any(title.startswith("Record PC-100") for title in titles))
        self.assertEqual(self.browser.page, "start")
        self.assertEqual(self.browser.log, [("open", "r0"), ("open", "r1")])

    async def test_a_wrong_record_does_not_stop_the_others(self):
        await self.desktop.run("look", {}, self.env, 60)
        reply = await self.desktop.run("read_records", {"records": ["PC-999", "PC-100"]}, self.env, 60)
        self.assertIn('1. click "PC-999": NOT DONE', reply.note)
        self.assertEqual(self.browser.log, [("open", "r1")])

    async def test_reading_never_presses_a_button(self):
        await self.desktop.run("look", {}, self.env, 60)
        reply = await self.desktop.run("read_records", {"records": ["Filter"]}, self.env, 60)
        self.assertIn("This is a button", getattr(reply, "note", reply))
        self.assertEqual(self.browser.log, [])

    async def test_a_record_is_opened_from_the_list_behind_the_open_record(self):
        await self.act({"action": "click", "label": "PC-000"})
        reply = await self.act({"action": "click", "label": "PC-100"})
        self.assertIn("went back to the list first, then a new page", reply.note)
        self.assertEqual(self.browser.log, [("open", "r0"), ("open", "r1")])

    async def test_reading_goes_back_to_the_list_and_stays_there(self):
        await self.act({"action": "click", "label": "PC-000"})
        reply = await self.desktop.run("read_records", {"records": ["PC-100", "PC-000"]}, self.env, 60)
        self.assertNotIn("NOT DONE", reply.note)
        self.assertEqual(self.browser.log, [("open", "r0"), ("open", "r1"), ("open", "r0")])
        self.assertEqual(self.browser.page, "start")

    def waiting_list(self) -> None:
        """A filter shows records that the list itself does not show. The menu leads to the list."""
        menu = [Item("text", 60, 20, "@Credit list", "start"), Item("text", 300, 20, "@Customers", "start")]
        self.browser.pages = {
            "start": FakePage(
                [*menu, Item("link", 60, 60, "Waiting", "waiting"), *[
                    Item("link", 60, 100 + 40 * i, f"PC-{i}00", "other") for i in range(3)
                ]]
            ),
            "waiting": FakePage(
                [*menu, Item("text", 60, 60, "2 orders wait"), Item("link", 60, 200, "PC-770", "r7"),
                 Item("link", 60, 240, "PC-780", "r8")]
            ),
            "other": FakePage([*menu, Item("text", 60, 100, "A voucher of last year")]),
            **{
                name: FakePage(
                    [*menu, Item("text", 60, 60, "< Credit list", "start"),
                     Item("text", 60, 100, f"Order of the {text} department"),
                     Item("button", 60, 300, "Approve", "saved")]
                )
                for name, text in (("r7", "sales"), ("r8", "finance"))
            },
            "saved": FakePage([*menu, Item("text", 60, 160, "The order was approved")]),
        }

    async def test_a_filtered_list_is_opened_again_for_its_next_record(self):
        self.waiting_list()
        await self.act({"action": "click", "label": "Waiting"}, {"action": "click", "label": "PC-770"})
        await self.act({"action": "click", "label": "Credit list"}, {"action": "click", "label": "Waiting"},
                       {"action": "click", "label": "PC-780"})
        self.browser.log.clear()
        reply = await self.act(
            {"action": "click", "label": "Approve"},
            {"action": "click", "label": "\u2190 Credit list"},  # One in the menu, one with an arrow.
            {"action": "click", "label": "PC-770"},
        )
        self.assertIn("opened the list with this text first, then", reply.note)
        self.assertEqual([page for _, page in self.browser.log], ["saved", "start", "waiting", "r7"])

    async def test_a_button_is_never_pressed_on_the_way(self):
        self.waiting_list()
        await self.act({"action": "click", "label": "Waiting"}, {"action": "click", "label": "PC-770"},
                       {"action": "click", "label": "Approve"}, {"action": "click", "label": "Credit list"})
        self.browser.log.clear()
        reply = await self.act({"action": "click", "label": "Approve"})
        self.assertIn('No text "Approve" on this page', reply.note)
        self.assertEqual(self.browser.log, [])

    async def test_texts_that_are_nowhere_do_not_cost_much_time(self):
        await self.act({"action": "click", "label": "PC-000"})
        before = self.browser.programs
        reply = await self.desktop.run("read_records", {"records": ["Bills"]}, self.env, 60)
        one = self.browser.programs - before
        reply = await self.desktop.run(
            "read_records", {"records": ["Bills", "Bills", "Payments", "Contracts", "Notes"]}, self.env, 60
        )
        self.assertLess(self.browser.programs - before - one, 5 * one)
        self.assertEqual(reply.note.count("name the record in records and this text in links"), 5)

    def test_a_link_is_opened_once(self):
        self.assertEqual(Desktop._link_texts(["Bills", "Payments", " Bills"]), ["Bills", "Payments"])

    async def test_nothing_happens_when_the_list_does_not_have_the_text_or_it_is_a_button(self):
        await self.act({"action": "click", "label": "PC-000"})
        for text in ("PC-999", "Filter"):
            with self.subTest(text=text):
                reply = await self.act({"action": "click", "label": text})
                self.assertIn(f'No text "{text}" on this page', reply.note)
                self.assertEqual((self.browser.page, self.browser.log), ("r0", [("open", "r0")]))

    async def test_options_are_shown_and_chosen(self):
        await self.act({"action": "click", "label": "PC-000"})
        reply = await self.act({"action": "choose", "label": "Status"})
        self.assertIn("the list has 3 options", reply.note)
        self.assertEqual(self.browser.log, [("open", "r0")])
        await self.act({"action": "choose", "label": "Status", "option": 3})
        self.assertEqual(self.browser.log[-1], ("choose", "Rejected"))

    async def test_an_option_with_another_number_than_before_is_not_chosen(self):
        await self.act({"action": "click", "label": "PC-000"}, {"action": "choose", "label": "Status", "option": 2})
        self.assertEqual(self.browser.log[-1], ("choose", "Approved"))
        reply = await self.act(
            {"action": "click", "label": "All vouchers"}, {"action": "click", "label": "PC-100"},
            {"action": "choose", "label": "Status", "option": 2},
        )
        self.assertIn("that text is option 1 in this list", reply.note)
        self.assertEqual(self.browser.log[-1], ("open", "r1"))

    async def test_nothing_is_pressed_while_the_options_were_only_shown(self):
        await self.act({"action": "click", "label": "PC-000"})
        numbers = {t.kind: n for n, t in self.desktop.page.targets.items()}
        for press in ({"action": "click", "label": "All vouchers"}, {"action": "key", "key": "Enter"}):
            with self.subTest(press=press):
                reply = await self.act({"action": "choose", "mark": numbers["select"]}, press)
                self.assertIn(f"2. {Desktop._step_name(press)}: NOT DONE. The step choose {numbers['select']} only shows", reply.note)
                self.assertEqual(self.browser.log, [("open", "r0")])
        await self.act({"action": "choose", "label": "Status", "option": 2}, {"action": "click", "label": "All vouchers"})
        self.assertEqual(self.browser.log[-2:], [("choose", "Approved"), ("open", "start")])

    async def test_a_number_that_was_guessed_before_the_options_were_seen_is_checked_first(self):
        reply = await self.act(
            {"action": "click", "label": "PC-000"}, {"action": "choose", "label": "Status"},
            {"action": "choose", "label": "Status", "option": 3}, {"action": "click", "label": "All vouchers"},
        )
        self.assertIn('4. click "All vouchers": NOT DONE. An option was chosen by number', reply.note)
        self.assertEqual(self.browser.log, [("open", "r0"), ("choose", "Rejected")])

    def test_an_option_is_known_again_when_its_row_starts_higher(self):
        def row(text: str, down: int) -> np.ndarray:
            image = np.full((18, 200, 3), 255, np.uint8)
            cv2.putText(image, text, (3, 11 + down), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 0), 1, cv2.LINE_AA)
            return image

        self.assertGreater(Desktop._alike(row("TRUNG_CA_TRUC", 0), row("TRUNG_CA_TRUC", 2)), 0.9)
        self.assertLess(Desktop._alike(row("TRUNG_CA_TRUC", 0), row("HET_NGAY_PHEP", 1)), 0.6)

    async def test_nothing_is_pressed_after_an_option_that_was_chosen_unseen(self):
        reply = await self.act(
            {"action": "click", "label": "PC-000"}, {"action": "choose", "label": "Status", "option": 2},
            {"action": "click", "label": "All vouchers"},
        )
        self.assertEqual(self.browser.log, [("open", "r0"), ("choose", "Approved")])
        self.assertIn('3. click "All vouchers": NOT DONE. An option was chosen by number', reply.note)
        self.assertEqual([title for title, _ in reply.pictures][-1], "Options of this list")
        # The list was in the pictures now, also for another option of it.
        reply = await self.act(
            {"action": "choose", "label": "Status", "option": 3}, {"action": "click", "label": "All vouchers"},
        )
        self.assertNotIn("NOT DONE", reply.note)
        self.assertEqual(self.browser.log[-2:], [("choose", "Rejected"), ("open", "start")])

    async def test_a_control_below_a_fixed_header_is_reached_from_the_end(self):
        await self.act({"action": "click", "label": "PC-000"})
        number = next(n for n, t in self.desktop.page.targets.items() if t.kind == "select")
        await self.act({"action": "scroll", "direction": "down", "amount": 10})
        self.assertGreater(self.browser.offset, 500)
        await self.act({"action": "choose", "mark": number, "option": 2})
        self.assertEqual(self.browser.log[-1], ("choose", "Approved"))


class FilesTest(IsolatedAsyncioTestCase):
    """PDF files and pictures that the harness opens without being asked."""

    async def asyncSetUp(self):
        def mail(number: int, *files: str) -> FakePage:
            links = [Item("link", 160, 100 + 30 * n, name if "." in name else f"{name}.pdf", name) for n, name in enumerate(files)]
            return FakePage([
                Item("link", 60, 20, "Inbox", "start"), Item("link", 200, 20, "Policy (PDF)", "policy"),
                *[Item("text", 60, 200 + 40 * n, f"This is line {n} of the long mail {number}") for n in range(9)], *links,
            ])

        def paper(name: str) -> FakePage:
            return FakePage([Item("text", 260, 100, f"Content of the file {name}")], document=True)

        self.browser = FakeBrowser({
            "start": FakePage([
                Item("link", 60, 20, "Inbox", "start"), Item("link", 200, 20, "Policy (PDF)", "policy"),
                Item("text", 300, 100, "offer.pdf"), *[Item("link", 60, 100 + 40 * n, f"M-{n}01", f"m{n}") for n in range(3)],
            ]),
            "m0": mail(0, "offer", "terms"), "m1": mail(1), "m2": mail(2, "terms"),
            "policy": paper("policy"), "offer": paper("offer"), "terms": paper("terms"),
        })
        self.enterContext(patch("potato.desktop.run_program", self.browser.run_program))
        self.desktop = Desktop("http")
        self.env = AsyncMock()

    async def test_first_look_opens_the_rules(self):
        reply = await self.desktop.run("look", {}, self.env, 60)
        self.assertEqual([title for title, _ in reply.pictures], ["Current page", "Document that this page links to (1)"])
        self.assertIn("1 files (PDF or picture) that this page links to were opened", reply.note)
        self.assertEqual((self.browser.page, self.browser.log), ("start", [("open", "policy")]))
        await self.desktop.run("look", {}, self.env, 60)
        self.assertEqual(self.browser.log, [("open", "policy")])

    async def test_records_come_with_their_files_but_not_with_those_of_the_list(self):
        await self.desktop.run("look", {}, self.env, 60)
        reply = await self.desktop.run("read_records", {"records": ["M-001", "M-101", "M-201"]}, self.env, 60)
        opened = [name for _, name in self.browser.log]
        self.assertEqual(opened, ["policy", "m0", "offer", "terms", "m1", "m2", "terms"])
        self.assertEqual(
            [title for title, _ in reply.pictures],
            [
                "Record M-001: Current page", "Record M-001: Document that this page links to (1)",
                "Record M-001: Document that this page links to (2)", "Record M-101: Current page",
                "Record M-201: Current page", "The screen now",
            ],
        )
        self.assertEqual(self.browser.page, "start")

    def attach(self, *names: str) -> None:
        """Give each mail one file, with the link at the same place."""
        self.browser.shows_visited = True
        for number, name in enumerate(names):
            self.browser.pages[name] = FakePage([Item("text", 260, 100, f"Content of the file {name}")], document=True)
            mail = self.browser.pages[f"m{number}"]
            mail.items = [i for i in mail.items if i.to not in ("offer", "terms")] + [Item("link", 160, 100, name, name)]

    async def test_files_that_were_named_are_searched_for_once(self):
        names = ["IMG_0001.png", "IMG_0002.png", "IMG_0003.png"]
        kinds = ["pdf", ".png", ".jp"]
        self.attach(*names)
        # The policy in the menu of the mails is a file, too. One of the names could be the text of that link.
        for menu, extra in ((True, names), (False, [])):
            if not menu:
                for number in range(3):
                    mail = self.browser.pages[f"m{number}"]
                    mail.items = [i for i in mail.items if i.to != "policy"]
            self.browser.log.clear()
            self.desktop = Desktop("http")
            await self.desktop.run("look", {}, self.env, 60)
            with patch.object(FakeBrowser, "do_type", autospec=True, side_effect=FakeBrowser.do_type) as typed:
                reply = await self.desktop.run(
                    "read_records", {"records": ["M-001", "M-101", "M-201"], "links": names}, self.env, 60
                )
            opened = [name for _, name in self.browser.log if name.startswith("IMG")]
            self.assertEqual(opened, [*names[: len(extra) // 3], *names])
            # The files of the next mails are known by the end of their names.
            searched = [text for call in typed.call_args_list if (text := call.args[1]["text"]).isascii()]
            self.assertEqual(searched, ["M-001", *kinds, *extra, "M-101", "M-201"])
            self.assertEqual("NOT opened" in reply.note, menu)
            self.assertEqual(sum("Document that this page links to (1)" in title for title, _ in reply.pictures), 3)

    async def test_another_file_at_the_place_of_a_known_one_is_opened(self):
        self.attach("IMG_0003.png", "IMG_0003.png", "IMG_0008.png")
        await self.desktop.run("look", {}, self.env, 60)
        reply = await self.desktop.run("read_records", {"records": ["M-001", "M-101", "M-201"]}, self.env, 60)
        files = [title for title, _ in reply.pictures if "Document" in title]
        self.assertEqual(files, [f"Record M-{n}01: Document that this page links to (1)" for n in (0, 2)])
        # Only a file that the model asks for by name is shown a second time.
        again = await self.desktop.run("read_records", {"records": ["M-001"]}, self.env, 60)
        self.assertFalse([title for title, _ in again.pictures if "Document" in title])
        named = await self.desktop.run("read_records", {"records": ["M-201"], "links": ["IMG_0008.png"]}, self.env, 60)
        self.assertTrue([title for title, _ in named.pictures if "Document" in title], named)

    async def test_pictures_of_a_record_come_with_it(self):
        names = ["IMG_1.png", "IMG_2.JPG", "IMG_3.jpeg", "IMG_4.png"]
        for name in names:
            self.browser.pages[name] = FakePage([Item("text", 260, 100, f"Content of the file {name}")], document=True)
        self.browser.pages["m1"].items += [Item("link", 160, 100 + 30 * n, name, name) for n, name in enumerate(names)]
        await self.desktop.run("look", {}, self.env, 60)
        reply = await self.desktop.run("read_records", {"records": ["M-101"], "links": names[2:]}, self.env, 60)
        self.assertEqual([name for _, name in self.browser.log], ["policy", "m1", *names[:3], "IMG_3.jpeg", "IMG_4.png"])
        self.assertIn("3 files (PDF or picture) that this page links to were opened for you and closed again.", reply.note)
        self.assertIn("It links to 1 more, which were not opened.", reply.note)
        self.assertIn('"IMG_3.jpeg": this file is already among the pictures of this call', reply.note)
        self.assertEqual(
            [title for title, _ in reply.pictures],
            [
                "Record M-101: Current page", *[f"Record M-101: Document that this page links to ({n})" for n in (1, 2, 3)],
                "Record M-101, IMG_4.png: Document that this step opened", "The screen now",
            ],
        )

    async def test_a_long_record_is_scrolled_through_once_for_links_that_it_does_not_have(self):
        self.browser.pages["m1"].items += [Item("text", 60, 600 + 100 * n, f"Part {n} of the mail") for n in range(14)]
        self.browser.pages["m1"].height = 2100
        await self.desktop.run("look", {}, self.env, 60)
        with patch.object(self.desktop, "_read_page", wraps=self.desktop._read_page) as read:
            reply = await self.desktop.run(
                "read_records", {"records": ["M-101"], "links": ["Invoices", "Payments", "Contracts"]}, self.env, 60
            )
        self.assertEqual(reply.note.count("There is no such link on this page"), 3)
        self.assertEqual(read.await_count, 2)  # The record itself, and once more for the first missing link.


class ReportTest(IsolatedAsyncioTestCase):
    async def test_only_a_confirmed_write_changes_the_status(self):
        desktop, env = Desktop("http", report=True), AsyncMock()
        report = {"da_duyet": ["PC-1"], "ghi_chu": "đầu ra"}
        env.exec.return_value = ExecResult(return_code=1, stderr="Bearer PRIVATE")
        self.assertEqual(await desktop.run("save_report", {"report": report}, env, 7), "Report write failed.")
        self.assertEqual(desktop.report_status, "")
        env.exec.return_value = ExecResult(return_code=0)
        self.assertIn("read back", await desktop.run("save_report", {"report": report}, env, 7))
        self.assertEqual(json.loads(desktop.report_status), report)
        command = shlex.split(env.exec.await_args.args[0])
        self.assertEqual(command[:3], ["python3", "-I", "-c"])
        self.assertEqual(json.loads(command[4]), report)
        env.exec.reset_mock()
        for value in ([], "text", {"blob": "x" * 65537}):
            await desktop.run("save_report", {"report": value}, env, 7)
        env.exec.assert_not_awaited()

    async def test_unknown_when_no_report_was_requested(self):
        desktop = Desktop("http")
        self.assertIsNone(desktop.report_status)
        self.assertIn("Unsupported", await desktop.run("save_report", {"report": {}}, AsyncMock(), 5))


class DesktopForTest(TestCase):
    def test_instruction_selects_the_desktop(self):
        self.assertEqual(desktop_for("Open the app with DISPLAY=:99 and type.").kind, "x11")
        for text in ("Use DISPLAY=:990.", "Use DISPLAY=:99.5.", "Use MY_DISPLAY=:99.", "Token /app/.gui_token only."):
            with self.subTest(text=text):
                self.assertIsNone(desktop_for(text))
        web = "Open `http://gui.local:8000` with `/app/.gui_token`."
        self.assertEqual(desktop_for(web).kind, "http")
        self.assertNotIn("save_report", desktop_for(web).tools)
        self.assertIn("save_report", desktop_for(web + " Save `/app/output/answer.json`.").tools)
        self.assertIsNone(desktop_for("Open http://gui.local:8000.evil/ with /app/.gui_token."))
        self.assertEqual(desktop_for(web + " DISPLAY=:99").kind, "http")
