"""Offline tool-boundary checks of a desktop session. No agent loop, browser, Docker or model."""

import json
import tempfile
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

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
