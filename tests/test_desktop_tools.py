"""Offline tool-boundary checks of a desktop session. No agent loop, browser, Docker or model."""

import base64
import json
import tempfile
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

import cv2
import numpy as np
from fake_browser import FakeBrowser, FakePage, Item, still
from openai.types.chat import ChatCompletion
from potato.desktop import Desktop, desktop_for
from potato.tools import ToolArgumentsError, execute_tool, parse_call, tool_definitions

WEB = "http://gui.local:8000 /app/.gui_token /app/output/answer.json"


def response(name, **args):
    call = {
        "type": "function",
        "id": "id1",
        "function": {"name": name, "arguments": json.dumps(args)},
    }
    return ChatCompletion.model_validate(
        {
            "id": "test",
            "object": "chat.completion",
            "created": 1,
            "model": "fake",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "tool_calls",
                    "message": {"role": "assistant", "tool_calls": [call]},
                }
            ],
        }
    )


class ToolSetTest(TestCase):
    def test_the_browser_session_offers_only_its_own_tools(self):
        desktop = desktop_for(WEB)
        tools = tool_definitions(False, desktop)
        self.assertEqual(
            [item["function"]["name"] for item in tools], ["look", "read_records", "act", "calculate", "save_report", "finish"]
        )
        for name in ("run_shell", "run_python", "read_pdf", "view_image"):
            with self.subTest(name=name), self.assertRaises(ToolArgumentsError):
                parse_call(response(name, path="/app/.gui_token"), desktop=desktop)
        with self.assertRaises(ValueError):
            parse_call(response("look"))

    def test_a_window_session_keeps_the_file_tools(self):
        names = [t["function"]["name"] for t in tool_definitions(False, Desktop("x11"))]
        self.assertTrue({"look", "read_records", "act", "run_python", "view_image", "finish"} <= set(names))
        self.assertNotIn("save_report", names)

    def test_a_step_called_like_a_tool_is_accepted(self):
        call = parse_call(response("click", label="PC-1"), desktop=desktop_for(WEB))
        steps = {"steps": [{"action": "click", "label": "PC-1"}]}
        self.assertEqual((call.function_name, call.arguments), ("act", steps))

    def test_planning_does_not_leak_into_other_sessions(self):
        desktop = Desktop("x11")
        tools = tool_definitions(True, desktop)
        look = tools[0]["function"]["parameters"]
        self.assertIn("plan", look["properties"])
        self.assertNotIn("plan", look["required"])
        self.assertNotIn(
            "plan", tool_definitions(False, desktop)[0]["function"]["parameters"]["properties"]
        )
        self.assertNotIn("look", [t["function"]["name"] for t in tool_definitions(False)])


def window(rows, selected=None):
    image = np.full((800, 1280, 3), 217, np.uint8)
    image[42:260, 20:400] = 255
    for i, row in enumerate(rows):
        color = (0, 0, 0)
        if i == selected:
            image[42 + 20 * i : 62 + 20 * i, 21:399] = (152, 105, 74)
            color = (255, 255, 255)
        cv2.putText(image, row, (24, 57 + 20 * i), 0, 0.42, color, 1)
    cv2.putText(image, "Name  Date  Sign", (24, 37), 0, 0.42, (0, 0, 0), 1)
    return image


class ListTextTest(IsolatedAsyncioTestCase):
    async def show(self, desktop, image, reader):
        with tempfile.TemporaryDirectory() as folder, patch("potato.desktop.run_program", still(image)):
            call = parse_call(response("look"), desktop=desktop)
            feedback, _ = await execute_tool(
                call, AsyncMock(), 60, Path(folder), 3, AsyncMock(), desktop, reader=reader
            )
            return feedback

    async def test_a_new_list_is_read_once_as_text(self):
        rows = [f"Nga {i} 2026-12-{28 + i // 3} {'TR' if i == 2 else 'N'}" for i in range(8)]
        desktop, reader = Desktop("x11"), AsyncMock()
        reader.read_pictures.return_value = "Name | Date | Sign"
        feedback = await self.show(desktop, window(rows), reader)
        self.assertIn("read by another model", feedback[-1]["text"])
        self.assertTrue(feedback[-1]["text"].endswith("Name | Date | Sign"))
        url = reader.read_pictures.await_args.args[0][0]
        data = base64.b64decode(url.removeprefix("data:image/jpeg;base64,"))
        picture = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        self.assertGreater(picture.shape[0], 2 * 8 * 20)  # At twice its size.
        self.assertLess(picture.shape[1], 2 * 420)
        done = [rows[0] + " OK", *rows[1:]]  # One record was decided, another one is selected.
        self.assertNotIn("another model", str(await self.show(desktop, window(done, selected=1), reader)))
        self.assertEqual(reader.read_pictures.await_count, 1)
        # Partial scroll with >=3 unseen rows (even <50% of 8 visible rows) triggers OCR.
        partial = [*rows[3:], "Toan 1 2026-12-01 D", "Toan 2 2026-12-02 TR", "Toan 3 2026-12-03 N"]
        self.assertIn("another model", str(await self.show(desktop, window(partial), reader)))
        self.assertEqual(reader.read_pictures.await_count, 2)
        await self.show(desktop, window([f"Request {i} 3 days" for i in range(5)]), reader)
        self.assertEqual(reader.read_pictures.await_count, 3)

    async def test_short_lists_and_unreadable_ones_add_nothing(self):
        reader = AsyncMock()
        reader.read_pictures.return_value = ""
        self.assertNotIn("another model", str(await self.show(Desktop("x11"), window(["A 1", "B 2"]), reader)))
        reader.read_pictures.assert_not_awaited()
        self.assertNotIn("another model", str(await self.show(Desktop("x11"), window(list("ABCDE")), reader)))


class ExecuteTest(IsolatedAsyncioTestCase):
    async def execute(self, run_program, desktop, name, **args):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, env = Path(folder.name), AsyncMock()
        call = parse_call(response(name, **args), desktop=desktop, planning=True)
        with patch("potato.desktop.run_program", run_program):
            return await execute_tool(call, env, 60, self.folder, 3, AsyncMock(), desktop)

    async def test_pictures_go_to_files_and_to_the_model_but_not_into_the_record(self):
        browser = FakeBrowser({"start": FakePage([Item("text", 60, 60, "Vouchers"), Item("button", 60, 120, "Save")])})
        feedback, observation = await self.execute(
            browser.run_program, desktop_for(WEB), "look", plan="Read the totals"
        )
        picture = next(part for part in feedback if part["type"] == "image_url")
        data = picture["image_url"]["url"].split(",", 1)[1]
        self.assertNotIn(data[:200], observation.model_dump_json())
        files = [part.source.path for part in observation.content if part.type == "image"]
        self.assertTrue(files)
        self.assertTrue(all((self.folder / name).read_bytes().startswith(b"\x89PNG") for name in files))
        self.assertIn("Pink numbers - buttons: 1", str(feedback))
        self.assertNotIn("Read the totals", str(feedback))

    async def test_an_error_is_plain_feedback(self):
        image = np.full((800, 1280, 3), 217, np.uint8)
        image[100:104, 100:900] = 0
        feedback, observation = await self.execute(
            still(image), Desktop("x11"), "act", plan="p", steps=[{"action": "click", "mark": 7}]
        )
        self.assertIn("uses number 7, which is not on the latest pictures", str(feedback))
        self.assertIn("Nothing was done", str(observation.content))
