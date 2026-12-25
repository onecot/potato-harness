"""Exercise the interpreter protocol with fixed test snippets, without Docker or a model."""

import asyncio
import os
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, skipUnless
from unittest.mock import AsyncMock

from harbor.environments.base import ExecResult
from potato.helpers import HELPERS_SETUP
from potato.python_session import PythonSession
from potato.web import page_setup
from test_web import FormHandler


@skipUnless(os.name == "posix", "The task interpreter uses Unix sockets")
class PythonSessionTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.env = AsyncMock()
        self.env.exec.side_effect = self.exec_fixture
        self.session = PythonSession(self.env)
        self.addAsyncCleanup(self.session.close)

    async def exec_fixture(self, command, timeout_sec):
        process = await asyncio.create_subprocess_shell(
            command,
            cwd=self.tmp,
            env={"PATH": os.environ["PATH"], "PYTHONUTF8": "1"},
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout_sec)
        return ExecResult(
            return_code=process.returncode, stdout=stdout.decode(), stderr=stderr.decode()
        )

    async def test_ready_imports_work_and_are_not_listed(self):
        session = PythonSession(self.env, setup=HELPERS_SETUP)
        self.addAsyncCleanup(session.close)
        code = "x = defaultdict(int)\nprint(Path('/a/b').name, date(2026, 1, 2), json.dumps([1]))"
        result = await session.run(code, 10)
        self.assertEqual(result.stdout.strip(), "b 2026-01-02 [1]", result.stderr)
        self.assertEqual(sorted(session.names), ["number", "x"])

    async def test_setup_defines_web_pages_again_after_a_restart(self):
        cookie = Path(self.tmp) / "session"
        cookie.write_text("session=secretvalue123", encoding="utf-8")
        setup = page_setup((("http", "shop.local", 8080),), session_path=str(cookie))
        session = PythonSession(self.env, setup=setup)
        self.addAsyncCleanup(session.close)
        code = (
            "print(web_pages('http://other.local/')[0]['error'])\n"
            "print([n for n in ('main', 'fetch', '_load', 'read_batch') if n in globals()])"
        )
        for _ in range(2):
            result = await session.run(code, 10)
            self.assertEqual(result.return_code, 0, result.stderr)
            # The reader's main() would print JSON or fail on argv.
            self.assertEqual(result.stdout.splitlines()[-1], "[]")
            self.assertIn("outside the origins", result.stdout)
            self.assertNotIn("secretvalue123", result.stdout + result.stderr)
            self.assertEqual(sorted(session.names), ["web_code", "web_pages", "web_rows"])
            await session.close()

    async def test_web_post_is_not_sent_again_after_a_restart(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), FormHandler)
        server.requests, server.cookies = [], []
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        cookie = Path(self.tmp) / "session"
        cookie.write_text("session=secretvalue123", encoding="utf-8")
        setup = page_setup(
            (("http", "127.0.0.1", server.server_port),), post=True,
            session_path=str(cookie), log_path=str(Path(self.tmp) / "posts.jsonl"),
        )
        session = PythonSession(self.env, setup=setup)
        self.addAsyncCleanup(session.close)
        code = (
            f"r = web_post('http://127.0.0.1:{server.server_port}/ok', {{'id': 1}})\n"
            "print(r['http_status'], r.get('already_sent', False))"
        )
        for expected in ("200 False", "200 True"):
            result = await session.run(code, 10)
            self.assertEqual(result.stdout.strip(), expected, result.stderr)
            await session.close()
        self.assertEqual(len(server.requests), 1)

    async def test_imports_functions_and_mutations_survive_exceptions(self):
        result = await self.session.run(
            "import math\nvalues = [9]\ndef root(): return math.sqrt(sum(values))", 10
        )
        self.assertEqual(result.return_code, 0)
        failed = await self.session.run("values.append(16)\nraise ValueError('bad')", 10)
        self.assertEqual(failed.return_code, 1)
        self.assertIn("ValueError: bad", failed.stderr)
        self.assertEqual(self.session.names, ["root", "values"])
        result = await self.session.run("print('Tổng', root())", 10)
        self.assertEqual(result.stdout, "Tổng 5.0\n")
        self.assertEqual(result.stderr, "")

    async def test_names_prioritize_functions_and_tables_without_showing_values(self):
        result = await self.session.run(
            "import os\n_private = 1\nlookup = {'a': 'private value'}\n"
            "def convert(): return lookup['a']\n"
            "globals()['not valid'] = 4\n"
            "for i in range(30): globals()['n' + str(i)] = i",
            10,
        )
        self.assertEqual(result.return_code, 0)
        self.assertEqual(self.session.names[:2], ["convert", "lookup"])
        self.assertEqual(len(self.session.names), 12)
        self.assertNotIn("private value", str(self.session.names))
        await self.session.run("del convert, lookup\nraise ValueError('bad')", 10)
        self.assertNotIn("convert", self.session.names)
        self.assertNotIn("lookup", self.session.names)

    async def test_sessions_are_isolated_and_cleanup_is_idempotent(self):
        other = PythonSession(self.env)
        self.addAsyncCleanup(other.close)
        await self.session.run("x = 12", 10)
        path = Path(self.session.path)
        self.assertTrue(path.is_socket())
        self.assertEqual((await other.run("print('x' in globals())", 10)).stdout, "False\n")
        await self.session.close()
        await self.session.close()
        self.assertFalse(path.exists())
        self.assertEqual(self.session.names, [])
        self.assertEqual((await other.run("print(42)", 10)).stdout, "42\n")

    async def test_timeout_resets_state_without_replaying_file_writes(self):
        await self.session.run("previous = 42", 10)
        self.assertEqual(self.session.names, ["previous"])
        result = await self.session.run(
            "import time\nx = 1\nwith open('log', 'a') as f: f.write('once')\ntime.sleep(5)", 3
        )
        self.assertIn("timed out", result.stderr)
        self.assertIsNone(self.session.path)
        self.assertEqual(self.session.names, [])
        result = await self.session.run("print('x' in globals(), open('log').read())", 10)
        self.assertEqual(result.stdout, "False once\n")

    async def test_capture_subprocess_output_and_limit_large_prints(self):
        result = await self.session.run(
            "import subprocess, sys\nsubprocess.run(['echo', 'child'])\n"
            "print('a' * 50000, 'end')\nprint('warning', file=sys.stderr)",
            10,
        )
        self.assertTrue(result.stdout.startswith("child\n"))
        self.assertTrue(result.stdout.endswith("end\n"))
        self.assertLess(len(result.stdout), 17000)
        self.assertEqual(result.stderr, "warning\n")

    async def test_own_version_of_a_predefined_helper_is_not_used(self):
        self.session.setup = HELPERS_SETUP
        code = "def number(text):\n    return float(text.replace('₫', ''))\nprint(number('975.000 ₫'))"
        result = await self.session.run(code, 10)
        self.assertIn("Your own version of it was not used", result.stdout)
        self.assertEqual(result.stdout.splitlines()[-1], "975000")
        result = await self.session.run("def number(text, default):\n    return default\nprint(number('x', 3))", 10)
        self.assertEqual(result.stdout, "3\n")

    async def test_wrong_reader_of_amounts_is_reported(self):
        self.session.setup = HELPERS_SETUP
        wrong = (
            "def parse_money(text):\n    text = text.replace('₫', '').strip()\n    try:\n        return float(text)\n"
            "    except ValueError:\n        return float(text.replace('.', ''))\nprint('total 238')"
        )
        result = await self.session.run(wrong, 10)
        self.assertIn("total 238", result.stdout)
        self.assertIn("your parse_money('975.000 ₫') returns 975.0, but the amount is 975000", result.stdout)
        for code in (
            "import re\ndef money(text): return int(re.sub(r'\\D', '', text))",
            "def first(text): return int(text.split('-')[0].replace('x', ''))",
            "calls = []\ndef save(text):\n    calls.append(text)\n    return int(text.replace('.', '')[:1])",
            "print(calls)",
        ):
            result = await self.session.run(code, 10)
            self.assertNotIn("[harness]", result.stdout)
        self.assertEqual(result.stdout, "[]\n")

    async def test_no_interpreter_when_budget_is_exhausted(self):
        result = await self.session.run("print(1)", 2)
        self.assertEqual(result.return_code, 1)
        self.env.exec.assert_not_awaited()
