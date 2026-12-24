"""Read-only web tool behavior and container boundaries."""

import json
import shlex
import tempfile
import threading
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, MagicMock, patch

from potato.desktop import desktop_for
from potato.tools import tool_definitions
from potato.web import web_get, web_origins
from potato.web_reader import (
    MAX_BATCH_FILE_BYTES,
    MAX_BATCH_URLS,
    WebReadError,
    fetch,
    read_batch,
    read_web,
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
