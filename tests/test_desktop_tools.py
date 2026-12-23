"""Offline tool-boundary checks. No agent loop, browser, Docker or model."""

import base64
import json
import tempfile
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock

from harbor.environments.base import ExecResult
from openai.types.chat import ChatCompletion
from potato.context import request_messages
from potato.desktop import X11, Desktop, desktop_for
from potato.tools import execute_tool, parse_call, tool_definitions

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="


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


class DesktopToolTest(IsolatedAsyncioTestCase):
    async def test_screenshot_ignores_echoed_output_fields_only_for_capture(self):
        for desktop in (Desktop(X11()), desktop_for("http://gui.local:8000 /app/.gui_token")):
            env = AsyncMock()
            env.exec.return_value = ExecResult(return_code=0, stdout=PNG)
            supplied = {"frame_id": "old", "native_image_bytes": "unused", "path": "/tmp/ignore"}
            call = parse_call(response("screenshot", **supplied), desktop=desktop)
            with tempfile.TemporaryDirectory() as folder:
                feedback, _ = await execute_tool(
                    call, env, 10, Path(folder), 3, AsyncMock(), desktop
                )
            self.assertIn("frame_id=1", feedback[1]["text"])
            self.assertEqual(call.arguments, supplied)
            env.exec.assert_awaited_once_with(
                desktop.backend.command("screenshot", {}), timeout_sec=10
            )

    def test_error_streak_resets_on_change_or_success(self):
        desktop = Desktop(X11())
        self.assertEqual(desktop.observe("click", "stale"), 1)
        self.assertEqual(desktop.observe("click", "stale"), 2)
        self.assertEqual(desktop.observe("click", "outside"), 1)
        self.assertEqual(desktop.observe("scroll", "outside"), 1)
        self.assertEqual(desktop.observe("scroll", [{"type": "image_url"}]), 0)
        self.assertEqual(desktop.observe("scroll", "outside"), 1)
        self.assertEqual(desktop.observe("run_python", "outside"), 0)

    def test_http_only_offers_supported_actions_and_fixed_report(self):
        desktop = desktop_for("http://gui.local:8000 /app/.gui_token /app/output/answer.json")
        tools = tool_definitions(False, desktop)
        self.assertEqual(
            [item["function"]["name"] for item in tools],
            ["screenshot", "click", "type_text", "press_key", "scroll", "save_report", "finish"],
        )
        for name in ("run_shell", "run_python", "read_pdf", "view_image"):
            with self.assertRaises(ValueError):
                parse_call(response(name, path="/app/.gui_token"), desktop=desktop)
        with self.assertRaises(ValueError):
            parse_call(response("screenshot"))

    def test_planning_does_not_leak_into_other_sessions(self):
        desktop = Desktop(X11())
        tools = tool_definitions(True, desktop)
        self.assertIn("plan", tools[0]["function"]["parameters"]["required"])
        self.assertNotIn(
            "plan", tool_definitions(False, desktop)[0]["function"]["parameters"]["properties"]
        )
        self.assertNotIn("screenshot", [t["function"]["name"] for t in tool_definitions(False)])

    async def test_screen_caption_survives_feedback_and_plan_is_never_executed(self):
        env = AsyncMock()
        env.exec.return_value = ExecResult(return_code=0, stdout=PNG)
        desktop = Desktop(X11())
        answer = response("screenshot", plan="Read the totals")
        call = parse_call(answer, desktop=desktop, planning=True)
        with tempfile.TemporaryDirectory() as folder:
            feedback, observation = await execute_tool(
                call, env, 10, Path(folder), 3, AsyncMock(), desktop
            )
            self.assertNotIn("Read the totals", env.exec.await_args.args[0])
            self.assertIn(PNG, feedback[0]["image_url"]["url"])
            self.assertNotIn(PNG, observation.model_dump_json())
            self.assertEqual(
                (Path(folder) / observation.content[0].source.path).read_bytes(),
                base64.b64decode(PNG),
            )
            self.assertIn("frame_id=1", observation.content[1].text)
            history = [
                {"role": "system", "content": "Use screenshot"},
                {"role": "user", "content": "Read the invoice"},
                answer.choices[0].message.model_dump(exclude_none=True),
                {"role": "tool", "tool_call_id": "id1", "content": feedback},
            ]
            messages = request_messages(history, 2, planning=True, desktop=True)
            self.assertIn("frame_id=1", messages[-1]["content"][1]["text"])
            self.assertIn("Read the totals", messages[-1]["content"][-1]["text"])
            self.assertNotIn("run_python", messages[-1]["content"][-1]["text"])


class HttpTransportTest(TestCase):
    """Run the small HTTP adapter script against an in-memory fake server only."""

    def run_request(self, name, args, status=200, body=b'{"ok":true,"step":1}'):
        import io
        import shlex
        from contextlib import redirect_stdout
        from unittest.mock import patch

        from potato.desktop_http import HttpDesktop

        backend = HttpDesktop()
        argv = shlex.split(backend.command(name, args))
        output = io.StringIO()
        with (
            patch("sys.argv", ["-c", *argv[4:]]),
            patch("pathlib.Path.read_text", return_value="fake-token\n"),
            patch("http.client.HTTPConnection") as connection,
            redirect_stdout(output),
        ):
            client = connection.return_value
            reply = client.getresponse.return_value
            reply.status = status
            reply.read.return_value = base64.b64decode(PNG) if name == "screenshot" else body
            exec(argv[3], {})  # noqa: S102
            connection.assert_called_once_with("gui.local", 8000, timeout=10)
            self.assertEqual(client.request.call_count, 1)
        return client.request.call_args, output.getvalue().strip()

    def test_get_and_post_are_scoped_to_desktop(self):
        request, output = self.run_request("screenshot", {})
        self.assertEqual(request.args, ("GET", "/v1/screenshot"))
        self.assertEqual(request.kwargs["headers"]["Authorization"], "Bearer fake-token")
        self.assertEqual(output, PNG)
        request, output = self.run_request("type_text", {"text": "Đã duyệt"})
        self.assertEqual(request.args[:2], ("POST", "/v1/action"))
        self.assertEqual(json.loads(request.args[2]), {"type": "type", "text": "Đã duyệt"})
        self.assertEqual(output, "")

    def test_post_needs_positive_acknowledgement_even_on_http_200(self):
        for body in (b'{"ok":false}', b'{"ok":"true"}', b"{}", b"not json"):
            with self.subTest(body=body), self.assertRaises(SystemExit):
                self.run_request("click", {"x": 10, "y": 20}, body=body)

    def test_no_redirect_to_another_host(self):
        with self.assertRaises(SystemExit):
            self.run_request("screenshot", {}, status=302)
