"""Offline tests for the X11 and HTTP desktop backends."""

import base64
import json
import shlex
import struct
import zlib
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock

from harbor.environments.base import ExecResult
from potato.desktop import KEYS, X11, Desktop, Frame, decode_screen, desktop_for
from potato.desktop_http import MAX_SCREEN_BYTES, HttpDesktop

PREFIX = "DISPLAY=:99 LC_ALL=C.UTF-8 "


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png(width: int, height: int) -> bytes:
    raw = (b"\x00" + b"\x00" * (width * 3)) * height
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + _chunk(b"IDAT", zlib.compress(raw))
        + _chunk(b"IEND", b"")
    )


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def shot(width: int, height: int, *, stderr: str | None = None) -> ExecResult:
    return ExecResult(return_code=0, stdout=b64(png(width, height)) + "\n", stderr=stderr)


class X11CommandTest(TestCase):
    def test_keys_scroll_and_unsupported(self):
        for key, mapped in KEYS.items():
            with self.subTest(key=key):
                command = X11().command("press_key", {"key": key})
                self.assertEqual(
                    shlex.split(command[len(PREFIX) :]),
                    ["xdotool", "key", "--clearmodifiers", mapped],
                )
        for direction, steps, button in [("up", 2, "4"), ("down", 10, "5")]:
            with self.subTest(direction=direction):
                command = X11().command(
                    "scroll", {"x": 12, "y": 34, "direction": direction, "steps": steps}
                )
                self.assertEqual(
                    shlex.split(command[len(PREFIX) :]),
                    [
                        "xdotool",
                        "mousemove",
                        "12",
                        "34",
                        "click",
                        "--repeat",
                        str(steps),
                        "--delay",
                        "100",
                        button,
                    ],
                )
        with self.assertRaises(ValueError):
            X11().command("double_click", {})


class DecodeScreenTest(TestCase):
    def test_valid_and_corrupt_pngs(self):
        image = png(4, 3)
        self.assertEqual(decode_screen(b64(image)), (image, 4, 3))

        def resized(width: int, height: int) -> str:
            data = bytearray(image)
            struct.pack_into(">II", data, 16, width, height)
            return b64(bytes(data))

        bad = {
            "empty": "",
            "bad-b64": "%%%",
            "short": b64(b"too short"),
            "no-iend": b64(image[:-12]),
            "truncated": b64(image[:-1]),
            "oversize": "A" * (4 * ((MAX_SCREEN_BYTES + 2) // 3) + 4),
            "zero-width": resized(0, 3),
            "wide": resized(8193, 3),
            "too-many-pixels": resized(5000, 5000),
        }
        for label, value in bad.items():
            with self.subTest(label=label), self.assertRaises(ValueError):
                decode_screen(value)


class X11DesktopTest(IsolatedAsyncioTestCase):
    async def test_x11_screenshot_click_unicode_typing_keys_scroll_and_frames(self):
        desktop = Desktop(X11())
        env = AsyncMock()
        env.exec.side_effect = [
            shot(w, h, stderr="MOCK-STDERR")
            for w, h in [(320, 200), (321, 201), (322, 202), (323, 203), (324, 204)]
        ]
        capture = X11().command("screenshot", {})

        image = await desktop.run("screenshot", {}, env, 15)
        self.assertEqual(image, png(320, 200))
        self.assertEqual(desktop.frame, Frame(1, 320, 200))
        self.assertEqual(desktop.frame.caption(), "frame_id=1, 320x200 pixels, origin top left.")
        self.assertEqual(env.exec.await_args.kwargs, {"timeout_sec": 15})

        image = await desktop.run("click", {"frame_id": 1, "x": 10, "y": 20}, env, 15)
        self.assertEqual(image, png(321, 201))
        self.assertEqual(desktop.frame, Frame(2, 321, 201))
        command = env.exec.await_args.args[0]
        action, delay, capture_part = command.split(" && ")
        self.assertEqual(action, X11().command("click", {"x": 10, "y": 20}) + " >/dev/null")
        self.assertEqual(delay, "sleep 0.3")
        self.assertEqual(capture_part, capture)
        self.assertNotIn("frame_id", command)

        text = "Xin chào; $(touch /tmp/pwn) `echo $HOME` & ' \" | > out"
        image = await desktop.run("type_text", {"text": text}, env, 15)
        self.assertEqual(image, png(322, 202))
        self.assertEqual(desktop.frame, Frame(3, 322, 202))
        action = env.exec.await_args.args[0].split(" && ")[0].removesuffix(" >/dev/null")
        self.assertTrue(action.startswith(PREFIX))
        self.assertEqual(
            shlex.split(action[len(PREFIX) :]),
            ["xdotool", "type", "--clearmodifiers", "--delay", "20", "--", text],
        )

        image = await desktop.run("press_key", {"key": "Ctrl+A"}, env, 15)
        self.assertEqual(image, png(323, 203))
        self.assertEqual(desktop.frame, Frame(4, 323, 203))
        action = env.exec.await_args.args[0].split(" && ")[0].removesuffix(" >/dev/null")
        self.assertEqual(action, X11().command("press_key", {"key": "Ctrl+A"}))

        image = await desktop.run(
            "scroll", {"frame_id": 4, "x": 30, "y": 40, "direction": "down", "steps": 4}, env, 15
        )
        self.assertEqual(image, png(324, 204))
        self.assertEqual(desktop.frame, Frame(5, 324, 204))
        action = env.exec.await_args.args[0].split(" && ")[0].removesuffix(" >/dev/null")
        self.assertEqual(
            action, X11().command("scroll", {"x": 30, "y": 40, "direction": "down", "steps": 4})
        )
        self.assertEqual(env.exec.await_count, 5)

    async def test_rejects_stale_out_of_bounds_invalid_and_unsupported(self):
        desktop = Desktop(X11())
        env = AsyncMock()
        env.exec.side_effect = [shot(100, 80), shot(101, 81)]
        await desktop.run("screenshot", {}, env, 5)
        await desktop.run("screenshot", {}, env, 5)
        self.assertEqual(desktop.frame, Frame(2, 101, 81))

        fresh = Desktop(X11())
        result = await fresh.run("click", {"frame_id": 1, "x": 0, "y": 0}, env, 5)
        self.assertEqual(result, "Call screenshot first.")

        cases = [
            ("click", {"frame_id": 1, "x": 0, "y": 0}, "Stale frame"),
            ("click", {"frame_id": 2, "x": 101, "y": 0}, "Coordinates outside"),
            ("click", {"frame_id": 2, "x": 0, "y": 81}, "Coordinates outside"),
            ("click", {"frame_id": 2, "x": 0, "y": 0, "extra": 1}, "Expected arguments"),
            (
                "scroll",
                {"frame_id": 1, "x": 0, "y": 0, "direction": "down", "steps": 1},
                "Stale frame",
            ),
            (
                "scroll",
                {"frame_id": 2, "x": 101, "y": 0, "direction": "down", "steps": 1},
                "Coordinates outside",
            ),
            ("press_key", {"key": "Nope"}, "Unsupported key"),
            ("type_text", {"text": "a\nb"}, "Use printable text"),
            ("type_text", {"text": ""}, "Use printable text"),
            ("double_click", {}, "Unsupported desktop action"),
        ]
        for name, args, expected in cases:
            with self.subTest(name=name, args=args):
                result = await desktop.run(name, args, env, 5)
                self.assertIn(expected, result)
        self.assertEqual(env.exec.await_count, 2)

    async def test_no_retry_or_stderr_leak_after_uncertain_result(self):
        for failure in (
            TimeoutError("slow"),
            ExecResult(return_code=0, stdout="not-base64", stderr="Bearer PRIVATE"),
            ExecResult(return_code=1, stdout="PRIVATE", stderr="Bearer PRIVATE"),
        ):
            with self.subTest(failure=failure):
                desktop = Desktop(X11())
                env = AsyncMock()
                env.exec.side_effect = [shot(10, 10), failure]
                await desktop.run("screenshot", {}, env, 5)
                args = {"frame_id": 1, "x": 1, "y": 1}
                error = await desktop.run("click", args, env, 5)
                self.assertIn("Outcome unknown", error)
                self.assertNotIn("PRIVATE", error)
                self.assertIsNone(desktop.frame)
                self.assertEqual(await desktop.run("click", args, env, 5), "Call screenshot first.")
                self.assertEqual(env.exec.await_count, 2)


class HttpDesktopTest(IsolatedAsyncioTestCase):
    async def test_disabled_actions_and_missing_support(self):
        http = HttpDesktop({})
        self.assertEqual(http.actions, ("screenshot",))
        desktop = Desktop(http)
        self.assertEqual(desktop.actions, ("screenshot",))
        self.assertEqual(
            [tool["function"]["name"] for tool in desktop.definitions()], ["screenshot"]
        )
        env = AsyncMock()
        for name, args in [
            ("click", {"frame_id": 1, "x": 0, "y": 0}),
            ("save_report", {"report": {"ok": True}}),
        ]:
            with self.subTest(name=name):
                result = await desktop.run(name, args, env, 5)
                self.assertEqual(result, "Unsupported desktop action. No command sent.")
        self.assertEqual(env.exec.await_count, 0)

    async def test_injected_encoder_shared_flow(self):
        # Fictional wire names for a mock service, not the competition API.
        http = HttpDesktop(
            {
                "click": lambda args: {"col": args["x"], "row": args["y"]},
                "type_text": lambda args: {"literal": args["text"]},
                "scroll": lambda args: {
                    "delta": args["steps"] * (1 if args["direction"] == "down" else -1)
                },
                "press_key": lambda args: {"code": {"Enter": "RETURN"}[args["key"]]},
            }
        )
        desktop = Desktop(http)
        env = AsyncMock()
        env.exec.return_value = shot(200, 100)
        await desktop.run("screenshot", {}, env, 9)
        self.assertEqual(desktop.frame, Frame(1, 200, 100))
        first = shlex.split(env.exec.await_args.args[0])
        self.assertIn("/app/.gui_token", first[3])
        self.assertEqual(first[4:], [str(MAX_SCREEN_BYTES)])
        for name, args, expected in (
            ("click", {"frame_id": 1, "x": 5, "y": 6}, {"col": 5, "row": 6}),
            ("type_text", {"text": "Nhà cung cấp"}, {"literal": "Nhà cung cấp"}),
            ("press_key", {"key": "Enter"}, {"code": "RETURN"}),
            (
                "scroll",
                {"frame_id": 4, "x": 1, "y": 2, "direction": "up", "steps": 2},
                {"delta": -2},
            ),
        ):
            image = await desktop.run(name, args, env, 9)
            self.assertEqual(image, png(200, 100))
            command = shlex.split(env.exec.await_args.args[0])
            self.assertEqual(json.loads(command[5]), expected)
        self.assertEqual(desktop.frame.frame_id, 5)
        result = await desktop.run("press_key", {"key": "Tab"}, env, 9)
        self.assertIn("Unsupported conversion", result)
        self.assertEqual(env.exec.await_count, 5)

    async def test_save_report_fixed_path_validation_and_stderr_redaction(self):
        desktop = Desktop(HttpDesktop(), report=True)
        self.assertIn("save_report", desktop.actions)
        self.assertEqual(
            [tool["function"]["name"] for tool in desktop.definitions()],
            ["screenshot", "click", "type_text", "press_key", "scroll", "save_report"],
        )
        env = AsyncMock()
        report = {"ok": True, "label": "đầu ra"}
        env.exec.return_value = ExecResult(return_code=0, stdout="", stderr="Bearer PRIVATE-STDERR")
        result = await desktop.run("save_report", {"report": report}, env, 7)
        self.assertEqual(result, "Report saved and read back.")
        self.assertNotIn("PRIVATE", result)
        args = shlex.split(env.exec.await_args.args[0])
        self.assertEqual(args[:3], ["python3", "-I", "-c"])
        self.assertIn("pathlib.Path('/app/output/answer.json')", args[3])
        self.assertEqual(json.loads(args[4]), report)
        self.assertIn("đầu ra", args[4])
        self.assertEqual(env.exec.await_args.kwargs, {"timeout_sec": 7})

        env.exec.reset_mock()
        env.exec.return_value = ExecResult(return_code=1, stdout="", stderr="Bearer PRIVATE-STDERR")
        result = await desktop.run("save_report", {"report": report}, env, 7)
        self.assertEqual(result, "Report write failed.")
        self.assertNotIn("PRIVATE", result)

        env.exec.reset_mock()
        env.exec.side_effect = TimeoutError("Bearer PRIVATE-STDERR")
        result = await desktop.run("save_report", {"report": report}, env, 7)
        self.assertEqual(result, "Report could not be confirmed.")
        self.assertNotIn("PRIVATE", result)

        env.exec.reset_mock()
        env.exec.side_effect = None
        env.exec.return_value = ExecResult(return_code=0, stdout="")
        for args_value, expected in [
            ({"report": []}, "Expected one report object."),
            ({"report": report, "path": "/tmp/x"}, "Expected one report object."),
            ({"report": {"blob": "x" * 65537}}, "Report exceeds 64 KiB."),
        ]:
            with self.subTest(args=args_value):
                result = await desktop.run("save_report", args_value, env, 7)
                self.assertEqual(result, expected)
                self.assertEqual(env.exec.await_count, 0)

    async def test_http_failure_hides_mock_stderr(self):
        desktop = Desktop(HttpDesktop())
        env = AsyncMock()
        env.exec.return_value = ExecResult(
            return_code=1, stdout="PRIVATE-STDOUT", stderr="Bearer PRIVATE-STDERR"
        )
        result = await desktop.run("screenshot", {}, env, 5)
        self.assertEqual(result, "Screenshot unavailable. Check the desktop before continuing.")
        self.assertNotIn("PRIVATE", result)
        self.assertIsNone(desktop.frame)


class DesktopForTest(TestCase):
    def test_markers_routing_and_report_flag(self):
        desktop = desktop_for("Open the app with DISPLAY=:99 and type.")
        self.assertIsInstance(desktop.backend, X11)
        self.assertEqual(
            desktop.actions, ("screenshot", "click", "type_text", "press_key", "scroll")
        )
        self.assertNotIn("save_report", desktop.actions)
        for instruction in [
            "Use DISPLAY=:990 instead.",
            "Use DISPLAY=:99.5 instead.",
            "Use MY_DISPLAY=:99 instead.",
        ]:
            with self.subTest(instruction=instruction):
                self.assertIsNone(desktop_for(instruction))

        base = "Open http://gui.local:8000/ with /app/.gui_token."
        desktop = desktop_for(base)
        self.assertIsInstance(desktop.backend, HttpDesktop)
        self.assertEqual(
            desktop.actions, ("screenshot", "click", "type_text", "press_key", "scroll")
        )
        self.assertNotIn("save_report", desktop.actions)
        desktop = desktop_for(base + " Save `/app/output/answer.json`.")
        self.assertIn("save_report", desktop.actions)
        self.assertIsInstance(
            desktop_for("Use `http://gui.local:8000` with `/app/.gui_token`.").backend, HttpDesktop
        )

        for instruction in [
            "Open http://gui.local:8000/ without token.",
            "Token is /app/.gui_token but no desktop URL.",
            "Open http://gui.local:8000.evil/ with /app/.gui_token.",
        ]:
            with self.subTest(instruction=instruction):
                self.assertIsNone(desktop_for(instruction))
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            desktop_for("Use DISPLAY=:99 with http://gui.local:8000/ and /app/.gui_token.")
