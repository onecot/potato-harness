"""A part of the harness, the gateway or an input that breaks must not end the run."""

import asyncio
import json
from contextlib import suppress
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

import httpx
import test_agent
from harbor.environments.base import ExecResult
from harbor.models.agent.context import AgentContext
from openai import (
    APITimeoutError, AsyncOpenAI, AuthenticationError, BadRequestError, InternalServerError, NotFoundError,
    RateLimitError,
)
from potato import model_calls
from potato.agent import MAX_UNUSABLE, ask_model
from potato.context import BARE_CHARS, bare_messages, drop_pictures, plain_messages
from potato.model_calls import StandIn
from potato.safety import MAX_BROKEN_TURNS, Shield, sendable
from potato.tools import parse_call
from test_final import MODELS, REQUEST, FinalBase, use
from test_model_calls import Pieces, piece

FILES = "Sum up `/app/files/data.csv` with CODE_ONE into `/app/output/answer.json`."
WEB = "Approve on http://shop.local:8080 using /app/.session. Write `/app/output/answer.json`."
POST = "r = web_post('http://shop.local:8080/x', {'a': 1})"
HALF = "b\udce1o c\udce1o.txt"  # What JSON gives for a file name in an old encoding.


def refused(kind, status):
    return kind("no", response=httpx.Response(status, request=REQUEST), body=None)


class ShieldTest(IsolatedAsyncioTestCase):
    async def test_an_error_costs_the_help_only(self):
        async def work():
            raise KeyError("Lê Văn A")

        shield = Shield(True)
        self.assertEqual(shield.run([], int, "x"), [])
        self.assertIsNone(await shield.wait(None, work()))
        self.assertEqual([place.split(" at ")[0] for place in shield.places], ["ValueError", "KeyError"])
        self.assertNotIn("Lê Văn A", str(shield.places))

    async def test_experiments_show_every_error(self):
        with self.assertRaises(ValueError):
            Shield(False).run([], int, "x")
        self.assertFalse(Shield(False).turn_may_go_on(ValueError()))

    def test_only_half_characters_are_replaced(self):
        good = [{"role": "user", "content": "Lê Văn A 😀"}]
        self.assertIs(sendable(good), good)
        self.assertEqual(sendable({"a": HALF + "😀"}), {"a": "b\ufffdo c\ufffdo.txt😀"})


class HistoryTest(TestCase):
    def test_the_smallest_request_has_no_pictures_and_only_ends_of_long_texts(self):
        picture = {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}
        history = [
            {"role": "system", "content": "s" * 9000},
            {"role": "user", "content": [{"type": "text", "text": "task"}, picture]},
            {"role": "assistant", "content": None, "tool_calls": []},
            {"role": "tool", "content": "a" + "x" * 9000 + "z"},
        ]
        system, task, call, result = bare_messages(history)
        self.assertEqual(len(system["content"]), 9000)
        self.assertTrue(task["content"].startswith("task\n[The model server refused this picture"))
        self.assertIs(call, history[2])
        self.assertLess(len(result["content"]), BARE_CHARS + 20)
        self.assertEqual((result["content"][0], result["content"][-1]), ("a", "z"))
        drop_pictures(history)
        self.assertEqual(history[1]["content"], task["content"])

    def test_the_plain_request_keeps_the_task_and_whole_pairs(self):
        history = [{"role": "system", "content": "s"}, {"role": "user", "content": "task"}]
        for number in range(9):
            history += [{"role": "assistant", "content": number}, {"role": "tool", "content": number}]
        plain = plain_messages(history, 3)
        self.assertIn("You have 3 calls left", plain[0]["content"])
        self.assertEqual([m["role"] for m in plain[:4]], ["system", "user", "assistant", "tool"])
        self.assertEqual(plain[-1]["content"], 8)


class BrokenPartTest(FinalBase):
    """Every helper raises once it is called. The run must reach finish all the same."""

    async def drive(self, instruction, *calls):
        """The worker sends these calls, then finish until the run ends. Requests of its helpers fail."""
        left = list(calls)

        async def create(**request):
            json.dumps(request["messages"], ensure_ascii=False).encode()
            self.sent.append(request)
            if "tools" in request:
                return left.pop(0) if left else use("finish")
            raise APITimeoutError(REQUEST)

        self.sent = []
        self.create.side_effect = create
        await self.agent.run(instruction, self.env, AgentContext())
        self.assertEqual(left, [])
        return self.read_trace()

    async def broken(self, instruction, names, *calls):
        for name in names:
            calls_now = [call() for call in calls]
            with self.subTest(name=name), patch(f"potato.{name}", side_effect=RuntimeError("boom")) as part:
                trace = await self.drive(instruction, *calls_now)
                part.assert_called()
                self.assertEqual(trace.extra["stop_reason"], "finish")
                self.assertRegex(trace.extra["harness_errors"][0], r"^RuntimeError at \w+\.py:\d+$")
                self.assertLess(len(self.sent), 24)

    async def test_files(self):
        snapshots = iter(range(10**6))

        async def execute(command, **_):
            if "MAX_ENTRIES" in command:  # The state of the outputs changes with every look.
                found = [{
                    "path": "/app/output/answer.json", "status": "file", "size": 5, "mtime_ns": 5,
                    "fingerprint": str(next(snapshots)), "complete": True,
                }]
            else:
                found = {"folders": [], "total": 0, "session": False, "left": {}, "seen": []}
            return ExecResult(return_code=0, stdout=json.dumps(found))

        self.env.exec.side_effect = execute
        await self.broken(
            FILES,
            [
                "agent.common_meanings", "agent.read_inputs", "agent.needs_brief", "agent.request_messages",
                "agent.verify_files", "agent.confirmation_issues", "agent.typed_hint",
                "agent.inspect_output_snapshot", "agent.compare_output_snapshots", "agent.inspect_files",
                "agent._post_write_record", "codes.KnownCodes.add", "codes.KnownCodes.read",
                "codes.KnownCodes.hint", "codes.KnownCodes.output_issues", "codes.Spelling.add",
                "agent.AuditGate.check", "agent.is_state_change",
            ],
            lambda: use("run_python", code="total = 5\nprint(total)"),
            lambda: use("run_shell", command="ls"),
        )

    async def test_sites(self):
        posts = [{"url": "http://shop.local:8080/x", "fields": {"a": 1}, "result": {"http_status": 200}}]
        self.enterContext(patch("potato.agent.read_web_posts", AsyncMock(return_value=(posts, 1))))
        await self.broken(
            WEB,
            [
                "agent.html_parsing_hint", "agent.track_confirmations", "agent.compact_posts",
                "agent.read_web_posts", "web.PageGuard.changed", "agent.is_state_change",
            ],
            lambda: use("run_python", code="print(1)"),
            lambda: use("run_python", code=POST),
            lambda: use("web_submit", url="http://shop.local:8080/x", method="POST", fields={"a": "1"}),
        )

    async def test_screens(self):
        self.enterContext(patch("potato.desktop.run_program", test_agent.vouchers().run_program))
        await self.broken(
            test_agent.WEB_DESKTOP,
            ["agent.verify_browser_report", "desktop.Desktop.done", "agent.request_messages"],
            lambda: use("save_report", report={"approved": []}),
        )

    async def test_a_part_that_breaks_every_turn_does_not_use_up_all_calls(self):
        parts = [parse_call, *[RuntimeError("boom")] * (MAX_BROKEN_TURNS + 1)]

        def broken(*args, **more):
            part = parts.pop(0)
            if isinstance(part, Exception):
                raise part
            return part(*args, **more)

        with patch("potato.agent.parse_call", broken):
            trace = await self.drive(FILES, use("run_shell", command="ls"))
        self.assertEqual((trace.extra["stop_reason"], trace.extra["error_type"]), ("error", "RuntimeError"))
        self.assertEqual(parts, [])

    async def test_file_names_in_an_old_encoding(self):
        listing = {
            "folders": [{"path": "/app/files", "files": [{"name": HALF, "size": 5, "pages": 0}]}],
            "total": 1, "session": False, "missing": [],
        }

        async def execute(command, **_):
            return ExecResult(return_code=0, stdout=json.dumps(listing) if "find_spec" in command else "ok")

        self.env.exec.side_effect = execute
        trace = await self.drive(FILES, use("run_python", code=f"print({HALF!r})"))
        self.assertEqual(trace.extra, {"stop_reason": "finish"})
        self.assertIn("b\ufffdo c\ufffdo.txt (5 B)", self.sent[-1]["messages"][1]["content"])

    async def test_a_full_disk_costs_the_trace_only(self):
        with patch("pathlib.Path.write_text", side_effect=OSError("No space left on device")) as write:
            with suppress(FileNotFoundError):  # The trace that is read at the end.
                await self.drive(FILES)
        write.assert_called()
        self.assertEqual(self.sent[0]["model"], MODELS[2])


class RefusedRequestTest(FinalBase):
    async def refuse(self, wrong, *answers):
        """The server refuses requests for which wrong(request) is true."""
        left = list(answers)

        async def create(**request):
            if "tools" not in request:
                raise APITimeoutError(REQUEST)
            self.sent.append(request)
            if wrong(request):
                raise refused(BadRequestError, 400)
            return left.pop(0) if left else use("finish")

        self.sent = []
        self.create.side_effect = create
        await self.agent.run(test_agent.WEB_DESKTOP, self.env, AgentContext())
        return self.read_trace()

    async def test_a_picture_that_the_server_refuses_is_left_out_for_good(self):
        self.enterContext(patch("potato.desktop.run_program", test_agent.vouchers().run_program))
        trace = await self.refuse(
            lambda request: "image_url" in json.dumps(request["messages"]),
            use("save_report", report={"approved": []}),
        )
        self.assertEqual(trace.extra["stop_reason"], "finish")
        self.assertEqual([step.extra.get("refused_requests") for step in trace.steps[3:]], [2, None])
        self.assertEqual(len(self.sent), 4)

    async def test_the_other_model_is_the_last_try(self):
        self.enterContext(patch("potato.desktop.run_program", test_agent.vouchers().run_program))
        trace = await self.refuse(lambda request: request["model"] == MODELS[2])
        self.assertEqual({step.model_name for step in trace.steps[3:]}, {MODELS[0]})
        self.assertEqual([r["model"] for r in self.sent[:4]], [*[MODELS[2]] * 3, MODELS[0]])


class StandInTest(IsolatedAsyncioTestCase):
    """x/v-pro does the work, x/v-flash takes over."""

    def setUp(self):
        self.sent = []
        self.stand_in = StandIn("x/v-flash")
        self.enterContext(patch("potato.agent.asyncio.sleep", new_callable=AsyncMock))

    async def ask(self, **errors):
        """errors: what a model raises, as a list with one entry per request. Then it answers."""

        async def create(**request):
            name = request["model"].rsplit("/", 1)[-1].replace("-", "_")
            self.sent.append((name, request["timeout"], "reasoning_effort" in request))
            if left := errors.get(name):
                raise left.pop(0)
            return test_agent.reply(test_agent.tool("{}", "finish"))

        client = AsyncMock()
        client.chat.completions.create = create
        deadline = asyncio.get_running_loop().time() + 500
        _, facts = await ask_model(
            client, "x/v-pro", [{"role": "system", "content": "s"}], deadline, True, [], stand_in=self.stand_in,
        )
        return facts

    async def test_an_outage_that_lasts(self):
        down = refused(InternalServerError, 503)
        with patch("potato.agent.PATIENCE", 0):
            facts = await self.ask(v_pro=[down])
        self.assertEqual(facts["stand_in"], "x/v-flash")
        self.assertEqual([name for name, *_ in self.sent], ["v_pro", "v_flash"])
        self.assertEqual([effort for *_, effort in self.sent], [True, False])
        self.sent.clear()
        self.assertEqual((await self.ask())["stand_in"], "x/v-flash")  # At once in the next turn.
        self.stand_in.until = 0.1  # Later the own model gets one try, with less time.
        self.assertEqual((await self.ask(v_pro=[down]))["stand_in"], "x/v-flash")
        self.assertEqual([name for name, *_ in self.sent], ["v_flash", "v_pro", "v_flash"])
        self.assertEqual(self.sent[1][1], 60)
        self.stand_in.until = 0.1
        self.assertNotIn("stand_in", await self.ask())

    async def test_a_short_outage_is_waited_out(self):
        down = refused(InternalServerError, 503)
        self.assertNotIn("stand_in", await self.ask(v_pro=[down, down]))
        self.assertEqual([name for name, *_ in self.sent], ["v_pro"] * 3)

    async def test_a_model_that_the_gateway_does_not_know(self):
        gone = refused(NotFoundError, 404)
        self.assertEqual((await self.ask(v_pro=[gone]))["stand_in"], "x/v-flash")
        self.sent.clear()
        self.stand_in.until = 0.0
        with self.assertRaises(NotFoundError):
            await self.ask(v_pro=[gone] * 9, v_flash=[gone] * 9)
        self.assertEqual([name for name, *_ in self.sent], ["v_pro", "v_flash"])

    async def test_a_lost_key_of_the_gateway_passes(self):
        lost = refused(AuthenticationError, 401)
        self.assertEqual((await self.ask(v_pro=[lost]))["stand_in"], "x/v-flash")
        self.sent.clear()
        # The stand-in is at work and its key is lost for a while.
        self.assertEqual((await self.ask(v_flash=[lost] * 3))["stand_in"], "x/v-flash")
        self.assertEqual([name for name, *_ in self.sent], ["v_flash"] * 4)
        self.assertEqual(asyncio.sleep.await_count, 3)
        self.sent.clear()
        with patch("potato.agent.PATIENCE", 0):  # For longer: the own model gets its work back.
            self.assertNotIn("stand_in", await self.ask(v_flash=[lost] * 9))
        self.assertEqual([name for name, *_ in self.sent], ["v_flash", "v_pro"])

    async def test_a_full_minute_is_no_outage(self):
        busy = refused(RateLimitError, 429)
        with patch("potato.agent.PATIENCE", 0):
            self.assertNotIn("stand_in", await self.ask(v_pro=[busy, busy]))

    async def test_a_quota_of_the_day_that_is_used_up(self):
        busy = refused(RateLimitError, 429)
        with patch("potato.agent.LIMIT_PATIENCE", 0):
            self.assertEqual((await self.ask(v_pro=[busy]))["stand_in"], "x/v-flash")
        self.sent.clear()
        self.stand_in.until = 0.1  # Later one try is enough, without another wait.
        facts = await self.ask(v_pro=[busy])
        self.assertEqual(facts["stand_in"], "x/v-flash")
        self.assertNotIn("retry_wait_sec", facts)
        self.assertEqual([name for name, *_ in self.sent], ["v_pro", "v_flash"])
        # It answers again, so the quota of the day was not used up: a full minute is waited out as before.
        self.stand_in.until = 0.1
        self.assertNotIn("stand_in", await self.ask())
        facts = await self.ask(v_pro=[busy])
        self.assertNotIn("stand_in", facts)
        self.assertGreater(facts["retry_wait_sec"], 0)
        # After another kind of outage a full minute is still waited out.
        self.stand_in.until, self.stand_in.day_over = 0.1, False
        self.assertNotIn("stand_in", await self.ask(v_pro=[busy]))

    async def test_a_full_minute_late_in_the_run_is_not_waited_out(self):
        busy = refused(RateLimitError, 429)
        with patch("potato.agent.LIMIT_LATE", 1e9):
            facts = await self.ask(v_pro=[busy])
            self.assertEqual(facts["stand_in"], "x/v-flash")
            self.assertNotIn("retry_wait_sec", facts)
            self.assertEqual((await self.ask())["stand_in"], "x/v-flash")  # Until the minute is over.
            self.assertEqual([name for name, *_ in self.sent], ["v_pro", "v_flash", "v_flash"])
            self.assertEqual(self.stand_in.until, 0.0)  # It is no outage: V Pro keeps its long time limit.
            self.stand_in.busy_until = 0.0
            self.sent.clear()
            self.assertNotIn("stand_in", await self.ask())
            self.assertEqual(self.sent[0][1], 120)

    async def test_both_models_over_their_limit_are_waited_for(self):
        busy = refused(RateLimitError, 429)
        with patch("potato.agent.LIMIT_LATE", 1e9):
            await self.ask(v_pro=[busy] * 2, v_flash=[busy] * 2)
        self.assertEqual([name for name, *_ in self.sent], ["v_pro", *["v_flash"] * 3])
        self.assertEqual(asyncio.sleep.await_count, 2)

    async def test_both_models_down_are_asked_in_turn_with_waits_in_between(self):
        down = refused(InternalServerError, 503)
        self.stand_in.until = 0.1
        with patch("potato.agent.PATIENCE", 1e9):
            await self.ask(v_pro=[down], v_flash=[down] * 3)
        self.assertEqual([name for name, *_ in self.sent], ["v_pro", *["v_flash"] * 4])
        self.assertEqual(asyncio.sleep.await_count, 3)


def event(data) -> bytes:
    return f"data: {data if isinstance(data, str) else json.dumps(data)}\n\n".encode()


def answer_pieces(name, arguments, call_id="c1", answer_id="r1") -> list[bytes]:
    call = {"index": 0, "id": call_id, "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}
    head = {"id": answer_id, "object": "chat.completion.chunk", "created": 1, "model": "m"}
    return [
        event({**head, "choices": [{"index": 0, "delta": {"role": "assistant", "content": None}}]}),
        event({**head, "choices": [{"index": 0, "delta": {"tool_calls": [call]}}]}),
        event({**head, "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}),
        event({**head, "choices": [], "usage": {"prompt_tokens": 9, "completion_tokens": 2, "total_tokens": 11}}),
        event("[DONE]"),
    ]


class WireTest(FinalBase):
    """The real client library against a model server that misbehaves in every way."""

    async def serve(self, *script) -> str:
        """One entry per streamed request: (status, type, pieces, clean end). Then finish. Others get 503."""
        left = list(script)
        self.asked = []

        async def handle(reader, writer):
            with suppress(ConnectionError, asyncio.IncompleteReadError):
                head = (await reader.readuntil(b"\r\n\r\n")).decode().lower()
                length = int(head.split("content-length:")[1].split("\r\n")[0])
                request = json.loads(await reader.readexactly(length))
                worker = bool(request.get("tools"))
                self.asked.append((request["model"], bool(request.get("stream")), worker))
                if not worker:
                    status, kind, pieces, clean = 503, "application/json", [b'{"error":{"message":"down"}}'], True
                else:
                    status, kind, pieces, clean = (
                        left.pop(0) if left else (200, "text/event-stream", answer_pieces("finish", {}), True)
                    )
                if status:
                    extra = "retry-after: 1\r\n" if status == 429 else ""
                    writer.write(
                        f"HTTP/1.1 {status} X\r\ncontent-type: {kind}\r\n{extra}transfer-encoding: chunked\r\n"
                        "connection: close\r\n\r\n".encode()
                    )
                    for part in pieces:
                        writer.write(f"{len(part):x}\r\n".encode() + part + b"\r\n")
                        await writer.drain()
                    if clean:
                        writer.write(b"0\r\n\r\n")
                    await writer.drain()
            writer.close()

        server = await asyncio.start_server(handle, "127.0.0.1", 0)
        self.addAsyncCleanup(server.wait_closed)
        self.addCleanup(server.close)
        self.left = left
        return f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/v1"

    async def run_against(self, *script):
        self.agent = self.final_agent(await self.serve(*script))
        with patch("potato.agent.AsyncOpenAI", AsyncOpenAI):
            await self.agent.run("Inspect the workspace", self.env, AgentContext())
        self.assertEqual(self.left, [])
        return self.read_trace()

    async def test_every_kind_of_failure_is_followed_by_the_answer(self):
        stream = "text/event-stream"
        good = answer_pieces("run_shell", {"command": "ls"})
        whole = json.dumps({
            "id": "r", "object": "chat.completion", "created": 1, "model": "m",
            "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                "role": "assistant", "content": None, "tool_calls": [
                    {"id": "c", "type": "function", "function": {"name": "run_shell", "arguments": '{"command":"ls"}'}}
                ]}}],
        }).encode()
        cases = {
            "closed at once": [(0, "", [], False)],
            "unavailable": [(503, "application/json", [b'{"error":{"message":"down"}}'], True)] * 3,
            "bad gateway with a page": [(502, "text/html", [b"<html>Bad gateway</html>"], True)],
            "too many requests": [(429, "application/json", [b'{"error":{"message":"tpm"}}'], True)] * 2,
            "cut in the middle": [(200, stream, good[:2], False)],
            "ended in the middle": [(200, stream, good[:2], True)],
            "an error in the stream": [(200, stream, [good[0], event({"error": {"message": "upstream"}})], True)],
            "broken JSON": [(200, stream, [good[0], event('{"id": "r1", "cho')], True)],
            "no choices": [(200, stream, [event({"id": "r1", "choices": None}), event("[DONE]")], True)],
            "a page instead of an answer": [(200, "text/html", [b"<html>Login</html>"], True)] * 2,
            "whole answer although a stream was asked for": [(200, "application/json", [whole], True)] * 2,
            "no ids": [(200, stream, answer_pieces("run_shell", {"command": "ls"}, None, None), True)],
        }
        for name, script in cases.items():
            with self.subTest(name):
                trace = await self.run_against(*script, (200, stream, good, True))
                self.assertEqual(trace.extra, {"stop_reason": "finish"})
                tools = [step.tool_calls[0].function_name for step in trace.steps if step.tool_calls]
                self.assertIn("run_shell", tools)

    async def test_answers_without_choices_lose_a_turn_only(self):
        nothing = (200, "text/event-stream", [event({"id": "r1", "choices": [{"index": 0, "finish_reason": "stop",
                                                                              "delta": {}}]}), event("[DONE]")], True)
        trace = await self.run_against(*[nothing] * (MAX_UNUSABLE + 1))
        self.assertEqual(trace.extra, {"stop_reason": "finish"})
        self.assertTrue(any(step.extra.get("lost_turn") for step in trace.steps if step.extra))


class EmptyAnswerTest(FinalBase):
    async def test_an_answer_without_choices_is_a_lost_turn(self):
        empty = test_agent.reply(test_agent.tool("{}", "finish"))
        empty.choices = []
        empty.id = None
        with patch("potato.agent.create", AsyncMock(side_effect=[
            *[(empty, 1)] * (MAX_UNUSABLE + 1), (test_agent.reply(test_agent.tool("{}", "finish")), 1),
        ])):
            await self.agent.run("Inspect", self.env, AgentContext())
        trace = self.read_trace()
        self.assertEqual(trace.extra, {"stop_reason": "finish"})
        self.assertEqual([s.extra.get("lost_turn") for s in trace.steps if "turns_left" in (s.extra or {})], [True, None])


class StreamTest(IsolatedAsyncioTestCase):
    async def test_a_call_without_an_id_gets_one(self):
        class Client:
            chat = AsyncMock()

        call = piece(tool_calls=[{"index": 0, "id": None, "function": {"name": "finish", "arguments": "{}"}}])
        Client.chat.completions.create.return_value = Pieces([(0, call), (0, piece(finish="tool_calls"))])
        response, _ = await model_calls.create(
            Client, model="v-pro", timeout=5, stream=True, messages=[{"role": "user", "content": "x"}],
        )
        self.assertRegex(response.choices[0].message.tool_calls[0].id, r"^call-\w{12}$")
