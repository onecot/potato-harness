"""Run from kit/ with python -m unittest discover -s ../tests."""

import json
import tempfile
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from harbor.environments.base import ExecResult
from harbor.models.agent.context import AgentContext
from harbor.models.trajectories import Trajectory
from openai.types.chat import ChatCompletion

from potato.agent import Potato


def reply(*calls):
    return ChatCompletion.model_validate({
        "id": "response-1",
        "object": "chat.completion",
        "model": "test-model",
        "created": 1,
        "choices": [{
            "index": 0,
            "finish_reason": "tool_calls",
            "message": {"role": "assistant", "content": None, "tool_calls": list(calls)},
        }],
        "usage": {"prompt_tokens": 42, "completion_tokens": 8, "total_tokens": 50},
    })


def tool(arguments, name="run_shell"):
    return {
        "id": "call-1",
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

    async def test_one_call_and_one_observation(self):
        self.create.return_value = reply(tool(json.dumps({"command": "pwd"})))
        self.env.exec.return_value = ExecResult(return_code=0, stdout="/app\n")
        await self.agent.run("Inspect the workspace", self.env, self.context)
        self.create.assert_awaited_once()
        self.assertEqual(self.client.call_args.kwargs["max_retries"], 0)
        self.env.exec.assert_awaited_once_with("pwd", timeout_sec=10)
        step = self.read_trace().steps[-1]
        self.assertEqual(step.extra["response_id"], "response-1")
        self.assertEqual(step.observation.results[0].source_call_id, "call-1")
        self.assertEqual(step.observation.results[0].content, "/app\n")
        self.assertEqual(self.context.n_input_tokens, 42)
        self.assertEqual(self.context.n_output_tokens, 8)

    async def test_invalid_calls_are_logged_but_never_executed(self):
        good = tool('{"command":"pwd"}')
        for response in (
            reply(),
            reply(good, good),
            reply(tool("bad JSON")),
            reply(tool('{"command":"pwd"}', name="unknown")),
            reply(tool('{"command":"pwd","other":true}')),
            reply(tool('{"command":"pwd && echo extra"}')),
        ):
            with self.subTest(response=response):
                self.create.return_value = response
                with self.assertRaises(ValueError):
                    await self.agent.run("Inspect the workspace", self.env, self.context)
                self.env.exec.assert_not_awaited()
                self.assertEqual(self.read_trace().steps[-1].extra["response_id"], "response-1")
