"""Extended mode: longer history, larger outputs and a clean stop on the time budget."""

import json
from copy import deepcopy
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

import httpx
import test_agent
from harbor.environments.base import ExecResult
from openai import APITimeoutError, BadRequestError
from potato.agent import MAX_FAILURES, Potato, turns_within_time
from potato.web import html_parsing_hint
from potato.verify import MAX_RULE_CHARS, remember_rules
from potato.context import EXTENDED_HISTORY_CHARS, RECENT_PAIRS, request_messages
from test_agent import reply, tool

REQUEST = httpx.Request("POST", "https://example.invalid")


def history(pairs, stdout, code="print(1)"):
    messages = [{"role": "system", "content": "Work."}, {"role": "user", "content": "Read."}]
    for index in range(pairs):
        call = tool(json.dumps({"code": code}), "run_python", f"call-{index}")
        result = json.dumps({"return_code": 0, "stdout": f"{index} {stdout}", "stderr": ""})
        messages.append({"role": "assistant", "tool_calls": [call]})
        messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
    return messages


class ExtendedContextTest(TestCase):
    def test_documents_stay_whole_for_some_calls_after_they_were_read(self):
        def turn(name: str, size: int) -> list[dict]:
            result = {"source": name, "result_path": "/tmp/r.json", "files": [{"path": "/a", "kind": "text", "pages": 1, "text": "x" * size}]}
            call = {"id": "1", "type": "function", "function": {"name": name, "arguments": "{}"}}
            return [
                {"role": "assistant", "content": "", "tool_calls": [call]},
                {"role": "tool", "tool_call_id": "1", "content": json.dumps(result)},
            ]

        def whole(*turns: list[dict]) -> list[bool]:
            start = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
            sent = request_messages([*start, *sum(turns, [])], 9, extended=True)
            return [len(m["content"]) > 5000 for m in sent if m["role"] == "tool"]

        read = turn("read_documents", 13_000)
        self.assertEqual(whole(read, read), [True, True])
        self.assertEqual(whole(read, read, read, read), [False, True, True, True])
        self.assertEqual(whole(read, read, turn("other", 100)), [True, True, False])
        work = [turn("other", 4500)] * 3
        self.assertEqual(whole(read, read, *work)[:2], [True, True])
        self.assertEqual(whole(read, read, *work, turn("other", 100))[:2], [False, True])
        self.assertFalse(whole(read, turn("other", 19_000), turn("other", 6000))[0])

    def test_small_results_stay_complete_beyond_the_fixed_window(self):
        messages = history(RECENT_PAIRS * 3, "x" * 900)
        self.assertIn("shortened", request_messages(messages, 10)[3]["content"])
        self.assertEqual(request_messages(messages, 10, extended=True)[3], messages[3])

    def test_total_size_is_bounded_and_calls_stay_paired(self):
        messages = history(60, "x" * 8000, code="y" * 3000)
        before = deepcopy(messages)
        sent = request_messages(messages, 10, extended=True)
        self.assertEqual(messages, before)
        self.assertEqual(sent[-1], messages[-1])
        size = len(json.dumps(sent))
        self.assertLess(size, EXTENDED_HISTORY_CHARS + 60 * 2200)
        self.assertLess(size, len(json.dumps(messages)) / 3)
        for call, result in zip(sent[2::2], sent[3::2]):
            self.assertEqual(call["tool_calls"][0]["id"], result["tool_call_id"])
            json.loads(call["tool_calls"][0]["function"]["arguments"])

    def test_one_huge_result_is_still_sent(self):
        messages = history(1, "x" * (EXTENDED_HISTORY_CHARS * 2))
        self.assertEqual(request_messages(messages, 10, extended=True)[-1], messages[-1])

    def test_turns_follow_the_remaining_time(self):
        # From the first call on: 60 seconds went into reading, a call takes about 25.
        self.assertEqual(turns_within_time(60, 0, 60, 60), 19)
        self.assertEqual(turns_within_time(5, 0, 60, 60), 5)
        # Then the trial's own pace counts more and more.
        self.assertEqual(turns_within_time(60, 10, 100), 31)
        self.assertEqual(turns_within_time(60, 10, 300), 8)
        self.assertEqual(turns_within_time(60, 10, 549), 2)


class ExtendedAgentTest(IsolatedAsyncioTestCase):
    # Borrow the fixtures only. Subclassing would run the whole agent suite twice.
    asyncSetUp = test_agent.PotatoTest.asyncSetUp
    read_trace = test_agent.PotatoTest.read_trace

    async def run_extended(self, **options):
        self.agent.options = Potato.parse_options({"extended": True, "verify": False, **options})
        await self.agent.run("Inspect the workspace", self.env, self.context)
        return self.read_trace()

    async def test_extended_keeps_longer_output(self):
        self.env.exec.return_value = ExecResult(return_code=0, stdout="x" * 7000)
        self.create.side_effect = [reply(tool('{"command":"ls"}')), reply(tool("{}", "finish"))]
        trace = await self.run_extended()
        self.assertNotIn("[truncated]", trace.steps[2].observation.results[0].content)

    @patch("potato.agent.asyncio.sleep", new_callable=AsyncMock)
    async def test_extended_timeout_after_work_keeps_the_trial(self, sleep):
        error = APITimeoutError(REQUEST)
        self.env.exec.return_value = ExecResult(return_code=0, stdout="ok")
        self.create.side_effect = [reply(tool('{"command":"ls"}')), *[error] * (MAX_FAILURES + 1)]
        trace = await self.run_extended()
        self.assertEqual(trace.extra, {"stop_reason": "timeout", "error_type": "APITimeoutError"})

    @patch("potato.agent.asyncio.sleep", new_callable=AsyncMock)
    async def test_extended_timeout_before_any_work_is_reported(self, sleep):
        self.create.side_effect = APITimeoutError(REQUEST)
        with self.assertRaises(APITimeoutError):
            await self.run_extended()

    async def test_extended_context_overflow_retries_with_short_history(self):
        overflow = BadRequestError("too long", response=httpx.Response(400, request=REQUEST), body=None)
        self.create.side_effect = [overflow, reply(tool("{}", "finish"))]
        trace = await self.run_extended()
        self.assertEqual(trace.extra["stop_reason"], "finish")
        self.assertEqual(self.create.await_count, 2)

    @patch("potato.agent.monotonic", side_effect=[0, 555])
    async def test_extended_stops_cleanly_when_time_runs_out(self, clock):
        trace = await self.run_extended()
        self.assertEqual(trace.extra, {"stop_reason": "time_limit"})
        self.create.assert_not_awaited()

    async def test_rule_review_pauses_finish_once(self):
        pdf = {"text_path": "/tmp/rules", "window": "Rule 5: break ties by revenue.", "render": {}}
        self.env.exec.return_value = ExecResult(return_code=0, stdout=json.dumps(pdf))
        read = reply(tool('{"path":"/app/files/rules.pdf"}', "read_pdf"))
        finish = reply(tool("{}", "finish"))
        self.create.side_effect = [read, finish, finish]
        trace = await self.run_extended(rule_check=True)
        self.assertEqual(self.create.await_count, 3)
        self.assertIn("break ties by revenue", trace.steps[3].observation.results[0].content)
        self.assertEqual(trace.extra["stop_reason"], "finish")
        self.create.reset_mock(side_effect=True)
        self.create.side_effect = [read, finish]
        await self.run_extended()
        self.assertEqual(self.create.await_count, 2)


class EarlyRuleReviewTest(IsolatedAsyncioTestCase):
    asyncSetUp = test_agent.PotatoTest.asyncSetUp
    read_trace = test_agent.PotatoTest.read_trace

    async def test_first_output_triggers_the_review_and_finish_is_not_paused_again(self):
        pdf = {"text_path": "/tmp/rules", "window": "Rule 5: break ties.", "render": {}}
        self.create.side_effect = [
            reply(tool('{"path":"/app/files/rules.pdf"}', "read_pdf")),
            reply(tool('{"command":"write"}')),
            reply(tool("{}", "finish")),
        ]
        self.agent.options = Potato.parse_options(
            {"rule_check": True, "verify": True, "progress_checkpoints": False}
        )
        self.env.exec.return_value = ExecResult(return_code=0, stdout=json.dumps(pdf))
        missing = [{"path": "/app/output/a.json", "status": "missing", "fingerprint": "0", "complete": True}]
        written = [{"path": "/app/output/a.json", "status": "file", "fingerprint": "1", "complete": True}]
        with (
            patch("potato.agent.inspect_output_snapshot", AsyncMock(side_effect=[missing, written])),
            patch("potato.agent.inspect_files", AsyncMock(return_value=[])),
            patch("potato.agent.verify_files", AsyncMock(return_value=[])),
        ):
            await self.agent.run("Write `/app/output/a.json`.", self.env, self.context)
        trace = self.read_trace()
        result = json.loads(trace.steps[3].observation.results[0].content)
        self.assertIn("break ties", result["rule_review"])
        self.assertEqual(trace.extra["stop_reason"], "finish")
        self.assertEqual(self.create.await_count, 3)


class HtmlHintTest(TestCase):
    def test_only_html_parsing_code_gets_the_hint(self):
        self.assertIn("data_path", html_parsing_hint("rows = re.findall(r'<tr>(.*?)</tr>', html)"))
        self.assertIn("data_path", html_parsing_hint("urllib.request.urlopen(url)"))
        self.assertEqual(html_parsing_hint("data = json.load(open(path)); print(len(data))"), "")
        self.assertEqual(html_parsing_hint("re.sub(r'\\s+', ' ', text)"), "")


class RememberRulesTest(TestCase):
    def test_only_short_task_documents_are_kept(self):
        def result(text, **extra):
            return json.dumps({"source": "pdftotext", "stdout": text, **extra})

        rules = {}
        remember_rules(rules, {"path": "/app/files/a.pdf"}, result("Rule 1"))
        remember_rules(rules, {"path": "/tmp/b.pdf"}, result("Attachment"))
        remember_rules(rules, {"path": "/app/files/long.pdf"}, result("x", next_offset=8000))
        remember_rules(rules, {"path": "/app/files/big.pdf"}, result("x" * MAX_RULE_CHARS))
        remember_rules(rules, {"path": "/app/files/scan.pdf"}, [{"type": "text", "text": "image"}])
        remember_rules(rules, {"path": "/app/files/bad.pdf"}, '{"error": "No text."}')
        self.assertEqual(rules, {"/app/files/a.pdf": "Rule 1"})
