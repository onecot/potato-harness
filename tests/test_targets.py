from unittest import TestCase

import cv2
import numpy as np
from potato.targets import Target, detect
from potato.visual import VisualFeedback


class TargetTest(TestCase):
    def test_target_center_and_frozen(self):
        target = Target("field", 10, 20, 31, 15)
        self.assertEqual(target.center, (25, 27))
        with self.assertRaises(AttributeError):
            target.x = 0

    def test_detects_controls_in_changed_layout_and_reading_order(self):
        image = np.full((260, 420, 3), 238, np.uint8)
        cv2.rectangle(image, (240, 35), (385, 64), (70, 70, 70), 1)
        cv2.rectangle(image, (241, 36), (384, 63), (255, 255, 255), -1)
        cv2.rectangle(image, (30, 105), (120, 139), (35, 90, 220), -1)
        cv2.putText(image, "Save", (47, 129), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1)
        cv2.putText(
            image,
            "Details",
            (230, 200),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (210, 70, 20),
            1,
        )
        targets = detect(image)
        self.assertEqual([t.kind for t in targets], ["field", "button", "link"])
        self.assertEqual([t.y for t in targets], sorted(t.y for t in targets))

    def test_faint_table_borders_do_not_make_input_fields(self):
        image = np.full((240, 520, 3), 255, np.uint8)
        for x in (10, 165, 320):
            for y in (30, 62, 94):
                cv2.rectangle(image, (x, y), (x + 155, y + 32), (225, 225, 225))
        self.assertEqual(detect(image), [])

    def test_light_table_headers_are_ignored_while_narrow_controls_are_detected(self):
        image = np.full((240, 520, 3), 255, np.uint8)
        # Light gray table header row with faint border (like ERP grids)
        cv2.rectangle(image, (20, 30), (220, 57), (238, 232, 224), -1)
        cv2.rectangle(image, (20, 30), (220, 57), (212, 212, 212), 1)
        # Narrow bordered light button (e.g. "Lưu", 58px) and <select> box (46px)
        cv2.rectangle(image, (30, 90), (88, 117), (245, 243, 240), -1)
        cv2.rectangle(image, (30, 90), (88, 117), (140, 140, 140), 1)
        cv2.rectangle(image, (30, 140), (76, 163), (255, 255, 255), -1)
        cv2.rectangle(image, (30, 140), (76, 163), (185, 185, 185), 1)
        targets = detect(image)
        self.assertEqual([t.kind for t in targets], ["button", "field"])
        self.assertTrue(30 < targets[0].center[0] < 88 and 90 < targets[0].center[1] < 117)
        self.assertTrue(30 < targets[1].center[0] < 76 and 140 < targets[1].center[1] < 163)

    def test_visited_link_keeps_its_id_when_the_user_returns(self):
        image = np.full((200, 380, 3), 255, np.uint8)
        for y in (60, 120):
            cv2.putText(image, "Open", (75, y), 0, 0.7, (250, 20, 20), 2)
        original = detect(image)
        self.assertEqual([t.kind for t in original], ["link", "link"])
        cv2.putText(image, "Open", (75, 60), 0, 0.7, (139, 26, 85), 2)
        self.assertEqual(original, detect(image))

    def test_adjacent_button_and_return_link_are_distinct(self):
        image = np.full((180, 380, 3), 255, np.uint8)
        blue = (240, 80, 25)
        cv2.rectangle(image, (85, 45), (174, 75), blue, -1)
        cv2.putText(image, "OK", (118, 65), 0, 0.5, (255, 255, 255), 1)
        cv2.putText(image, "Return", (179, 65), 0, 0.5, blue, 1)
        cv2.line(image, (179, 67), (232, 67), blue)
        targets = detect(image)
        self.assertEqual([t.kind for t in targets], ["button", "link"])
        self.assertTrue(110 < targets[0].center[0] < 150)
        self.assertTrue(180 < targets[1].center[0] < 232)

    def test_underlined_navigation_link_has_a_badge_beside_dense_text(self):
        image = np.full((200, 480, 3), 245, np.uint8)
        blue = (240, 130, 37)
        cv2.putText(image, "Back", (180, 65), 0, .5, blue, 1, cv2.LINE_AA)
        cv2.line(image, (180, 67), (220, 67), blue)
        for x in (154, 221):
            cv2.putText(image, " / ", (x, 65), 0, .5, (90, 90, 90), 1)
        visual = VisualFeedback(True)
        visual.update(cv2.imencode(".png", image)[1].tobytes(), "screenshot", {})
        self.assertEqual(len(visual.targets), 1)
        link = visual.targets[0]
        self.assertEqual(link.kind, "link")
        cx, cy = link.center
        self.assertTrue(180 < cx < 220 and 52 < cy < 68)

    def test_sparse_color_fringes_and_round_icons_are_not_links(self):
        image = np.full((120, 320, 3), 255, np.uint8)
        cv2.circle(image, (270, 30), 9, (255, 0, 0), 1)
        for y in (60, 62, 64, 66, 68, 70):
            image[y, 35:150:10] = (255, 0, 0)
        self.assertEqual(detect(image), [])

    def test_adjacent_short_page_numbers_do_not_merge_into_one_link(self):
        image = np.full((120, 320, 3), 255, np.uint8)
        cv2.putText(image, "2", (109, 69), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (240, 60, 20), 1)
        cv2.putText(image, "3", (124, 69), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (240, 60, 20), 1)
        self.assertEqual(detect(image), [])

    def test_numbered_fields_stay_clickable_after_typing(self):
        for x, width in [(40, 160), (190, 265), (80, 110)]:
            image = np.full((320, 490, 3), 205, np.uint8)
            visual = VisualFeedback(True)
            for y in (42, 99, 156):
                cv2.rectangle(image, (x, y), (x + width, y + 26), (80, 80, 80))
                cv2.rectangle(image, (x + 1, y + 1), (x + width - 1, y + 25), (255, 255, 255), -1)
            for action in ("screenshot", "type_text"):
                if action == "type_text":
                    cv2.putText(image, "Item", (x + 5, 117), 0, 0.5, (0, 0, 0), 1)
                raw = cv2.imencode(".png", image)[1].tobytes()
                output = visual.update(raw, action, {})
                self.assertNotEqual(output, raw)
                self.assertEqual([t.kind for t in visual.targets], ["field"] * 3)
                if action == "type_text":
                    self.assertIn("previous field ID 2", visual.note)
                for t, y in zip(visual.targets, (42, 99, 156)):
                    cx, cy = t.center
                    self.assertTrue(x < cx < x + width and y < cy < y + 26)

    def test_empty_or_invalid_images(self):
        self.assertEqual(detect(np.zeros((80, 100, 3), np.uint8)), [])
        with self.assertRaises(ValueError):
            detect(np.zeros((20, 20), np.uint8))
