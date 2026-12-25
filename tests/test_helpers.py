"""number(), web_rows, the page shape, the compressed setup and linked documents."""

import io
import json
import shlex
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import parse_qs, urlsplit

from harbor.environments.base import ExecResult
from potato.helpers import HELPERS_SETUP, number
from potato.prefetch import read_inputs
from potato.verify import rule_documents
from potato.web import page_setup
from potato.web_reader import fetch_documents, map_site, page_reader, read_batch


class NumberTest(TestCase):
    def test_amounts_and_quantities(self):
        for text, expected in (
            ("2.650.000 ₫", 2650000), ("265.000 ₫", 265000), ("1.234,5", 1234.5),
            ("12,5%", 12.5), ("1,250,000", 1250000), ("1,234.5", 1234.5), ("(1.000)", -1000),
            ("-1.000 đ", -1000), ("3", 3), ("1.5", 1.5), ("0,75", 0.75), ("0,750", 0.75),
            ("1 250 000", 1250000), ("1\xa0250\xa0000 đ", 1250000), ("3 chai", 3),
            (7, 7), (2.5, 2.5), ("", None), ("Đang bán", None), (None, None),
        ):
            with self.subTest(text=text):
                self.assertEqual(number(text), expected)
                self.assertIs(type(number(text)), type(expected))
        for text in ("2 hộp x 3", "12/03/2026", "1.2.3", "250k", "1,5 triệu"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                number(text)

    def test_setup_source_defines_number(self):
        namespace = {}
        exec(HELPERS_SETUP, namespace)
        self.assertEqual(namespace["number"]("1.000 ₫"), 1000)
        for name in ("csv", "json", "re", "Path", "date", "datetime", "timedelta", "Counter", "defaultdict"):
            self.assertIn(name, namespace)


class SetupSizeTest(TestCase):
    def test_setup_and_command_stay_small(self):
        origins = (("http", "shop.local", 8080),)
        setup = HELPERS_SETUP + page_setup(origins, post=True)
        self.assertLess(len(shlex.quote(setup).encode()), 60_000)
        namespace = {}
        exec(setup, namespace)
        self.assertTrue(callable(namespace["web_rows"]) and callable(namespace["web_post"]))


def table(rows, extra=""):
    cells = "".join(
        f'<tr><td><a href="/list/{i}">R{i}</a><td>{i}.000 ₫<td>x<td>y' for i in rows
    )
    return f"<table><tr><th>Id<th>Price<th>Note<th>Note{cells}</table>{extra}"


def pager(page, last):
    shown = sorted({1, 2, 3, last, min(page + 1, last)})
    return "<div>Trang " + " ".join(
        str(n) if n == page else f'<a href="/list?m=a&trang={n}">{n}</a>' for n in shown
    ) + "</div>"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        path, query = urlsplit(self.path).path, parse_qs(urlsplit(self.path).query)
        kind, status, body = "text/html; charset=utf-8", 200, ""
        if path == "/list":
            page = int(query.get("trang", ["1"])[0])
            body = table(range((page - 1) * 2, page * 2), pager(page, 7))
            if page == 5 and "broken" in query.get("m", [""])[0]:
                status = 500
        elif path == "/two":  # Eight codes on every page; only the programs are paged.
            page = int(query.get("trang", ["1"])[0])
            codes = "".join(f"<tr><td>C{i}<td>{i}" for i in range(8))
            programs = "".join(f"<tr><td>P{i}<td>open" for i in range(page * 4 - 4, page * 4))
            body = (
                f"<table><tr><th>Code<th>Used{codes}</table>"
                f"<table><tr><th>Program<th>State{programs}</table>"
                + "".join(f'<a href="/two?trang={n}">{n}</a>' for n in range(1, 4))
            )
        elif path == "/api":
            offset = int(query.get("offset", ["0"])[0])
            kind = "application/json"
            body = json.dumps({
                "items": [{"id": i} for i in range(offset, min(offset + 2, 5))], "total": 5,
                "nextOffset": offset + 2 if offset + 2 < 5 else None,
            })
        elif path == "/":
            body = '<title>Home</title><p>Shop system</p><a href="/stock">Stock</a>'
        elif path == "/stock":
            body = (
                '<title>Stock</title><p>Shop system</p><p>Trang 1 2 3 … 48</p><p>3 rows</p>'
                '<a href="/f/quy_trinh_nhap_kho.pdf">quy_trinh_nhap_kho.pdf</a>'
                '<a href="/f/big.png">scan</a><table><tr><th>Sku<tr><td>P1</table>'
            )
        elif path.startswith("/f/"):
            kind = "application/pdf" if path.endswith("pdf") else "image/png"
            body = "%PDF-1.4" if path.endswith("pdf") else "x" * (3 * 1024 * 1024 + 10)
        else:
            status = 404
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class RowsTest(TestCase):
    cookie = "session=secretvalue123"

    def setUp(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.site = f"http://127.0.0.1:{server.server_port}"
        self.allowed = {("http", "127.0.0.1", server.server_port)}
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        session = self.tmp / "session"
        session.write_text(self.cookie, encoding="utf-8")
        self.web_pages = page_reader([list(a) for a in self.allowed], str(session))

    def rows(self, path):
        with patch("sys.stdout", new_callable=io.StringIO) as out:
            rows = self.web_pages.rows(self.site + path)
        return rows, out.getvalue()

    def test_all_pages_with_gaps_and_duplicate_headers(self):
        for path in ("/list?m=a", "/list?m=a&trang=3"):
            rows, output = self.rows(path)
            self.assertEqual([r["Id"] for r in rows], [f"R{i}" for i in range(14)])
            self.assertEqual(
                rows[3],
                {"Id": "R3", "Price": "3.000 ₫", "Note": "x", "Note 2": "y",
                 "_url": self.site + "/list/3"},
            )
            self.assertEqual(
                output, "web_rows: 14 rows from 7 pages; columns: Id, Price, Note, Note 2\n"
            )

    def test_incomplete_lists_are_loud(self):
        with patch("potato.web_reader.ROWS_PAGES", 3):
            rows, output = self.rows("/list?m=a")
        self.assertEqual(len(rows), 6)
        self.assertIn("INCOMPLETE", output)
        self.assertIn("INCOMPLETE", self.rows("/missing")[1])

    def test_a_table_repeated_on_every_page_counts_once(self):
        rows, output = self.rows("/two")
        self.assertEqual([r["Program"] for r in rows], [f"P{i}" for i in range(12)])
        self.assertIn("another table here has 8 rows (Code, Used): web_rows(url, column='Code')", output)
        with patch("sys.stdout", new_callable=io.StringIO):
            codes = self.web_pages.rows(self.site + "/two", column="Code")
            none = self.web_pages.rows(self.site + "/two", column="Missing")
        self.assertEqual([r["Used"] for r in codes], [str(i) for i in range(8)])
        self.assertEqual(none, [])

    def test_json_list_follows_next_offset(self):
        rows, output = self.rows("/api")
        self.assertEqual(rows, [{"id": i} for i in range(5)])
        self.assertIn("5 rows from 3 pages; columns: id", output)
        self.assertNotIn("WARNING", output)

    def test_one_page_shape(self):
        with patch("sys.stdout", new_callable=io.StringIO):
            good, bad = self.web_pages([self.site + "/list?m=a", self.site + "/missing"])
        self.assertEqual((good["ok"], good["final_url"]), (True, good["url"]))
        self.assertEqual(
            (bad["ok"], bad["text"], bad["tables"], bad["links"], bad["forms"], bad["details"]),
            (False, "", [], [], [], {}),
        )
        batch = read_batch(
            [self.site + "/list?m=a", self.site + "/missing"], None, self.allowed, self.cookie,
            full_pages=True,
        )
        saved = json.loads(Path(batch["result_path"]).read_text())
        self.assertNotIn("results", saved)
        self.assertEqual([p["ok"] for p in saved["pages"]], [True, False])
        self.assertEqual(saved["pages"][1]["url"], self.site + "/missing")
        self.assertEqual(saved["pages"][1]["tables"], [])
        self.assertIn("['pages']", batch["usage"])

    def test_map_text_documents_and_downloads(self):
        sections = map_site(self.site + "/", self.allowed, self.cookie)["sections"]
        self.assertEqual(sections[0]["text"], "3 rows | quy_trinh_nhap_kho.pdf scan")
        self.assertEqual(
            [d["text"] for d in sections[0]["documents"]], ["quy_trinh_nhap_kho.pdf", "scan"]
        )
        urls = [d["url"] for d in sections[0]["documents"]] + [self.site + "/f/no.html"]
        pdf, big, missing = fetch_documents(urls, self.allowed, self.cookie)["files"]
        self.assertTrue(pdf["path"].endswith("/quy_trinh_nhap_kho.pdf"))
        self.assertIn("3 MiB", big["error"])
        self.assertIn("error", missing)


class LinkedDocumentsTest(IsolatedAsyncioTestCase):
    async def test_linked_documents_join_the_local_ones(self):
        site = "http://a.local"
        saved = "/tmp/potato-doc-x/0/quy_trinh_nhap_kho.pdf"
        section = {"url": site + "/stock", "documents": [
            {"text": "rules", "url": site + "/f/quy_trinh_nhap_kho.pdf"},
            {"text": "gone", "url": site + "/f/gone.pdf"},
            {"text": "sheet", "url": site + "/f/a.xlsx"},
        ]}

        async def run(command, timeout_sec):
            args = shlex.split(command)
            if "--map" in args:
                return ExecResult(return_code=0, stdout=json.dumps({"sections": [section]}))
            if "--fetch" in args:
                self.assertEqual(len(json.loads(args[5])), 2)
                return ExecResult(return_code=0, stdout=json.dumps({"files": [
                    {"url": site + "/f/quy_trinh_nhap_kho.pdf", "path": saved},
                    {"url": site + "/f/gone.pdf", "error": "HTTP 404."},
                ]}))
            if "--pages" in args:
                return ExecResult(return_code=0, stdout='{"kind":"html","title":"T"}')
            return ExecResult(return_code=1)

        env = AsyncMock()
        env.exec.side_effect = run
        reader = MagicMock()
        reader.read = AsyncMock(return_value={
            "source": "read_documents", "result_path": "/tmp/r.json", "errors": [],
            "files": [{"path": saved, "kind": "pdf", "pages": 1, "text": "Nhap kho"}],
        })
        text, result = await read_inputs(
            f"Open {site}/", env, reader, (("http", "a.local", 80),)
        )
        self.assertEqual(reader.read.await_args.args[0], [saved])
        self.assertIn(f"[{site}/f/quy_trinh_nhap_kho.pdf (saved {saved}) | pdf", text)
        self.assertIn(f"Document {site}/f/gone.pdf: not downloaded (HTTP 404.).", text)
        self.assertEqual(rule_documents(result), {saved: "Nhap kho"})
        other = {"files": [{**result["files"][0], "path": "/tmp/potato-doc-x/0/anh.pdf"}]}
        self.assertEqual(rule_documents(other), {})
