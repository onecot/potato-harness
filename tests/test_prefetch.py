"""Offline tests for XLSX reading and the prefetch option. Container steps run locally."""

import asyncio
import json
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

import test_agent
from fake_browser import FakeBrowser, FakePage, Item
from harbor.environments.base import ExecResult
from potato.agent import SYSTEM_PROMPT, Potato
from potato.context import RECENT_PAIRS, request_messages
from potato.documents import INLINE_CHARS
from potato.prefetch import (
    _UNPACK,
    WHEEL_FOLDER,
    WHEELS,
    document_text,
    AHEAD_PAGES,
    LIGHT_CHARS,
    can_read_ahead,
    documents_to_read,
    file_list,
    read_inputs,
)
from test_agent import facts_reply, reply, tool
from test_documents import PNG, Base
from test_tools import run_local

MAIN = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
REL = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def workbook(path: Path, sheets: list[tuple], shared=(), styles="") -> None:
    """sheets: (name, state, rows XML, extra XML)."""
    with zipfile.ZipFile(path, "w") as z:
        listed = "".join(
            f'<sheet name="{name}" sheetId="{i}" r:id="r{i}" state="{state}"/>'
            for i, (name, state, _, _) in enumerate(sheets, 1)
        )
        z.writestr("xl/workbook.xml", f"<workbook {MAIN} {REL}><sheets>{listed}</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", "<Relationships>" + "".join(
            f'<Relationship Id="r{i}" Target="worksheets/sheet{i}.xml"/>'
            for i in range(1, len(sheets) + 1)
        ) + "</Relationships>")
        for i, (_, _, rows, extra) in enumerate(sheets, 1):
            z.writestr(
                f"xl/worksheets/sheet{i}.xml",
                f'<worksheet {MAIN}><dimension ref="A1:D9"/><sheetData>{rows}</sheetData>{extra}</worksheet>',
            )
        items = "".join(f"<si>{item}</si>" for item in shared)
        z.writestr("xl/sharedStrings.xml", f"<sst {MAIN}>{items}</sst>")
        z.writestr("xl/styles.xml", f"<styleSheet {MAIN}>{styles}</styleSheet>")


class XlsxTest(Base):
    async def test_values_formulas_dates_merges_and_hidden_sheets(self):
        rows = (
            '<row r="1"><c r="A1" t="s"><v>0</v></c>'
            '<c r="B1" t="inlineStr"><is><t>inline</t></is></c>'
            '<c r="C1" t="b"><v>1</v></c><c r="D1" t="e"><v>#N/A</v></c></row>'
            '<row r="3"><c r="A3" s="1"><v>45292</v></c><c r="B3" s="2"><v>45292.5</v></c>'
            '<c r="C3"><v>45292</v></c><c r="D3"/></row>'
            '<row r="4"><c r="B4"><f t="shared" si="0" ref="B4:B5">A4*$C$1</f><v>2</v></c></row>'
            '<row r="5"><c r="B5"><f t="shared" si="0"/><v>4</v></c></row>'
        )
        styles = (
            '<numFmts><numFmt numFmtId="164" formatCode="dd/mm/yyyy hh:mm"/></numFmts>'
            '<cellXfs><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="164"/></cellXfs>'
        )
        path = self.files / "book.xlsx"
        workbook(path, [
            ("Data", "visible", rows, '<mergeCells><mergeCell ref="A1:B1"/></mergeCells>'),
            ("Secret", "hidden", "", ""),
        ], shared=["<r><t>Mã </t></r><r><t>số</t></r>"], styles=styles)
        result = await self.read([str(path)])
        item = result["files"][0]
        self.assertEqual((item["kind"], item["pages"]), ("xlsx", 2))
        self.assertIn("openpyxl", item["note"])
        for line in (
            '[Sheet "Data" | A1:D9]', "merged: A1:B1",
            "1: A=Mã số | B=inline | C=TRUE | D=#N/A",
            "3: A=2024-01-01 | B=2024-01-01 12:00:00 | C=45292",
            "4: B==A4*$C$1 -> 2", "5: B==A5*$C$1 -> 4", '[Sheet "Secret" | A1:D9 | hidden]',
        ):
            self.assertIn(line, item["text"])
        self.assertEqual(self.create.await_count, 0)

    async def test_values_of_a_small_table_carry_their_column_name(self):
        def rows(*lines):
            return "".join(
                f'<row r="{n}">' + "".join(
                    f'<c r="{letter}{n}" t="inlineStr"><is><t>{value}</t></is></c>'
                    for letter, value in zip("ABC", line, strict=False)
                ) + "</row>"
                for n, line in enumerate(lines, 1)
            )

        head = ("Mã KH", "Tên", "MST")
        path = self.files / "small.xlsx"
        workbook(path, [
            ("Small", "visible", rows(head, ("K1", "An", "0800796931"), ("K2", "Bình")), ""),
            ("Large", "visible", rows(head, *[(f"K{n}", "An", "1") for n in range(12)]), ""),
            ("Titled", "visible", rows(("Bảng kê",), head, ("K1", "An", "2")), ""),
            ("No head", "visible", rows(("K1", "An", "0800796931"), ("K2", "Bình", "0800796932")), ""),
        ])
        text = (await self.read([str(path)]))["files"][0]["text"]
        small, large, titled, no_head = text.split("[Sheet ")[1:]
        self.assertIn("1: A=Mã KH | B=Tên | C=MST", small)
        self.assertIn("2: Mã KH (A)=K1 | Tên (B)=An | MST (C)=0800796931", small)
        self.assertIn("3: Mã KH (A)=K2 | Tên (B)=Bình", small)
        for other in (large, titled, no_head):
            self.assertNotIn("(A)=", other)
        self.assertIn("2: A=K0 | B=An | C=1", large)

    async def test_caps_and_long_text_keeps_head_and_tail(self):
        rows = "".join(
            f'<row r="{n}"><c r="A{n}"><v>{n}</v></c><c r="CW{n}"><v>9</v></c></row>'
            for n in range(1, 5003)
        )
        path = self.files / "big.xlsx"
        workbook(path, [("S", "visible", rows, "")])
        result = await self.read([str(path)])
        text = self.full(result)[str(path)]
        self.assertIn("5000: A=5000", text)
        self.assertNotIn("5001:", text)
        self.assertNotIn("CW=", text)
        self.assertIn("columns after CV left out", text)
        shown = result["files"][0]["text"]
        self.assertTrue(result["files"][0]["shortened"])
        self.assertLessEqual(len(shown), INLINE_CHARS)
        self.assertIn("[...]", shown)
        self.assertTrue(shown.startswith("[Sheet"))
        self.assertTrue(shown.rstrip().endswith("left out]"))

    async def test_broken_workbooks_give_a_note_and_csv_stays_text(self):
        broken = self.write("a.xlsx", b"PK\x03\x04 nope")
        bad_xml = self.files / "b.xlsx"
        with zipfile.ZipFile(bad_xml, "w") as z:
            z.writestr("xl/workbook.xml", "<oops")
        csv = self.write("c.csv", b"a,b\n")
        result = await self.read([broken, str(bad_xml), csv])
        self.assertEqual([f["kind"] for f in result["files"]], ["other", "other", "text"])
        self.assertIn("run_python", result["files"][0]["note"])
        self.assertIn("run_python", result["files"][1]["note"])
        self.assertEqual(result["errors"], [])


class PrefetchBase(Base):
    def setUp(self):
        super().setUp()
        self.app = self.root / "app"
        (self.app / "files").mkdir(parents=True)
        (self.app / "output").mkdir()
        (self.app / "output" / "old.txt").write_text("previous output")
        (self.app / ".session").write_text("session=TOPSECRETVALUE")
        (self.app / "files" / "rules.txt").write_text("Rule 1: round down.")
        patcher = patch("potato.prefetch.APP_ROOT", str(self.app))
        patcher.start()
        self.addCleanup(patcher.stop)

    def extra(self, folder: str, count: int) -> None:
        (self.app / folder).mkdir(exist_ok=True)
        for n in range(count):
            (self.app / folder / f"{n:02}.txt").write_text("x")


class PrefetchTest(PrefetchBase):
    async def test_lists_and_reads_without_the_cookie(self):
        self.extra("data", 2)
        text, result = await read_inputs("Do it.", self.env, self.reader(), ())
        self.assertTrue(text.startswith("Inputs read by the harness before your first call."))
        self.assertIn(f"full texts are in {result['result_path']} (JSON path -> text).", text)
        self.assertIn("rules.txt", text)
        self.assertIn("Rule 1: round down.", text)
        self.assertEqual(result["count"], 3)
        self.assertIn(f"{self.app}/.session (session cookie", text)
        self.assertNotIn("TOPSECRET", text)
        self.assertNotIn("old.txt", text)
        self.assertNotIn("openpyxl", text)

    async def test_of_many_data_files_only_samples_are_read(self):
        self.extra("data", 41)
        reader = self.reader()
        text, result = await read_inputs("Do it.", self.env, reader, ())
        names = [Path(item["path"]).name for item in result["files"]]
        self.assertEqual(names, ["00.txt", "01.txt", "02.txt", "rules.txt"])
        self.assertIn(f"Much data: {self.app}/data. Below are samples only", text)
        self.assertNotIn("Not read yet", text)
        self.assertIsNone(reader.ahead)
        self.assertIn("41 files in total", text)
        self.assertIn("09.txt", text)
        self.assertNotIn("10.txt", text)

    async def test_light_folders_are_read_at_once_and_scans_beside_the_first_calls(self):
        self.extra("logs", 2)
        (self.app / "logs" / "long.txt").write_text("y" * 20_000)
        (self.app / "scans").mkdir()
        scan = self.app / "scans" / "a.pdf"
        scan.write_bytes(b"%PDF scan pages=41")
        reader = self.reader()
        text, result = await read_inputs("Do it.", self.env, reader, ())
        names = [Path(item["path"]).name for item in result["files"]]
        self.assertEqual(names, ["rules.txt", "00.txt", "01.txt", "long.txt"])
        self.assertEqual(sum(len(item["text"]) for item in result["files"][1:]), LIGHT_CHARS)
        self.assertIn(f"Not read yet: {self.app}/scans. Use read_documents for them.\n", text)
        # The call of the worker waits for these pages. Each is read once.
        own = await reader.read([str(self.app)], self.env)
        self.assertTrue(reader.ahead.done())
        self.assertIn("page 41 ---\ntext of file 1 page 41", self.full(own)[str(scan)])
        self.assertEqual(self.create.await_count, 5)

    def test_page_limit_and_list_limit(self):
        folder = lambda path, n, pages=0: {
            "path": path, "files": [{"name": f"{i}.pdf", "size": 1, "pages": pages} for i in range(n)]
        }
        with patch("potato.prefetch.APP_ROOT", "/app"):
            listing = {"folders": [folder("/app/files", 1, 30), folder("/app/x", 1, 11)],
                       "total": 2, "session": False}
            self.assertEqual(documents_to_read(listing), (["/app/files/0.pdf"], ["/app/x"], [], False))
            self.assertTrue(can_read_ahead(listing, ["/app/x"]))
            listing["folders"][1]["files"][0]["pages"] = AHEAD_PAGES + 1
            self.assertFalse(can_read_ahead(listing, ["/app/x"]))
            listing["folders"][1]["files"][0]["pages"] = 10
            self.assertEqual(documents_to_read(listing).unread, [])
        many = {"folders": [folder(f"/app/{n}", 25) for n in range(8)], "total": 200,
                "session": False}
        text = file_list(many)
        self.assertEqual(text.count(".pdf ("), 150)
        self.assertIn("200 files in total", text)
        self.assertNotIn("Not in Python here", text)
        text = file_list({**many, "folders": [], "missing": ["PIL", "docx"]})
        self.assertEqual(text, "Files:\nNot in Python here, and nothing can be installed: PIL, docx")

    def test_rule_documents_come_first(self):
        def item(path, kind):
            return {"path": path, "kind": kind, "pages": 1, "text": path}

        text = document_text({"files": [item("/app/files/a.txt", "text"),
                                        item("/app/files/z.pdf", "pdf")], "errors": []})
        self.assertLess(text.index("z.pdf"), text.index("a.txt"))

    async def test_rule_files_are_not_cut(self):
        long = self.write("big.txt", b"b" * 30000)
        rules = self.write("r.pdf", b"%PDF pages=1")
        result = await self.reader().read(
            [long, rules], self.env, inline_chars=100, first=f"{self.files}/"
        )
        self.assertNotIn("shortened", result["files"][1])
        self.assertTrue(result["files"][0]["shortened"])

    async def test_openpyxl_comes_with_the_harness_when_a_workbook_needs_it(self):
        workbook(self.app / "files" / "a.xlsx", [("S", "visible", "", "")])
        real = self.env.exec.side_effect
        commands = []

        async def execute(command, timeout_sec):
            commands.append(command)
            if "import openpyxl" in command:
                return ExecResult(return_code=0 if "zipfile" in command else 1)
            return ExecResult(return_code=0) if "mkdir" in command else await real(command, timeout_sec)

        self.env.exec.side_effect = execute
        text, _ = await read_inputs("Do it.", self.env, None, ())
        self.assertIn("openpyxl: available", text)
        self.assertNotIn("Documents:", text)
        self.assertNotIn("full texts", text)
        self.assertFalse([c for c in commands if "pip " in c])  # There is no network in round 2.
        sent = [call.args for call in self.env.upload_file.await_args_list]
        self.assertEqual([source.name.split("-")[0] for source, _ in sent], ["et_xmlfile", "openpyxl"])
        self.assertEqual([f"{WHEEL_FOLDER}/{source.name}" for source, _ in sent], [target for _, target in sent])
        output, _ = await read_inputs("Write `/app/output/r.xlsm`.", self.env, None, ())
        self.assertIn("openpyxl: available", output)

    def test_the_wheels_unpack_to_a_working_openpyxl(self):
        with tempfile.TemporaryDirectory() as folder:
            script = _UNPACK.replace("site.getsitepackages()[0]", repr(folder))
            check = f"import sys; sys.path[:0] = [{folder!r}]; import openpyxl; print(openpyxl.__file__, openpyxl.Workbook().active.title)"
            subprocess.run([sys.executable, "-I", "-c", script, str(WHEELS)], check=True)
            shown = subprocess.run([sys.executable, "-I", "-c", check], check=True, capture_output=True, text=True)
        self.assertTrue(shown.stdout.startswith(folder))
        self.assertIn("Sheet", shown.stdout)

    async def test_each_failing_or_slow_part_becomes_one_line(self):
        origins = (("http", "site.local", 80),)
        task = "Open http://site.local/ and `/app/output/r.xlsx`."
        env = AsyncMock()
        env.exec.side_effect = RuntimeError("docker gone")
        text, result = await read_inputs(task, env, self.reader(), origins)
        self.assertIsNone(result)
        self.assertIn("File list: failed (RuntimeError).", text)
        self.assertIn("openpyxl: failed (RuntimeError).", text)
        self.assertIn("Entry page http://site.local/: The page could not be read.", text)

        async def hang(command, timeout_sec):
            await asyncio.sleep(30)

        env.exec.side_effect = hang
        with patch("potato.prefetch.TIME_LIMIT", 0.2):
            text, _ = await read_inputs(task, env, self.reader(), origins)
        self.assertIn("File list: timed out.", text)
        self.assertIn("Entry page http://site.local/: timed out.", text)

        reader = self.reader()
        reader.read = AsyncMock(side_effect=ValueError("bad"))
        text, _ = await read_inputs("Do it.", self.env, reader, ())
        self.assertIn("Documents: failed (ValueError).", text)
        self.assertIn("rules.txt", text)

    async def test_entry_pages_are_limited(self):
        data = self.root / "page.json"
        links = [{"text": str(n), "url": f"http://site.local/{n}"} for n in range(60)]
        data.write_text(json.dumps({"links": links}))
        real = self.env.exec.side_effect

        async def page(url, *args, **kwargs):
            return {"source": "web_get", "kind": "html", "url": url, "text": "t" * 4000,
                    "data_path": str(data), "links": [], "forms": [{"action": "/save"}]}

        task = "http://site.local/a http://site.local/b http://site.local/c http://other.local/"
        with patch("potato.prefetch.web_get", page):
            self.env.exec.side_effect = real
            text, _ = await read_inputs(task, self.env, None, (("http", "site.local", 80),))
        self.assertEqual(text.count("Entry page"), 2)
        self.assertNotIn("t" * 2501, text)
        self.assertIn("http://site.local/39", text)
        self.assertNotIn("http://site.local/40", text)
        self.assertIn("/save", text)


class HistoryTest(unittest.TestCase):
    def test_the_harness_message_is_never_shortened(self):
        history = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"},
                   {"role": "user", "content": "h" * 30000}]
        for index in range(RECENT_PAIRS * 3):
            history.append({"role": "assistant", "tool_calls": [
                tool(json.dumps({"code": "c" * 3000}), "run_python", str(index))]})
            history.append({"role": "tool", "tool_call_id": str(index), "content": json.dumps(
                {"return_code": 0, "stdout": "o" * 3000, "stderr": ""})})
        for extended in (False, True):
            sent = request_messages(history, 10, extended=extended, planning=True)
            self.assertEqual(sent[2], history[2])


class AgentPrefetchTest(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_agent.PotatoTest.asyncSetUp
    read_trace = test_agent.PotatoTest.read_trace

    async def test_order_records_and_option_off_or_browser(self):
        app = self.agent.logs_dir / "app"
        (app / "files").mkdir(parents=True)
        (app / "files" / "scan.png").write_bytes(PNG)
        self.env.exec.side_effect = run_local
        self.create.side_effect = [
            facts_reply("=== file 1 page 1 ===\nhello", response_id="doc-9"),
            reply(tool("{}", "finish"), response_id="a1"),
        ]
        self.agent.options = Potato.parse_options(
            {"prefetch": True, "documents": True, "verify": False}
        )
        with patch("potato.prefetch.APP_ROOT", str(app)):
            await self.agent.run("Inspect", self.env, self.context)
        trace = self.read_trace()
        self.assertEqual([s.source for s in trace.steps], ["system", "user", "user", "agent", "agent"])
        self.assertIn("listed and read below the task", trace.steps[0].message)
        self.assertNotIn("In one call list inputs", trace.steps[0].message)
        self.assertEqual(trace.steps[2].extra, {"harness_context": True})
        self.assertIn("hello", trace.steps[2].message)
        self.assertEqual(trace.steps[3].extra["response_id"], "doc-9")
        sent = self.create.await_args.kwargs["messages"]
        self.assertEqual([m["role"] for m in sent], ["system", "user"])
        self.assertEqual(sent[1]["content"], f"Inspect\n\n{trace.steps[2].message}")
        path = json.loads(Path(
            trace.steps[2].message.split("full texts are in ")[1].split(" (JSON")[0]
        ).read_text())
        self.assertEqual(list(path.values()), ["hello"])
        shutil.rmtree(Path(
            trace.steps[2].message.split("full texts are in ")[1].split(" (JSON")[0]).parent)

        page = FakeBrowser({"start": FakePage([Item("text", 60, 60, "Vouchers")])})
        self.enterContext(patch("potato.desktop.run_program", page.run_program))
        browser = "Open http://gui.local:8000 with /app/.gui_token"
        for options, task in (({}, "Inspect"), ({"prefetch": True}, browser)):
            self.env.exec.reset_mock()
            self.create.side_effect = [reply(tool("{}", "finish"))]
            self.agent.options = Potato.parse_options({"verify": False, **options})
            await self.agent.run(task, self.env, self.context)
            trace = self.read_trace()
            first_look = ["user"] if task == browser else []
            self.assertEqual([s.source for s in trace.steps], ["system", "user", *first_look, "agent"])
            self.assertNotIn("listed and read below the task", trace.steps[0].message)
            self.assertNotIn("prefetch", trace.agent.extra)
            self.env.exec.assert_not_awaited()
        self.assertIn("In one call list inputs", SYSTEM_PROMPT)


if __name__ == "__main__":
    unittest.main()
