"""Focused tests for screen feedback and target clicks, using synthetic PNGs."""

import base64
import sys
import unittest
from unittest.mock import AsyncMock, patch

import cv2
import numpy as np
from harbor.environments.base import ExecResult
from potato.desktop import X11, Desktop
from potato.desktop_http import HttpDesktop
from potato.targets import Target
from potato.tools import tool_definitions
from potato.visual import VisualFeedback, link_column


def png(image):
    ok, data = cv2.imencode(".png", image)
    assert ok
    return data.tobytes()


def encoded(image):
    return base64.b64encode(png(image)).decode("ascii")


def form(text=""):
    image = np.full((180, 360, 3), 245, np.uint8)
    cv2.rectangle(image, (45, 70), (245, 112), (180, 90, 20), -1)
    cv2.rectangle(image, (45, 70), (245, 112), (50, 50, 50), 2)
    if text:
        cv2.putText(image, text, (58, 99), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (20, 20, 20), 2)
    return image


class VisualFeedbackTest(unittest.TestCase):
    def test_search_result_links_are_not_pinned_as_a_form_receipt(self):
        links = [Target("link", 18, y, 95, 15) for y in (30, 66, 104)]
        self.assertTrue(link_column(links))
        self.assertFalse(link_column([Target("link", x, 30, 45, 15) for x in (0, 60, 120)]))
        feedback = VisualFeedback(True)
        feedback.update(png(form()), "screenshot", {})
        with patch("potato.targets.detect", return_value=links):
            feedback.update(png(np.full_like(form(), 255)), "click", {"x": 110, "y": 90})
        self.assertFalse(feedback.button_disappeared)

    def test_only_button_click_to_a_view_without_controls_marks_a_possible_receipt(self):
        feedback = VisualFeedback(True)
        page = png(form())
        result = png(np.full_like(form(), 255))
        point = {"x": 110, "y": 90}
        feedback.update(page, "screenshot", {})
        feedback.update(page, "click", point)
        self.assertFalse(feedback.button_disappeared)
        feedback.update(result, "click", point)
        self.assertTrue(feedback.button_disappeared)
        feedback.update(result, "screenshot", {})
        self.assertFalse(feedback.button_disappeared)
        feedback.update(page, "screenshot", {})
        feedback.update(result, "click", {"x": 20, "y": 15})
        self.assertFalse(feedback.button_disappeared)

    def test_popup_cycle_warns_even_if_every_click_changes_pixels(self):
        feedback = VisualFeedback(False)
        form_page = form()
        popup = form_page.copy()
        popup[15:115, 170:310] = 0
        feedback.update(png(form_page), "screenshot", {})
        for frame in (popup, form_page, popup):
            feedback.update(png(frame), "click", {"x": 180, "y": 15})
        self.assertEqual(feedback.streak, 0)
        self.assertIn("toggling popup", feedback.note)
        feedback.update(png(form_page), "click", {"x": 125, "y": 65})
        self.assertNotIn("toggling popup", feedback.note)

    def test_no_change_and_pointer_only_alerts_exclude_cursor(self):
        feedback = VisualFeedback(False)
        image = np.full((120, 160, 3), 255, np.uint8)
        feedback.update(png(image), "screenshot", {})
        self.assertEqual(feedback.update(png(image.copy()), "screenshot", {}), png(image))
        self.assertIn("No visible change.", feedback.note)
        cursor = image.copy()
        cv2.rectangle(cursor, (48, 48), (53, 53), (0, 0, 0), -1)
        feedback.update(png(cursor), "click", {"x": 50, "y": 50})
        self.assertIn("Only small changes near the pointer.", feedback.note)
        feedback.update(png(cursor), "click", {"x": 50, "y": 50})
        self.assertIn("2 similar actions", feedback.note)

    def test_typing_describes_diff_and_shape_change_resets_history(self):
        feedback = VisualFeedback(False)
        before = form()
        after = form("abc")
        feedback.update(png(before), "screenshot", {})
        feedback.update(png(after), "type_text", {"text": "abc"})
        self.assertIn("Changed regions (x,y,w,h):", feedback.note)
        self.assertIn("Check the changed field", feedback.note)
        self.assertIsNotNone(feedback.previous)
        feedback.update(png(np.zeros((90, 200, 3), np.uint8)), "screenshot", {})
        self.assertEqual(feedback.note, "")
        self.assertEqual(feedback.streak, 0)

    def test_raw_frame_is_kept_for_following_diff(self):
        feedback = VisualFeedback(True)
        image = form()
        raw = cv2.imencode(".png", image)[1].tobytes()
        output = feedback.update(raw, "screenshot", {})
        self.assertEqual(feedback.previous.shape, image.shape)
        self.assertTrue(
            np.array_equal(feedback.previous, cv2.imdecode(np.frombuffer(raw, np.uint8), 1))
        )
        changed = form("typed")
        feedback.update(png(changed), "type_text", {"text": "typed"})
        self.assertIn("Changed regions", feedback.note)
        self.assertNotEqual(output, raw)


class DesktopVisualIntegrationTest(unittest.IsolatedAsyncioTestCase):
    async def test_scrollable_form_requires_inspection_before_button_or_enter(self):
        desktop = Desktop(HttpDesktop(), report=True)
        desktop.enable_feedback(targets=True)
        env = AsyncMock()
        listing = np.full((300, 500, 3), 250, np.uint8)
        cv2.putText(listing, "Form details", (190, 140), 0, 0.7, (20, 20, 20), 2)
        page = listing.copy()
        page[40:190, -12:-4] = 140
        links = [Target("link", 65, y, 95, 15) for y in (50, 100, 150)]
        controls = [Target("button", 60, 60, 80, 26), Target("field", 60, 120, 150, 26)]
        env.exec.side_effect = [
            ExecResult(return_code=0, stdout=encoded(image))
            for image in (listing, page, listing, listing)
        ]
        with patch("potato.targets.detect", side_effect=[links, controls, controls, []]):
            await desktop.run("screenshot", {}, env, 5)
            await desktop.run("click_target", {"frame_id": 1, "target_id": 1}, env, 5)
            self.assertIn("cuộn xuống", desktop.caption())
            for name, args in (
                ("click_target", {"frame_id": 2, "target_id": 1}),
                ("click", {"frame_id": 2, "x": 95, "y": 68}),
                ("press_key", {"key": "Enter"}),
            ):
                self.assertIn("No input sent", await desktop.run(name, args, env, 5))
            self.assertEqual(env.exec.await_count, 2)
            scroll = {"frame_id": 2, "x": 110, "y": 180, "direction": "down", "steps": 3}
            await desktop.run("scroll", scroll, env, 5)
            await desktop.run("click_target", {"frame_id": 3, "target_id": 1}, env, 5)
            self.assertEqual(env.exec.await_count, 4)

    async def test_blank_browser_page_recaptured_without_sending_second_click(self):
        desktop = Desktop(HttpDesktop())
        desktop.enable_feedback(targets=True)
        env = AsyncMock()
        loading = np.full((360, 640, 3), 35, np.uint8)
        document = loading.copy()
        for y in range(105, 275, 30):
            cv2.putText(document, "Policy details", (260, y), 0, .7, (255, 255, 255), 2)
        env.exec.side_effect = [
            ExecResult(return_code=0, stdout=encoded(form())),
            ExecResult(return_code=0, stdout="action-ok:" + encoded(loading)),
            ExecResult(return_code=0, stdout=encoded(document)),
        ]
        await desktop.run("screenshot", {}, env, 10)
        await desktop.run("click_target", {"frame_id": 1, "target_id": 1}, env, 10)
        self.assertEqual(env.exec.await_count, 3)
        self.assertTrue(np.array_equal(desktop.visual.previous, document))
        self.assertEqual(desktop.frame.frame_id, 2)
        self.assertNotIn('{"type": "click"', env.exec.await_args.args[0])

    async def test_back_cannot_immediately_replay_the_same_button(self):
        desktop = Desktop(HttpDesktop())
        desktop.enable_feedback(targets=True)
        env = AsyncMock()
        env.exec.side_effect = [
            ExecResult(return_code=0, stdout=encoded(image))
            for image in [form(), form("saved"), form(), form(), form("list")]
        ]
        await desktop.run("screenshot", {}, env, 10)
        await desktop.run("click_target", {"frame_id": 1, "target_id": 1}, env, 10)
        await desktop.run("press_key", {"key": "Alt+Left"}, env, 10)
        self.assertIn("Do not submit twice", desktop.caption())
        blocked = await desktop.run("click_target", {"frame_id": 3, "target_id": 1}, env, 10)
        self.assertIn("No click sent", blocked)
        blocked = await desktop.run("click", {"frame_id": 3, "x": 100, "y": 90}, env, 10)
        self.assertIn("No click sent", blocked)
        self.assertEqual(env.exec.await_count, 3)
        await desktop.run("screenshot", {}, env, 10)
        blocked = await desktop.run("click_target", {"frame_id": 4, "target_id": 1}, env, 10)
        self.assertIn("No click sent", blocked)
        await desktop.run("click", {"frame_id": 4, "x": 10, "y": 30}, env, 10)
        self.assertEqual(env.exec.await_count, 5)
        self.assertFalse(desktop.visual.returned_to_button)

    def test_missing_optional_dependencies_leave_the_pixel_tools_available(self):
        desktop = Desktop(HttpDesktop())
        with patch.dict(sys.modules, {"cv2": None}):
            sys.modules.pop("potato.visual", None)
            with self.assertWarnsRegex(RuntimeWarning, "requirements-gui"):
                self.assertFalse(desktop.enable_feedback(targets=True))
        self.assertIsNone(desktop.visual)
        self.assertNotIn("click_target", desktop.actions)
        self.assertIn("click", desktop.actions)

    async def test_failed_annotation_drops_ids_without_retrying_the_click(self):
        desktop = Desktop(X11())
        desktop.enable_feedback(targets=True)
        env = AsyncMock()
        env.exec.return_value = ExecResult(return_code=0, stdout=encoded(form()))
        await desktop.run("screenshot", {}, env, 10)
        with patch("potato.targets.detect", side_effect=cv2.error("unavailable")):
            result = await desktop.run("click_target", {"frame_id": 1, "target_id": 1}, env, 10)
        self.assertEqual(result, png(form()))
        self.assertIn("unmarked", desktop.caption())
        self.assertEqual(desktop.visual.targets, [])
        self.assertEqual(env.exec.await_count, 2)

    async def test_x11_target_schema_caption_click_and_invalid_ids(self):
        desktop = Desktop(X11())
        desktop.enable_feedback(targets=True)
        env = AsyncMock()
        screen = encoded(form())
        env.exec.return_value = ExecResult(return_code=0, stdout=screen)
        await desktop.run("screenshot", {}, env, 10)
        self.assertIn("frame_id=1", desktop.caption())
        tools = tool_definitions(False, desktop)
        spec = next(t["function"] for t in tools if t["function"]["name"] == "click_target")
        self.assertEqual(spec["parameters"]["required"], ["frame_id", "target_id"])
        target_ids = desktop.visual.targets
        self.assertTrue(target_ids)
        for target_id in (0, len(target_ids) + 1, True):
            result = await desktop.run(
                "click_target", {"frame_id": 1, "target_id": target_id}, env, 10
            )
            self.assertTrue("target" in result.lower() or "integer" in result.lower())
        result = await desktop.run("click_target", {"frame_id": 99, "target_id": 1}, env, 10)
        self.assertIn("Stale frame. Latest frame_id is 1.", result)
        self.assertEqual(env.exec.await_count, 1)
        target = target_ids[0]
        env.exec.return_value = ExecResult(return_code=0, stdout=screen)
        await desktop.run("click_target", {"frame_id": 1, "target_id": 1}, env, 10)
        command = env.exec.await_args.args[0]
        self.assertIn(f"{target.center[0]} {target.center[1]}", command)

    async def test_http_target_click_uses_http_action_and_raw_failure_invalidates(self):
        desktop = Desktop(HttpDesktop())
        desktop.enable_feedback(targets=True)
        env = AsyncMock()
        screen = encoded(form())
        env.exec.return_value = ExecResult(return_code=0, stdout=screen)
        await desktop.run("screenshot", {}, env, 10)
        self.assertTrue(desktop.visual.targets)
        await desktop.run("click_target", {"frame_id": 1, "target_id": 1}, env, 10)
        command = env.exec.await_args.args[0]
        self.assertIn("/v1/action", command)
        self.assertIn('"type": "click"', command)
        self.assertNotIn('"frame_id"', command)
        env.exec.return_value = ExecResult(return_code=1, stdout="")
        result = await desktop.run("screenshot", {}, env, 10)
        self.assertIn("Screenshot unavailable", result)
        self.assertIsNone(desktop.frame)
        self.assertEqual(desktop.visual.targets, [])
        self.assertEqual(desktop.visual.note, "")

    async def test_python_invalidation_resets_visual_state(self):
        desktop = Desktop(X11())
        desktop.enable_feedback(targets=True)
        desktop.visual.previous = np.zeros((4, 4, 3), np.uint8)
        desktop.visual.note = "old"
        desktop.visual.targets = [object()]
        desktop.invalidate()
        self.assertIsNone(desktop.frame)
        self.assertIsNone(desktop.visual.previous)
        self.assertEqual(desktop.visual.targets, [])
        self.assertEqual(desktop.visual.note, "")
