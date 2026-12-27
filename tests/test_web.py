"""Read-only web tool behavior and container boundaries."""

import io
import json
import os
import shlex
import tempfile
import threading
from contextlib import redirect_stdout
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import parse_qs

from potato.desktop import desktop_for
from potato.tools import tool_definitions
from potato.python_session import PythonSession
from potato.tools import execute_tool
from potato.web import (
    SIMILAR_PAGE_CALLS,
    PageGuard,
    page_setup,
    page_shape,
    track_confirmations,
    web_get,
    web_origins,
    web_submit,
)
from potato.web_reader import (
    MAX_BATCH_FILE_BYTES,
    MAX_BATCH_URLS,
    Page,
    WebReadError,
    _plain_text,
    confirm_request,
    fetch,
    logged_submit,
    page_reader,
    post_sender,
    read_batch,
    read_posts,
    read_web,
    submit_web,
)

SITE = "http://shop.local:8080"
ORIGINS = (("http", "shop.local", 8080),)


class WebOptionsTest(IsolatedAsyncioTestCase):
    def test_tool_is_scoped_to_declared_session_origins(self):
        task = f"Read [{SITE}/admin]({SITE}/admin) using `/app/.session`."
        self.assertEqual(web_origins(task), ORIGINS)
        self.assertEqual(web_origins(f"Read {SITE}/admin using /app/.session."), ORIGINS)
        self.assertEqual(web_origins(f"Read {SITE}/admin using /app/.session.old."), ())
        self.assertEqual(
            web_origins(f"Read {SITE}/admin and /app/files/session.txt."), ()
        )
        browser = desktop_for("http://gui.local:8000 /app/.gui_token")
        for planning, desktop, web, expected in (
            (False, None, False, False),
            (True, None, True, True),
            (True, browser, True, False),
        ):
            tools = {
                t["function"]["name"]
                for t in tool_definitions(planning, desktop, web=web)
            }
            self.assertEqual("web_get" in tools, expected)

    async def test_rejects_wrong_origin_without_contacting_container(self):
        env = AsyncMock()
        for url in (
            "/files/one.pdf",
            "http://shop.local:8081",
            "http://test@shop.local:8080",
        ):
            self.assertIn("error", await web_get(url, ORIGINS, env, 10))
        env.exec.assert_not_awaited()


    async def test_single_url_uses_legacy_command_and_payload(self):
        env = AsyncMock()
        env.exec.return_value = MagicMock(
            return_code=0,
            stdout=json.dumps({"kind": "html", "data_path": "/tmp/page.json"}),
        )
        result = await web_get(SITE + "/page", ORIGINS, env, 10)
        self.assertEqual(
            result,
            {"source": "web_get", "kind": "html", "data_path": "/tmp/page.json"},
        )
        command = shlex.split(env.exec.await_args.args[0])
        self.assertEqual(command[:3], ["python3", "-I", "-c"])
        self.assertEqual(command[-2], SITE + "/page")
        self.assertEqual(json.loads(command[-1]), [["http", "shop.local", 8080]])
        self.assertEqual(env.exec.await_args.kwargs, {"timeout_sec": 10})

    async def test_batch_array_and_file_paths_use_container_script(self):
        env = AsyncMock()
        env.exec.return_value = MagicMock(
            return_code=0,
            stdout=json.dumps(
                {
                    "batch": True,
                    "count": 1,
                    "ok": 1,
                    "failed": 0,
                    "result_path": "/tmp/batch.json",
                    "errors": [],
                }
            ),
        )
        result = await web_get(None, ORIGINS, env, 10, file="/tmp/urls.json")
        self.assertEqual(
            (result["source"], result["batch"], result["result_path"]),
            ("web_get", True, "/tmp/batch.json"),
        )
        args = shlex.split(env.exec.await_args.args[0])
        self.assertEqual(args[4], "--batch")
        self.assertEqual(json.loads(args[5]), {"urls": [], "file": "/tmp/urls.json"})
        self.assertEqual(json.loads(args[6]), [["http", "shop.local", 8080]])
        self.assertEqual(args[7], "9")
        self.assertEqual(env.exec.await_args.kwargs["timeout_sec"], 10)

        env.reset_mock()
        await web_get([SITE + "/a", SITE + "/b"], ORIGINS, env, 20)
        args = shlex.split(env.exec.await_args.args[0])
        self.assertEqual(
            json.loads(args[5]), {"urls": [SITE + "/a", SITE + "/b"], "file": None}
        )
        self.assertEqual(args[7], "19")
        self.assertEqual(env.exec.await_args.kwargs["timeout_sec"], 20)

    async def test_batch_rejections_happen_without_contacting_container(self):
        env = AsyncMock()
        cases = [
            ({"url": [SITE + "/a"]}, {"web_batch": False}, "Batch web_get is disabled"),
            (
                {"url": None},
                {"file": "/tmp/urls.json", "web_batch": False},
                "Batch web_get is disabled",
            ),
            ({"url": None}, {"file": "relative.json"}, "absolute JSON list"),
            ({"url": None}, {}, "Provide a URL"),
            ({"url": [SITE + "/a"] * (MAX_BATCH_URLS + 1)}, {}, "Too many URLs"),
        ]
        for args, kwargs, message in cases:
            with self.subTest(kwargs=kwargs, message=message):
                result = await web_get(args["url"], ORIGINS, env, 10, **kwargs)
                self.assertIn(message, result["error"])
        env.exec.assert_not_awaited()


class WebReaderTest(TestCase):
    def test_large_table_full_snapshot_absolute_links_and_form_fields(self):
        rows = "".join(f"<tr><td>{index}<td>{100 + index}" for index in range(2646))
        html = (
            "<!doctype html><title>Đơn hàng</title><script>secret()</script>"
            '<a href="?page=2">Trang 2</a><a href="/files/Báo cáo.pdf">Tệp PDF</a>'
            '<form action="save" method="post"><input type="hidden" name="id" value="7">'
            '<select name="status"><option value="A" selected>Mở<option value="B">Đóng</select>'
            '<input type="password" name="secret" value="pass-example"></form>'
            f"<table><tr><th>Mã<th>Tiền{rows}</table><p>session=sample-secret</p>"
        )
        headers = Message()
        headers["Content-Type"] = "text/html; charset=utf-8"
        url = SITE + "/admin/orders"
        with patch(
            "potato.web_reader.fetch", return_value=(url, headers, html.encode())
        ):
            result = read_web(url, set(ORIGINS), "csrf=abc; session=sample-secret")
        path = Path(result["data_path"])
        self.addCleanup(path.unlink)
        data = path.read_text()
        self.assertNotIn("sample-secret", data)
        self.assertNotIn("pass-example", data)
        self.assertNotIn("secret()", data)
        snapshot = json.loads(data)
        self.assertEqual(result["title"], "Đơn hàng")
        self.assertEqual(result["tables"][0]["row_count"], 2646)
        self.assertEqual(snapshot["tables"][0]["headers"], ["Mã", "Tiền"])
        self.assertEqual(snapshot["tables"][0]["rows"][-1], ["2645", "2745"])
        self.assertEqual(result["links"][0]["url"], url + "?page=2")
        self.assertEqual(result["links"][1]["url"], SITE + "/files/B%C3%A1o%20c%C3%A1o.pdf")
        form = snapshot["forms"][0]
        self.assertEqual(
            (form["method"], form["action"]), ("POST", SITE + "/admin/save")
        )
        self.assertEqual(form["fields"][1]["options"][1]["value"], "B")

    def test_editable_cells_and_record_details_are_read_like_a_browser_shows_them(self):
        page = Page(SITE)
        page.feed(
            "<nav><a href=a>Kho</a><a href=b>Hàng hóa</a></nav>"
            "<form method=post><input type=hidden name=m value=hang-hoa><table>"
            "<tr><th>Mã<th>TT<th>Giá<th>Khóa</tr>"
            "<tr><td>SP1<td><select name='TT[SP1]'><option>DB<option selected>NK</select>"
            "<td><input name='GB[SP1]' value='253000'><td><input type=checkbox name=k checked></tr>"
            "<tr><td>SP2<td><select name='TT[SP2]'><option>DB<option>NK</select>"
            "<td><input name='GB[SP2]' value=''><td><input type=checkbox name=k></tr></table>"
            "<textarea name=note>nháp</textarea></form>"
            "<dl><dt>Mã VT</dt><dd>SP1</dd><dt>Tên:</dt><dd>Sữa <b>t</b>ươi</dd></dl>"
            "<p>Đơn: <a href=c>DH-1</a> · Trạng thái: Đã giao · Ghi chú: </p>"
            "<p>Giao lúc: 14:30 · tầng 2</p><p>Đơn: DH-9</p>"
            "<table><tr><th>Số thuế</th><td>0221</td></tr></table>"
        )
        page.close()
        data = page.snapshot(SITE)
        self.assertEqual(
            data["tables"][0]["rows"], [["SP1", "NK", "253000", "[x]"], ["SP2", "DB", "", "[ ]"]]
        )
        self.assertIn("Kho Hàng hóa", data["text"])
        self.assertIn("Mã VT: SP1\nTên: Sữa tươi", data["text"])
        self.assertEqual(
            data["details"],
            {
                "Mã VT": "SP1", "Tên": "Sữa tươi", "Đơn": "DH-1", "Trạng thái": "Đã giao",
                "Ghi chú": "", "Giao lúc": "14:30 · tầng 2", "Số thuế": "0221",
            },
        )
        fields = {field["name"]: field for field in data["forms"][0]["fields"]}
        self.assertEqual([o["text"] for o in fields["TT[SP1]"]["options"]], ["DB", "NK"])
        self.assertEqual(fields["note"]["value"], "nháp")

    def test_binary_attachment_is_saved_with_an_appropriate_extension(self):
        headers = Message()
        headers["Content-Type"] = "application/octet-stream"
        headers["Content-Disposition"] = 'attachment; filename="lich.xlsx"'
        data = b"attachment bytes"
        url = SITE + "/files/7"
        with patch("potato.web_reader.fetch", return_value=(url, headers, data)):
            result = read_web(url, set(ORIGINS), "session=example")
        path = Path(result["file_path"])
        self.addCleanup(path.unlink)
        self.assertEqual(path.suffix, ".xlsx")
        self.assertEqual(path.read_bytes(), data)

    def test_get_follows_local_redirect_and_rejects_another_origin(self):
        def redirect(location):
            response = MagicMock(status=302)
            response.getheader.return_value = location
            response.__enter__.return_value = response
            return response

        with patch("potato.web_reader.http.client.HTTPConnection") as connect:
            connection = connect.return_value
            connection.getresponse.side_effect = [
                redirect("/target"),
                redirect("http://elsewhere.local:8080/target"),
            ]
            with self.assertRaisesRegex(WebReadError, "outside the origins"):
                fetch(SITE + "/admin", set(ORIGINS), "session=test")
            self.assertEqual(connect.call_count, 2)
            self.assertEqual(
                [call.args for call in connection.request.call_args_list],
                [("GET", "/admin"), ("GET", "/target")],
            )
            self.assertEqual(
                connection.request.call_args.kwargs["headers"],
                {"Cookie": "session=test"},
            )


class WebHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def send_body(self, status, content_type, body, extra=None):
        self.send_response(status)
        if content_type:
            self.send_header("Content-Type", content_type)
        for name, value in (extra or {}).items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_GET(self):
        self.server.cookies.append(self.headers.get("Cookie", ""))
        path = self.path.split("?", 1)[0]
        cookie = self.headers.get("Cookie", "")
        if path == "/page":
            body = (
                "<!doctype html><html><head><title>Orders</title></head><body>"
                f"<p>Xin chào {cookie}</p>"
                '<a href="/next">Next page</a><a href="/files/report.pdf">Report</a>'
                '<form action="/save" method="post"><input name="id" value="7"></form>'
                "<table><tr><th>Code</th><th>Total</th></tr>"
                "<tr><td>A1</td><td>10</td></tr></table></body></html>"
            ).encode()
            self.send_body(200, "text/html; charset=utf-8", body)
        elif path == "/next":
            self.send_body(200, "text/html", b"<title>Next</title><p>next page</p>")
        elif path == "/empty":
            self.send_body(
                200,
                "text/html",
                b"<html><head><title>Empty</title></head><body></body></html>",
            )
        elif path == "/files/report.pdf":
            self.send_body(
                200,
                "application/pdf",
                b"%PDF-1.4\nreport\n%%EOF",
                {'Content-Disposition': 'attachment; filename="report.pdf"'},
            )
        elif path == "/files/empty.txt":
            self.send_body(200, "text/plain", b"")
        elif path == "/redirect":
            self.send_body(302, None, b"", {"Location": "/next"})
        elif path == "/offsite":
            self.send_body(
                302,
                None,
                b"",
                {"Location": f"http://localhost:{self.server.server_port}/page"},
            )
        else:
            self.send_body(404, "text/plain", b"missing")


class WebBatchTest(TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), WebHandler)
        self.server.cookies = []
        self.port = self.server.server_port
        self.base = f"http://127.0.0.1:{self.port}"
        self.allowed = {("http", "127.0.0.1", self.port)}
        self.thread = threading.Thread(
            target=self.server.serve_forever, daemon=True
        )
        self.thread.start()
        self.addCleanup(self.thread.join, 3)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def load_batch(self, result):
        path = Path(result["result_path"])
        self.addCleanup(path.unlink, missing_ok=True)
        document = json.loads(path.read_text(encoding="utf-8"))
        for entry in document["results"]:
            for key in ("data_path", "file_path"):
                if key in entry:
                    self.addCleanup(Path(entry[key]).unlink, missing_ok=True)
        return document, path.read_text(encoding="utf-8")

    def test_batch_array_extracts_pages_links_attachments_and_partial_errors(self):
        cookie = "session=topsecret; csrf=abc12345"
        urls = [
            self.base + "/page",
            self.base + "/empty",
            self.base + "/files/report.pdf",
            self.base + "/files/empty.txt",
            self.base + "/missing?value=topsecret",
            self.base + "/offsite",
            self.base + "/redirect",
        ]
        result = read_batch(urls, None, self.allowed, cookie)
        document, raw_batch = self.load_batch(result)
        self.assertEqual((result["count"], result["ok"], result["failed"]), (7, 5, 2))
        self.assertEqual(
            (document["count"], document["ok"], document["failed"]), (7, 5, 2)
        )
        self.assertEqual([error["index"] for error in result["errors"]], [4, 5])
        self.assertIn("HTTP 404", result["errors"][0]["error"])
        self.assertIn("outside the origins", result["errors"][1]["error"])
        self.assertNotIn("topsecret", raw_batch)
        self.assertNotIn("topsecret", json.dumps(result))
        self.assertNotIn("abc12345", raw_batch)
        self.assertNotIn(cookie, raw_batch)

        page = document["results"][0]
        self.assertTrue(page["ok"])
        self.assertEqual(
            (page["kind"], page["title"], page["link_count"], page["form_count"]),
            ("html", "Orders", 2, 1),
        )
        self.assertEqual(page["table_count"], 1)
        snapshot_text = Path(page["data_path"]).read_text(encoding="utf-8")
        snapshot = json.loads(snapshot_text)
        self.assertEqual(
            [link["url"] for link in snapshot["links"]],
            [self.base + "/next", self.base + "/files/report.pdf"],
        )
        self.assertEqual(snapshot["tables"][0]["headers"], ["Code", "Total"])
        self.assertEqual(snapshot["tables"][0]["rows"], [["A1", "10"]])
        self.assertIn("[redacted]", snapshot["text"])
        self.assertNotIn("topsecret", snapshot_text)
        self.assertNotIn("abc12345", snapshot_text)

        empty = document["results"][1]
        self.assertTrue(empty["ok"])
        self.assertEqual(
            (empty["kind"], empty["link_count"], empty["form_count"], empty["table_count"]),
            ("html", 0, 0, 0),
        )
        empty_document = json.loads(
            Path(empty["data_path"]).read_text(encoding="utf-8")
        )
        self.assertEqual(
            empty_document["text"], ""
        )
        self.assertEqual(empty_document["links"], [])
        self.assertEqual(empty_document["tables"], [])

        attachment = document["results"][2]
        self.assertTrue(attachment["ok"])
        self.assertEqual(attachment["kind"], "file")
        self.assertEqual(Path(attachment["file_path"]).suffix, ".pdf")
        self.assertEqual(
            Path(attachment["file_path"]).read_bytes(), b"%PDF-1.4\nreport\n%%EOF"
        )
        self.assertEqual(attachment["size"], len(b"%PDF-1.4\nreport\n%%EOF"))
        empty_file = document["results"][3]
        self.assertTrue(empty_file["ok"])
        self.assertEqual(empty_file["size"], 0)
        self.assertEqual(Path(empty_file["file_path"]).read_bytes(), b"")
        redirect = document["results"][6]
        self.assertEqual(
            (redirect["ok"], redirect["final_url"], redirect["title"]),
            (True, self.base + "/next", "Next"),
        )
        self.assertEqual(document["results"][4]["error"], result["errors"][0]["error"])
        self.assertEqual(self.server.cookies, [cookie] * 8)

    def test_file_list_combines_with_array_and_keeps_per_url_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "urls.json"
            path.write_text(
                json.dumps(
                    [
                        self.base + "/page",
                        self.base + "/missing",
                        "http://localhost:1/other",
                        "ftp://invalid",
                        123,
                    ]
                ),
                encoding="utf-8",
            )
            result = read_batch(
                [self.base + "/next"],
                str(path),
                self.allowed,
                "session=example",
            )
        document, _ = self.load_batch(result)
        self.assertEqual((result["count"], result["ok"], result["failed"]), (6, 2, 4))
        self.assertEqual(document["results"][0]["title"], "Next")
        self.assertEqual(document["results"][1]["title"], "Orders")
        errors = {error["index"]: error for error in result["errors"]}
        self.assertEqual(set(errors), {2, 3, 4, 5})
        self.assertIn("HTTP 404", errors[2]["error"])
        self.assertIn("outside the origins", errors[3]["error"])
        self.assertIn("absolute HTTP(S)", errors[4]["error"])
        self.assertIn("Each URL", errors[5]["error"])
        self.assertEqual(document["results"][5]["error"], errors[5]["error"])

    def test_batch_file_errors_bounds_and_empty_list_are_actionable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "bad.json").write_text("{", encoding="utf-8")
            (root / "object.json").write_text("{}", encoding="utf-8")
            (root / "empty.json").write_text("[]", encoding="utf-8")
            (root / "many.json").write_text(
                json.dumps([self.base + "/page"] * (MAX_BATCH_URLS + 1)),
                encoding="utf-8",
            )
            (root / "large.json").write_bytes(b" " * (MAX_BATCH_FILE_BYTES + 1))
            cases = [
                (None, "relative.json", "absolute JSON list"),
                (None, str(root / "missing.json"), "Could not read the URL list file"),
                (None, str(root / "bad.json"), "UTF-8 JSON"),
                (None, str(root / "object.json"), "JSON list of URLs"),
                (None, str(root / "empty.json"), "No URLs to read"),
                (None, str(root / "many.json"), "Too many URLs"),
                (None, str(root / "large.json"), "exceeds 64 KiB"),
                ([self.base + "/page"] * (MAX_BATCH_URLS + 1), None, "Too many URLs"),
            ]
            for urls, file_path, message in cases:
                with self.subTest(file=file_path, message=message), self.assertRaisesRegex(
                    WebReadError, message
                ):
                    read_batch(urls, file_path, self.allowed, "session=example")

    def test_batch_byte_budget_keeps_completed_items_and_reports_limit(self):
        with patch("potato.web_reader.MAX_BATCH_BYTES", 100):
            result = read_batch(
                [self.base + "/empty", self.base + "/page"],
                None,
                self.allowed,
                "session=example",
            )
        document, _ = self.load_batch(result)
        self.assertEqual((result["count"], result["ok"], result["failed"]), (2, 1, 1))
        self.assertTrue(document["results"][0]["ok"])
        self.assertIn("byte limit", result["errors"][0]["error"])
        self.assertIn("byte limit", document["results"][1]["error"])


CONFIRM_PAGE = (
    "<title>Xác nhận thao tác</title><style>body{{color:red}}</style>"
    '<h1>Xác nhận thao tác</h1><form method="post" action="/confirm">'
    '<input type="hidden" name="id" value="{id}">'
    '<input type="hidden" name="note" value="{note}">'
    "<button>Đồng ý</button></form>"
)


class PageHandler(BaseHTTPRequestHandler):
    requests: list[str] = []

    def do_GET(self):
        self.requests.append(self.path)
        kind = "text/html; charset=utf-8"
        if self.path == "/file.csv":
            kind, body = "text/csv", "a,b\n1,2\n"
        elif self.path == "/missing":
            self.send_error(404)
            return
        else:
            number = self.path.rsplit("/", 1)[-1]
            size = 9000 if "long" in self.path else 1
            body = (
                f"<title>Page {number}</title><div>Home menu</div><div>Orders menu</div>"
                f"<p>Order {number} {self.headers['Cookie']}</p><p>{'x' * size}</p>"
                "<table><tr><th>Item<tr><td>Pen</table><a href='/next'>Next</a>"
            )
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class WebPagesTest(TestCase):
    cookie = "session=secretvalue123"

    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), PageHandler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        PageHandler.requests.clear()
        self.site = f"http://127.0.0.1:{self.server.server_port}"
        self.allowed = [["http", "127.0.0.1", self.server.server_port]]
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.session = Path(tmp) / "session"
        self.session.write_text(self.cookie, encoding="utf-8")
        self.web_pages = page_reader(self.allowed, str(self.session))

    def read(self, urls):
        with patch("sys.stdout", new_callable=io.StringIO) as out:
            pages = self.web_pages(urls)
        self.assertNotIn("secretvalue123", out.getvalue() + json.dumps(pages))
        return pages, out.getvalue()

    def test_order_duplicates_and_content(self):
        urls = [self.site + path for path in ("/p/2", "/p/1", "/p/2")]
        pages, output = self.read(iter(urls))
        self.assertEqual([page["url"] for page in pages], urls)
        self.assertEqual(PageHandler.requests, ["/p/2", "/p/1"])
        self.assertEqual(
            set(pages[0]),
            {"ok", "url", "final_url", "title", "text", "details", "tables", "forms", "links"},
        )
        self.assertEqual(pages[0]["tables"], [{"headers": ["Item"], "rows": [["Pen"]]}])
        self.assertIn("[redacted]", pages[0]["text"])
        self.assertEqual(output, "")
        self.assertEqual(self.read(urls[0])[0], pages[:1])

    def test_failures_and_foreign_origin_do_not_stop_the_rest(self):
        foreign = f"http://localhost:{self.server.server_port}/p/9"
        pages, output = self.read(
            [self.site + "/missing", foreign, "/relative", self.site + "/p/1"]
        )
        self.assertIn("HTTP 404", pages[0]["error"])
        self.assertIn("outside the origins", pages[1]["error"])
        self.assertIn("error", pages[2])
        self.assertEqual(pages[3]["title"], "Page 1")
        self.assertNotIn("/p/9", PageHandler.requests)
        self.assertTrue(output.startswith("web_pages: 3 of 4 URLs failed."))
        self.assertEqual(output.count("\n"), 1)

    def test_attachment_time_limit_and_url_cap(self):
        page = self.read(self.site + "/file.csv")[0][0]
        self.assertEqual((page["content_type"], page["size"]), ("text/csv", 8))
        self.assertEqual(Path(page["file_path"]).read_text(), "a,b\n1,2\n")
        self.assertEqual(page["text"], "a,b\n1,2\n")
        with patch("potato.web_reader.SESSION_SECONDS", 0):
            pages = self.read([self.site + "/p/1"])[0]
        self.assertIn("Call web_pages again", pages[0]["error"])
        self.assertNotIn("/p/1", PageHandler.requests)
        with self.assertRaises(ValueError):
            self.web_pages([self.site] * 201)

    def test_plain_text_only_for_small_text_attachments(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "file"
            for data, expected in (
                ("\ufeff<a>Hóa đơn</a>".encode(), {"text": "<a>Hóa đơn</a>"}),
                (b"%PDF-1.4 plain", {}),
                (b"PK\x00\x01", {}),
                (b"\xff\xfe", {}),
                (b"a" * (256 * 1024 + 1), {}),
            ):
                path.write_bytes(data)
                self.assertEqual(_plain_text(path), expected)

    def test_batch_inline_text_and_full_result_file(self):
        urls = [self.site + path for path in ("/p/1", "/long/2", "/long/3", "/file.csv")]
        allowed = {tuple(item) for item in self.allowed}
        plain = read_batch(urls, None, allowed, self.cookie)
        self.assertNotIn("pages", plain)
        self.assertNotIn("usage", plain)
        self.assertNotIn("text", json.loads(Path(plain["result_path"]).read_text())["results"][0])
        result = read_batch(urls, None, allowed, self.cookie, full_pages=True)
        short, first, second, attached = result["pages"]
        self.assertTrue(short["text"].startswith("Order 1"))
        self.assertNotIn("menu", first["text"])
        self.assertNotIn("shortened", short)
        self.assertTrue(first["shortened"] and second["shortened"])
        self.assertEqual(sum(len(page.get("text", "")) for page in result["pages"]), 6000)
        self.assertEqual(set(attached), {"url", "file_path", "content_type"})
        saved = Path(result["result_path"]).read_text()
        self.assertNotIn("secretvalue123", saved + json.dumps(result))
        full = json.loads(saved)["pages"][1]
        self.assertIn("Home menu", full["text"])
        self.assertGreater(len(full["text"]), 9000)
        self.assertEqual(full["tables"][0]["rows"], [["Pen"]])
        self.assertTrue({"index", "data_path", "forms", "links", "url", "title"} <= set(full))

    def test_single_page_text_limit(self):
        allowed = {tuple(item) for item in self.allowed}
        url = self.site + "/long/1"
        self.assertEqual(len(read_web(url, allowed, self.cookie)["text"]), 900)
        self.assertEqual(
            len(read_web(url, allowed, self.cookie, text_chars=3000)["text"]), 3000
        )


class WebPythonWrapperTest(IsolatedAsyncioTestCase):
    async def test_option_only_adds_flags_to_commands(self):
        env = AsyncMock()
        env.exec.return_value = MagicMock(return_code=0, stdout="{}")
        for enabled in (False, True):
            await web_get(SITE + "/a", ORIGINS, env, 10, web_python=enabled)
            args = shlex.split(env.exec.await_args.args[0])
            self.assertEqual(args[-1] == "--pages", enabled)
            await web_get([SITE + "/a"], ORIGINS, env, 10, web_python=enabled)
            args = shlex.split(env.exec.await_args.args[0])
            self.assertEqual("pages" in json.loads(args[5]), enabled)
            await web_submit(SITE + "/a", {}, ORIGINS, env, 10, log=enabled)
            args = shlex.split(env.exec.await_args.args[0])
            self.assertEqual(args[-1] == "--log", enabled)
        self.assertNotIn("post_sender(", page_setup(ORIGINS).split("return ")[-1])
        self.assertLess(len(shlex.quote(page_setup(ORIGINS))), 100_000)


class SentBeforeTest(TestCase):
    def test_a_letter_that_was_accepted_is_not_sent_twice_by_mistake(self):
        letter = {"m": "thu", "id": "M-401", "MOI[TRA_LOI]": "M-401", "MOI[NOI_DUNG]": "Số tài liệu hợp lệ: 4. " * 4}
        form = {"url": "http://mail.local:8080/erp", "fields": letter}
        accepted = {"http_status": 200, "needs_confirmation": False}
        guard = PageGuard()
        self.assertIsNone(guard.sent_before(form))
        guard.note_sent(form, accepted)
        # The same letter without the number of the open page is still the same letter.
        again = {**form, "fields": {name: value for name, value in letter.items() if name != "id"}}
        self.assertIn("sent items", guard.sent_before(again))
        self.assertIsNone(guard.sent_before(again))  # The model looked and decides.
        # Another record, another text, a refused form and a form to confirm are no repetition.
        guard.note_sent(form, accepted)
        self.assertIsNone(guard.sent_before({**form, "fields": {**letter, "id": "M-402"}}))
        self.assertIsNone(guard.sent_before({**form, "fields": {**letter, "MOI[NOI_DUNG]": "x" * 60}}))
        for result in ({"http_status": 500}, {"http_status": 200, "needs_confirmation": True}, {"error": "timeout"}):
            guard = PageGuard()
            guard.note_sent(form, result)
            self.assertIsNone(guard.sent_before(form))
        # Short fields are the same in many records, such as two equal lines of a stock slip.
        guard = PageGuard()
        line = {"url": form["url"], "fields": {"item": "A-1", "amount": 5}}
        guard.note_sent(line, accepted)
        self.assertIsNone(guard.sent_before(line))


class PageGuardTest(IsolatedAsyncioTestCase):
    def test_shape_ignores_ids_and_page_numbers(self):
        self.assertEqual(page_shape(SITE + "/erp?m=don&id=DH-1"), page_shape(SITE + "/erp?m=don&id=DH-27#x"))
        self.assertEqual(page_shape(SITE + "/don/DH-1"), "don/#")
        self.assertNotEqual(page_shape(SITE + "/erp?m=don&id=DH-1"), page_shape(SITE + "/erp?m=kho&id=K1"))

    async def test_similar_single_reads_move_to_web_pages(self):
        env = AsyncMock()
        env.exec.return_value = MagicMock(return_code=0, stdout="{}")
        guard = PageGuard()

        async def call(name, arguments):
            tool = MagicMock(function_name=name, arguments=arguments, tool_call_id="c")
            content, _ = await execute_tool(
                tool, env, 10, None, 1, PythonSession(env), web_origins=ORIGINS,
                web_python=True, guard=guard,
            )
            return json.loads(content)

        for number in range(SIMILAR_PAGE_CALLS):
            self.assertNotIn("error", await call("web_get", {"urls": [f"{SITE}/don/DH-{number}"]}))
        sent = env.exec.await_count
        blocked = await call("web_get", {"urls": [SITE + "/don/DH-9"]})
        self.assertIn("web_pages(urls)", blocked["error"])
        self.assertEqual(env.exec.await_count, sent)
        # Other pages, and pages without an ID, stay available.
        self.assertNotIn("error", await call("web_get", {"urls": [SITE + "/kho/K-1"]}))
        # The same page again without a change in between is refused once.
        answers = [await call("web_get", {"urls": [SITE + "/don"]}) for _ in range(SIMILAR_PAGE_CALLS + 1)]
        self.assertEqual(["error" in answer for answer in answers], [False, True, False, False])
        self.assertIn("nothing was sent since", answers[1]["error"])
        self.assertNotIn("error", await call("web_get", {"urls": [SITE + "/don", SITE + "/kho"]}))
        await call("web_submit", {"url": f"{SITE}/ghi-chu", "fields": {}})
        self.assertNotIn("error", await call("web_get", {"urls": [SITE + "/don", SITE + "/kho"]}))
        self.assertIn("error", await call("web_get", {"urls": [SITE + "/kho"]}))
        sent = env.exec.await_count
        many = await call("web_get", {"urls": [f"{SITE}/list?page={n}" for n in range(6)]})
        self.assertIn("web_pages(urls)", many["error"])
        self.assertEqual(env.exec.await_count, sent)
        answers = [
            await call("web_submit", {"url": f"{SITE}/don/DH-{n}/duyet", "fields": {}})
            for n in range(SIMILAR_PAGE_CALLS)
        ]
        self.assertEqual(["next" in answer for answer in answers], [False, False, True])


class FormHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def reply(self, status, body="", location=None):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if location:
            self.send_header("Location", location)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.server.requests.append(("GET", self.path, ""))
        # An ordinary record page with its own POST forms.
        self.reply(
            200,
            "<title>Phiếu 7</title><h1>Đã xác nhận</h1>"
            '<form method="post" action="/comment"><input type="hidden" name="id" value="7">'
            '<textarea name="text">nháp</textarea></form>'
            '<form method="post" action="/logout"><input type="hidden" name="id" value="7"></form>',
        )

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"])).decode("ascii")
        self.server.requests.append(("POST", self.path, body))
        self.server.cookies.append(self.headers["Cookie"])
        fields = parse_qs(body)
        if self.path == "/approve":
            page = CONFIRM_PAGE.format(id=fields["id"][0], note=fields.get("note", [""])[0])
            self.reply(200, page + f"<p>{self.headers['Cookie']}</p>")
        elif self.path == "/redirect":
            self.reply(303, location="/record")
        elif self.path == "/keep":
            self.reply(307, location="/comment")
        elif self.path == "/offsite":
            self.reply(303, location="http://elsewhere.local/record")
        elif self.path == "/bad":
            self.reply(400, "<title>Lỗi</title><p>Thiếu lý do</p>")
        elif self.path == "/drop":
            self.close_connection = True
        elif self.path == "/order":
            order = "/order/DH-" + fields["id"][0]
            self.reply(
                200,
                f'<title>Đơn {order[7:]}</title><form method="post" action="{order}/items"><input name="sku">'
                '<input name="qty"><input type="hidden" name="v" value="1"><button>Thêm</button></form>'
                f'<form method="post" action="{order}/cancel"><button>Hủy</button></form>',
            )
        elif self.path == "/letter":  # The same form again; text that is too short is given back.
            text = fields["text"][0]
            kept = text if len(text) < 5 else ""
            self.reply(
                200,
                f'<title>Hộp thư</title><p>{"Quá ngắn" if kept else "Đã gửi"}</p><form method="post" action="/letter">'
                f'<input name="to" value="{fields["to"][0] if kept else ""}"><input type="hidden" name="box" value="1">'
                f'<textarea name="text">{kept}</textarea><button>Gửi</button></form>',
            )
        else:
            self.reply(200, "<title>Phiếu 7</title><p>Đã lưu</p>")


class WebPostTest(TestCase):
    cookie = "session=topsecret123"

    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FormHandler)
        self.server.requests, self.server.cookies = [], []
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.allowed = [["http", "127.0.0.1", self.server.server_port]]
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        session = tmp / "session"
        session.write_text(self.cookie, encoding="utf-8")
        self.log = tmp / "posts.jsonl"
        self.web_post = post_sender(self.allowed, str(session), str(self.log))

    def post(self, path, fields, **options):
        result = self.web_post(self.base + path, fields, **options)
        self.assertNotIn("topsecret123", json.dumps(result))
        if self.log.exists():
            self.assertNotIn("topsecret123", self.log.read_text(encoding="utf-8"))
        return result

    def sent(self):
        return [path for method, path, _ in self.server.requests if method == "POST"]

    def test_confirm_completes_the_step_and_repeats_are_not_sent(self):
        first = self.post("/approve", {"id": 7, "note": "ok"})
        self.assertEqual(
            first["confirm"],
            {"url": self.base + "/confirm", "fields": {"id": "7", "note": "ok"}},
        )
        done = self.web_post(**first["confirm"])
        self.assertEqual((done["http_status"], done["confirm"]), (200, None))
        again = self.post("/approve", {"id": "7", "note": "ok"})
        self.assertTrue(again["already_sent"])
        self.assertEqual(again["confirm"], first["confirm"])
        self.assertTrue(self.web_post(**again["confirm"])["already_sent"])
        self.assertEqual(self.sent(), ["/approve", "/confirm"])
        self.assertNotIn("already_sent", self.post("/approve", {"id": 7, "note": "ok"}, repeat=True))
        self.assertEqual(len(self.sent()), 3)
        if os.name == "posix":
            self.assertEqual(self.log.stat().st_mode & 0o777, 0o600)

    def test_new_form_on_the_page_that_comes_back_is_named_once(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.post("/order", {"id": 1})
            self.post("/order", {"id": 2})
            self.post("/order/DH-1/items", {"sku": "A", "qty": 2})
            self.post("/approve", {"id": 7})  # Its confirmation form is reported by needs_confirmation.
        self.assertEqual(out.getvalue().count("web_post:"), 1)
        self.assertIn(f"'Đơn DH-1', also has this form: POST {self.base}/order/DH-1/items with sku, qty", out.getvalue())

    def test_a_second_letter_that_differs_only_in_its_text_is_not_sent(self):
        letter = {"box": 1, "to": "an@x.vn", "text": "Số tài liệu hợp lệ: 4\nHết hạn: Không"}
        first = self.post("/letter", letter)
        self.assertIn("with to, text empty: this is the form for the next record", first["next_step"])
        second = self.post("/letter", {**letter, "text": "Số tài liệu hợp lệ: 4\nHết hạn: CCNL"})
        self.assertIn("Not sent", second["error"])
        self.assertIn("same box, to; only text differs", second["error"])
        self.assertIn("Đã gửi", second["earlier"]["text"])
        self.assertEqual(len(self.sent()), 1)
        # Another receiver, another short value and a wanted second letter go through.
        self.assertNotIn("error", self.post("/letter", {**letter, "to": "binh@x.vn"}))
        self.assertNotIn("error", self.post("/letter", {**letter, "text": "ngắn gọn"}))
        self.assertNotIn("error", self.post("/letter", {**letter, "text": "Dòng 1\nDòng 2"}, repeat=True))
        # A refused request does not count.
        for text in ("Dòng 1\nDòng 2", "Dòng 1\nDòng 3"):
            self.assertEqual(self.post("/bad", {"id": 1, "text": text})["http_status"], 400)
        self.assertEqual(self.sent(), ["/letter"] * 4 + ["/bad"] * 2)

    def test_unknown_outcome_waits_and_client_error_may_be_sent_again(self):
        for attempt in range(2):
            result = self.post("/drop", {"id": 1})
            self.assertEqual(result["outcome"], "unknown")
            self.assertEqual(bool(result.get("already_sent")), attempt == 1)
            self.assertEqual(self.post("/bad", {"id": 1})["http_status"], 400)
        self.assertEqual(self.sent(), ["/drop", "/bad", "/bad"])
        # An attempt whose process died left no result line.
        lines = self.log.read_text(encoding="utf-8").splitlines(keepends=True)
        self.log.write_text(lines[0], encoding="utf-8")
        self.assertTrue(self.post("/drop", {"id": 1})["already_sent"])
        self.assertEqual(len(self.sent()), 3)

    def test_rejections_and_short_time_send_nothing(self):
        for url, fields in (
            ("http://elsewhere.local/x", {}),
            ("/relative", {}),
            (self.base + "/ok", {"a": {"b": 1}}),
            (self.base + "/ok", "a=1"),
        ):
            self.assertIn("Not sent", self.web_post(url, fields)["error"])
        with patch("potato.web_reader.signal") as timer:
            timer.getitimer.return_value = (2.0, 0)
            self.assertIn("Not sent", self.post("/ok", {"id": 1})["error"])
        self.assertEqual(self.sent(), [])

    def test_web_submit_is_logged_skipped_and_only_web_post_is_tracked(self):
        allowed = {tuple(item) for item in self.allowed}
        result = logged_submit(
            self.base + "/ok", {"id": 5}, "POST", allowed, self.cookie,
            by="web_submit", log_path=str(self.log),
        )
        self.assertNotIn("already_sent", result)
        self.assertTrue(self.post("/ok", {"id": "5"})["already_sent"])
        self.post("/approve", {"id": 7})
        self.assertEqual(self.sent(), ["/ok", "/approve"])
        read = read_posts(0, str(self.log))
        self.assertEqual(read["offset"], self.log.stat().st_size)
        self.assertEqual([p["url"] for p in read["posts"]], [self.base + "/approve"])
        self.assertEqual(read_posts(read["offset"], str(self.log))["posts"], [])
        pending = []
        post = read["posts"][0]
        track_confirmations(
            pending, {"url": post["url"], "fields": post["fields"]}, post["result"]
        )
        self.assertEqual(len(pending), 1)

    def test_no_confirm_when_a_choice_or_input_is_missing(self):
        def result(*fields, actions=("/c",), forms=1):
            form = {"action": "/c", "method": "POST", "fields": list(fields)}
            return {
                "needs_confirmation": True,
                "confirm_actions": list(actions),
                "forms": [form] * forms,
            }

        hidden = {"name": "id", "type": "hidden", "value": "7"}
        button = {"name": "go", "type": "submit", "value": "yes"}
        cancel = {"name": "go", "type": "submit", "value": "cancel"}
        self.assertEqual(
            confirm_request(result(hidden, button, cancel))["fields"],
            {"id": "7", "go": "yes"},
        )
        for bad in (
            result(hidden, actions=("/c", "/d")),
            result(hidden, forms=2),
            result(hidden, {"name": "why", "type": "text", "value": ""}),
            result(hidden, {"name": "why", "type": "textarea"}),
            result(hidden, {"name": "agree", "type": "checkbox", "value": "1"}),
            result(hidden, {"name": "r", "type": "radio", "value": "1"}),
            result(hidden, button, {**button, "value": "other"}),
        ):
            self.assertIsNone(confirm_request(bad))


class WebSubmitTest(TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FormHandler)
        self.server.requests, self.server.cookies = [], []
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.allowed = {("http", "127.0.0.1", self.server.server_port)}
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def submit(self, path, fields, method="POST"):
        result = submit_web(
            self.base + path, fields, method, self.allowed, "session=topsecret123"
        )
        if "data_path" in result:
            self.addCleanup(Path(result["data_path"]).unlink, missing_ok=True)
        return result

    def test_success_sends_repeated_and_vietnamese_fields(self):
        result = self.submit("/save", {"tag": ["a", "b"], "note": "Đã duyệt", "ok": True})
        self.assertEqual((result["http_status"], result["needs_confirmation"]), (200, False))
        self.assertIn("Đã lưu", result["text"])
        self.assertEqual(
            parse_qs(self.server.requests[0][2]),
            {"tag": ["a", "b"], "note": ["Đã duyệt"], "ok": ["true"]},
        )
        self.assertEqual(self.server.cookies, ["session=topsecret123"])

    def test_confirmation_page_is_flagged_without_css_or_cookie(self):
        result = self.submit("/approve", {"id": 7, "note": "Đồng ý"})
        self.assertTrue(result["needs_confirmation"])
        self.assertEqual(result["confirm_actions"], [self.base + "/confirm"])
        self.assertIn("web_get", result["next_step"])
        self.assertEqual(
            [field.get("value") for field in result["forms"][0]["fields"][:2]], ["7", "Đồng ý"]
        )
        self.assertNotIn("color:red", result["text"])
        saved = Path(result["data_path"]).read_text(encoding="utf-8")
        self.assertNotIn("topsecret123", saved + json.dumps(result))
        done = self.submit("/confirm", {"id": "7", "note": "Đồng ý"})
        self.assertFalse(done["needs_confirmation"])

    def test_a_form_that_comes_back_filled_in_is_not_called_empty(self):
        self.assertIn("next record", self.submit("/letter", {"to": "an@x.vn", "text": "đủ dài", "box": 1})["next_step"])
        self.assertNotIn("next_step", self.submit("/letter", {"to": "an@x.vn", "text": "ngắn"[:3], "box": 1}))

    def test_redirects_and_ordinary_pages(self):
        result = self.submit("/redirect", {"id": "7"})
        self.assertEqual(result["url"], self.base + "/record")
        self.assertFalse(result["needs_confirmation"])
        self.assertEqual(result["forms"][0]["fields"][1]["value"], "nháp")
        self.assertEqual([r[:2] for r in self.server.requests], [("POST", "/redirect"), ("GET", "/record")])
        self.server.requests.clear()
        self.submit("/keep", {"id": "7"})
        self.assertEqual(self.server.requests[-1], ("POST", "/comment", "id=7"))
        self.server.requests.clear()
        result = self.submit("/offsite", {"id": "7"})
        self.assertEqual(result["outcome"], "unknown")
        self.assertIn("outside the origins", result["error"])
        self.assertEqual(len(self.server.requests), 1)

    def test_error_pages_and_lost_responses_are_not_resent(self):
        result = self.submit("/bad", {"id": "7"})
        self.assertEqual(result["http_status"], 400)
        self.assertIn("Thiếu lý do", result["text"])
        self.server.requests.clear()
        result = self.submit("/drop", {"id": "7"})
        self.assertEqual(result["outcome"], "unknown")
        self.assertEqual(len(self.server.requests), 1)
        with patch("potato.web_reader.http.client.HTTPConnection") as connect:
            connect.return_value.getresponse.side_effect = TimeoutError
            result = self.submit("/save", {"id": "7"})
        self.assertEqual(result["outcome"], "unknown")
        self.assertIn("Do not resend", result["error"])
        connect.return_value.request.assert_called_once()


class WebSubmitWrapperTest(IsolatedAsyncioTestCase):
    async def test_scoped_to_origins_and_exec_timeout_is_unknown(self):
        env = AsyncMock()
        result = await web_submit("http://other.local/x", {}, ORIGINS, env, 10)
        self.assertIn("error", result)
        env.exec.assert_not_awaited()
        env.exec.side_effect = TimeoutError
        result = await web_submit(SITE + "/x", {"a": "1"}, ORIGINS, env, 10)
        self.assertEqual((result["source"], result["outcome"]), ("web_submit", "unknown"))
        env.exec.assert_awaited_once()


class ConfirmationTrackingTest(TestCase):
    def test_same_url_confirmation_keeps_each_record_separate(self):
        url = "http://shop.local/approve"

        def waiting(record):
            fields = [
                {"name": "id", "type": "hidden", "value": record},
                {"name": "ok", "type": "hidden", "value": "1"},
            ]
            return {
                "http_status": 200,
                "needs_confirmation": True,
                "confirm_actions": [url],
                "forms": [{"action": url, "method": "POST", "fields": fields}],
            }

        done = {"http_status": 200, "needs_confirmation": False}
        pending = []
        track_confirmations(pending, {"url": url, "fields": {"id": "A"}}, waiting("A"))
        track_confirmations(pending, {"url": url, "fields": {"id": "B"}}, waiting("B"))
        self.assertEqual(len(pending), 2)
        track_confirmations(pending, {"url": url, "fields": {"id": "B", "ok": "1"}}, done)
        self.assertEqual([item["request"][1] for item in pending], [{("id", "A")}])
        track_confirmations(pending, {"url": url, "fields": {"id": "A", "ok": 1}}, done)
        self.assertEqual(pending, [])
