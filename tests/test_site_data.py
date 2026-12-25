"""site_data: the whole site read once, the dict-like pages, record details and URL documents."""

import asyncio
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

import test_agent
from harbor.environments.base import ExecResult
from potato.agent import SITE_PROMPT, Potato
from potato.prefetch import site_documents, site_text, task_ids
from potato.tools import ToolArgumentsError, parse_call, tool_definitions
from potato.web import SITE_SETUP
from potato.web_reader import Page, _shown, named_rows, page_reader, read_site, records
from test_agent import reply, tool
from test_documents import PNG, Base
from test_tools import run_local

MAIL = """<h1>Thư</h1><dl><dt>Tiêu đề</dt><dd>Yêu cầu A</dd></dl><pre class='thu'>Chào bạn,
xin duyệt.</pre><form method=post><table>
<tr><th>Tiêu đề</th><td><input name=t value='Re: Yêu cầu A'></td></tr>
<tr><th>Nội dung</th><td><textarea name=n></textarea></td></tr>
<tr><th>Gửi tới</th><td><input name=to value='an@a.vn'></td></tr>
<tr><th>Trạng thái</th><td><select name=s><option selected>Mới</option></select></td></tr></table></form>"""


class DetailsTest(TestCase):
    def test_reply_form_does_not_hide_the_mail(self):
        page = Page("http://a.local/m")
        page.feed(MAIL)
        details = page.snapshot("http://a.local/m")["details"]
        self.assertEqual(details["Tiêu đề"], "Yêu cầu A")
        self.assertEqual(details["Nội dung"], "Chào bạn,\nxin duyệt.")
        self.assertEqual(details["Gửi tới"], "an@a.vn")
        self.assertEqual(details["Trạng thái"], "Mới")

    def test_ticket_block_and_pictures(self):
        page = Page("http://a.local/t")
        page.feed("<div class='noi-dung'><p>Máy <b>hỏng</b></p></div><img src='/f/scan.png' alt=''>"
                  "<img src='data:image/png;base64,x'>")
        snapshot = page.snapshot("http://a.local/t")
        self.assertEqual(snapshot["details"], {"Nội dung": "Máy hỏng"})
        self.assertEqual(
            snapshot["links"], [{"text": "scan.png", "url": "http://a.local/f/scan.png", "image": True}]
        )


NAV = '<a href="/">Home</a><a href="/tickets">Tickets</a><img src="/logo.png">'


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        path, query = urlsplit(self.path).path, parse_qs(urlsplit(self.path).query)
        kind, body = "text/html; charset=utf-8", ""
        if path == "/":
            body = f"<title>Home - ACME</title>{NAV}"
        elif path == "/tickets" and "id" not in query:
            body = (
                f"<title>Tickets - ACME</title>{NAV}<table><tr><th>Id<th>TT"
                '<tr><td><a href="/tickets?id=1">T1</a><td>mới'
                '<tr><td><a href="/tickets?id=2">T2</a><td>mới</table>'
                "<h2>Thư đã gửi</h2><table><tr><th>Đến<tr><td>an@a.vn</table>"
            )
        elif path == "/tickets":
            number = query["id"][0]
            body = (
                f"<title>T{number} - ACME</title>{NAV}<dl><dt>Mã</dt><dd>T{number}</dd></dl>"
                f'<a href="/file?ten=a{number}.pdf#view=FitH">hóa đơn</a>'
                f'<a href="/data{number}.xml">xml</a><img src="/shot{number}">'
            )
        elif path == "/claims" and "id" not in query:
            rows = "".join(
                f'<tr><td><a href="/claims?id=C{i:03}">C{i:03}</a><td>NV-{i}'
                f"<td>{'CD' if i in (7, 31) else 'TC' if i % 5 == 0 else 'DD'}"
                for i in range(1, 61)
            )
            body = (f"<title>Claims - ACME</title>{NAV}<table><tr><th>Số CT<th>Người<th>TT{rows}</table>"
                    "<h2>Trả hàng</h2><table><tr><th>Số<th>Chứng từ<tr><td>1<td>hỏi về C042.</table>")
        elif path == "/claims":
            body = (
                f"<title>{query['id'][0]} - ACME</title>{NAV}<dl><dt>Chức danh</dt><dd>Nhân viên</dd>"
                f"<dt>Mã</dt><dd>{query['id'][0]}-x</dd></dl>"
                "<table><tr><th>Khoản<th>Tiền<tr><td>Phòng<td>800.000</table>"
            )
        elif path == "/start":
            body = '<title>Home - ACME</title><a href="/stock">Kho</a>'
        elif path == "/stock":
            table = "<h2>Kho {0}</h2><table><tr><th>Mã<th>SL<tr><td>{0}1<td>5<tr><td>{0}2<td>7</table>"
            cells = "".join(f'<input name="DC[X{i}]">' for i in range(1, 6))
            body = (
                "<title>Kho - ACME</title><a href='/start'>Home</a><a href='/slips'>Phiếu kho</a>"
                "<a href='/count'>Kiểm kê</a><a href='/stock?tu=2'>Tiếp</a><a href='/help.pdf'>Trợ giúp</a>"
                f"{table.format('A')}{table.format('B')}<form method=post>{cells}<input name=GHI_CHU></form>"
            )
        elif path == "/slips":
            body = "<title>Phiếu - ACME</title><table><tr><th>Số<th>Ngày<tr><td>PN-1<td>01/12/2026</table>"
        elif path == "/count":
            body = (
                "<title>Kiểm kê - ACME</title><form method=post action='/count'><select name=kho>"
                "<option value=A><option value=B></select><input name=sl></form>"
            )
        elif path.startswith("/data"):
            kind, body = "application/xml", "<hoadon/>"
        elif path == "/app":
            body = '<title>App</title><div id=x></div><script src="/app.js"></script>'
        elif path == "/app.js":
            kind = "text/javascript"
            body = ('fetch("/api/claims");fetch("/api/claims/"+id);'
                    'window.open(`/api/attachments/${name}`)')
        elif path == "/api/claims":
            kind, body = "application/json", '{"items":[{"id":"C1","scan":"hd 1.png"}],"total":1}'
        elif path == "/api/claims/C1":
            kind, body = "application/json", '{"id":"C1","scan":"hd 1.png","attachment":"x.xml"}'
        elif path.startswith("/api/attachments/"):
            kind, body = "text/plain", "text of " + path.rsplit("/", 1)[1]
        data = body.encode()
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class SiteTest(TestCase):
    cookie = "session=secretvalue123"

    def setUp(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base = f"http://127.0.0.1:{server.server_port}"
        self.allowed = {("http", "127.0.0.1", server.server_port)}
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.session, self.saved = folder / "session", folder / "site.json"
        self.session.write_text(self.cookie, encoding="utf-8")

    def site(self, path, names=()):
        summary = read_site(
            self.base + path, self.allowed, str(self.session), str(self.saved), names
        )
        return summary, json.loads(self.saved.read_text(encoding="utf-8"))

    def test_html_lists_record_pages_and_files(self):
        summary, site = self.site("/")
        self.assertEqual(list(site), ["Tickets", "Thư đã gửi"])
        row = site["Tickets"][1]
        self.assertEqual((row["Id"], row["_url"]), ("T2", self.base + "/tickets?id=2"))
        self.assertEqual(row["_page"]["details"], {"Mã": "T2"})
        self.assertEqual(
            {f["name"]: f["text"] for f in row["_files"]},
            {"a2.pdf": "", "data2.xml": "<hoadon/>", "shot2": ""},
        )
        links = [link["url"] for link in row["_page"]["links"]]
        self.assertNotIn(self.base + "/tickets", links)
        self.assertEqual(site["Thư đã gửi"], [{"Đến": "an@a.vn", "_files": []}])
        self.assertEqual(len(summary["documents"]), 4)
        entry = summary["lists"][0]
        self.assertEqual((entry["count"], entry["record_pages"], entry["documents"]), (2, "all", 6))
        self.assertEqual(entry["text"], "<hoadon/>")
        text = site_text(summary)
        self.assertIn('site["Tickets"] is a list of dicts: row["Id"]', text)
        self.assertIn('row["_files"][0]["text"]', text)
        self.assertNotIn("secretvalue", text + self.saved.read_text(encoding="utf-8"))

    def test_equal_tables_and_parts_that_only_a_list_links_to(self):
        summary, site = self.site("/start")
        self.assertEqual(list(site), ["Kho", "Phiếu"])
        self.assertEqual(
            [(row["Mã"], row["table heading"]) for row in site["Kho"]],
            [("A1", "Kho A"), ("A2", "Kho A"), ("B1", "Kho B"), ("B2", "Kho B")],
        )
        self.assertEqual(site["Phiếu"][0]["Số"], "PN-1")
        self.assertTrue(summary["complete"])
        text = site_text(summary)
        self.assertIn('"DC[X1] (one per row)", "GHI_CHU"', text)
        self.assertNotIn("DC[X2]", text)
        self.assertIn('"form page": "Kiểm kê"', text)
        self.assertIn('"kho=A|B", "sl"', text)

    def test_more_parts_than_the_limit_are_not_called_complete(self):
        with patch("potato.web_reader.SITE_MORE_SECTIONS", 1):
            summary, site = self.site("/start")
        self.assertFalse(summary["complete"])

    def test_limits_keep_the_rows(self):
        with patch("potato.web_reader.SITE_ROWS_ONLY", 1), patch("potato.web_reader.SITE_OPEN_ROWS", 1):
            summary, site = self.site("/")
        self.assertEqual(summary["lists"][0]["record_pages"], "rows only")
        self.assertIn("_page", site["Tickets"][0])  # The sample.
        self.assertNotIn("_page", site["Tickets"][1])

    def test_rows_worth_seeing_are_in_the_first_message(self):
        with patch("potato.web_reader.SITE_ROWS_ONLY", 45):
            summary, site = self.site("/claims", task_ids("Xử lý phiếu C005 (hồ sơ C-9, SP 12)."))
        entry = summary["lists"][0]
        self.assertEqual(entry["record_pages"], "rows only")
        self.assertEqual(entry["values"], {"TT": {"DD": 46, "TC": 12, "CD": 2}})
        self.assertEqual(entry["record"]["details"]["Chức danh"], "Nhân viên")
        # The rare state, the row named in the task, the row that a short list names, and the sample.
        read = [row["Số CT"] for row in site["Claims"] if "_page" in row]
        self.assertEqual(read, ["C001", "C005", "C007", "C031", "C042"])
        text = site_text(summary)
        self.assertIn('### site["Claims"], 4 of 60 rows\nSố CT | Người | TT\n', text)
        self.assertIn("(the same on all their record pages: Chức danh: Nhân viên; "
                      "Khoản | Tiền: Phòng | 800.000)", text)
        self.assertIn("C007 | NV-7 | CD\n  + Mã: C007-x", text)
        self.assertNotIn("C008", text)
        self.assertIn('### site["Trả hàng"], 1 of 1 rows\nSố | Chứng từ\n1 | hỏi về C042.', text)
        self.assertIn("Never guess URLs", text)

    def test_long_rows_are_cut(self):
        rows = [{"Mã": f"A{i}", "Nội dung": "x" * 300} for i in range(30)]
        text = _shown(rows, ["Mã", "Nội dung"])
        self.assertLess(len(text), 5100)
        self.assertIn("(14 more rows are in `site`)", text)
        self.assertEqual(_shown(rows[:1], ["Mã", "Nội dung"], 100), "")

    def test_text_that_the_list_cuts_is_shown_whole(self):
        whole = "Chào shop, máy xay của tôi kêu to ngay từ lần đầu dùng, nhờ shop hoàn tiền giúp."
        page = {"ok": True, "details": {"Đơn": "DH-1"}, "text": f"Phiếu YC-1\n{whole}\nĐóng phiếu"}
        for cut in (whole[:40], whole[:40] + "…"):
            text = _shown([{"Mã": "YC-1", "Nội dung": cut, "_page": page}], ["Mã", "Nội dung"])
            self.assertIn(f"  + Đơn: DH-1; Nội dung: {whole} Đóng phiếu", text)
        # Nothing is added twice, for a whole sentence or for a short cell.
        for cell, details, count in ((whole[:40], {"Nội dung": whole}, 2), (whole, {}, 1), ("Chào", {}, 1)):
            row = {"Mã": "YC-1", "Nội dung": cell, "_page": page | {"details": details}}
            self.assertEqual(_shown([row], ["Mã", "Nội dung"]).count("Nội dung"), count)

    def test_javascript_app(self):
        summary, site = self.site("/app")
        row = site["claims"][0]
        self.assertIn("C1 | hd 1.png\n  + attachment: x.xml; file: x.xml", summary["shown"][0]["text"])
        self.assertEqual(row["_url"], self.base + "/api/claims/C1")
        self.assertEqual(row["_page"]["json"]["attachment"], "x.xml")
        self.assertEqual(
            row["_files"],
            [
                {"name": "hd 1.png", "url": self.base + "/api/attachments/hd%201.png", "text": ""},
                {"name": "x.xml", "url": self.base + "/api/attachments/x.xml", "text": "text of x.xml"},
            ],
        )

    def test_pages_work_as_list_and_dict(self):
        web_pages = page_reader([list(a) for a in self.allowed], str(self.session))
        urls = [self.base + "/tickets?id=1", self.base + "/tickets?id=2"]
        with patch("sys.stdout", new_callable=io.StringIO):
            pages = web_pages(urls)
        self.assertEqual([p["url"] for p in pages], urls)
        self.assertIs(pages[urls[1]], pages[1])
        self.assertIs(pages.get(urls[0]), pages[0])
        self.assertIsNone(pages.get("x"))
        self.assertIn(urls[0], pages)
        self.assertEqual(list(pages.keys()), urls)
        self.assertEqual(list(pages.values()), pages[:])
        self.assertEqual([url for url, _ in pages.items()], urls)
        self.assertEqual(len(json.loads(json.dumps(pages)) + pages), 4)


    def test_table_rows_also_go_by_column_name(self):
        table = {"headers": ["Mã", "SL"], "rows": [["A", "1"], ["B"]]}
        full, short = named_rows({"tables": [table]})["tables"][0]["rows"]
        self.assertEqual((full["SL"], full[0], full.get("x", 0)), ("1", "A", 0))
        self.assertEqual((dict(full), json.dumps(full)), ({"Mã": "A", "SL": "1"}, '["A", "1"]'))
        self.assertIs(type(short), list)  # A cell is missing, so the names could be wrong.
        with self.assertRaisesRegex(KeyError, "the columns are"):
            full["Số lượng"]


class RecordsTest(TestCase):
    def test_record_pages_are_read_when_used(self):
        calls = []

        def read(urls):
            calls.append(list(urls))
            return [{"ok": u != "u4", "url": u, "error": "HTTP 404.", "text": u * 2} for u in urls]

        rows = records([{"Mã": str(i), "_url": f"u{i}"} for i in range(6)] + [{"Mã": "x"}], read)
        self.assertNotIn("_page", rows[1])
        self.assertEqual(rows[1]["_page"]["text"], "u1u1")
        self.assertEqual([row["_page"]["text"] for row in rows[:4]], ["u0u0", "u1u1", "u2u2", "u3u3"])
        self.assertEqual(rows[5].get("_page")["text"], "u5u5")
        self.assertEqual(calls, [["u1"], ["u0", "u2", "u3", "u4", "u5"]])
        with self.assertRaisesRegex(KeyError, "u4: HTTP 404"):
            rows[4]["_page"]
        self.assertIsNone(rows[6].get("_page"))
        self.assertEqual((rows[0].get("Mã"), rows[0].get("SL", 1)), ("0", 1))
        with self.assertRaisesRegex(KeyError, r"'SL'; this row has \['Mã'\]"):
            rows[6]["SL"]
        self.assertEqual(json.loads(json.dumps(rows[6])), {"Mã": "x"})


class SetupTest(TestCase):
    def test_site_is_defined_only_with_the_file(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        site, texts = folder / "site.json", folder / "texts.json"
        source = SITE_SETUP.replace("/tmp/potato-site.json", site.as_posix())
        source = source.replace("/tmp/potato-site-texts.json", texts.as_posix())
        namespace = {}
        exec(source, namespace)
        self.assertNotIn("site", namespace)
        site.write_text('{"L":[{"_files":[{"url":"u","text":""}]}]}', encoding="utf-8")
        texts.write_text('{"u":"long text"}', encoding="utf-8")
        exec(source, namespace)
        self.assertEqual(namespace["site"]["L"][0]["_files"][0]["text"], "long text")
        namespace = {"_records": lambda rows: records(rows, None)}
        exec(source, namespace)
        with self.assertRaisesRegex(KeyError, "this row has"):
            namespace["site"]["L"][0]["Mã"]


class UrlDocumentTest(Base):
    async def test_urls_are_downloaded_and_named_by_url(self):
        url = "http://a.local/f/scan.png"
        saved = self.write("saved.png", PNG)
        reader = self.reader()
        reader.download = AsyncMock(return_value=[
            {"url": url, "path": saved}, {"url": url + "2", "error": "HTTP 404."}
        ])
        result = await self.read([url, url + "2"], reader)
        self.assertEqual([f["path"] for f in result["files"]], [url])
        self.assertEqual(result["errors"], [{"path": url + "2", "error": "HTTP 404."}])
        self.assertEqual(list(self.full(result)), [url])

    def test_argument_and_description(self):
        def parse(**kwargs):
            call = tool(json.dumps({"paths": ["http://a.local/x.pdf"]}), "read_documents")
            return parse_call(reply(call), documents=True, **kwargs)

        parse(web_python=True)
        with self.assertRaises(ToolArgumentsError):
            parse()
        for web_python in (False, True):
            tools = tool_definitions(False, documents=True, web=True, web_python=web_python)
            found = next(t for t in tools if t["function"]["name"] == "read_documents")
            self.assertEqual("http(s) URLs" in found["function"]["description"], web_python)


class SiteDocumentsTest(IsolatedAsyncioTestCase):
    async def test_reads_in_parallel_and_refuses_too_many_pages(self):
        summary = {"documents": [["http://a.local/a.pdf", "a.pdf", "mails"]], "left_out": 0}
        env = AsyncMock()
        reader = MagicMock()
        reader.read = AsyncMock(return_value={
            "result_path": "/tmp/r.json", "errors": [],
            "files": [{"path": "http://a.local/a.pdf", "text": "Hóa đơn"}],
        })
        for pages in (2, 121):
            item = {"url": "http://a.local/a.pdf", "path": "/tmp/a.pdf", "pages": pages}
            with patch("potato.prefetch.fetch_documents", AsyncMock(return_value=[item])):
                note = await site_documents(summary, reader, env, ())
            if pages == 2:
                self.assertIn("1 of 1 read", note)
                self.assertIn('[http://a.local/a.pdf | site["mails"]]\nHóa đơn', note)
                with patch("potato.prefetch.SITE_DOCUMENT_CHARS", 3), patch(
                    "potato.prefetch.fetch_documents", AsyncMock(return_value=[item])
                ):
                    self.assertIn('Sample of site["mails"]', await site_documents(summary, reader, env, ()))
                self.assertEqual(reader.read.await_args.kwargs["parallel"], 5)
                # One character more than is shown whole: a cut text is never taken for a whole one.
                self.assertEqual(reader.read.await_args.kwargs["inline_chars"], 4)
                self.assertIn("potato-site-texts.json", env.exec.await_args.args[0])
            else:
                self.assertIn("121 pages", note)
                self.assertEqual(reader.read.await_count, 2)


class SiteAgentTest(IsolatedAsyncioTestCase):
    asyncSetUp = test_agent.PotatoTest.asyncSetUp
    read_trace = test_agent.PotatoTest.read_trace

    async def test_documents_are_appended_after_the_first_message(self):
        async def read_inputs(*args, site_data=False, tasks=None, **kwargs):
            self.assertTrue(site_data)

            async def work():
                await asyncio.sleep(0)
                return "Site documents: 1 of 1 read."

            tasks.append(asyncio.create_task(work()))
            return "FIRST", None

        self.env.exec.side_effect = run_local
        self.create.side_effect = [reply(tool("{}", "finish"))]
        self.agent.options = Potato.parse_options({
            "prefetch": True, "documents": True, "verify": False,
            "web_python": True, "site_data": True,
        })
        with patch("potato.agent.read_inputs", read_inputs):
            await self.agent.run("Inspect http://shop.local:8000/ with /app/.session", self.env, self.context)
        trace = self.read_trace()
        self.assertIn(SITE_PROMPT, trace.steps[0].message)
        self.assertEqual(trace.steps[3].message, "Site documents: 1 of 1 read.")
        self.assertEqual(trace.steps[3].extra, {"harness_context": True})
        sent = self.create.await_args.kwargs["messages"]
        self.assertTrue(sent[1]["content"].endswith("FIRST\n\nSite documents: 1 of 1 read."))
