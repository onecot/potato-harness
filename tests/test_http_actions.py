"""V2b.2 mappings for the verified HTTP desktop contract."""

import json
import shlex
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from harbor.environments.base import ExecResult
from potato.desktop import X11, Desktop, Frame
from potato.desktop_http import HttpDesktop

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="


class VerifiedHttpTest(IsolatedAsyncioTestCase):
    def test_schema_matches_each_backend_and_keeps_scroll_portable(self):
        def fields(backend):
            return {
                item["function"]["name"]: item["function"]["parameters"]
                for item in Desktop(backend).definitions()
            }

        http, x11 = fields(HttpDesktop()), fields(X11())
        self.assertEqual(http["scroll"], x11["scroll"])
        self.assertEqual(
            set(http["scroll"]["required"]), {"frame_id", "x", "y", "direction", "steps"}
        )
        self.assertEqual(
            set(http["press_key"]["properties"]["key"]["enum"]), {"Ctrl+A", "Tab", "Enter"}
        )
        self.assertIn("Escape", x11["press_key"]["properties"]["key"]["enum"])
        self.assertEqual(http["type_text"]["properties"]["text"]["maxLength"], 2000)
        self.assertEqual(x11["type_text"]["properties"]["text"]["maxLength"], 1000)

    def test_wire_payloads(self):
        http = HttpDesktop()
        point = {"x": 90, "y": 17}
        text = "Xin chào\nViệt Nam ' & $(echo hello)"
        for name, args, expected in (
            ("click", point, {"type": "click", **point}),
            ("type_text", {"text": text}, {"type": "type", "text": text}),
            ("press_key", {"key": "Ctrl+A"}, {"type": "key", "keys": ["ctrl", "a"]}),
            ("press_key", {"key": "Tab"}, {"type": "key", "keys": ["Tab"]}),
            ("press_key", {"key": "Enter"}, {"type": "key", "keys": ["Enter"]}),
            (
                "scroll",
                {**point, "direction": "up", "steps": 1},
                {"type": "scroll", **point, "dy": -1},
            ),
            (
                "scroll",
                {**point, "direction": "down", "steps": 2},
                {"type": "scroll", **point, "dy": 2},
            ),
        ):
            with self.subTest(name=name, args=args):
                argv = shlex.split(http.command(name, args))
                self.assertEqual(len(argv), 6)
                self.assertEqual(json.loads(argv[-1]), expected)

    async def test_scroll_rejects_invalid_target_before_dispatch_on_both_backends(self):
        env = AsyncMock()
        point = {"frame_id": 2, "x": 1279, "y": 719, "direction": "up", "steps": 1}
        for backend in (HttpDesktop(), X11()):
            desktop = Desktop(backend)
            desktop.frame = Frame(2, 1280, 720)
            for change in (
                {"x": 1280},
                {"y": 720},
                {"frame_id": 1},
                {"steps": True},
                {"steps": 11},
            ):
                result = await desktop.run("scroll", {**point, **change}, env, 5)
                self.assertIsInstance(result, str)
            env.exec.assert_not_awaited()
            env.exec.return_value = ExecResult(return_code=0, stdout=PNG)
            self.assertIsInstance(await desktop.run("scroll", point, env, 5), bytes)
            env.exec.assert_awaited_once()
            env.exec.reset_mock()

    async def test_http_accepts_line_breaks_but_rejects_unverified_keys_and_controls(self):
        env = AsyncMock()
        env.exec.return_value = ExecResult(return_code=0, stdout=PNG)
        desktop = Desktop(HttpDesktop())
        desktop.frame = Frame(1, 1280, 720)
        for text in ("abc\tdef", "a\x00b", "a\rb", "a" * 2001):
            await desktop.run("type_text", {"text": text}, env, 5)
        await desktop.run("press_key", {"key": "Escape"}, env, 5)
        env.exec.assert_not_awaited()
        result = await desktop.run("type_text", {"text": "Họ tên\nĐịa chỉ"}, env, 5)
        self.assertIsInstance(result, bytes)
        env.exec.assert_awaited_once()
