"""Facts read from drawn screenshots."""

from unittest import TestCase

import cv2
import numpy as np
from fake_browser import FakeBrowser, FakePage, Item
from potato import screens
from potato.screens import PAGE_BOTTOM, PAGE_TOP, Scrollbar
from potato.targets import SELECTED


def noise(height: int, width: int, seed: int = 1) -> np.ndarray:
    """A page whose rows all differ."""
    small = np.random.default_rng(seed).integers(0, 2, (height // 4, width // 16, 1), np.uint8)
    return cv2.resize(np.repeat(small * 200 + 30, 3, axis=2), (width, height), interpolation=cv2.INTER_NEAREST)


class EncodeTest(TestCase):
    def test_few_colors_stay_exact(self):
        image = np.full((40, 60, 3), 255, np.uint8)
        cv2.putText(image, "PC-4441", (2, 25), 0, 0.4, (30, 60, 200), 1, cv2.LINE_AA)
        self.assertTrue(np.array_equal(screens.decode(screens.encode(image)), image))

    def test_a_photo_keeps_its_look_and_gets_smaller(self):
        ramp = np.linspace(0, 255, 300).astype(np.uint8)
        image = np.stack([np.tile(ramp, (200, 1)), np.tile(ramp[:200, None], (1, 300)), np.full((200, 300), 90, np.uint8)], axis=2)
        data = screens.encode(image)
        self.assertLess(len(data), len(cv2.imencode(".png", image)[1]) * 1.2)
        self.assertLess(np.abs(screens.decode(data).astype(int) - image).mean(), 30)

    def test_garbage_is_refused(self):
        with self.assertRaises(ValueError):
            screens.decode(b"not a picture")


class RowTest(TestCase):
    def test_a_row_is_known_when_it_is_selected_but_not_with_another_digit(self):
        def row(text: str, selected: bool = False) -> np.ndarray:
            image = np.full((20, 300, 3), 255, np.uint8)
            if selected:
                image[:] = SELECTED
            cv2.putText(image, text, (8, 14), 0, 0.4, (255, 255, 255) if selected else (0, 0, 0), 1, cv2.LINE_AA)
            return image

        self.assertTrue(screens.same_row(row("HS-0412   14.800.000"), row("HS-0412   14.800.000", selected=True)))
        self.assertFalse(screens.same_row(row("HS-0412   14.800.000"), row("HS-0412   14.300.000")))
        self.assertFalse(screens.same_row(row("HS-0412   14.800.000"), row("HS-0418   14.800.000", selected=True)))
        self.assertFalse(screens.same_row(row("HS-0412"), row("HS-0412")[:18]))


class MovementTest(TestCase):
    def test_distance_is_found_even_below_a_fixed_bar(self):
        page = noise(900, 400)
        self.assertEqual(screens.moved_by(page[:600], page[212:812], 200), (212, 0))
        before, after = page[:600].copy(), page[212:812].copy()
        before[:48] = after[:48] = noise(48, 400, seed=2)
        step, hidden = screens.moved_by(before, after, 200)
        self.assertEqual(step, 212)
        self.assertAlmostEqual(hidden, 48, delta=5)

    def test_rows_that_look_alike_do_not_hide_the_right_distance(self):
        rows = [Item("check", 40, 40 + 36 * i) for i in range(60)] + [Item("link", 100, 37 + 36 * i, f"PC-{4401 + i}") for i in range(60)]
        browser = FakeBrowser({"start": FakePage(rows, height=2240)}, shows_arrow=True, arrow=(1236, 600))
        shots = []
        for browser.offset in (0, 480, 960, 1440, browser.lowest):
            shots.append(browser.screen())
        page = screens.join_down(shots, 480, top=PAGE_TOP, bottom=PAGE_BOTTOM, right=1262, pointer=(1236, 600))
        self.assertTrue(page.complete)
        self.assertEqual((len(page.picture), page.fixed), (2240, 0))
        whole = np.vstack([shots[0][PAGE_TOP:PAGE_BOTTOM], shots[-1][PAGE_TOP:PAGE_BOTTOM]])
        self.assertTrue(np.array_equal(page.picture[-300:, :1200], whole[-300:, :1200]))

    def test_unrelated_screens_do_not_match(self):
        self.assertIsNone(screens.moved_by(np.full((600, 400, 3), 255, np.uint8), noise(600, 400), 200))


class BrowserScreenTest(TestCase):
    def setUp(self):
        rows = [Item("text", 60, 40 + 60 * i, f"Row {i} total {i * 37}") for i in range(30)]
        self.browser = FakeBrowser({"start": FakePage([*rows, Item("link", 60, 1860, "Next", "start")], height=1900)})

    def test_scrollbar_tells_length_and_position(self):
        height = PAGE_BOTTOM - PAGE_TOP
        bar = screens.browser_scrollbar(self.browser.screen())
        self.assertFalse(bar.before)
        self.assertTrue(bar.after)
        self.assertAlmostEqual(bar.content(height), 1900, delta=40)
        self.browser.offset = self.browser.lowest
        bar = screens.browser_scrollbar(self.browser.screen())
        self.assertFalse(bar.after)
        self.assertAlmostEqual(bar.offset(height), self.browser.lowest, delta=40)

    def test_screens_are_joined_to_the_whole_page(self):
        shots = []
        for self.browser.offset in (0, 480, 960, self.browser.lowest):
            shots.append(self.browser.screen())
        page = screens.join_down(shots, 480, top=PAGE_TOP, bottom=PAGE_BOTTOM, right=1260, pointer=(1244, 600))
        self.assertTrue(page.complete)
        self.assertEqual(len(page.picture), 1900)
        height = PAGE_BOTTOM - PAGE_TOP
        # The word "Row" is at the same place in every screen, because rows repeat every 60 pixels.
        for shot, offset in zip(shots, (0, 480, 960, self.browser.lowest)):
            part = page.picture[offset : offset + height].astype(int)
            self.assertLess(np.abs(part - shot[PAGE_TOP:PAGE_BOTTOM, :1260]).max(), 40)
        self.assertEqual(page.offset_of(shots[2], height), 960)
        self.assertIsNone(page.offset_of(np.full_like(shots[0], 255), height))

    def test_search_shows_the_current_and_the_other_matches(self):
        self.browser.do_key({"keys": ["ctrl", "f"]})
        self.browser.do_type({"text": "Row 1"})
        image = self.browser.screen()
        current, others = screens.highlights(image)
        self.assertEqual(current[1], PAGE_TOP + 40 + 60 + 1)
        self.assertTrue(screens.stands_alone(image, current) is False or current[2] > 30)
        self.browser.do_type({"text": "Next"})
        image = self.browser.screen()
        current, others = screens.highlights(image)
        self.assertEqual(others, [])
        self.assertTrue(screens.stands_alone(image, current))

    def test_message_box_and_documents(self):
        image = self.browser.screen()
        self.assertIsNone(screens.dialog(image))
        self.assertIsNone(screens.is_document(image))
        dark = (image * 0.4).astype(np.uint8)
        dark[90:250, 415:865] = 255
        self.assertEqual(screens.dialog(dark), (415, 90, 450, 160))
        # A message of the application darkens only the page, and its box begins above the page.
        message = image.copy()
        message[PAGE_TOP:] = dark[PAGE_TOP:]
        self.assertIsNone(screens.dialog(message))
        message[82:250, 415:865] = 255
        self.assertEqual(screens.dialog(message), (415, 82, 450, 168))
        self.assertFalse(screens.asks_for_text(message, (415, 82, 450, 168)))
        message[PAGE_TOP:, :415] = image[PAGE_TOP:, :415]
        self.assertIsNone(screens.dialog(message))
        self.browser.pages["start"].document = True
        self.assertEqual(screens.is_document(self.browser.screen()), "pdf")


class TkTest(TestCase):
    """A document of 520 x 700 pixels in a window part of 300 x 400 with two old scrollbars."""

    def window(self, left: int, top: int, cursor: bool = False) -> np.ndarray:
        image = np.full((600, 700, 3), 217, np.uint8)
        image[50:450, 40:340] = noise(700, 520)[top : top + 400, left : left + 300]
        for axis, start, size, share, at in (("y", 50, 400, 400 / 700, top / 700), ("x", 40, 300, 300 / 520, left / 520)):
            bar = np.full((size, 15, 3), 179, np.uint8)
            bar[:12] = bar[-12:] = 217
            bar[:, 0] = 130  # The outer edge.
            track = size - 24
            a = 12 + round(track * at)
            bar[a : a + round(track * share), 1:] = 217
            if axis == "y":
                image[start : start + size, 345:360] = bar
            else:
                image[455:470, start : start + size] = bar.transpose(1, 0, 2)
        if cursor:
            image[100:115, 500] = 0
        return image

    def test_scrollbars(self):
        bars = {bar.axis: bar for bar in screens.tk_scrollbars(self.window(0, 0))}
        self.assertEqual(set(bars), {"x", "y"})
        self.assertTrue(bars["y"].after and not bars["y"].before)
        self.assertAlmostEqual(bars["y"].content(400), 700, delta=15)

    def test_tiles_are_joined_without_a_blinking_cursor_elsewhere(self):
        first = self.window(0, 0)
        down = next(b for b in screens.tk_scrollbars(first) if b.axis == "y")
        across = next(b for b in screens.tk_scrollbars(first) if b.axis == "x")
        tiles = [[self.window(x, y, cursor=y > 0) for y in (0, 300)] for x in (0, 220)]
        picture, box = screens.join_tiles(tiles, down, across)
        self.assertAlmostEqual(picture.shape[0], 700, delta=16)
        self.assertAlmostEqual(picture.shape[1], 520, delta=24)
        self.assertLess(box[0] + box[2], 345)
        self.assertIsNone(screens.join_tiles([[first, first]], Scrollbar("y", 352, 62, 438, (62, 300)), None))
