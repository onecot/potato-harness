"""Controls found on drawn screenshots."""

from unittest import TestCase

import cv2
import numpy as np
from fake_browser import FakeBrowser, FakePage, Item
from potato import targets
from potato.screens import PAGE_BOTTOM, PAGE_TOP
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
