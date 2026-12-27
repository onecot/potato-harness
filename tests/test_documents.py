"""Offline tests for read_documents. Container steps run locally; poppler is faked."""

import asyncio
import base64
import json
import re
import shlex
import shutil
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import cv2
import httpx
import numpy as np
import test_agent
from openai import APITimeoutError, BadRequestError, InternalServerError, RateLimitError
from potato.agent import DOCUMENTS_PROMPTS, SYSTEM_PROMPT, WEB_PROMPT, Potato
from potato.context import RECENT_PAIRS, request_messages
from potato.documents import (
    ALIKE,
    DOUBLE_PAGES,
    FALLBACK_MODEL,
    FULL_PIXELS,
    INLINE_CHARS,
    MANY_PIXELS,
    MAX_DIFFERENCES,
    TRANSCRIBE_PROMPT,
    DocumentReader,
    page_groups,
    parse_pages,
    picture_url,
    reading_differences,
    slice_tall_png,
)
from potato.tools import (
    DOCUMENT_TEXT,
    PAGE_TEXT,
    ToolArgumentsError,
    browser_texts,
    document_texts,
    images_feedback,
    parse_call,
    tool_definitions,
)
from potato.verify import MAX_RULE_CHARS, remember_rules
from potato.vision import VISION_MODEL
from test_agent import facts_reply, reply, tool
from test_tools import executable, run_local

REQUEST = httpx.Request("POST", "https://example.invalid")
JPEG = b"\xff\xd8\xff\xd9"
PNG = cv2.imencode(".png", np.full((4, 4, 3), 255, np.uint8))[1].tobytes()


def labels_of(kwargs) -> list[str]:
    return [
        part["text"].removeprefix("Label: ")
        for part in kwargs["messages"][1]["content"]
        if part["type"] == "text"
    ]


def answer(text: str, finish: str = "stop", response_id: str = "doc-1"):
    message = SimpleNamespace(content=text)
    return SimpleNamespace(
        id=response_id,
        choices=[SimpleNamespace(finish_reason=finish, message=message)],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5),
    )


def transcribe(**kwargs):
    return answer("\n".join(f"=== {label} ===\ntext of {label}" for label in labels_of(kwargs)))


def client(side_effect=transcribe):
    create = AsyncMock(side_effect=side_effect)
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))), create


def fake_poppler(root: Path) -> Path:
    """A PDF containing 'scan' has no text; its page count is the digit after 'pages='."""
    tools = root / "bin"
    tools.mkdir()
    count = "import pathlib, re, sys\ndef pages(p): return int(re.search(rb'pages=(\\d+)', pathlib.Path(p).read_bytes())[1])\n"
    executable(
        tools, "pdftotext",
        count + "src, out = sys.argv[-2], sys.argv[-1]\n"
        "body = '' if b'scan' in pathlib.Path(src).read_bytes() else 'layer'\n"
        "pathlib.Path(out).write_text(''.join(body + '\\f' for _ in range(pages(src))))\n",
    )
    executable(tools, "pdfinfo", count + "print('Pages:  %d' % pages(sys.argv[-1]))\n")
    executable(
        tools, "pdftoppm",
        count + "for n in range(1, pages(sys.argv[-2]) + 1):\n"
        "    pathlib.Path('%s-%02d.jpg' % (sys.argv[-1], n)).write_bytes(b'\\xff\\xd8\\xff\\xd9')\n",
    )
    return tools


def docx(path: Path, image: bytes | None = None) -> None:
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'

    def p(text):
        return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"

    table = "<w:tbl>" + "".join(
        "<w:tr>" + "".join(f"<w:tc>{p(cell)}</w:tc>" for cell in row) + "</w:tr>"
        for row in (("Mã", "Số tiền"), ("A1", "100"))
    ) + "</w:tbl>"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(
            "word/document.xml",
            f"<w:document {ns}><w:body>{p('Trước')}{table}{p('Sau')}</w:body></w:document>",
        )
        z.writestr("word/header1.xml", f"<w:hdr {ns}>{p('Đầu trang')}</w:hdr>")
        if image:
            z.writestr("word/media/image1.png", image)


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.files = self.root / "files"
        self.files.mkdir()
        bin_dir = fake_poppler(self.root)
        self.env = AsyncMock()
        self.outputs = []

        async def execute(command, timeout_sec):
            result = await run_local(f"PATH={shlex.quote(str(bin_dir))}:$PATH {command}", timeout_sec)
            for folder in re.findall(r"/tmp/potato-docs-\w+", result.stdout or ""):
                self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
            return result

        self.env.exec.side_effect = execute

    def write(self, name: str, data: bytes) -> str:
        path = self.files / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return str(path)

    def reader(self, side_effect=transcribe, deadline=1000, clock=lambda: 0, double=False):
        fake, self.create = client(side_effect)
        return DocumentReader(fake, deadline, double=double, clock=clock)

    async def read(self, paths, reader=None):
        result = await (reader or self.reader()).read(paths, self.env)
        self.assertNotIn("error", result)
        return result

    def full(self, result) -> dict:
        return json.loads(Path(result["result_path"]).read_text(encoding="utf-8"))


class ReadTest(Base):
    async def test_text_pdf_needs_no_model_and_scan_is_transcribed(self):
        text = self.write("a.pdf", b"%PDF pages=2")
        scan = self.write("b.pdf", b"%PDF scan pages=2")
        result = await self.read([text, scan])
        self.assertEqual([f["kind"] for f in result["files"]], ["pdf", "scan"])
        self.assertEqual([f["pages"] for f in result["files"]], [2, 2])
        self.assertEqual(self.create.await_count, 1)
        kwargs = self.create.await_args.kwargs
        self.assertEqual(kwargs["model"], VISION_MODEL)
        self.assertEqual(kwargs["max_tokens"], 8192)
        self.assertNotIn("extra_body", kwargs)
        self.assertEqual(kwargs["messages"][0]["content"], TRANSCRIBE_PROMPT)
        self.assertEqual(labels_of(kwargs), ["file 2 page 1", "file 2 page 2"])
        docs = self.full(result)
        self.assertEqual(docs[text], "--- page 1 ---\nlayer\n--- page 2 ---\nlayer")
        self.assertEqual(
            docs[scan],
            "--- page 1 ---\ntext of file 2 page 1\n--- page 2 ---\ntext of file 2 page 2",
        )
        self.assertEqual(result["errors"], [])
        self.assertIn("json.load", result["usage"])

    async def test_a_read_in_the_background_holds_only_calls_for_the_same_folders(self):
        ready = asyncio.Event()

        async def slow(**kwargs):
            await ready.wait()
            return transcribe(**kwargs)

        reader = self.reader(slow)
        self.write("a/scan.pdf", b"%PDF scan pages=1")
        other = self.write("b/c.txt", b"x")
        reader.read_ahead([str(self.files / "a")], self.env)
        self.assertEqual((await self.read([other], reader))["count"], 1)
        self.assertFalse(reader.ahead.done())
        asyncio.get_running_loop().call_later(0.1, ready.set)
        self.assertEqual((await self.read([str(self.files)], reader))["errors"], [])
        self.assertEqual(self.create.await_count, 1)

    async def test_numbers_in_groups_with_different_separators_are_pointed_out(self):
        plain = self.write("a.txt", "Mã 0004 2391 0983, ngày 2026-01-01, 1.250.000 đ, 079 557 115 195".encode())
        self.assertNotIn("written in groups", (await self.read([plain]))["usage"])
        self.assertNotIn("header line", (await self.read([plain]))["usage"])
        table = self.write("c.csv", "mst,hotline\n0308241316,19001234\n".encode())
        self.assertIn("header line", (await self.read([plain, table]))["usage"])
        mixed = self.write("b.txt", "Số định danh | 092 010 - 988 040 | [tick]".encode())
        usage = (await self.read([plain, mixed]))["usage"]
        self.assertIn("for example '092 010 - 988 040'", usage)
        pattern = re.search(r"re\.findall\(r'(.+?)', text\)", usage)[1]
        self.assertEqual(re.findall(pattern, Path(mixed).read_text(encoding="utf-8")), ["092 010 - 988 040"])

    async def test_small_pictures_are_sent_larger(self):
        def picture(height: int, width: int) -> bytes:
            return cv2.imencode(".png", np.full((height, width, 3), 200, np.uint8))[1].tobytes()

        def height_of(url: str) -> int:
            sent = np.frombuffer(base64.b64decode(url.split(",", 1)[1]), np.uint8)
            return cv2.imdecode(sent, cv2.IMREAD_COLOR).shape[0]

        self.assertEqual(height_of(picture_url(picture(60, 90))), 120)
        self.assertEqual(height_of(picture_url(picture(2000, 1414))), 2000)  # A page as it is rendered.
        self.assertIsNone(picture_url(b"no picture"))
        # Many pages get less room each.
        for count, most in ((1, FULL_PIXELS), (DOUBLE_PAGES + 1, MANY_PIXELS)):
            paths = [self.write(f"set{count}/{n}.png", picture(1000, 1200)) for n in range(count)]
            await self.read(paths)
            content = self.create.await_args.kwargs["messages"][1]["content"]
            for part in content:
                if "image_url" in part:
                    height = height_of(part["image_url"]["url"])
                    self.assertAlmostEqual(1.2 * height * height, most, delta=0.01 * most)

    async def test_image_docx_text_and_other_files(self):
        paths = [self.write("a.png", PNG), str(self.files / "b.docx"),
                 self.write("c.csv", "mã,1\n".encode()), self.write("d.bin", b"\x00\x01"),
                 str(self.files / "missing.pdf")]
        docx(self.files / "b.docx", PNG)
        result = await self.read(paths)
        self.assertEqual(
            [f["kind"] for f in result["files"]], ["image", "docx", "text", "other", "other"]
        )
        docs = self.full(result)
        self.assertEqual(docs[paths[0]], "text of file 1 page 1")
        body = "Trước\nMã | Số tiền\nA1 | 100\nSau\n[header]\nĐầu trang"
        self.assertIn(body, docs[paths[1]])
        self.assertIn("--- page 2 ---\ntext of file 2 page 2", docs[paths[1]])
        self.assertEqual(docs[paths[2]], "mã,1\n")
        self.assertNotIn(paths[3], docs)
        self.assertIn("run_python", result["files"][3]["note"])
        self.assertEqual([e["path"] for e in result["errors"]], [paths[4]])

    async def test_folder_is_sorted_skips_hidden_and_links_and_is_capped(self):
        for n in range(82):
            self.write(f"sub/{n:02}.txt", b"x")
        self.write("sub/.session", b"secret")
        (self.files / "sub" / "link.txt").symlink_to(self.files / "sub" / "00.txt")
        result = await self.read([str(self.files)])
        self.assertEqual(result["count"], 80)
        names = [Path(f["path"]).name for f in result["files"]]
        self.assertEqual(names, [f"{n:02}.txt" for n in range(80)])
        self.assertIn("2 files over", result["errors"][0]["error"])
        self.env.exec.reset_mock()
        hidden = await self.read([str(self.files / "sub" / ".session")])
        self.assertNotIn("secret", json.dumps(hidden))

    async def test_inline_budget_keeps_short_files_whole(self):
        paths = [self.write("a.txt", b"short"), self.write("b.txt", b"b" * 40000),
                 self.write("c.txt", b"c" * 40000)]
        result = await self.read(paths)
        shown = result["files"]
        self.assertEqual(shown[0]["text"], "short")
        self.assertNotIn("shortened", shown[0])
        self.assertTrue(shown[1]["shortened"] and shown[2]["shortened"])
        self.assertLessEqual(sum(len(f["text"]) for f in shown), INLINE_CHARS)
        self.assertLess(abs(len(shown[1]["text"]) - len(shown[2]["text"])), 2)
        self.assertEqual(len(self.full(result)[paths[1]]), 40000)

    async def test_large_transcripts_are_written_in_chunks(self):
        path = self.write("a.png", PNG)
        result = await self.read([path], self.reader(lambda **k: answer("=== file 1 page 1 ===\n" + "ă" * 50000)))
        self.assertEqual(self.full(result)[path], "ă" * 50000)

    async def test_files_opened_again_one_by_one_return_their_stored_text(self):
        paths = [self.write(f"s{n}.pdf", b"%PDF scan pages=3") for n in range(4)]
        reader = self.reader()
        await self.read(paths, reader)
        opened = [await reader.stored_text({"path": p, "pages": [2, 3]}, self.env) for p in paths[:3]]
        self.assertEqual(opened[:2], [None, None])
        self.assertEqual(
            opened[2]["text"],
            "--- page 2 ---\ntext of file 3 page 2\n--- page 3 ---\ntext of file 3 page 3",
        )
        # The same call again shows the picture. Unknown files are never answered from the store.
        self.assertIsNone(await reader.stored_text({"path": paths[2], "pages": [2, 3]}, self.env))
        self.assertIsNone(await reader.stored_text({"path": "/app/other.pdf"}, self.env))
        whole = await reader.stored_text({"path": paths[3]}, self.env)
        self.assertIn("text of file 4 page 1", whole["text"])

    async def test_cache_costs_no_new_model_calls_until_the_file_changes(self):
        path = self.write("a.png", PNG)
        reader = self.reader()
        first = await self.read([path], reader)
        second = await self.read([path], reader)
        self.assertEqual(self.create.await_count, 1)
        self.assertEqual(first["files"], second["files"])
        self.write("a.png", cv2.imencode(".png", np.zeros((4, 5, 3), np.uint8))[1].tobytes())
        await self.read([path], reader)
        self.assertEqual(self.create.await_count, 2)


class RequestTest(Base):
    def test_groups_and_labels(self):
        groups = page_groups([{"size": 100}] * 23)
        self.assertEqual([len(g) for g in groups], [10, 10, 3])
        self.assertEqual([len(g) for g in page_groups([{"size": 3 * 1024 * 1024}] * 2)], [1, 1])
        labels = ["file 1 page 1", "file 2 page 1"]
        text = "=== file 2 page 1 ===\ntwo\n=== File 1 page 1 ===\none\n=== file 9 page 9 ===\nx"
        self.assertEqual(parse_pages(text, labels), {labels[1]: "two", labels[0]: "one"})
        self.assertEqual(parse_pages("plain", labels[:1]), {labels[0]: "plain"})
        self.assertEqual(parse_pages("plain", labels), {})

    async def test_at_most_three_requests_run_at_once(self):
        running = peak = 0

        async def slow(**kwargs):
            nonlocal running, peak
            running += 1
            peak = max(peak, running)
            await asyncio.sleep(0.05)
            running -= 1
            return transcribe(**kwargs)

        await self.read([self.write("a.pdf", b"%PDF scan pages=55")], self.reader(slow))
        self.assertEqual(self.create.await_count, 6)
        self.assertEqual(peak, 3)

    async def test_length_splits_the_group(self):
        def limited(**kwargs):
            if len(labels_of(kwargs)) > 2:
                return answer("=== file 1 page 1 ===\ncut", "length")
            return transcribe(**kwargs)

        reader = self.reader(limited)
        path = self.write("a.pdf", b"%PDF scan pages=8")
        result = await self.read([path], reader)
        self.assertEqual(self.create.await_count, 7)  # 8, 4+4, four pairs.
        self.assertEqual(result["errors"], [])
        self.assertIn("text of file 1 page 8", self.full(result)[path])
        self.assertEqual(len(reader.take_records()), 7)

    async def test_split_depth_is_bounded_and_cut_pages_are_reported(self):
        reader = self.reader(lambda **k: answer(f"=== {labels_of(k)[0]} ===\nhalf", "length"))
        result = await self.read([self.write("a.pdf", b"%PDF scan pages=10")], reader)
        self.assertLess(self.create.await_count, 60)
        self.assertIn("cut off", result["errors"][0]["error"])

    async def test_timeout_and_missing_pages_retry_once_on_the_fallback(self):
        def flaky(**kwargs):
            if kwargs["model"] == VISION_MODEL:
                raise APITimeoutError(REQUEST)
            return transcribe(**kwargs)

        path = self.write("a.pdf", b"%PDF scan pages=2")
        result = await self.read([path], self.reader(flaky))
        self.assertEqual(
            [c.kwargs["model"] for c in self.create.await_args_list], [VISION_MODEL, FALLBACK_MODEL]
        )
        self.assertEqual(result["errors"], [])

        def partial(**kwargs):
            if kwargs["model"] == VISION_MODEL:
                return answer("=== file 1 page 1 ===\none")
            self.assertEqual(labels_of(kwargs), ["file 1 page 2"])
            return answer("nothing useful: two headers missing\n=== other ===")

        result = await self.read([path], self.reader(partial))
        self.assertEqual(self.create.await_count, 2)
        self.assertIn("Pages 2 incomplete: page not returned", result["errors"][0]["error"])
        self.assertIn("--- page 2 ---\n[not transcribed]", self.full(result)[path])

    async def test_time_limit_is_reported_per_file(self):
        async def hang(**kwargs):
            await asyncio.sleep(30)

        # 71s left: an 11s budget, of which 3s remain for the model requests.
        reader = self.reader(hang, deadline=time.monotonic() + 71.5, clock=time.monotonic)
        path = self.write("a.png", PNG)
        result = await asyncio.wait_for(reader.read([path], self.env), 20)
        self.assertEqual(result["errors"][0]["path"], path)
        self.assertIn("time limit reached", result["errors"][0]["error"])
        self.assertEqual(self.create.await_count, 1)
        short = await self.reader(deadline=65).read([path], self.env)
        self.assertIn("Not enough time", short["error"])

    @patch("potato.documents.asyncio.sleep", new_callable=AsyncMock)
    async def test_rate_limit_waits_and_retries(self, sleep):
        response = httpx.Response(429, request=REQUEST, headers={"retry-after": "7"})
        errors = [RateLimitError("slow", response=response, body=None)]

        def limited(**kwargs):
            if errors:
                raise errors.pop()
            return transcribe(**kwargs)

        result = await self.read([self.write("a.png", PNG)], self.reader(limited))
        sleep.assert_awaited_once_with(7)
        self.assertEqual(result["errors"], [])

    @patch("potato.documents.asyncio.sleep", new_callable=AsyncMock)
    async def test_a_short_outage_loses_no_page(self, sleep):
        response = httpx.Response(503, request=REQUEST)
        errors = [InternalServerError("down", response=response, body=None) for _ in range(2)]

        def failing(**kwargs):
            if errors:
                raise errors.pop()
            return transcribe(**kwargs)

        result = await self.read([self.write("a.png", PNG)], self.reader(failing))
        self.assertEqual([call.args for call in sleep.await_args_list], [(4,), (8,)])
        self.assertEqual(result["errors"], [])
        self.assertEqual({call.kwargs["model"] for call in self.create.await_args_list}, {VISION_MODEL})

    async def test_both_readers_are_asked_for_the_same_text_in_every_run(self):
        path = self.write("a.png", PNG)
        await self.reader(double=True).read([path], self.env)
        asked = [(call.kwargs["model"], call.kwargs["temperature"]) for call in self.create.await_args_list]
        self.assertCountEqual(asked, [(VISION_MODEL, 0), (FALLBACK_MODEL, 0)])

        def strict(**kwargs):
            if "temperature" in kwargs:
                raise BadRequestError("unknown", response=httpx.Response(400, request=REQUEST), body=None)
            return transcribe(**kwargs)

        result = await self.read([path], self.reader(strict))
        self.assertEqual(result["errors"], [])
        self.assertEqual([call.kwargs["model"] for call in self.create.await_args_list], [VISION_MODEL] * 2)


class DoubleReadTest(Base):
    def test_differences_name_the_place_and_skip_moved_or_equal_text(self):
        first = "PHIẾU THU\nSố: 0313\nLý do: tiền hàng tháng 1\n[handwriting: 5.000.000]"
        second = "PHIẾU THU\nSố: 0319\nLý do: tiền hàng Tháng 2\n5.000.000 [signature under: Thủ quỹ]"
        self.assertEqual(reading_differences(first, second), [
            "PHIẾU THU Số: [0313] or [0319]", "tiền hàng tháng [1] or [2]",
            "tháng 1 5.000.000 [nothing] or [Thủ quỹ]",
        ])
        moved = reading_differences("CỬA HÀNG A\nMã | Giá\nX1 | 5", "Mã | Giá\nX1 | 5\nCỬA HÀNG A")
        self.assertEqual(moved, [])
        self.assertEqual(reading_differences("| a | 1.000 |", "a 1,000"), [])

    async def test_the_second_reading_adds_a_note_and_leaves_the_text(self):
        def readings(**kwargs):
            number = "0313" if kwargs["model"] == VISION_MODEL else "0319"
            return answer(f"=== file 1 page 1 ===\nSố phiếu: {number}")

        path = self.write("a.png", PNG)
        reader = self.reader(readings, double=True)
        result = await self.read([path], reader)
        self.assertEqual({c.kwargs["model"] for c in self.create.await_args_list}, {VISION_MODEL, FALLBACK_MODEL})
        self.assertEqual(self.create.await_count, 2)
        self.assertEqual(result["files"][0]["text"], "Số phiếu: 0313")
        self.assertIn("[first] or [second]: Số phiếu: [0313] or [0319].", result["files"][0]["note"])
        self.assertEqual(len(reader.take_records()), 2)
        again = await self.read([path], reader)
        self.assertEqual((again["files"], self.create.await_count), (result["files"], 2))

    async def test_equal_readings_say_that_no_check_is_needed(self):
        result = await self.read([self.write("a.png", PNG)], self.reader(double=True))
        self.assertEqual(self.create.await_count, 2)
        self.assertEqual(result["files"][0]["note"], ALIKE)

    async def test_large_sets_and_downloads_are_read_once(self):
        path = self.write("a.pdf", f"%PDF scan pages={DOUBLE_PAGES + 1}".encode())
        await self.read([path], self.reader(double=True))
        self.assertEqual({c.kwargs["model"] for c in self.create.await_args_list}, {VISION_MODEL})
        path = self.write("a.png", PNG)
        reader = self.reader(double=True)
        await reader.read([path], self.env, aliases={path: "http://shop.local/a.png"})
        self.assertEqual(self.create.await_count, 1)

    async def test_a_failed_or_slow_second_reading_changes_nothing(self):
        def broken(**kwargs):
            if kwargs["model"] == FALLBACK_MODEL:
                raise APITimeoutError(REQUEST)
            return transcribe(**kwargs)

        async def slow(**kwargs):
            if kwargs["model"] == FALLBACK_MODEL:
                await asyncio.sleep(30)
            return transcribe(**kwargs)

        path = self.write("a.png", PNG)
        for effect in (broken, slow):
            with patch("potato.documents.DOUBLE_PATIENCE", 0.05):
                result = await asyncio.wait_for(self.read([path], self.reader(effect, double=True)), 10)
            self.assertEqual((result["files"][0]["text"], result["errors"]), ("text of file 1 page 1", []))
            self.assertNotIn("note", result["files"][0])

    async def test_many_differences_are_capped(self):
        def lines(**kwargs):
            mark = "a" if kwargs["model"] == VISION_MODEL else "b"
            return answer("=== file 1 page 1 ===\n" + "\n".join(f"dòng {n} {mark}{n} xong" for n in range(MAX_DIFFERENCES + 4)))

        result = await self.read([self.write("a.png", PNG)], self.reader(lines, double=True))
        note = result["files"][0]["note"]
        self.assertEqual(note.count("] or ["), MAX_DIFFERENCES + 1)  # One stands in the explanation.
        self.assertIn("; and 4 more.", note)


class ScreenDocumentTest(Base):
    async def test_pictures_of_one_document_become_one_text_once(self):
        def both(**request):
            return answer("=== file 1 page 1 ===\nĐiều 1\n=== file 1 page 2 ===\nĐiều 2")

        reader = self.reader(both)
        for _ in range(2):  # The second time the text is already known.
            self.assertEqual(await reader.read_pictures(["data:a", "data:b"]), "Điều 1\nĐiều 2")
        self.assertEqual(self.create.await_count, 1)
        self.assertEqual(reader.take_records()[0]["pages"], ["screen document page 1", "screen document page 2"])

    async def test_a_missing_part_gives_no_text(self):
        reader = self.reader(lambda **request: answer("=== file 1 page 1 ===\nĐiều 1"))
        self.assertEqual(await reader.read_pictures(["data:a", "data:b"]), "")

    async def test_the_text_stands_behind_the_last_part_of_its_document(self):
        pictures = [
            ("Step 1: Current page", b"1"),
            ("Step 2: Document that this step opened, part 1/2 from top to bottom", b"2"),
            ("Step 2: Document that this step opened, part 2/2 from top to bottom", b"3"),
            ("Step 4: Document that this step opened", b"4"),
        ]
        reader = AsyncMock()
        reader.read_pictures.side_effect = lambda urls: f"{len(urls)} parts" if len(urls) > 1 else ""
        texts = await document_texts(pictures, reader)
        self.assertEqual(list(texts), [3])
        feedback, observation = images_feedback(
            [(label, PNG) for label, _ in pictures], "note", self.root, 5, "call", texts
        )
        self.assertTrue(feedback[7]["text"].endswith("2 parts"))
        self.assertEqual([p["type"] for p in feedback], [p.type.replace("image", "image_url") for p in observation.content])

    async def test_browser_texts_reads_full_pages_and_documents_and_skips_chrome(self):
        pictures = [
            ("Step 1: Current page, part 1/2 from top to bottom", b"p1"),
            ("Step 1: Current page, part 2/2 from top to bottom", b"p2"),
            ("Step 1: Browser tabs (2 open, tab 1 active; numbered 1-2 left to right)", b"tab"),
            ("Step 2: Document that this step opened", b"doc"),
            ("Current page with numbered links", b"links"),
            ("The screen now", b"now"),
        ]
        reader = AsyncMock()
        reader.read_pictures.side_effect = lambda urls: f"read {len(urls)}"
        texts = await browser_texts(pictures, reader)
        self.assertEqual(sorted(texts), [2, 4])
        self.assertEqual(texts[2], PAGE_TEXT + "read 2")
        self.assertEqual(texts[4], DOCUMENT_TEXT + "read 1")
        # X11 stitched panels also match document_texts.
        x11_pics = [("Current window", b"w"), ("The whole document of this panel, hidden parts included", b"panel")]
        x11_texts = await document_texts(x11_pics, reader)
        self.assertEqual(x11_texts, {2: DOCUMENT_TEXT + "read 1"})
        # skip_last_page omits only the final page group while still reading opened documents.
        skipped = await browser_texts(pictures, reader, skip_last_page=True)
        self.assertEqual(sorted(skipped), [4])
        self.assertEqual(skipped[4], DOCUMENT_TEXT + "read 1")
        # Desktop tracks transcribed URL+layout so post-save banners skip re-OCR, while layout shifts re-OCR.
        from potato.desktop import Desktop
        from potato.screens import Page
        from potato.targets import Target
        d = Desktop("http")
        addr = np.zeros((22, 700, 3), np.uint8)
        d.page = Page(np.zeros((1800, 1264, 3), np.uint8), address=addr, links=[Target("link", 0, i * 30, 50, 16) for i in range(50)])
        self.assertFalse(d.page_already_transcribed())
        d.mark_page_transcribed()
        # Banner adds 44px after Save, same 50 links -> already transcribed.
        d.page = Page(np.zeros((1844, 1264, 3), np.uint8), address=addr.copy(), links=[Target("link", 0, i * 30, 50, 16) for i in range(50)])
        self.assertTrue(d.page_already_transcribed())
        # The same address, size and links with other text: a filter or the next record -> transcribe again.
        page = np.full((900, 1264, 3), 255, np.uint8)
        def written(words, top=0):
            picture = np.pad(page, ((top, 0), (0, 0), (0, 0)), constant_values=255)
            for row, word in enumerate(words):
                cv2.putText(picture, word, (40, 40 + top + 32 * row), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1)
            return Page(picture, address=addr.copy(), links=[])
        rows = [f"NCC-{n} 69609423{n}" for n in range(10, 34)]
        d.page = written(rows)
        d.mark_page_transcribed()
        d.page = written(["Saved", *rows[1:12], "Closed", *rows[13:]], top=44)
        self.assertTrue(d.page_already_transcribed())
        d.page = written([f"NCC-{n} 18600417{n}" for n in range(50, 74)])
        self.assertFalse(d.page_already_transcribed())
        d.page = Page(np.zeros((1800, 1264, 3), np.uint8), address=addr, links=[Target("link", 0, i * 30, 50, 16) for i in range(50)])
        d.mark_page_transcribed()
        # Filter narrows table to 3 rows -> height & link count change materially -> transcribe again.
        d.page = Page(np.zeros((420, 1264, 3), np.uint8), address=addr.copy(), links=[Target("link", 0, i * 30, 50, 16) for i in range(3)])
        self.assertFalse(d.page_already_transcribed())

    def test_slice_tall_png_cuts_between_rows_without_slicing_text(self):
        img = np.full((1300, 400, 3), 255, np.uint8)
        for y in range(20, 1280, 32):
            cv2.putText(img, f"ROW-{y:04d} 6960942360", (24, y + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (20, 20, 20), 1)
        ok, raw = cv2.imencode(".png", img)
        self.assertTrue(ok)
        bands = slice_tall_png(raw.tobytes(), max_height=720)
        self.assertEqual(len(bands), 2)
        heights = [cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_COLOR).shape[0] for b in bands]
        self.assertEqual(sum(heights), 1300)
        self.assertTrue(all(h <= 720 for h in heights))
        # Boundary between band 0 and band 1 must be blank (no cut through text).
        cut_y = heights[0]
        self.assertTrue((img[cut_y - 1 : cut_y + 2, 24:350] > 200).all())
        # Short images and non-PNG bytes pass through unchanged.
        self.assertEqual(slice_tall_png(b"not-a-png"), [b"not-a-png"])


@unittest.skipUnless(shutil.which("pdftoppm") and shutil.which("pdftotext"), "poppler missing")
class PopplerTest(Base):
    async def test_real_blank_pdf_is_a_scan_with_every_page_rendered(self):
        kids = " ".join(f"{n} 0 R" for n in range(3, 14))
        objects = ["<< /Type /Catalog /Pages 2 0 R >>", f"<< /Type /Pages /Kids [{kids}] /Count 11 >>"]
        objects += ["<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>"] * 11
        data, offsets = "%PDF-1.4\n", []
        for number, body in enumerate(objects, 1):
            offsets.append(len(data))
            data += f"{number} 0 obj\n{body}\nendobj\n"
        start = len(data)
        data += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
        data += "".join(f"{offset:010} 00000 n \n" for offset in offsets)
        data += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n"
        path = self.write("real.pdf", data.encode())
        self.env.exec.side_effect = run_local
        result = await self.read([path])
        self.addCleanup(shutil.rmtree, Path(result["result_path"]).parent, ignore_errors=True)
        self.assertEqual((result["files"][0]["kind"], result["files"][0]["pages"]), ("scan", 11))
        self.assertEqual(result["errors"], [])
        self.assertIn("text of file 1 page 11", self.full(result)[path])


def documents_result(files, errors=()):
    return json.dumps({
        "source": "read_documents", "result_path": "/tmp/r.json", "count": len(files),
        "files": files, "errors": list(errors), "usage": "u",
    })


def entry(path, text="Rule", kind="pdf", **extra):
    return {"path": path, "kind": kind, "pages": 1, "text": text, **extra}


class WiringTest(unittest.TestCase):
    def test_option_off_leaves_tools_unchanged(self):
        for planning in (False, True):
            off = tool_definitions(planning)
            self.assertEqual(off, tool_definitions(planning, documents=False))
            self.assertNotIn("read_documents", json.dumps(off))
            on = tool_definitions(planning, documents=True)
            self.assertEqual([t for t in on if t["function"]["name"] != "read_documents"], off)

    def test_arguments(self):
        def parse(args, **kwargs):
            return parse_call(reply(tool(json.dumps(args), "read_documents")), **kwargs)

        parse({"paths": ["/a"]}, documents=True)
        parse({"paths": ["/a"], "plan": "read"}, documents=True, planning=True)
        for args in ({}, {"paths": []}, {"paths": ["a"]}, {"paths": "/a"}, {"paths": ["/a"] * 61},
                     {"paths": ["/a"], "x": 1}):
            with self.assertRaises(ToolArgumentsError, msg=args):
                parse(args, documents=True)
        with self.assertRaises(ValueError):
            parse({"paths": ["/a"]})

    def test_old_results_keep_only_the_index(self):
        content = documents_result([entry("/app/files/a.pdf", "x" * 900, shortened=True)])
        history = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
        for index in range(RECENT_PAIRS + 1):
            history.append({"role": "assistant", "tool_calls": [tool("{}", "read_documents", str(index))]})
            history.append({"role": "tool", "tool_call_id": str(index), "content": content})
        sent = request_messages(history, 10)
        self.assertEqual(json.loads(sent[3]["content"]), {
            "source": "read_documents", "result_path": "/tmp/r.json", "count": 1, "usage": "u",
            "files": [{"path": "/app/files/a.pdf", "kind": "pdf", "pages": 1}],
        })
        self.assertIn("x" * 900, sent[-1]["content"])
        self.assertEqual(history[3]["content"], content)

    def test_old_results_keep_the_rule_documents_within_the_limit(self):
        content = documents_result([
            entry("/app/files/quy_che.pdf", "Điều 1. " + "x" * 900),
            entry("/app/files/don_mua/PO-1.pdf", "y" * 900, kind="scan"),
            entry("/app/files/phu_luc.pdf", "z" * MAX_RULE_CHARS),
        ])
        history = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
        for index in range(RECENT_PAIRS + 1):
            history.append({"role": "assistant", "tool_calls": [tool("{}", "read_documents", str(index))]})
            history.append({"role": "tool", "tool_call_id": str(index), "content": content})
        files = json.loads(request_messages(history, 10)[3]["content"])["files"]
        self.assertTrue(files[0]["text"].startswith("Điều 1. "))
        self.assertNotIn("text", files[1])
        self.assertNotIn("text", files[2])

    def test_prompt_sentences_to_replace_exist_once(self):
        for single, several in DOCUMENTS_PROMPTS:
            self.assertEqual((SYSTEM_PROMPT + WEB_PROMPT).count(single), 1)
            self.assertIn("read_documents", several)

    def test_only_complete_task_documents_are_remembered(self):
        rules = {}
        remember_rules(rules, {"paths": ["/app/files"]}, documents_result([
            entry("/app/files/a.pdf"), entry("/app/files/b.docx", kind="docx"),
            entry("/app/files/s.pdf", kind="scan"), entry("/app/files/sub/c.pdf"),
            entry("/tmp/d.pdf"), entry("/app/files/e.txt", kind="text"),
            entry("/app/files/f.pdf", shortened=True), entry("/app/files/g.pdf", kind="scan"),
            entry("/app/files/h.pdf", "x" * MAX_RULE_CHARS),
        ], [{"path": "/app/files/g.pdf", "error": "Pages 2 incomplete."}]))
        self.assertEqual(sorted(rules), ["/app/files/a.pdf", "/app/files/b.docx", "/app/files/s.pdf"])
        remember_rules(rules, {"paths": ["/x"]}, '{"error": "no"}')


class AgentTest(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_agent.PotatoTest.asyncSetUp
    read_trace = test_agent.PotatoTest.read_trace

    async def test_option_on_records_each_transcription_and_off_is_unchanged(self):
        image = self.agent.logs_dir / "scan.png"
        image.write_bytes(PNG)
        self.env.exec.side_effect = run_local
        self.create.side_effect = [
            reply(tool(json.dumps({"paths": [str(image)]}), "read_documents"), response_id="a1"),
            facts_reply("=== file 1 page 1 ===\nhello", response_id="doc-7"),
            reply(tool("{}", "finish"), response_id="a2"),
        ]
        self.agent.options = Potato.parse_options({"documents": True, "verify": False})
        await self.agent.run("Inspect", self.env, self.context)
        trace = self.read_trace()
        self.assertIn(DOCUMENTS_PROMPTS[0][1], trace.steps[0].message)
        self.assertNotIn(DOCUMENTS_PROMPTS[0][0], trace.steps[0].message)
        self.assertNotIn("Scanned PDFs", trace.steps[0].message)
        self.assertIn("read_documents", json.dumps(trace.agent.tool_definitions))
        result = json.loads(trace.steps[2].observation.results[0].content)
        self.addCleanup(shutil.rmtree, Path(result["result_path"]).parent, ignore_errors=True)
        self.assertEqual(result["files"][0]["text"], "hello")
        sub = trace.steps[3]
        self.assertEqual(sub.extra["response_id"], "doc-7")
        self.assertEqual(sub.extra["tool"], "read_documents")
        self.assertEqual(sub.model_name, VISION_MODEL)
        self.assertEqual(self.context.n_input_tokens, 1084)

        self.create.side_effect = [reply(tool("{}", "finish"))]
        self.agent.options = Potato.parse_options({"verify": False})
        await self.agent.run("Inspect", self.env, self.context)
        trace = self.read_trace()
        self.assertIn("Scanned PDFs", trace.steps[0].message)
        self.assertNotIn("read_documents", trace.steps[0].message)
        self.assertNotIn("read_documents", json.dumps(trace.agent.tool_definitions))
        self.assertNotIn("documents", trace.agent.extra)


if __name__ == "__main__":
    unittest.main()
