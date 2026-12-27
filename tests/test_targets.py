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


def window(height: int, width: int) -> np.ndarray:
    return np.full((height, width, 3), targets.WINDOW, np.uint8)


def write(image: np.ndarray, x: int, y: int, text: str, color=(0, 0, 0)) -> None:
    cv2.putText(image, text, (x, y), 0, 0.4, color, 1)


def box(image: np.ndarray, x: int, y: int, w: int, h: int, fill=255, edges=(130, 255)) -> None:
    """A sunken box of Tk's default theme. With the edges the other way round it is a raised one."""
    image[y : y + h, x : x + w] = fill
    image[y, x : x + w] = image[y : y + h, x] = edges[0]
    image[y + h - 1, x + 1 : x + w] = image[y + 1 : y + h, x + w - 1] = edges[1]


def drop_down(image: np.ndarray, x: int, y: int, w: int, text: str) -> None:
    box(image, x, y, w, 21, targets.WINDOW)
    write(image, x + 4, y + 14, text)
    for i in range(4):
        image[y + 9 + i, x + w - 11 + i : x + w - 4 - i] = 0


def spin_box(image: np.ndarray, x: int, y: int, w: int, text: str) -> None:
    box(image, x, y, w, 23, edges=(153, 230))
    write(image, x + 4, y + 15, text)
    for top, up in (y + 3, True), (y + 12, False):
        box(image, x + w - 14, top, 12, 8, targets.WINDOW, (217, 130))
        for i in range(4):
            image[top + (4 - i if up else 1 + i), x + w - 12 + i : x + w - 5 - i] = 0


def heading_list(image: np.ndarray, x: int, y: int, w: int, h: int, *rows: str, selected: bool = False) -> None:
    """A list with headings. The selected first row also gives the list the frame of the focus."""
    image[y : y + h, x : x + w] = targets.SELECTED if selected else 153
    image[y + 1 : y + h - 1, x + 1 : x + w - 1] = 255
    for start, text in (x + 1, "Code"), (x + w // 2, "Name"):
        box(image, start, y + 1, w // 2 - 1, 19, targets.WINDOW, (255, 130))
        write(image, start + 40, y + 14, text)
    for i, text in enumerate(rows):
        color = (0, 0, 0)
        if selected and i == 0:
            image[y + 20 : y + 40, x : x + w], color = targets.SELECTED, (255, 255, 255)
        write(image, x + 8, y + 34 + 20 * i, text, color)


def open_menu(image: np.ndarray, x: int, y: int, w: int, *entries: str | None, pointed: int | None = None) -> list[int]:
    """An open menu. None is a line between two entries. Gives the middle of each entry."""
    h = sum(22 if entry else 7 for entry in entries) + 2
    box(image, x, y, w, h, targets.WINDOW, (255, 130))
    middles, top = [], y + 1
    for i, entry in enumerate(entries):
        if entry is None:
            image[top + 3, x + 1 : x + w - 1], image[top + 4, x + 1 : x + w - 1] = 130, 255
            top += 7
            continue
        if i == pointed:
            box(image, x + 1, top, w - 2, 22, targets.POINTED, (255, 142))
            image[top + 1, x + 2 : x + w - 2] = image[top + 1 : top + 21, x + 2] = 255
        write(image, x + 6, top + 15, entry)
        middles.append(top + 11)
        top += 22
    return middles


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

    def test_wide_link_beats_internal_strokes_and_keeps_standalone_digit_link(self):
        image = np.full((160, 420, 3), 255, np.uint8)
        blue = (180, 90, 20)
        # Wide underlined link containing underscores and digits (like "thong_bao_412.pdf").
        cv2.putText(image, "thong_bao_412.pdf", (40, 56), cv2.FONT_HERSHEY_SIMPLEX, 0.5, blue, 1, cv2.LINE_AA)
        image[59, 40:196] = blue
        # Simulate an extra 5px internal horizontal stroke (like the bar of '4') and underscore pixels.
        image[55, 132:137] = blue
        image[60, 86:91] = blue
        image[60, 117:122] = blue
        # Standalone narrow 1-digit underlined link ("1", 6px wide).
        cv2.putText(image, "1", (42, 116), cv2.FONT_HERSHEY_SIMPLEX, 0.4, blue, 1, cv2.LINE_AA)
        image[119, 43:49] = blue
        links = [t for t in targets.find(image, "http") if t.kind == "link"]
        self.assertEqual(len(links), 2, links)
        wide = next(t for t in links if t.y < 80)
        narrow = next(t for t in links if t.y > 80)
        self.assertGreaterEqual(wide.w, 120)
        self.assertTrue(wide.contains(180, 52))
        self.assertEqual(narrow.w, 6)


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

    def test_the_inputs_of_a_form(self):
        image = window(420, 640)
        for i, label in enumerate(["Name", "Kind", "Months", "Until", "Notes"]):
            write(image, 20, 36 + 40 * i, label)
        box(image, 200, 20, 300, 23)
        write(image, 203, 36, "May tinh Lenovo")
        drop_down(image, 200, 60, 250, "May tinh")
        spin_box(image, 200, 100, 74, "36")
        box(image, 200, 140, 130, 23, targets.WINDOW)  # It takes no text now.
        box(image, 200, 180, 400, 74)
        found = targets.find(image, "x11")
        self.assertEqual([t.kind for t in found], ["field", "select", "field", "field", "field"])
        for target, (x, y) in zip(found, [(350, 31), (325, 70), (237, 111), (265, 151), (400, 217)]):
            self.assertLessEqual(abs(target.center[0] - x) + abs(target.center[1] - y), 4, target)

    def test_an_input_with_the_focus_and_selected_text(self):
        for text_selected in (False, True):
            image = window(200, 400)
            drop_down(image, 40, 40, 200, "")
            box(image, 40, 100, 200, 23)
            for y, h in (40, 21), (100, 23):
                image[y : y + h, 40], image[y : y + h, 239] = targets.SELECTED, targets.SELECTED
                image[y, 40:240] = image[y + h - 1, 40:240] = targets.SELECTED
            if text_selected:
                image[43:58, 43:100] = image[104:119, 43:140] = targets.SELECTED
            for y, text in (54, "May tinh"), (115, "30.050.000"):
                write(image, 45, y, text, (255, 255, 255) if text_selected else (0, 0, 0))
            found = targets.find(image, "x11")
            self.assertEqual([(t.kind, t.w >= 196) for t in found], [("select", True), ("field", True)])

    def test_the_only_row_of_a_list(self):
        for selected in (False, True):
            image = window(300, 500)
            heading_list(image, 20, 20, 440, 240, "TS-047   Man hinh LG 27", selected=selected)
            rows = [t for t in targets.find(image, "x11") if t.kind == "row"]
            self.assertEqual(len(rows), 1)
            self.assertLessEqual(abs(rows[0].center[1] - 50), 2)
        image = window(300, 500)
        heading_list(image, 20, 20, 440, 240)
        self.assertNotIn("row", [t.kind for t in targets.find(image, "x11")])

    def test_the_rows_of_a_tree_below_tabs(self):
        image = window(300, 500)
        for x, text in (100, "Draft"), (180, "Done"):  # As gray as the selected row of another theme.
            box(image, x, 14, 78, 24, 195)
            write(image, x + 12, 31, text)
        heading_list(image, 20, 40, 440, 220)
        rows = (0, True, "Records 2026"), (1, True, "December"), (2, False, "HS-0412"), (2, False, "HS-0415"), (0, False, "HS-0398")
        for i, (level, group, text) in enumerate(rows):
            x, y = 26 + 20 * level, 66 + 20 * i
            if group:
                cv2.rectangle(image, (x, y), (x + 8, y + 8), (0, 0, 0))
                image[y + 4, x + 2 : x + 7] = 0
            write(image, x + 12 + 20 * (not group), y + 8, text)
        found = targets.find(image, "x11")
        self.assertEqual([t.kind for t in found], ["button"] * 2 + ["row"] * 5)
        for i, target in enumerate(found[2:]):
            self.assertLessEqual(abs(target.center[1] - 70 - 20 * i), 3)

    def test_a_selected_row_as_gray_as_a_tab(self):
        image = np.full((76, 213, 3), 255, np.uint8)  # The open list of a control.
        image[21:39] = 195
        for i, text in enumerate(["VUOT_HAN_MUC", "THIEU_CHUNG_TU", "DA_HUY", "VUOT_SO_DU"]):
            write(image, 3, 16 + 18 * i, text)
        self.assertEqual([t.kind for t in targets.find(image, "x11")], ["row"] * 4)

    def test_digits_in_the_next_input_are_no_arrow(self):
        image = window(120, 400)
        for x in (40, 140):
            box(image, x, 40, 98, 25)
        for row, line in enumerate(["....#.", "...#..", "..#...", ".#....", "######"]):  # The lower part of a 2.
            for column, sign in enumerate(line):
                if sign == "#":
                    image[53 + row, 144 + column] = 0
        self.assertEqual([t.kind for t in targets.find(image, "x11")], ["field", "field"])

    def test_the_entries_of_an_open_menu(self):
        for ground in (targets.WINDOW, 255):
            for pointed in (None, 0, 1):
                image = window(300, 500)
                image[60:260, 20:480] = ground
                middles = open_menu(image, 200, 100, 150, "Mark as checked", "Return ...", None, "Details", pointed=pointed)
                menus = [t for t in targets.find(image, "x11") if t.kind == "menu"]
                self.assertEqual(len(menus), 3, (ground, pointed))
                for target, middle in zip(menus, middles):
                    self.assertLessEqual(abs(target.center[1] - middle), 4)

    def test_a_raised_panel_with_inputs_is_no_menu(self):
        image = window(300, 500)
        box(image, 40, 40, 300, 160, targets.WINDOW, (255, 130))
        for i, label in enumerate(["Name", "Kind", "Until"]):
            write(image, 52, 70 + 40 * i, label)
            box(image, 140, 54 + 40 * i, 180, 23)
        self.assertEqual([t.kind for t in targets.find(image, "x11")], ["field"] * 3)

    def test_the_menu_bar(self):
        for opened in (None, 0, 1):
            image = window(300, 500)
            image[0], image[31] = 255, 130
            for i, name in enumerate(["System", "Records", "Help"]):
                if i == opened:
                    box(image, 1 + 80 * i, 0, 78, 31, targets.POINTED, (255, 142))
                write(image, 10 + 80 * i, 20, name)
            found = targets.find(image, "x11")
            self.assertEqual([t.kind for t in found], ["menu"] * 3, opened)
            self.assertTrue(all(t.contains(20 + 80 * i, 16) for i, t in enumerate(found)))
        drawn = targets.draw(image, dict(enumerate(found, 1)))
        self.assertTrue(np.array_equal(drawn[8:21, 8:40], image[8:21, 8:40]))

    def test_the_headings_of_a_list_are_no_menu_bar(self):
        image = window(300, 500)
        heading_list(image, 0, 0, 500, 240, "TS-047   Man hinh LG 27", "TS-048   May in")
        self.assertEqual({t.kind for t in targets.find(image, "x11")}, {"row"})

    def test_a_table_in_a_picture_has_no_row(self):
        image = window(300, 500)
        image[20:260, 20:460] = 255  # A scanned report. Its headings are not those of a list.
        image[60:80, 40:440] = 235
        write(image, 50, 74, "Code       Name")
        write(image, 50, 98, "TS-047     Man hinh")
        self.assertNotIn("row", [t.kind for t in targets.find(image, "x11")])

    def test_a_tab_below_the_pages_is_no_drop_down_list(self):
        image = window(300, 500)
        for x, text in (20, "Draft"), (90, "Done"):
            box(image, x, 250, 66, 24, 195)
            write(image, x + 12, 266, text)
        self.assertNotIn("select", [t.kind for t in targets.find(image, "x11")])


class ClamTest(TestCase):
    """The clam theme of Tk: other grays, and frames of one color with open corners."""

    GRAY, EDGE, LIGHT = (213, 218, 220), (145, 154, 158), (231, 235, 238)

    def frame(self, image: np.ndarray, x: int, y: int, w: int, h: int, fill=GRAY, inner=LIGHT) -> None:
        image[y : y + h, x + 1 : x + w - 1] = image[y + 1 : y + h - 1, x : x + w] = self.EDGE
        image[y + 1 : y + h - 1, x + 1 : x + w - 1] = inner
        image[y + 2 : y + h - 2, x + 2 : x + w - 2] = fill

    def drop_down(self, image: np.ndarray, x: int, y: int, w: int, text: str) -> None:
        self.frame(image, x, y, w, 23)
        image[y + 1 : y + 22, x + w - 15] = self.EDGE
        write(image, x + 4, y + 15, text)
        for i in range(5):
            image[y + 9 + i, x + w - 12 + i : x + w - 3 - i] = 0

    def test_the_controls_of_a_form(self):
        image = np.full((300, 700, 3), self.GRAY, np.uint8)
        image[20:44, 20:120] = (171, 181, 186)  # A tab that is not in front.
        write(image, 30, 36, "Records")
        self.drop_down(image, 120, 70, 200, "Room")
        for x, ticked in (120, False), (200, True):
            self.frame(image, x, 110, 11, 11, (255, 255, 255), (255, 255, 255))
            image[120, x + 1 : x + 11] = image[111:121, x + 10] = (200, 205, 207)
            if ticked:
                cv2.line(image, (x + 3, 113), (x + 7, 117), (0, 0, 0), 1)
                cv2.line(image, (x + 7, 113), (x + 3, 117), (0, 0, 0), 1)
        self.frame(image, 120, 150, 115, 33)
        write(image, 160, 170, "Save")
        found = targets.find(image, "x11")
        self.assertEqual([t.kind for t in found], ["button", "select", "check", "check", "button"])
        self.assertEqual([targets.ticked(image, t) for t in found if t.kind == "check"], [False, True])
        self.assertTrue(found[1].contains(310, 80))  # The arrow belongs to the list.
        # Cells of a drawing in the window look like buttons but for their ground.
        image[200:290, 20:600] = 255
        for x in (40, 140):
            self.frame(image, x, 220, 89, 31, (255, 230, 208), (255, 230, 208))
            write(image, x + 40, 240, "N")
        self.assertEqual([t.kind for t in targets.find(image, "x11")].count("button"), 2)

    def test_the_options_of_an_open_list(self):
        image = np.full((300, 700, 3), self.GRAY, np.uint8)
        self.drop_down(image, 120, 70, 200, "Room")
        self.frame(image, 120, 93, 200, 92, (255, 255, 255), (255, 255, 255))
        for i, text in enumerate(["Sales", "Stock", "Office", "Repair", "Cash"]):
            write(image, 124, 107 + 18 * i, text)
        self.frame(image, 120, 195, 200, 23, (255, 255, 255))  # The next input is no list.
        control = Target("select", 121, 71, 198, 21)
        rows = targets.options(image, control, "x11")
        self.assertEqual(len(rows), 5)
        self.assertTrue(rows[2].contains(130, 140))
        self.assertEqual(targets.options(image, Target("select", 120, 162, 200, 23), "x11"), [])


class DrawTest(TestCase):
    def test_the_number_of_a_drop_down_list_hides_neither_its_arrow_nor_its_text(self):
        image = window(80, 330)
        write(image, 0, 34, "Kind of the asset, dept")  # No room around the list.
        drop_down(image, 180, 20, 140, "May")
        image[10:19, 175:325] = image[42:52, 175:325] = image[10:52, 322:327] = 60
        found = targets.find(image, "x11")
        self.assertEqual([t.kind for t in found], ["select"])
        drawn = targets.draw(image, {12: found[0]})
        for part in (slice(27, 36), slice(306, 318)), (slice(24, 38), slice(182, 215)):
            self.assertTrue(np.array_equal(drawn[part], image[part]))

    def test_a_number_covers_lines_rather_than_text(self):
        image = np.full((90, 200, 3), 255, np.uint8)
        image[30:60, 60:140] = 200
        for x, y in (70, 24), (70, 74), (28, 49), (146, 49):
            write(image, x, y, "Text")
        image[60:62] = 90  # A line right below, and text around it on the other sides.
        image[64:80, 70:140] = 255
        drawn = targets.draw(image, {3: Target("button", 60, 30, 80, 30)})
        self.assertTrue(np.array_equal(drawn[10:28], image[10:28]))
        self.assertTrue(np.array_equal(drawn[35:52, 145:180], image[35:52, 145:180]))
        self.assertTrue((drawn[63:75] == targets.PINK).all(axis=2).any())

    def test_numbers_do_not_cover_text_or_other_controls(self):
        image = page(Item("text", 40, 40, "Reason"), Item("field", 160, 36), Item("button", 60, 120, "Save"))
        found = targets.find(image, "http")
        drawn = targets.draw(image, dict(enumerate(found, 1)))
        self.assertTrue((image == page(Item("text", 40, 40, "Reason"), Item("field", 160, 36), Item("button", 60, 120, "Save"))).all())
        label = slice(36, 60), slice(38, 100)
        self.assertTrue(np.array_equal(drawn[label], image[label]))
        self.assertTrue((drawn == targets.PINK).all(axis=2).any())
