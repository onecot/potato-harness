"""JSON APIs and pages built by JavaScript, against a local server and a small fake script."""

import io
import json
import shlex
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from harbor.environments.base import ExecResult
from potato.audit import is_state_change
from potato.prefetch import _entry_page
from potato.tools import parse_call, tool_definitions
from potato.web import compact_posts, track_confirmations, web_submit
from potato.web_reader import (
    code_search,
    logged_submit,
    page_reader,
    post_sender,
    read_batch,
    read_posts,
    read_web,
    script_urls,
)
from test_agent import reply, tool

SHELL = '<title>App</title><div id="app">Loading...</div><script src="/assets/app.js"></script>'
SCRIPT = r"""
// api("/api/v1/commented")
const root = document.getElementById("app");
async function api(path, body) {
  const opts = {};
  if (body !== undefined) { opts.method = "POST"; opts.body = JSON.stringify(body); }
  return (await fetch(path, opts)).json();
}
const file = (name) => h("a", { href: `/api/v1/files/${encodeURIComponent(name)}${/\.pdf$/i.test(name) ? "#view" : ""}` });
function view(id, v) {
  const enc = encodeURIComponent(id);
  list("/api/v1/things", [["Id", "id"]]);
  api("/api/v1/me");
  api(`/api/v1/things/${enc}`);
  api("/api/v1/gone");
  api("/api/v1/export");
  api(`/api/v1/things/${enc}/close`, {});
  api("/api/v1/things", v);
  fetch("/api/v1/notes", { method: "POST", body: "{}" });
  client.post(`/api/v1/things/${enc}/lines?from=${id}`, v);
}
"""
THINGS = [{"id": f"T-{i}", "content": "x" * 500} for i in range(3)]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body, kind="application/json"):
        data = (body if isinstance(body, str) else json.dumps(body)).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.server.requests.append(("GET", self.path))
        if self.path == "/":
            self.reply(200, SHELL, "text/html; charset=utf-8")
        elif self.path == "/assets/app.js":
            self.reply(200, SCRIPT, "text/javascript")
        elif self.path == "/api/v1/me":
            self.reply(200, {"app": "Demo", "modules": [{"key": "a"}], "can": {}})
        elif self.path == "/api/v1/things":
            self.reply(200, {"items": THINGS, "total": 812, "nextOffset": 3})
        elif self.path == "/api/v1/big":
            self.reply(200, {"items": ["y" * 100] * 100})
        else:
            self.reply(404, {"error": "no such module"})

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.requests.append(("POST", self.path))
        self.server.bodies.append((self.headers["Content-Type"], json.loads(body)))
        if self.path.endswith("/bad"):
            self.reply(422, {"error": "quantity is required"})
        else:
            self.reply(200, {"id": "T-1", "echo": self.headers["Cookie"]})


class AppTest(TestCase):
    cookie = "session=secretvalue123"

    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.requests, self.server.bodies = [], []
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.site = f"http://127.0.0.1:{self.server.server_port}"
        self.allowed = {("http", "127.0.0.1", self.server.server_port)}
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("potato.web_reader.APP_DIR", str(self.tmp)))
        self.session = self.tmp / "session"
        self.session.write_text(self.cookie, encoding="utf-8")
        self.log = self.tmp / "posts.jsonl"
        origins = [list(item) for item in self.allowed]
        self.web_pages = page_reader(origins, str(self.session))
        self.web_post = post_sender(origins, str(self.session), str(self.log))

    def test_json_pages_single_batch_and_option_off(self):
        url = self.site + "/api/v1/things"
        page = self.web_pages(url)[0]
        self.assertEqual(page["json"]["total"], 812)
        self.assertNotIn("text", page)
        small = read_web(self.site + "/api/v1/me", self.allowed, self.cookie, rich=True)
        self.assertEqual((small["kind"], small["json"]["app"]), ("json", "Demo"))
        self.assertIn("nextOffset", small["usage"])
        big = read_web(self.site + "/api/v1/big", self.allowed, self.cookie, rich=True)
        self.assertNotIn("json", big)
        self.assertEqual(len(big["preview"]), 3000)
        self.assertGreater(big["chars"], 4000)
        self.assertEqual(len(json.loads(Path(big["data_path"]).read_text())["items"]), 100)
        batch = read_batch(
            [url, self.site + "/api/v1/big"], None, self.allowed, self.cookie, full_pages=True
        )
        self.assertLessEqual(sum(len(p["text"]) for p in batch["pages"]), 6000)
        self.assertTrue(batch["pages"][1]["shortened"])
        saved = json.loads(Path(batch["result_path"]).read_text())["pages"]
        self.assertEqual(saved[0]["json"]["total"], 812)
        self.assertEqual(read_web(url, self.allowed, self.cookie)["kind"], "file")

    def test_json_post_ok_error_and_repeat(self):
        url = self.site + "/api/v1/things/1/close"
        body = {"note": "đã", "lines": [{"sku": "A", "quantity": "2"}]}
        first = self.web_post(url, body, json=True)
        self.assertEqual((first["http_status"], first["ok"], first["json"]["id"]), (200, True, "T-1"))
        self.assertIsNone(first["confirm"])
        self.assertEqual(self.server.bodies[0], ("application/json; charset=utf-8", body))
        self.assertTrue(self.web_post(url, body, json=True)["already_sent"])
        self.assertNotIn("already_sent", self.web_post(url, body, json=True, repeat=True))
        self.assertNotIn(
            "already_sent", self.web_post(url, {**body, "lines": []}, json=True)
        )
        for _ in range(2):
            bad = self.web_post(self.site + "/api/v1/bad", [1], json=True)
            self.assertEqual(
                (bad["ok"], bad["error"]), (False, "quantity is required")
            )
        self.assertEqual(len(self.server.bodies), 5)
        self.assertIn("Not sent", self.web_post(url, "x", json=True)["error"])
        self.assertNotIn("secretvalue123", json.dumps(first) + self.log.read_text(encoding="utf-8"))
        logged_submit(
            url, {"a": {"b": 1}}, "POST", self.allowed, self.cookie,
            by="web_submit", log_path=str(self.log), as_json=True,
        )
        self.assertTrue(self.web_post(url, {"a": {"b": 1}}, json=True)["already_sent"])
        posts = read_posts(0, str(self.log))["posts"]
        records = compact_posts(posts)
        self.assertEqual(
            (records[-1]["http_status"], records[-1]["error"], records[-1]["fields"]),
            (422, "quantity is required", {"body": "[1]"}),
        )
        pending = []
        for post in posts:
            track_confirmations(pending, post, post["result"])
        self.assertEqual(pending, [])

    def test_app_discovery_and_web_code(self):
        page = self.web_pages(self.site + "/")[0]
        app = page["app"]
        self.assertEqual(Path(app["scripts"][0]).read_text(encoding="utf-8"), SCRIPT)
        self.assertEqual(
            app["read"],
            ["/api/v1/files/{name}", "/api/v1/things", "/api/v1/me", "/api/v1/things/{enc}",
             "/api/v1/export"],
        )
        self.assertEqual(
            app["send"],
            ["POST /api/v1/things/{enc}/close {}", "POST /api/v1/things", "POST /api/v1/notes",
             "POST /api/v1/things/{enc}/lines?from={id}"],
        )
        things = app["lists"][0]
        self.assertEqual((things["total"], things["keys"]), (812, ["id", "content"]))
        self.assertEqual(len(things["sample"]), 300)
        self.assertEqual(app["data"][self.site + "/api/v1/me"]["app"], "Demo")
        self.assertNotIn(("GET", "/api/v1/export"), self.server.requests)
        self.assertNotIn(("POST", "/api/v1/notes"), self.server.requests)
        self.assertEqual(read_web(self.site + "/", self.allowed, self.cookie, rich=True)["app"], app)
        self.assertNotIn("app", read_web(self.site + "/", self.allowed, self.cookie))
        with patch("potato.web_reader.APP_CHARS", 900):
            cut = read_web(self.site + "/", self.allowed, self.cookie, rich=True)["app"]
        self.assertLess(len(json.dumps(cut)), 900)
        with patch("sys.stdout", new_callable=io.StringIO) as out:
            code_search(str(self.tmp))("things/${enc}/close", before=1, after=1)
            code_search(str(self.tmp))("nowhere")
        self.assertIn("api(`/api/v1/things/${enc}/close`, {});", out.getvalue())
        self.assertIn("no match", out.getvalue())
        self.assertLess(len(out.getvalue().splitlines()), 8)

    def test_templates_without_wrapper_are_reads(self):
        found = script_urls('list("/api/a"); other("/api/b", v); x = "/img/c.png"', "http://h/")
        self.assertEqual(found, (["/api/a", "/api/b"], [], {}))

    def test_body_fields_of_posts(self):
        script = r"""
async function api(path, body) { return fetch(path, { method: "POST", body: JSON.stringify(body) }); }
const refund = (p) => dialog("Refund", [{ name: "orderId", value: p.id }, { label: "Why", name: "reason", options: ME.reasons },
  { name: "amount", label: "Amount", hint: "Whole number" }], "Save", (v) => api("/api/refunds", v));
function receive(o) {
  dialog("Receive", [{ name: "note" }], "Save", async (v) => {
    const lines = o.lines.map((l) => ({ sku: l.sku, quantity: v[`q:${l.sku}`] })).filter((l) => l.quantity !== "");
    await api(`/api/orders/${o.id}/receipts`, { store: v.store, note: "a, b: {c}", lines });
  });
}
function price(p) {
  const specs = [{ name: "price", label: "New price" }];
  if (p.cost) specs.push({ name: "cost", label: "Cost" });
  return button(() => dialog("Price", specs, "Save", (v) => api(`/api/products/${p.sku}/price`, v), "x"));
}
fetch("/api/notes", { method: "POST", body: JSON.stringify({ text: t, by: { id } }) });
fetch("/api/raw", { method: "POST", body: data });
api("/api/other", v);
"""
        bodies = script_urls(script, "http://h/")[2]
        self.assertEqual(bodies, {
            "/api/refunds": "{orderId, reason=ME.reasons, amount (Whole number)}",
            "/api/orders/{id}/receipts": "{store, note, lines: [{sku, quantity}]}",
            "/api/products/{sku}/price": "{price, cost}",
            "/api/notes": "{text, by}",
            "/api/raw": "",
            "/api/other": "",
        })


class JsonToolTest(IsolatedAsyncioTestCase):
    def test_web_submit_arguments(self):
        def submit(tools):
            return next(t for t in tools if t["function"]["name"] == "web_submit")["function"]

        on = submit(tool_definitions(False, web=True, web_python=True))
        off = submit(tool_definitions(False, web=True))
        self.assertIn("json", on["parameters"]["properties"])
        self.assertNotIn("json", off["parameters"]["properties"])
        nested = {"url": "http://a.local/x", "fields": {"lines": [{"a": 1}]}, "json": True}
        response = reply(tool(json.dumps(nested), "web_submit"))
        call = parse_call(response, web=True, web_python=True)
        self.assertTrue(is_state_change(call, web_post=True))
        for args, on_flag in (
            (nested, False),
            ({**nested, "json": False}, True),
            ({**nested, "json": "yes"}, True),
            ({**nested, "method": "GET"}, True),
        ):
            with self.assertRaises(ValueError):
                parse_call(
                    reply(tool(json.dumps(args), "web_submit")), web=True, web_python=on_flag
                )

    async def test_web_submit_passes_the_json_flag(self):
        env = AsyncMock()
        env.exec.return_value = ExecResult(return_code=0, stdout='{"http_status": 200}')
        origins = (("http", "a.local", 80),)
        for flag in (False, True):
            await web_submit("http://a.local/x", {}, origins, env, 10, as_json=flag)
            payload = json.loads(shlex.split(env.exec.await_args.args[0])[5])
            self.assertEqual("json" in payload, flag)

    async def test_prefetch_keeps_the_app_object_uncut(self):
        app = {"note": "n", "send": ["POST /api/" + "p" * 11_000]}
        env = AsyncMock()
        env.exec.return_value = ExecResult(
            return_code=0, stdout=json.dumps({"kind": "html", "text": "t", "app": app})
        )
        text = await _entry_page("http://a.local/", (("http", "a.local", 80),), env)
        self.assertIn(json.dumps(app), text)
