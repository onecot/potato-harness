"""Controls found on drawn screenshots."""

from unittest import TestCase

import cv2
import numpy as np
from fake_browser import FakeBrowser, FakePage, Item, put_check
from potato import targets
from potato.screens import PAGE_BOTTOM, PAGE_TOP, same_words
from potato.targets import Target


def page(*items: Item) -> np.ndarray:
    return FakeBrowser({"start": FakePage(list(items))}).screen()[PAGE_TOP:PAGE_BOTTOM]


class BrowserTargetTest(TestCase):
    def test_controls_in_reading_order(self):
        found = targets.find(
            page(
                Item("text", 40, 40, "Reason"), Item("field", 160, 36), Item("button", 60, 120, "Save"),
                Item("link", 40, 200, "Details of PC-4441"), Item("link", 300, 200, "2"),
            ),
            "http",
        )
        self.assertEqual([t.kind for t in found], ["field", "button", "link", "link"])
        self.assertEqual((found[0].x, found[0].y), (160, 36))
        self.assertTrue(found[1].contains(80, 134))

    def test_table_borders_and_plain_text_are_not_controls(self):
        image = np.full((240, 520, 3), 255, np.uint8)
        for x in (10, 165, 320):
            for y in (30, 62, 94):
                cv2.rectangle(image, (x, y), (x + 155, y + 32), (225, 225, 225))
                cv2.putText(image, "Total", (x + 30, y + 21), 0, 0.5, (40, 40, 40), 1, cv2.LINE_AA)
        self.assertEqual(targets.find(image, "http"), [])

    def test_a_column_beside_a_covered_one_is_not_an_input(self):
        image = np.full((240, 520, 3), 255, np.uint8)
        for x in (10, 165):
            for y in (30, 62, 94):
                cv2.rectangle(image, (x, y), (x + 155, y + 32), (209, 213, 219))
        image[50:90, 5:60] = 240  # A menu lies over a part of the first column.
        self.assertEqual(targets.find(image, "http"), [])

    def test_buttons_in_a_white_box_on_a_darkened_page(self):
        image = (page(Item("field", 40, 40), Item("link", 40, 400, "Details of PC-4441")) * 0.55).astype(np.uint8)
        image[120:300, 400:820] = 255
        cv2.rectangle(image, (420, 250), (519, 279), (235, 99, 37), -1)
        cv2.putText(image, "Approve", (434, 269), 0, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
        found = [(t.kind, t.x, t.y) for t in targets.find(image, "http")]
        self.assertIn(("button", 420, 250), found)
        self.assertNotIn("field", [kind for kind, x, _ in found if x > 300])  # The box itself is no input.

    def test_the_frame_of_a_selected_link_is_not_an_input(self):
        # After the way back, Chromium shows the link that was opened selected and with its focus ring.
        image = np.full((200, 520, 3), 255, np.uint8)
        cv2.rectangle(image, (40, 40), (90, 57), (16, 16, 16))
        image[42:57, 41:90] = targets.MARKED
        cv2.putText(image, "HD-215", (43, 54), 0, 0.42, (255, 255, 255), 1, cv2.LINE_AA)
        self.assertEqual(targets.find(image, "http"), [])
        cv2.rectangle(image, (40, 100), (240, 123), (118, 118, 118))  # Selected text in an input.
        image[104:120, 44:93] = targets.MARKED
        cv2.putText(image, "HD-215", (46, 117), 0, 0.42, (255, 255, 255), 1, cv2.LINE_AA)
        self.assertEqual([(t.kind, t.x, t.y) for t in targets.find(image, "http")], [("field", 40, 100)])

    def test_the_mouse_pointer_does_not_hide_an_input(self):
        image = page(Item("field", 160, 36))
        image[35:58, 268:272] = 0  # A text cursor over the upper line of the frame.
        self.assertEqual(targets.find(image, "http"), [])
        targets.uncover(image, 270, 46)
        self.assertEqual([(t.kind, t.x, t.y) for t in targets.find(image, "http")], [("field", 160, 36)])

    def test_a_date_field_and_its_empty_part(self):
        browser = FakeBrowser({"start": FakePage([Item("date", 60, 40), Item("date", 60, 90), Item("field", 60, 140, "11/03/2026")])})
        image = browser.screen()[PAGE_TOP:PAGE_BOTTOM]
        found = targets.find(image, "http")
        self.assertEqual([t.kind for t in found], ["date", "date", "field"])
        self.assertEqual([targets.date_sign(image, t) for t in found], ["date", "date", None])
        self.assertIsNone(targets.date_part(image, found[0]))
        browser.do_click({"x": 66, "y": PAGE_TOP + 62})
        image = browser.screen()[PAGE_TOP:PAGE_BOTTOM]
        self.assertEqual([targets.date_part(image, t) for t in found], [("month", False), None, None])
        browser.do_key({"keys": ["Right"]})  # A field with the day first looks like this.
        self.assertEqual(targets.date_part(browser.screen()[PAGE_TOP:PAGE_BOTTOM], found[0])[0], "day")

    def test_drop_down_list_is_told_from_an_input(self):
        image = np.full((120, 400, 3), 255, np.uint8)
        for y, arrow in ((20, False), (70, True)):
            cv2.rectangle(image, (30, y), (230, y + 26), (118, 118, 118), 1)
            cv2.putText(image, "Pending", (38, y + 18), 0, 0.5, (20, 20, 20), 1, cv2.LINE_AA)
            if arrow:
                cv2.polylines(image, [np.array([[212, y + 11], [216, y + 15], [220, y + 11]])], False, (20, 20, 20), 2)
        self.assertEqual([t.kind for t in targets.find(image, "http")], ["field", "select"])

    def test_options_of_an_open_list(self):
        before = np.full((300, 400, 3), 255, np.uint8)
        control = Target("select", 30, 40, 200, 26)
        after = before.copy()
        cv2.rectangle(after, (30, 66), (229, 66 + 97), (118, 118, 118), 1)
        after[67 + 24 : 67 + 48, 31:229] = (210, 103, 25)
        rows = targets.options(after, control, "http")
        self.assertEqual(len(rows), 4)
        self.assertEqual([r.h for r in rows], [24] * 4)
        self.assertEqual(targets.options(before, control, "http"), [])


class WordsTest(TestCase):
    def test_buttons_that_differ_in_one_letter(self):
        image = page(Item("button", 40, 40, "Q1", w=60), Item("button", 140, 40, "Q7", w=60), Item("button", 240, 41, "Q1", w=60))
        one, seven, again = (image[y : y + 28, x : x + 60] for x, y in ((40, 40), (140, 40), (240, 40)))
        self.assertFalse(same_words(one, seven))
        self.assertTrue(same_words(one, again))


class CheckTest(TestCase):
    def test_boxes_and_round_options_with_their_state(self):
        items = [
            Item("check", 40, 40, "Gift"), Item("check", 40, 70, "Express", on=True), Item("option", 40, 100, "Yes", on=True),
            Item("option", 140, 100, "No"),
        ]
        image = page(*items)
        found = targets.find(image, "http")
        self.assertEqual([(t.kind, t.x, t.y, t.w, t.h) for t in found], [("check", i.x, i.y, 13, 13) for i in items])
        self.assertEqual([targets.ticked(image, t) for t in found], [False, True, True, False])

    def test_letters_and_colored_marks_are_not_boxes(self):
        image = np.full((200, 700, 3), 255, np.uint8)
        cv2.putText(image, "O 0 o D Q KHO 0 O U", (20, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (118, 118, 118), 1, cv2.LINE_AA)
        cv2.putText(image, "O 0 o D Q KHO 0 O U", (20, 100), cv2.FONT_HERSHEY_DUPLEX, 0.7, (40, 40, 40), 1, cv2.LINE_AA)
        image[130:144, 20:34] = (255, 117, 0)  # The color sample of a chart.
        cv2.circle(image, (67, 137), 6, (74, 163, 22), -1, cv2.LINE_AA)  # The dot of a status.
        for x, sign in ((100, "3"), (130, "7"), (160, "!"), (190, "2")):  # Counts.
            image[130:146, x : x + 16] = (255, 117, 0)
            cv2.putText(image, sign, (x + 4, 142), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1, cv2.LINE_AA)
        self.assertEqual([t for t in targets.find(image, "http") if t.kind == "check"], [])

    def test_the_sign_inside_an_input_belongs_to_the_input(self):
        image = page(Item("field", 40, 40))
        cv2.rectangle(image, (238, 46), (250, 58), (30, 30, 30), 1)
        self.assertEqual([t.kind for t in targets.find(image, "http")], ["field"])

    def test_a_switch(self):
        image = np.full((80, 200, 3), 246, np.uint8)
        for x, knob, color in ((20, 30, (225, 213, 203)), (100, 128, (74, 163, 22))):
            cv2.rectangle(image, (x + 10, 30), (x + 28, 49), color, -1)
            cv2.circle(image, (x + 10, 40), 10, color, -1)
            cv2.circle(image, (x + 28, 40), 10, color, -1)
            cv2.circle(image, (knob, 40), 8, (255, 255, 255), -1)
        found = [t for t in targets.find(image, "http") if t.kind == "check"]
        self.assertEqual([targets.ticked(image, t) for t in found], [False, True])

    def test_a_number_never_hides_the_state(self):
        image = np.full((60, 300, 3), 255, np.uint8)
        image[:, 38] = 210  # The line of a table right before the box.
        put_check(image, 46, 24, True)
        cv2.putText(image, "Gift", (63, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (30, 30, 30), 1, cv2.LINE_AA)
        image[[10, 50]] = 210
        [box] = targets.find(image, "http")
        drawn = targets.draw(image, {12: box})
        inside = slice(24, 37), slice(46, 59)
        self.assertTrue(np.array_equal(drawn[inside], image[inside]))


class TkTargetTest(TestCase):
    def test_list_rows_button_and_input(self):
        image = np.full((300, 500, 3), 217, np.uint8)
        image[20:160, 20:300] = 255
        for i in range(6):
            cv2.putText(image, f"PC-{i} 12.000", (23, 36 + 22 * i), 0, 0.4, (0, 0, 0), 1)
        cv2.rectangle(image, (330, 40), (450, 68), (217, 217, 217), -1)  # A raised button.
        image[40, 330:451] = image[40:69, 330] = 255
        image[68, 330:451] = image[40:69, 450] = 130
        cv2.putText(image, "Approve", (355, 59), 0, 0.45, (0, 0, 0), 1)
        image[200, 330:451] = image[200:225, 330] = 130  # A sunken input.
        image[201:225, 331:451] = 255
        kinds = [t.kind for t in targets.find(image, "x11")]
        self.assertEqual(kinds.count("row"), 6)
        self.assertEqual(kinds.count("button"), 1)
        self.assertEqual(kinds.count("field"), 1)


    def test_an_input_stays_one_when_its_text_fills_the_whole_width(self):
        image = np.full((200, 400, 3), 217, np.uint8)
        image[20:120, 20:180] = 255  # A document without a frame.
        image[40, 200:361] = image[40:62, 200] = 130  # A sunken input.
        image[41:62, 201:361] = 255
        cv2.putText(image, "NAM 12 LE LOI, HA DONG, H", (201, 56), 0, 0.4, (0, 0, 0), 1)
        image[:, 361:] = image[62:, 180:] = 217
        self.assertTrue(targets.is_input(image, Target("field", 200, 40, 161, 22)))
        self.assertFalse(targets.is_input(image, Target("field", 40, 50, 120, 22)))
        self.assertFalse(targets.is_input(image, Target("field", 200, 100, 161, 22)))


class DrawTest(TestCase):
    def test_numbers_do_not_cover_text_or_other_controls(self):
        image = page(Item("text", 40, 40, "Reason"), Item("field", 160, 36), Item("button", 60, 120, "Save"))
        found = targets.find(image, "http")
        drawn = targets.draw(image, dict(enumerate(found, 1)))
        self.assertTrue((image == page(Item("text", 40, 40, "Reason"), Item("field", 160, 36), Item("button", 60, 120, "Save"))).all())
        label = slice(36, 60), slice(38, 100)
        self.assertTrue(np.array_equal(drawn[label], image[label]))
        self.assertTrue((drawn == targets.PINK).all(axis=2).any())
