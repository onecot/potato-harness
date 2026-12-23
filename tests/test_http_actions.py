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
    async def test_cannot_close_initial_tab_or_replay_close_after_lost_capture(self):
        desktop = Desktop(HttpDesktop())
        env = AsyncMock()
        env.exec.side_effect = [
            ExecResult(return_code=0, stdout=PNG),
            ExecResult(return_code=0, stdout="action-ok:" + PNG),
            ExecResult(return_code=1, stdout="action-ok:"),
            ExecResult(return_code=0, stdout=PNG),
        ]
        close = {"key": "Ctrl+W"}
        await desktop.run("screenshot", {}, env, 5)
        self.assertIn("not sent", await desktop.run("press_key", close, env, 5))
        await desktop.run("click", {"frame_id": 1, "x": 0, "y": 0}, env, 5)
        self.assertIn("capture failed", await desktop.run("press_key", close, env, 5))
        await desktop.run("screenshot", {}, env, 5)
        self.assertIn("not sent", await desktop.run("press_key", close, env, 5))
        self.assertEqual(env.exec.await_count, 4)

    async def test_only_verified_report_writes_update_the_reminder(self):
        self.assertIsNone(Desktop(HttpDesktop()).report_status)
        desktop = Desktop(HttpDesktop(), report=True)
        env = AsyncMock()
        env.exec.side_effect = [
            ExecResult(return_code=1),
            ExecResult(return_code=0),
            TimeoutError(),
        ]
        first = {"report": {"items": ["Đã lưu"]}}
        await desktop.run("save_report", first, env, 5)
        self.assertEqual(desktop.report_status, "")
        await desktop.run("save_report", first, env, 5)
        self.assertEqual(json.loads(desktop.report_status), first["report"])
        await desktop.run("save_report", {"report": {}}, env, 5)
        self.assertEqual(json.loads(desktop.report_status), first["report"])

    async def test_acknowledged_action_is_not_retried_when_capture_fails(self):
        env = AsyncMock()
        desktop = Desktop(HttpDesktop())
        desktop.frame = Frame(1, 1280, 720)
        env.exec.side_effect = [
            ExecResult(return_code=0, stdout="action-ok:" + PNG),
            ExecResult(return_code=1, stdout="action-ok:", stderr="private"),
        ]
        args = {"key": "Enter"}
        self.assertIsInstance(await desktop.run("press_key", args, env, 5), bytes)
        error = await desktop.run("press_key", args, env, 5)
        self.assertIn("accepted the action", error)
        self.assertNotIn("private", error)
        self.assertIsNone(desktop.frame)
        self.assertEqual(await desktop.run("press_key", args, env, 5), "Call screenshot first.")
        self.assertEqual(env.exec.await_count, 2)
        self.assertIn("&& printf 'action-ok:' &&", env.exec.await_args.args[0])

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
            set(http["press_key"]["properties"]["key"]["enum"]),
            {
                "Ctrl+A",
                "Ctrl+S",
                "Tab",
                "Enter",
                "Backspace",
                "Delete",
                "Escape",
                "Space",
                "Up",
                "Down",
                "Left",
                "Right",
                "Home",
                "End",
                "PageUp",
                "PageDown",
                "Shift+Tab",
                "Alt+Left",
                "Ctrl+W",
            },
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
            ("press_key", {"key": "Ctrl+S"}, {"type": "key", "keys": ["ctrl", "s"]}),
            ("press_key", {"key": "Down"}, {"type": "key", "keys": ["Down"]}),
            ("press_key", {"key": "Backspace"}, {"type": "key", "keys": ["BackSpace"]}),
            ("press_key", {"key": "Tab"}, {"type": "key", "keys": ["Tab"]}),
            ("press_key", {"key": "Enter"}, {"type": "key", "keys": ["Enter"]}),
            ("press_key", {"key": "Alt+Left"}, {"type": "key", "keys": ["alt", "Left"]}),
            ("press_key", {"key": "Ctrl+W"}, {"type": "key", "keys": ["ctrl", "w"]}),
            ("press_key", {"key": "PageDown"}, {"type": "key", "keys": ["Page_Down"]}),
            ("press_key", {"key": "Shift+Tab"}, {"type": "key", "keys": ["shift", "Tab"]}),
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
        await desktop.run("press_key", {"key": "F12"}, env, 5)
        env.exec.assert_not_awaited()
        result = await desktop.run("type_text", {"text": "Họ tên\nĐịa chỉ"}, env, 5)
        self.assertIsInstance(result, bytes)
        env.exec.assert_awaited_once()
