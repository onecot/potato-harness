"""Run from kit/ with python -m unittest discover -s ../tests."""

import json
import tempfile
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

import httpx
from harbor.environments.base import ExecResult
from harbor.models.agent.context import AgentContext
from harbor.models.trajectories import Trajectory
from openai import APIConnectionError
from openai.types.chat import ChatCompletion
from potato.agent import Potato


def reply(*calls, response_id="response-1"):
    return ChatCompletion.model_validate(
        {
            "id": response_id,
            "object": "chat.completion",
            "model": "test-model",
            "created": 1,
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "tool_calls",
                    "message": {"role": "assistant", "content": None, "tool_calls": list(calls)},
                }
            ],
            "usage": {"prompt_tokens": 42, "completion_tokens": 8, "total_tokens": 50},
        }
    )


def tool(arguments, name="run_shell", call_id="call-1"):
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": arguments},
    }


class PotatoTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.agent = Potato(
            logs_dir=Path(tmp.name),
            model_name="openai/test-model",
            base_url="https://example.invalid/v1",
            model_api_key_name="TEST_KEY",
            extra_env={"TEST_KEY": "not-a-real-key"},
        )
        self.env = AsyncMock()
        self.context = AgentContext()
        self.client = self.enterContext(patch("potato.agent.AsyncOpenAI"))
        self.create = self.client.return_value.__aenter__.return_value.chat.completions.create
        await self.agent.setup(self.env)

    def read_trace(self):
        data = (self.agent.logs_dir / "trajectory.json").read_text()
        self.assertNotIn("not-a-real-key", data)
        return Trajectory.model_validate_json(data)

    async def test_error_then_repair_then_finish(self):
        first = reply(tool('{"command":"python missing.py"}'))
        first.choices[0].message.content = "Checking the script"
        second = reply(tool('{"command":"pwd && ls"}', call_id="call-2"), response_id="r2")
        done = reply(tool("{}", "finish", "call-3"), response_id="r3")
        self.create.side_effect = [first, second, done]
        self.env.exec.side_effect = [
            ExecResult(return_code=2, stderr="File not found"),
            ExecResult(return_code=0, stdout="/app\nfiles\n"),
        ]
        await self.agent.run("Inspect the workspace", self.env, self.context)

        self.assertEqual(self.create.await_count, 3)
        self.assertEqual(self.client.call_args.kwargs["max_retries"], 0)
        self.assertEqual(
            [c.args[0] for c in self.env.exec.await_args_list], ["python missing.py", "pwd && ls"]
        )
        request = self.create.await_args.kwargs
        self.assertEqual(request["tool_choice"], "required")
        self.assertFalse(request["parallel_tool_calls"])
        history = request["messages"]
        self.assertEqual(
            [m["role"] for m in history],
            ["system", "user", "assistant", "tool", "assistant", "tool"],
        )
        self.assertEqual(history[2], first.choices[0].message.model_dump(exclude_none=True))
        self.assertEqual(
            json.loads(history[3]["content"]),
            {"return_code": 2, "stderr": "File not found", "stdout": ""},
        )
        self.assertEqual(json.loads(history[5]["content"])["stdout"], "/app\nfiles\n")
        trace = self.read_trace()
        self.assertEqual(trace.extra["stop_reason"], "finish")
        self.assertEqual(
            [s.extra["response_id"] for s in trace.steps[2:]], ["response-1", "r2", "r3"]
        )
        for step, message in zip(trace.steps[2:4], [history[3], history[5]], strict=True):
            obs = step.observation.results[0]
            self.assertEqual(obs.source_call_id, message["tool_call_id"])
            self.assertEqual(obs.content, message["content"])
        self.assertEqual(trace.steps[-1].tool_calls[0].function_name, "finish")
        self.assertEqual(self.context.n_input_tokens, 126)
        self.assertEqual(self.context.n_output_tokens, 24)

    async def test_finish_accepts_an_optional_summary_without_running_shell(self):
        self.create.return_value = reply(tool('{"reason":"Saved and checked"}', "finish"))
        await self.agent.run("Complete the task", self.env, self.context)
        self.env.exec.assert_not_awaited()
        trace = self.read_trace()
        self.assertEqual(trace.extra["stop_reason"], "finish")
        self.assertEqual(trace.steps[-1].tool_calls[0].arguments, {"reason": "Saved and checked"})

    async def test_cookie_is_masked_in_history_and_on_disk(self):
        self.create.side_effect = [
            reply(tool('{"command":"inspect"}')),
            reply(tool("{}", "finish", "call-2")),
        ]
        self.env.exec.return_value = ExecResult(
            return_code=0,
            stdout="session=private-cookie\n",
            stderr="Session=private-cookie; Path=/",
        )
        await self.agent.run("Inspect the workspace", self.env, self.context)
        history = self.create.await_args.kwargs["messages"]
        self.assertIn("session=[redacted]", history[-1]["content"])
        self.assertNotIn("private-cookie", str(history))
        self.assertNotIn("private-cookie", self.read_trace().model_dump_json())

    @patch("potato.agent.MAX_TURNS", 1)
    async def test_turn_limit_and_output_clipping(self):
        self.create.return_value = reply(tool('{"command":"cat big.txt"}'))
        self.env.exec.return_value = ExecResult(return_code=0, stdout="x" * 9000 + "end")
        await self.agent.run("Inspect the workspace", self.env, self.context)
        self.create.assert_awaited_once()
        trace = self.read_trace()
        self.assertEqual(trace.extra["stop_reason"], "turn_limit")
        output = json.loads(trace.steps[-1].observation.results[0].content)["stdout"]
        self.assertIn("[truncated]", output)
        self.assertTrue(output.endswith("end"))

    @patch("potato.agent.monotonic", side_effect=[0, 560, 571])
    async def test_budget_expires_before_shell(self, clock):
        self.create.return_value = reply(tool('{"command":"pwd"}'))
        with self.assertRaises(TimeoutError):
            await self.agent.run("Inspect the workspace", self.env, self.context)
        self.assertEqual(self.create.await_args.kwargs["timeout"], 10)
        self.env.exec.assert_not_awaited()
        self.assertEqual(self.read_trace().extra["error_type"], "TimeoutError")

    async def test_gateway_error_preserves_type(self):
        self.create.side_effect = APIConnectionError(
            request=httpx.Request("POST", "https://example.invalid")
        )
        with self.assertRaises(APIConnectionError):
            await self.agent.run("Inspect the workspace", self.env, self.context)
        self.env.exec.assert_not_awaited()
        self.assertEqual(self.read_trace().extra["error_type"], "APIConnectionError")

    async def test_invalid_calls_are_logged_but_never_executed(self):
        good = tool('{"command":"pwd"}')
        for response in (
            reply(),
            reply(good, good),
            reply(tool("bad JSON")),
            reply(tool('{"command":"pwd"}', name="unknown")),
            reply(tool('{"command":"pwd","other":true}')),
            reply(tool('{"command":42}')),
            reply(tool('{"command":" "}')),
            reply(tool('{"command":"pwd"}', name="finish")),
            reply(tool('{"reason":true}', name="finish")),
            reply(tool("{}", call_id="")),
        ):
            with self.subTest(response=response):
                self.create.return_value = response
                with self.assertRaises(ValueError):
                    await self.agent.run("Inspect the workspace", self.env, self.context)
                self.env.exec.assert_not_awaited()
                self.assertEqual(self.read_trace().steps[-1].extra["response_id"], "response-1")
