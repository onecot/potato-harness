"""Bounded PDF rendering and exact file-copy fixtures."""

import asyncio
import json
import shlex
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import cv2
import numpy as np
from harbor.environments.base import ExecResult
from harbor.models.trajectories import ToolCall
from potato.tools import (
    ToolArgumentsError,
    copy_files,
    execute_tool,
    parse_call,
    read_pdf,
)


async def run_local(command: str, timeout_sec: int = 10) -> ExecResult:
    proc = await asyncio.create_subprocess_shell(
        command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout_sec)
    return ExecResult(
        return_code=proc.returncode or 0,
        stdout=out.decode("utf-8"),
        stderr=err.decode("utf-8"),
    )


def executable(folder: Path, name: str, source: str) -> None:
    path = folder / name
    path.write_text("#!/usr/bin/env python3\n" + source, encoding="utf-8")
    path.chmod(0o755)


class ReadPdfTest(unittest.IsolatedAsyncioTestCase):
    async def test_text_pagination_is_unchanged_and_scanned_page_uses_private_png(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            tools = root / "bin"
            tools.mkdir()
            source = root / "input.pdf"
            source.write_bytes(b"text")
            marker = root / "render-args"
            executable(
                tools,
                "pdftotext",
                "import pathlib, sys\np=pathlib.Path(sys.argv[-1])\n"
                "raw=pathlib.Path(sys.argv[-2]).read_bytes()\n"
                "p.write_text('Hà Nội!' if raw == b'unicode' else 'text layer' if raw == b'text' else '  \\n', encoding='utf-8')\n",
            )
            executable(
                tools,
                "pdftoppm",
                f"import base64, pathlib, sys\npathlib.Path({str(marker)!r}).write_text(' '.join(sys.argv[1:]))\n"
                "pathlib.Path(sys.argv[-1] + '.jpg').write_bytes(b'\\xff\\xd8\\xff\\xd9')\n",
            )
            env = AsyncMock()
            async def execute(command, timeout_sec):
                return await run_local(f"PATH={shlex.quote(str(tools))}:$PATH {command}", timeout_sec)
            env.exec.side_effect = execute

            extracted = await read_pdf(str(source), env, 5, offset=0)
            self.assertEqual(extracted["stdout"], "text layer")
            self.assertNotIn("image_path", extracted)
            text_path = Path(extracted["text_path"])
            self.assertEqual(text_path.read_text(encoding="utf-8"), "text layer")
            self.assertEqual(marker.exists(), False)
            source.write_bytes(b"unicode")
            resumed = await read_pdf(str(source), env, 5, offset=3)
            self.assertEqual(resumed["stdout"], "Nội!")
            Path(resumed["text_path"]).unlink(missing_ok=True)

            source.write_bytes(b"scanned")
            rendered = await read_pdf(str(source), env, 5, pages=[1])
            self.assertEqual(rendered["images"][0]["data"], b"\xff\xd8\xff\xd9")
            image = Path(rendered["image_path"])
            self.assertEqual(rendered["page"], 1)
            self.assertTrue(image.is_file())
            self.assertTrue(image.parent.name.startswith("potato-pdf-render-"))
            self.assertEqual(marker.read_text(), "-f 1 -l 1 -singlefile -scale-to 1600 -gray -jpeg -jpegopt quality=80 " + str(source) + " " + str(image.with_suffix("")))
            self.assertEqual(source.read_bytes(), b"scanned")
            selected = await read_pdf(str(source), env, 5, page=3)
            self.assertEqual(selected["page"], 3)
            self.assertNotIn("text_path", selected)
            self.assertIn("-f 3 -l 3", marker.read_text())
            Path(selected["image_path"]).unlink(missing_ok=True)
            Path(selected["image_path"]).parent.rmdir()
            text_path.unlink(missing_ok=True)
            image.unlink(missing_ok=True)
            image.parent.rmdir()

    async def test_explicit_page_validation_disabled_render_and_timeout_are_diagnostic(self):
        env = AsyncMock()
        for page in (0, -1, True, "1"):
            result = await read_pdf("/app/doc.pdf", env, 1, page=page)
            self.assertIn("positive integer", result["error"])
        self.assertEqual(env.exec.await_count, 0)
        self.assertIn("disabled", (await read_pdf("/app/doc.pdf", env, 1, page=2, render_enabled=False))["error"])
        env.exec.side_effect = TimeoutError()
        self.assertIn("timed out", (await read_pdf("/app/doc.pdf", env, 1))["error"])

    async def test_missing_renderer_reports_status_without_claiming_an_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            tools = root / "bin"
            tools.mkdir()
            import sys
            (tools / "python3").symlink_to(sys.executable)
            source = root / "scan.pdf"
            source.write_bytes(b"scan")
            executable(
                tools,
                "pdftotext",
                "import pathlib, sys\npathlib.Path(sys.argv[-1]).write_text('')\n",
            )
            env = AsyncMock()
            async def execute(command, timeout_sec):
                return await run_local(f"PATH={shlex.quote(str(tools))} {command}", timeout_sec)
            env.exec.side_effect = execute
            result = await read_pdf(str(source), env, 5)
            self.assertEqual(result["render_status"], "unavailable")
            self.assertIn("not installed", result["diagnostic"])
            self.assertNotIn("image_path", result)
            Path(result.get("text_path", "/nonexistent")).unlink(missing_ok=True)


def fake_poppler(root: Path, pages: int = 6, text: str = "", image_bytes: int = 4) -> Path:
    """Fake poppler: page N is a JPEG of image_bytes; page 3 of a 'bad' file fails."""
    tools = root / "bin"
    tools.mkdir()
    executable(
        tools, "pdftotext",
        f"import pathlib, sys\npathlib.Path(sys.argv[-1]).write_text({text!r} + '\\f' * {pages})\n",
    )
    executable(tools, "pdfinfo", f"print('Pages:          {pages}')\n")
    executable(
        tools, "pdftoppm",
        "import pathlib, sys\n"
        "if 'bad' in sys.argv[-2] and sys.argv[2] == '3': sys.exit('broken page')\n"
        f"body = b'\\xff\\xd8\\xff' + bytes({image_bytes} - 5) + b'\\xff\\xd9' if {image_bytes} > 4 else b'\\xff\\xd8\\xff\\xd9'\n"
        "pathlib.Path(sys.argv[-1] + '.jpg').write_bytes(body)\n",
    )
    return tools


class MultiImageTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.logs = self.root / "logs"
        self.logs.mkdir()

    def env(self, tools: Path | None = None):
        env = AsyncMock()
        prefix = f"PATH={shlex.quote(str(tools))}:$PATH " if tools else ""

        async def execute(command, timeout_sec):
            return await run_local(prefix + command, timeout_sec)

        env.exec.side_effect = execute
        return env

    async def read(self, name="scan.pdf", poppler=None, **kwargs):
        source = self.root / name
        source.write_bytes(b"pdf")
        env = self.env(fake_poppler(self.root, **(poppler or {})))
        result = await read_pdf(str(source), env, 10, **kwargs)
        for item in result.get("images", []):
            folder = Path(item["image_path"]).parent
            self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        if result.get("text_path"):
            self.addCleanup(Path(result["text_path"]).unlink, missing_ok=True)
        return result

    async def test_scan_returns_first_four_pages_without_another_call(self):
        result = await self.read()
        self.assertTrue(result["scanned"])
        self.assertEqual(result["page_count"], 6)
        self.assertEqual([i["page"] for i in result["images"]], [1, 2, 3, 4])
        self.assertIn("pages", result["more_pages"])

    async def test_text_pdf_returns_text_only(self):
        result = await self.read(poppler={"text": "hello"})
        self.assertEqual(result["source"], "pdftotext")
        self.assertIn("hello", result["stdout"])
        self.assertEqual(result["page_count"], 6)
        self.assertNotIn("images", result)

    async def test_failed_page_keeps_the_others(self):
        result = await self.read("bad.pdf", pages=[2, 3, 5])
        self.assertEqual([i["page"] for i in result["images"]], [2, 5])
        self.assertEqual(result["page_errors"][0]["page"], 3)

    async def test_total_image_budget_omits_pages(self):
        result = await self.read(poppler={"image_bytes": 1_500_000}, pages=[1, 2, 3, 4])
        self.assertEqual([i["page"] for i in result["images"]], [1, 2])
        self.assertEqual(result["omitted_pages"], [3, 4])

    async def test_bad_page_arguments_do_not_run_anything(self):
        env = AsyncMock()
        for kwargs in (
            {"pages": []}, {"pages": [0]}, {"pages": [1, 1]}, {"pages": list(range(1, 8))},
            {"pages": [True]}, {"pages": [1], "page": 2},
        ):
            self.assertIn("pages must", (await read_pdf("/a.pdf", env, 5, **kwargs))["error"])
        env.exec.assert_not_awaited()

    def test_parse_call_checks_pages_and_paths(self):
        def parse(name, **args):
            function = SimpleNamespace(name=name, arguments=json.dumps(args))
            call = SimpleNamespace(type="function", id="c", function=function)
            message = SimpleNamespace(tool_calls=[call])
            choice = SimpleNamespace(message=message, finish_reason="tool_calls")
            return parse_call(SimpleNamespace(choices=[choice]))

        parse("read_pdf", path="/a.pdf", pages=[1, 2])
        parse("view_image", paths=["/a.png"])
        parse("view_image", regions=[{"path": "/a.png", "box": [0, 0.4, 1, 0.55]}])
        parse("view_image", regions=[{"path": "/a.pdf", "page": 2, "box": [0, 0, 1, 0.5]}])
        whole = [0, 0, 1, 1]
        call = parse("view_image", path="/a.png", regions=[{"box": whole}, {"path": "/b.png", "box": whole}])
        self.assertEqual(
            call.arguments, {"regions": [{"box": whole, "path": "/a.png"}, {"path": "/b.png", "box": whole}]}
        )
        for name, args in (
            ("read_pdf", {"path": "/a.pdf", "pages": []}),
            ("read_pdf", {"path": "/a.pdf", "pages": [1], "page": 1}),
            ("view_image", {"paths": []}),
            ("view_image", {"paths": ["/a.png"] * 7}),
            ("view_image", {"paths": "/a.png"}),
            ("view_image", {"path": "/a.png", "paths": ["/b.png"]}),
            ("view_image", {}),
            ("view_image", {"regions": []}),
            ("view_image", {"regions": [{"path": "/a.png"}]}),
            ("view_image", {"regions": [{"path": "/a.png", "box": [0.5, 0, 0.5, 1]}]}),
            ("view_image", {"regions": [{"path": "/a.png", "box": [0, 0, 1]}]}),
            ("view_image", {"regions": [{"path": "/a.pdf", "page": 0, "box": [0, 0, 1, 1]}]}),
            ("view_image", {"paths": ["/a.png"], "regions": [{"path": "/a.png", "box": [0, 0, 1, 1]}]}),
        ):
            with self.assertRaises(ToolArgumentsError, msg=args):
                parse(name, **args)

    async def run_tool(self, name, env, step, **args):
        call = ToolCall(tool_call_id="c", function_name=name, arguments=args)
        return await execute_tool(call, env, 10, self.logs, step, None)

    async def test_multiple_paths_report_errors_and_log_separate_files(self):
        paths = []
        for name in ("a.jpg", "b.jpg"):
            (self.root / name).write_bytes(b"\xff\xd8\xff" + name.encode() + b"\xff\xd9")
            paths.append(str(self.root / name))
        paths.insert(1, str(self.root / "missing.jpg"))
        feedback, observation = await self.run_tool("view_image", self.env(), 3, paths=paths)
        self.assertEqual(
            [part["type"] for part in feedback], ["text", "text", "image_url", "text", "image_url"]
        )
        self.assertIn("missing.jpg", feedback[0]["text"])
        self.assertEqual(feedback[1]["text"], f"[image: {paths[0]}]")
        logged = [part.source.path for part in observation.content if part.type == "image"]
        self.assertEqual(logged, ["step-3-1.jpeg", "step-3-2.jpeg"])
        self.assertEqual(len(list(self.logs.iterdir())), 2)

        feedback, observation = await self.run_tool("view_image", self.env(), 4, paths=paths[:1])
        self.assertEqual(observation.content[1].source.path, "step-4.jpeg")

    async def test_regions_are_cut_out_and_enlarged_without_code(self):
        picture = np.zeros((400, 300, 3), np.uint8)
        picture[200:240, 60:240] = 255
        path = str(self.root / "photo.png")
        Path(path).write_bytes(cv2.imencode(".png", picture)[1].tobytes())
        env = self.env()
        regions = [
            {"path": path, "box": [0.2, 0.5, 0.8, 0.6]}, {"path": path, "box": [60, 200, 240, 240]},
            {"path": path, "box": [2, 0, 3, 1]}, {"path": str(self.root / "missing.png"), "box": [0, 0, 1, 1]},
        ]
        feedback, observation = await self.run_tool("view_image", env, 6, regions=regions)
        self.assertEqual(env.exec.await_count, 2)  # Each file is read once.
        errors = json.loads(feedback[0]["text"])["errors"]
        self.assertIn("300 x 400 pixels", errors[0]["error"])
        self.assertIn("missing.png", errors[1]["path"])
        self.assertEqual(feedback[1]["text"], f"[image: {path}] Enlarged part [0.2, 0.5, 0.8, 0.6]")
        logged = [part.source.path for part in observation.content if part.type == "image"]
        self.assertEqual(len(logged), 2)
        for name in logged:
            part = cv2.imread(str(self.logs / name))
            self.assertEqual(part.shape[:2], (240, 1080))  # Six times larger.
            self.assertGreater(part.mean(), 250)

    async def test_part_of_a_pdf_page_is_enlarged(self):
        page = np.zeros((2400, 1700), np.uint8)
        page[1200:1440] = 255
        (self.root / "page.jpg").write_bytes(cv2.imencode(".jpg", page)[1].tobytes())
        tools = self.root / "tools"
        tools.mkdir()
        executable(
            tools, "pdftoppm",
            "import shutil, sys\n"
            "if sys.argv[2] != '2': sys.exit('no such page')\n"
            f"shutil.copy({str(self.root / 'page.jpg')!r}, sys.argv[-1] + '.jpg')\n",
        )
        path = str(self.root / "scan file.pdf")
        env = self.env(tools)
        regions = [
            {"path": path, "page": 2, "box": [0, 0.5, 1, 0.6]}, {"path": path, "page": 2, "box": [0, 0, 1, 0.1]},
            {"path": path, "box": [0, 0, 1, 1]},
        ]
        feedback, observation = await self.run_tool("view_image", env, 7, regions=regions)
        self.assertEqual(env.exec.await_count, 2)  # Each page is rendered once.
        self.assertIn("Cannot show page 1", feedback[0]["text"])
        self.assertEqual(feedback[1]["text"], f"[image: {path} page 2] Enlarged part [0, 0.5, 1, 0.6]")
        logged = [part.source.path for part in observation.content if part.type == "image"]
        means = [cv2.imread(str(self.logs / name)).mean() for name in logged]
        self.assertGreater(means[0], 240)
        self.assertLess(means[1], 10)

    async def test_read_pdf_images_reach_the_model_with_labels(self):
        source = self.root / "scan.pdf"
        source.write_bytes(b"pdf")
        env = self.env(fake_poppler(self.root, pages=2))
        feedback, observation = await self.run_tool("read_pdf", env, 5, path=str(source))
        summary = json.loads(feedback[0]["text"])
        self.assertNotIn("images", summary)
        self.assertEqual(feedback[1]["text"], f"[image: {source} page 1]")
        self.assertEqual(feedback[3]["text"], f"[image: {source} page 2]")
        self.assertNotIn("base64", observation.model_dump_json())
        self.assertEqual(
            sorted(p.name for p in self.logs.iterdir()), ["step-5-1.jpeg", "step-5-2.jpeg"]
        )
        for page in summary["rendered_pages"]:
            shutil.rmtree(Path(page["image_path"]).parent, ignore_errors=True)


class CopyFilesTest(unittest.IsolatedAsyncioTestCase):
    async def run_copy(
        self, source_root: Path, output_root: Path, files: list[dict], declared: list[str],
        inputs: list[str] | None = None,
    ):
        env = AsyncMock()
        env.exec.side_effect = run_local
        with patch("potato.tools.COPY_SOURCE_ROOT", str(source_root)), patch(
            "potato.tools.COPY_OUTPUT_ROOT", str(output_root)
        ):
            return await copy_files(files, env, 5, declared, declared_inputs=inputs)

    async def test_declared_input_directory_outside_default_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            source_root, output_root = root / "files", root / "output"
            shared = root / "team_docs"
            shared.mkdir()
            source = shared / "item.txt"
            source.write_text("shared data")
            pair = {"source": str(source), "destination": str(output_root / "item.txt")}
            rejected = await self.run_copy(source_root, output_root, [pair], [f"{output_root}/"])
            self.assertEqual(rejected["failed"], 1)
            result = await self.run_copy(
                source_root, output_root, [pair], [f"{output_root}/"], inputs=[f"{shared}/"]
            )
            self.assertEqual(result["copied"], 1)
            self.assertEqual((output_root / "item.txt").read_text(), "shared data")

    async def test_items_succeed_or_fail_independently_and_retry_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            source_root, output_root = root / "files", root / "output"
            source_root.mkdir()
            (source_root / "a.csv").write_bytes(b"a,b\n1,2\n")
            (source_root / "b.csv").write_bytes(b"different\n")
            declared = [f"{output_root}/"]
            result = await self.run_copy(
                source_root, output_root,
                [
                    {"source": str(source_root / "a.csv"), "destination": str(output_root / "a.csv")},
                    {"source": str(source_root / "missing.csv"), "destination": str(output_root / "missing.csv")},
                    {"source": str(source_root / "b.csv"), "destination": str(output_root / "a.csv")},
                ],
                declared,
            )
            self.assertEqual([item["status"] for item in result["results"]], ["copied", "failed", "failed"])
            self.assertEqual((output_root / "a.csv").read_bytes(), b"a,b\n1,2\n")
            retry = await self.run_copy(
                source_root, output_root,
                [{"source": str(source_root / "a.csv"), "destination": str(output_root / "a.csv")}],
                declared,
            )
            self.assertEqual(retry["results"][0]["status"], "already_present")

    async def test_declared_paths_traversal_hidden_sources_and_symlinks_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            source_root, output_root = root / "files", root / "output"
            source_root.mkdir()
            (source_root / "ok.txt").write_text("ok")
            (source_root / ".session").write_text("do not copy")
            (source_root / "link.txt").symlink_to(source_root / "ok.txt")
            output_root.mkdir()
            outside = root / "outside"
            outside.mkdir()
            (output_root / "escape").symlink_to(outside, target_is_directory=True)
            declared = [str(output_root / "only.txt")]
            results = await self.run_copy(
                source_root, output_root,
                [
                    {"source": str(source_root / "ok.txt"), "destination": str(output_root / "other.txt")},
                    {"source": str(source_root / ".session"), "destination": str(output_root / "only.txt")},
                    {"source": str(source_root / "link.txt"), "destination": str(output_root / "only.txt")},
                    {"source": str(source_root / "ok.txt"), "destination": str(output_root / "../outside" / "x")},
                ],
                declared,
            )
            self.assertTrue(all(item["status"] == "failed" for item in results["results"]))
            self.assertFalse((outside / "x").exists())
            escaped = await self.run_copy(
                source_root, output_root,
                [{"source": str(source_root / "ok.txt"), "destination": str(output_root / "escape" / "x")}],
                [f"{output_root}/"],
            )
            self.assertEqual(escaped["results"][0]["status"], "failed")
            self.assertFalse((outside / "x").exists())

    async def test_limits_and_exact_file_declaration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            source_root, output_root = root / "files", root / "output"
            source_root.mkdir()
            (source_root / "a").write_text("a")
            declared_file = output_root / "answer.txt"
            pair = {"source": str(source_root / "a"), "destination": str(declared_file)}
            good = await self.run_copy(source_root, output_root, [pair], [str(declared_file)])
            self.assertEqual(good["results"][0]["status"], "copied")
            too_many = await self.run_copy(
                source_root, output_root, [pair] * 21, [f"{output_root}/"]
            )
            self.assertIn("error", too_many)
            oversized = source_root / "large.bin"
            oversized.write_bytes(b"x" * (8 * 1024 * 1024 + 1))
            large = await self.run_copy(
                source_root, output_root,
                [{"source": str(oversized), "destination": str(output_root / "large.bin")}],
                [f"{output_root}/"],
            )
            self.assertIn("8 MiB", large["results"][0]["reason"])
            self.assertFalse((output_root / "large.bin").exists())
            self.assertEqual(len(list(output_root.iterdir())), 1)


if __name__ == "__main__":
    unittest.main()
