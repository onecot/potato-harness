"""The working rules that V Pro writes before the first turn."""

import asyncio
import json
import tempfile
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from harbor.environments.base import ExecResult
from harbor.models.agent.context import AgentContext
from harbor.models.trajectories import Trajectory
from potato.agent import Potato
from potato.audit import build_case
from potato.brief import (
    BRIEF_ARRIVED, BRIEF_FIRST, BRIEF_HEADER, BRIEF_LATE, BRIEF_MODEL, BRIEF_PENDING, BRIEF_PROMPT,
    common_meanings, needs_brief, write_brief,
)
from test_agent import reply, tool
from test_audit import answer, call, verdict

RULES = "Refunds made after the closing day count in the month they were made. " * 6


def found(path="/app/files/rules.pdf", kind="pdf", text=RULES, **extra):
    return {"files": [{"path": path, "kind": kind, "pages": 1, "text": text, **extra}], "errors": []}


class NeedsBriefTest(TestCase):
    def test_only_with_complete_written_rules_in_the_task_folder(self):
        self.assertTrue(needs_brief(found()))
        self.assertTrue(needs_brief(found("/app/files/guide.txt", "text")))
        for other in (
            None,
            found(text="Short note."),
            found("/app/files/invoices/1.pdf"),
            found("/app/files/data.csv", "text"),
            found("/app/files/data.xlsx", "xlsx"),
            found(shortened=True),
        ):
            self.assertFalse(needs_brief(other))


class MeaningsTest(TestCase):
    def test_only_for_tasks_about_the_topic(self):
        self.assertIn("newest valid full backup", common_meanings("Khôi phục dữ liệu từ bản sao lưu."))
        text = common_meanings("Thư chỉ hỏi giá thì không tạo đơn. Không thực hiện thao tác nào khác.")
        self.assertIn("gets no order", text)
        self.assertIn("they get no reply either", text)
        self.assertEqual(common_meanings("Duyệt phiếu chi của phòng Kế toán."), "")


class WriteBriefTest(IsolatedAsyncioTestCase):
    async def test_answer_failure_and_cut_answer(self):
        client = AsyncMock()
        create = client.chat.completions.create
        create.return_value = answer(" target(row) ", "b1")
        text, record = await write_brief(client, "Do it", "x" * 70_000, 500)
        self.assertEqual((text, record["error"], record["model"]), ("target(row)", None, BRIEF_MODEL))
        sent = create.await_args.kwargs
        self.assertEqual((sent["timeout"], sent["reasoning_effort"]), (90, "medium"))
        self.assertLess(len(sent["messages"][1]["content"]), 60_100)
        cut = answer("half", "b2")
        cut.choices[0].finish_reason = "length"
        create.return_value = cut
        text, record = await write_brief(client, "Do it", "x", 20)
        self.assertEqual((text, record["error"]), ("", "Incomplete"))
        create.side_effect = TimeoutError()
        self.assertEqual(await write_brief(client, "Do it", "x", 20), ("", None))

    def test_reviewer_sees_the_rules(self):
        held = call("finish")
        self.assertIn("# WORKING RULES (can contain mistakes)\ntarget(row)",
                      build_case("T", {}, [], [], held, "target(row)"))
        self.assertNotIn("WORKING RULES", build_case("T", {}, [], [], held))


class AgentBriefTest(IsolatedAsyncioTestCase):
    async def run_agent(self, options, responses, documents):
        with tempfile.TemporaryDirectory() as tmp:
            agent = Potato(
                logs_dir=Path(tmp), model_name="openai/test-model",
                base_url="https://example.invalid/v1", model_api_key_name="TEST_KEY",
                extra_env={"TEST_KEY": "not-a-real-key"},
            )
            agent.options = Potato.parse_options(
                {"documents": True, "verify": False, "progress_checkpoints": False,
                 "post_write_verify": False, **options}
            )
            env = AsyncMock()
            env.exec.return_value = ExecResult(return_code=0, stdout=json.dumps([]))
            read = AsyncMock(return_value=("Files: rules.pdf", documents))
            with patch("potato.agent.AsyncOpenAI") as client, patch("potato.agent.read_inputs", read):
                create = client.return_value.__aenter__.return_value.chat.completions.create
                create.side_effect = responses
                context = AgentContext()
                await agent.run("Count the refunds.", env, context)
            trace = Trajectory.model_validate_json((Path(tmp) / "trajectory.json").read_text())
            return trace, create.await_args_list, context

    async def test_rules_reach_the_worker_and_the_reviewer(self):
        trace, calls, context = await self.run_agent(
            {"prefetch": True, "brief": True, "audit": True},
            [answer("target(row) = month", "brief-1"), reply(tool("{}", "finish")),
             answer(verdict(), "audit-1")],
            found(),
        )
        self.assertEqual(calls[0].kwargs["messages"][0]["content"], BRIEF_PROMPT)
        self.assertIn("Files: rules.pdf", calls[0].kwargs["messages"][1]["content"])
        first = calls[1].kwargs["messages"][1]["content"]
        self.assertTrue(first.startswith("Count the refunds.\n\nFiles: rules.pdf"))
        self.assertIn(f"{BRIEF_HEADER}\n\ntarget(row) = month", first)
        self.assertIn("WORKING RULES", calls[2].kwargs["messages"][1]["content"])
        step = next(s for s in trace.steps if (s.extra or {}).get("brief"))
        self.assertEqual((step.extra["response_id"], step.model_name), ("brief-1", BRIEF_MODEL))
        self.assertEqual(step.message, "target(row) = month")
        self.assertEqual(context.n_input_tokens,
                         sum(s.metrics.prompt_tokens for s in trace.steps if s.metrics))
        self.assertTrue(trace.agent.extra["brief"])

    async def test_no_call_without_rules_and_the_task_goes_on_after_a_failure(self):
        end = reply(tool("{}", "finish"))
        options = {"prefetch": True, "brief": True}
        trace, calls, _ = await self.run_agent(options, [end], None)
        self.assertEqual(len(calls), 1)
        trace, calls, _ = await self.run_agent(options, [RuntimeError(), end], found())
        self.assertEqual(len(calls), 2)
        self.assertNotIn(BRIEF_HEADER, calls[1].kwargs["messages"][1]["content"])
        self.assertEqual(trace.extra["stop_reason"], "finish")
        trace, calls, _ = await self.run_agent({"brief": True}, [end], found())
        self.assertNotIn("brief", trace.agent.extra)


class ParallelBriefTest(IsolatedAsyncioTestCase):
    """The first calls of a web task are made while the rules are still being written."""

    async def run_agent(self, *worker, rules="target(row) = month", wait_for=2):
        """wait_for: the number of the worker call that lets the rules arrive."""
        ready, self.requests, turns = asyncio.Event(), [], iter(worker)

        async def create(**request):
            messages = request["messages"]
            if messages[0]["content"] == BRIEF_PROMPT:
                await ready.wait()
                if isinstance(rules, Exception):
                    raise rules
                return answer(rules, "brief-1")
            self.requests.append(json.loads(json.dumps(messages)))
            if len(self.requests) >= wait_for:
                ready.set()
            else:  # The rules can only come by themselves.
                asyncio.get_running_loop().call_later(0.05, ready.set)
            await asyncio.sleep(0.01)
            return next(turns)

        with tempfile.TemporaryDirectory() as tmp:
            agent = Potato(
                logs_dir=Path(tmp), model_name="openai/test-model",
                base_url="https://example.invalid/v1", model_api_key_name="TEST_KEY",
                extra_env={"TEST_KEY": "not-a-real-key"},
            )
            agent.options = Potato.parse_options(
                {"documents": True, "verify": False, "progress_checkpoints": False, "post_write_verify": False,
                 "prefetch": True, "brief": True, "parallel_brief": True, "web_python": True}
            )
            env = AsyncMock()
            env.exec.side_effect = self.exec
            self.submitted = 0
            read = AsyncMock(return_value=("Site pages: /orders", found()))
            with patch("potato.agent.AsyncOpenAI") as client, patch("potato.agent.read_inputs", read):
                client.return_value.__aenter__.return_value.chat.completions.create.side_effect = create
                await agent.run("Read http://shop.local:8080 using /app/.session", env, AgentContext())
            return Trajectory.model_validate_json((Path(tmp) / "trajectory.json").read_text())

    async def exec(self, command, timeout_sec):
        if "--submit" in command:
            self.submitted += 1
            return ExecResult(return_code=0, stdout='{"http_status": 200}')
        if "--posts" in command:
            return ExecResult(return_code=0, stdout='{"offset": 0, "posts": []}')
        await asyncio.sleep(0.02)
        return ExecResult(return_code=0, stdout=json.dumps([0, "rows", "", []]))

    def python(self, number):
        return reply(tool('{"code": "print(1)"}', "run_python", f"p{number}"))

    def submit(self, number):
        args = {"url": "http://shop.local:8080/a", "fields": {"id": 7}}
        return reply(tool(json.dumps(args), "web_submit", f"s{number}"))

    async def test_rules_join_the_first_message_when_they_are_ready(self):
        trace = await self.run_agent(
            self.python(1), self.python(2), self.python(3), reply(tool("{}", "finish", "end")),
        )
        first = [request[1]["content"] for request in self.requests]
        ready = next(number for number, text in enumerate(first) if BRIEF_LATE in text)
        self.assertIn(ready, (1, 2))  # On a busy computer the second call can start late.
        self.assertTrue(all(text.endswith(BRIEF_PENDING) for text in first[:ready]))
        self.assertTrue(first[ready].endswith(f"{BRIEF_LATE}\n\ntarget(row) = month"))
        self.assertNotIn(BRIEF_PENDING, first[ready])
        self.assertEqual(first[ready:], [first[ready]] * (4 - ready))
        news = [request[-1]["content"].count(BRIEF_ARRIVED) for request in self.requests]
        self.assertEqual(news, [int(number == ready) for number in range(4)])
        self.assertEqual(sum(bool((s.extra or {}).get("brief")) for s in trace.steps), 1)
        self.assertTrue(trace.agent.extra["parallel_brief"])

    async def test_a_change_waits_for_the_rules_and_is_held_once(self):
        trace = await self.run_agent(self.submit(1), self.submit(2), reply(tool("{}", "finish", "end")), wait_for=9)
        self.assertTrue(self.requests[1][-1]["content"].startswith(BRIEF_FIRST))
        self.assertIn(BRIEF_LATE, self.requests[1][1]["content"])
        self.assertEqual(self.submitted, 1)
        held = [s for s in trace.steps if (s.extra or {}).get("held_for_brief")]
        self.assertEqual(len(held), 1)

    async def test_without_rules_nothing_is_held(self):
        await self.run_agent(self.submit(1), reply(tool("{}", "finish", "end")), rules=RuntimeError(), wait_for=9)
        self.assertEqual(self.submitted, 1)
        self.assertNotIn(BRIEF_PENDING, self.requests[1][1]["content"])
        self.assertNotIn(BRIEF_LATE, self.requests[1][1]["content"])
