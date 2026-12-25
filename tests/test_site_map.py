"""The site map of HTML sites, inactive app modules, record samples and compaction."""

import json
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from harbor.environments.base import ExecResult
from potato.context import RECENT_PAIRS, request_messages
from potato.prefetch import READ_ALL, SITE_MAP, read_inputs
from potato.web_reader import _short_forms, map_site, read_web

NAV = (
    '<nav><a href="/">Home</a> <a href="/orders">Orders</a> <a href="/stock">Stock</a> '
    '<a href="/broken">Broken</a> <a href="/logout">Sign out</a> <a href="/2">2</a></nav>'
    "<p>Shop system</p>"
)
ORDERS = (
    "<title>Orders</title>" + NAV + "<p>1003 rows, page 1/51</p>"
    '<form method="get"><input type="text" name="q"></form>'
    '<table><tr><th><a href="/orders?sort=id">Id</a><th>Who'
    '<tr><td><a href="/orders/A1">A1</a><td>An<tr><td><a href="/orders/A2">A2</a><td>Binh</table>'
    '<a href="/orders?page=2">2</a>'
)
RECORD = (
    "<title>Order A1</title>" + NAV + "<dl><dt>Status<dd>Open " + "z" * 200 + "</dl>"
    "<table><tr><th>Sku<th>Qty<tr><td>P1<td>3</table>"
    '<form method="post" action="/orders/A1/close"><input type="hidden" name="id" value="A1">'
    '<select name="why"><option value="a">A<option value="b">B</select>'
    '<button>Close</button></form><a href="/files/a.pdf">a.pdf</a>'
)
GRID = (
    "<title>Grid</title>" + NAV + '<form method="post" action="/save"><table><tr><th>Sku<th>Qty'
    + "".join(f'<tr><td>P{i}<td><input name="q{i}">' for i in range(20))
    + "</table></form>"
)
PAGES = {
    "/": "<title>Home</title>" + NAV,
    "/orders": ORDERS,
    "/orders/A1": RECORD,
    "/stock": "<title>Stock</title>" + NAV + "<table><tr><th>Sku<tr><td>P1</table>",
    "/grid": GRID,
}
SHELL = '<title>App</title><script src="/app.js"></script>'
SCRIPT = """
async function api(path, body) { return fetch(path, {method: "POST", body}); }
list("/api/things"); list("/api/off");
api(`/api/things/${id}`); api(`/api/off/${id}`);
api(`/api/things/${id}/close`, {}); api(`/api/off/${id}/close`, {}); api("/api/off", v);
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.requests.append(self.path)
        kind, status, body = "text/html; charset=utf-8", 200, PAGES.get(self.path)
        if self.path == "/app":
            body = SHELL
        elif self.path == "/app.js":
            kind, body = "text/javascript", SCRIPT
        elif self.path.startswith("/api/things"):
            kind = "application/json"
            one = {"id": "T 1", "text": "y" * 900}
            body = json.dumps({"items": [one]} if self.path == "/api/things" else one)
        elif self.path == "/broken":
            status, body = 500, "boom"
        elif body is None:
            status, body = 404, "{}"
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class SiteTest(TestCase):
    cookie = "session=secretvalue123"

    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.requests = []
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.site = f"http://127.0.0.1:{self.server.server_port}"
        self.allowed = {("http", "127.0.0.1", self.server.server_port)}

    def map(self, path):
        return map_site(self.site + path, self.allowed, self.cookie)["sections"]

    def test_sections_and_sample_record(self):
        orders, stock = self.map("/")
        self.assertEqual(
            (orders["url"], orders["headers"], orders["rows"], orders["sample"]),
            (self.site + "/orders", ["Id", "Who"], 2, ["A1", "An"]),
        )
        self.assertEqual(orders["text"], "1003 rows, page 1/51 | 2")
        self.assertEqual(orders["more"], self.site + "/orders?page=2")
        self.assertEqual(orders["forms"], [])
        record = orders["record"]
        self.assertEqual(record["url"], self.site + "/orders/A1")
        self.assertEqual(len(record["details"]["Status"]), 80)
        self.assertEqual(record["tables"], [{"headers": ["Sku", "Qty"], "row": ["P1", "3"]}])
        self.assertEqual(record["forms"][0]["fields"], ["id=A1", "why=a|b"])
        self.assertEqual([link["text"] for link in record["links"]], ["a.pdf"])
        self.assertNotIn("record", stock)
        self.assertNotIn("/logout", self.server.requests)
        self.assertNotIn("/2", self.server.requests)
        page = read_web(self.site + "/orders", self.allowed, self.cookie)
        self.assertEqual({key for link in page["links"] for key in link}, {"text", "url"})

    def test_grid_entry_is_the_first_section(self):
        sections = self.map("/grid")
        self.assertEqual(sections[0]["title"], "Grid")
        self.assertEqual(sections[0]["forms"][0]["fields"], ["q0 (one per row)"])

    def test_long_forms_are_cut(self):
        fields = [{"type": "text", "name": name} for name in "abcdefghijklmnopqrst"]
        form = {"method": "POST", "action": "/x", "fields": fields}
        shown = _short_forms([form])[0]["fields"]
        self.assertEqual((len(shown), shown[-1]), (13, "... 8 more"))

    def test_size_limit_shortens_samples_first(self):
        full = self.map("/")
        with patch("potato.web_reader.MAP_CHARS", len(json.dumps(full)) - 20):
            cut = self.map("/")
        self.assertEqual(len(cut), 2)
        self.assertLess(len(json.dumps(cut)), len(json.dumps(full)) - 20)
        self.assertEqual(cut[0]["headers"], ["Id", "Who"])
        with patch("potato.web_reader.MAP_CHARS", 300):
            self.assertLess(len(json.dumps(self.map("/"))), 300)

    def test_inactive_modules_record_sample_and_note(self):
        with tempfile.TemporaryDirectory() as tmp, patch("potato.web_reader.APP_DIR", tmp):
            app = read_web(self.site + "/app", self.allowed, self.cookie, rich=True)["app"]
            other = read_web(
                self.site + "/app", self.allowed, self.cookie, rich=True, post=False
            )["app"]
        self.assertEqual(app["read"], ["/api/things", "/api/things/{id}"])
        self.assertEqual(app["send"], ["POST /api/things/{id}/close {}"])
        self.assertIn("/api/things/T%201", self.server.requests)
        self.assertEqual(len(app["lists"][0]["record"]), 500)
        self.assertNotIn("first", app["lists"][0])
        self.assertIn("web_post", app["note"])
        self.assertNotIn("web_post", other["note"])


class PrefetchAndContextTest(IsolatedAsyncioTestCase):
    async def test_map_follows_the_entry_page(self):
        entry = {"kind": "html", "url": "http://a.local/", "title": "Home", "text": "Orders",
                 "links": [{"text": "Orders", "url": "http://a.local/orders"}],
                 "table_count": 0, "form_count": 0}
        sections = [{"url": "http://a.local/orders", "rows": 2}]

        async def run(command, timeout_sec):
            if "--map" in command.split():
                return ExecResult(return_code=0, stdout=json.dumps({"sections": sections}))
            if "--pages" in command:
                return ExecResult(return_code=0, stdout=json.dumps(entry))
            return ExecResult(return_code=1)

        env = AsyncMock()
        env.exec.side_effect = run
        text, _ = await read_inputs(
            "Open http://a.local/", env, None, (("http", "a.local", 80),)
        )
        self.assertIn(SITE_MAP + '\n{"url":"http://a.local/orders","rows":2}', text)
        self.assertEqual(text.count(READ_ALL), 1)
        self.assertNotIn('"links"', text)

    def test_old_app_result_keeps_what_changes_need(self):
        app = {"note": "n" * 2000, "scripts": ["/tmp/a.js"], "send": ["POST /api/a"],
               "lists": [{"url": "http://a.local/api/a", "sample": "s"}], "data": {}}
        history = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
        results = [json.dumps({"source": "web_get", "data_path": "/tmp/p", "app": app})]
        for number, content in enumerate(results + ["OK"] * RECENT_PAIRS):
            history += [
                {"role": "assistant", "tool_calls": [{"id": str(number)}]},
                {"role": "tool", "tool_call_id": str(number), "content": content},
            ]
        short = json.loads(request_messages(history, 10)[3]["content"])
        self.assertEqual(
            short["app"],
            {"scripts": ["/tmp/a.js"], "send": ["POST /api/a"],
             "lists": ["http://a.local/api/a"]},
        )
