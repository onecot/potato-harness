"""The handed-in version: what round 2 starts, without any option and with V Flash listed first."""

import json
from importlib import import_module
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

import httpx
import test_agent
from harbor.agents.base import BaseAgent
from harbor.environments.base import ExecResult
from openai import APITimeoutError, NotFoundError
from potato.agent import MAX_LOST_TURNS, MAX_UNUSABLE, PotatoOptions
from potato.final import FinalOptions, FinalPotato
from test_model_calls import Pieces, call, piece

REQUEST = httpx.Request("POST", "https://example.invalid")
ROUND2 = Path(__file__).parents[1] / "round2"
MODELS = [f"vnptai-hackathon-2026/{name}" for name in ("v-flash", "v-swift", "v-pro")]


def use(name: str, **arguments) -> Pieces:
    return Pieces([
        (0, piece(tool_calls=[call(0, json.dumps(arguments), id="c1", name=name)])), (0, piece(finish="tool_calls")),
    ])


def no_call() -> Pieces:
    return Pieces([(0, piece(content="Done.")), (0, piece(finish="stop"))])


class HandInTest(TestCase):
    """What the organiser reads from round2/, see section 2 to 5 of the guide."""

    def test_the_named_class_is_an_agent_of_harbor(self):
        named = json.loads((ROUND2 / "submission.json").read_text(encoding="utf-8"))
        module, name = named["agent_import_path"].split(":")
        self.assertIs(getattr(import_module(module), name), FinalPotato)
        self.assertTrue(issubclass(FinalPotato, BaseAgent))

    def test_the_image_gets_the_package_and_fixed_libraries_only(self):
        copied = [line for line in (ROUND2 / "Dockerfile").read_text(encoding="utf-8").splitlines() if line.startswith("COPY")]
        self.assertEqual(copied, ["COPY requirements.txt constraints.txt /tmp/", "COPY potato /harness/potato"])
        wanted = set((ROUND2 / "requirements.txt").read_text(encoding="utf-8").split())
        self.assertIn("harbor==0.27.0", wanted)
        self.assertLessEqual(wanted, set((ROUND2 / "constraints.txt").read_text(encoding="utf-8").split()))


class FinalBase(IsolatedAsyncioTestCase):
    read_trace = test_agent.PotatoTest.read_trace

    def final_agent(self, base_url: str = "https://example.invalid/v1") -> FinalPotato:
        return FinalPotato(
            logs_dir=self.agent.logs_dir, model_name=f"openai/{MODELS[0]}",
            base_url=base_url, model_api_key_name="TEST_KEY",
            extra_env={"TEST_KEY": "not-a-real-key"},
        )

    async def asyncSetUp(self):
        await test_agent.PotatoTest.asyncSetUp(self)
        self.agent = self.final_agent()
        self.enterContext(patch.dict("os.environ", VNPTAI_MODELS=",".join(MODELS)))
        self.enterContext(patch("potato.agent.asyncio.sleep", new_callable=AsyncMock))
        self.env.exec.return_value = ExecResult(return_code=0, stdout="ok")


class FinalTest(FinalBase):
    async def work(self, *answers) -> dict:
        """Run with these answers for the worker. Requests of its helpers fail."""
        self.sent = []
        left = list(answers)

        async def create(**request):
            self.sent.append(request)
            answer = left.pop(0) if "tools" in request else APITimeoutError(REQUEST)
            if isinstance(answer, Exception):
                raise answer
            return answer

        self.create.side_effect = create
        await self.agent.run("Inspect the workspace", self.env, self.context)
        self.assertEqual(left, [])
        return self.read_trace()

    async def test_every_tested_setting_is_on_without_options(self):
        trace = await self.work(use("run_shell", command="ls"), use("finish"))
        self.assertEqual(trace.extra, {"stop_reason": "finish"})
        first, review = self.sent[0], self.sent[-1]
        self.assertEqual((first["model"], first["reasoning_effort"]), (MODELS[2], "medium"))
        self.assertEqual((trace.agent.model_name, review["model"]), (MODELS[2], MODELS[0]))
        changed = {
            name for name, field in FinalOptions.model_fields.items()
            if field.default != PotatoOptions.model_fields[name].default
        }
        self.assertEqual(changed, {
            "model_id", "desktop_model", "thinking", "max_turns", "extended", "python_state", "web_python",
            "site_data", "typed_hint", "code_check", "audit", "second_solution", "documents", "double_read",
            "prefetch", "brief", "parallel_brief", "stream", "keep_work", "stand_in",
        })
        for name in ("thinking", "extended", "python_state", "documents", "double_read", "prefetch", "brief", "audit"):
            self.assertTrue(trace.agent.extra[name], name)
        self.assertEqual(trace.agent.extra["max_turns"], 60)

    async def test_a_tool_that_breaks_is_reported_to_the_model(self):
        broken = patch("potato.tools.execution_feedback", side_effect=KeyError("Lê Văn A"))
        with broken:
            trace = await self.work(use("run_shell", command="ls"), use("finish"))
        self.assertEqual(trace.extra["stop_reason"], "finish")
        told = self.sent[1]["messages"][-1]["content"]
        self.assertIn("The tool broke (KeyError)", told)
        self.assertNotIn("Lê Văn A", told)
        self.assertRegex(trace.steps[-2].extra["tool_error"], r"^KeyError at tools\.py:\d+$")

    async def test_errors_of_another_environment_do_not_end_the_run(self):
        self.env.exec.side_effect = ConnectionError("rpc lost")
        trace = await self.work(use("run_shell", command="ls"), use("finish"))
        self.assertEqual(trace.extra["stop_reason"], "finish")
        self.assertIn('"return_code": 124', self.sent[1]["messages"][-1]["content"])

    async def test_an_error_after_the_first_call_keeps_the_work(self):
        gone = NotFoundError("gone", response=httpx.Response(404, request=REQUEST), body=None)
        trace = await self.work(use("run_shell", command="ls"), gone, gone)
        self.assertEqual((trace.extra["stop_reason"], trace.extra["error_type"]), ("error", "NotFoundError"))
        with self.assertRaises(NotFoundError):  # Nothing was done, so the caller may start again.
            await self.work(gone, gone)

    async def test_a_turn_without_a_tool_call_is_not_the_end(self):
        lost = [no_call() for _ in range(MAX_UNUSABLE + 1)]
        trace = await self.work(*lost, use("finish"))
        self.assertEqual(trace.extra["stop_reason"], "finish")
        self.assertEqual([step.extra.get("lost_turn") for step in trace.steps[-2:]], [True, None])
        endless = [no_call() for _ in range((MAX_UNUSABLE + 1) * (MAX_LOST_TURNS + 1))]
        trace = await self.work(use("run_shell", command="ls"), *endless)
        self.assertEqual((trace.extra["stop_reason"], trace.extra["error_type"]), ("error", "ValueError"))
