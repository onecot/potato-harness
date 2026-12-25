"""The program that runs in the task container, against an in-memory desktop service."""

import base64
import contextlib
import io
import json
import shlex
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from harbor.environments.base import ExecResult
from potato.desktop_io import run_program

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
CLICK = ["act", {"type": "click", "x": 10, "y": 20}]


class CommandTest(IsolatedAsyncioTestCase):
    async def command(self, kind, ops):
        env = AsyncMock()
        env.exec.return_value = ExecResult(return_code=0, stdout="")
        await run_program(kind, ops, env, 9)
        self.assertEqual(env.exec.await_args.kwargs, {"timeout_sec": 9})
        return shlex.split(env.exec.await_args.args[0])

    def play(self, command, answers, status=200):
        """Run the container program with fake answers. Returns (requests, output lines)."""
        output = io.StringIO()
        with (
            patch("sys.argv", ["-c", *command[4:]]),
            patch("pathlib.Path.read_text", return_value="fake-token\n"),
            patch("http.client.HTTPConnection") as connection,
            patch("time.sleep"),
            contextlib.redirect_stdout(output),
            contextlib.suppress(SystemExit),
        ):
            answer = connection.return_value.getresponse.return_value
            answer.status = status
            answer.read.side_effect = answers
            exec(command[3], {})  # noqa: S102 - our own program
            self.assertTrue(all(call.args[:2] == ("gui.local", 8000) for call in connection.call_args_list))
        return connection.return_value.request.call_args_list, output.getvalue().splitlines()

    async def test_actions_and_screenshots_come_back_in_order(self):
        text = ["act", {"type": "type", "text": "Đã duyệt"}]
        command = await self.command("http", [text, ["shot", 0, 0]])
        self.assertEqual(command[:3], ["python3", "-I", "-c"])
        requests, lines = self.play(command, [b'{"ok":true}', base64.b64decode(PNG)])
        self.assertEqual(requests[0].args[:2], ("POST", "/v1/action"))
        self.assertEqual(json.loads(requests[0].args[2]), text[1])
        self.assertEqual(requests[0].args[3]["Authorization"], "Bearer fake-token")
        self.assertEqual(requests[1].args[:2], ("GET", "/v1/screenshot"))
        self.assertEqual(lines, ["ok ", "png " + PNG])
        self.assertNotIn("fake-token", "".join(lines))

    async def test_nothing_follows_an_action_that_was_not_acknowledged(self):
        command = await self.command("http", [CLICK, CLICK, ["shot", 0, 0]])
        for body in (b'{"ok":false}', b'{"ok":"true"}', b"{}", b"not json"):
            with self.subTest(body=body):
                requests, lines = self.play(command, [body])
                self.assertEqual((len(requests), lines), (1, []))


    async def test_a_redirect_or_an_error_page_is_never_a_result(self):
        command = await self.command("http", [["shot", 0, 0], CLICK])
        for status in (302, 401, 500):
            with self.subTest(status=status):
                requests, lines = self.play(command, [base64.b64decode(PNG)] * 9, status)
                self.assertEqual(lines, [])
                self.assertTrue(all(request.args[1] == "/v1/screenshot" for request in requests))


class ResultTest(IsolatedAsyncioTestCase):
    async def test_a_lost_answer_keeps_what_was_acknowledged(self):
        env = AsyncMock()
        env.exec.return_value = ExecResult(return_code=1, stdout=f"ok \npng {PNG}\nok \n", stderr="Bearer PRIVATE")
        result = await run_program("http", [CLICK, ["shot", 0, 0], CLICK, CLICK], env, 9)
        self.assertEqual((result.ok, result.acknowledged, len(result.images)), (False, 2, 1))

    async def test_failures_never_raise(self):
        for failure in (TimeoutError("slow"), RuntimeError("gone"), ExecResult(return_code=0, stdout="png %%%")):
            with self.subTest(failure=failure):
                env = AsyncMock()
                env.exec.side_effect = [failure]
                self.assertFalse((await run_program("x11", [["shot", 0, 0]], env, 9)).ok)
