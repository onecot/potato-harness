"""Bounded PDF rendering and exact file-copy fixtures."""

import asyncio
import shlex
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from harbor.environments.base import ExecResult
from potato.tools import copy_files, read_pdf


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
                "pathlib.Path(sys.argv[-1] + '.png').write_bytes(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/Yl8AAAAASUVORK5CYII='))\n",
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
            rendered = await read_pdf(str(source), env, 5)
            image = Path(rendered["image_path"])
            self.assertEqual(rendered["page"], 1)
            self.assertTrue(image.is_file())
            self.assertTrue(image.parent.name.startswith("potato-pdf-render-"))
            self.assertEqual(marker.read_text(), "-f 1 -l 1 -singlefile -scale-to 1400 -png " + str(source) + " " + str(image.with_suffix("")))
            self.assertEqual(source.read_bytes(), b"scanned")
            selected = await read_pdf(str(source), env, 5, page=3)
            self.assertEqual(selected["page"], 3)
            self.assertNotIn("text_path", selected)
            self.assertIn("-f 3 -l 3", marker.read_text())
            Path(selected["image_path"]).unlink(missing_ok=True)
            Path(selected["image_path"]).parent.rmdir()
            Path(rendered["text_path"]).unlink(missing_ok=True)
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
