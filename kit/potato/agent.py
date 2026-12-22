"""V1.2: ask the configured model for one read-only shell action."""

import json

from harbor.agents.base import AgentCapabilities, BaseAgent
from harbor.agents.terminus_2.terminus_2 import Terminus2
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from harbor.models.trajectories import (
    Agent,
    Metrics,
    Observation,
    ObservationResult,
    Step,
    ToolCall,
    Trajectory,
)
from openai import APIError, AsyncOpenAI
from openai.types.chat import ChatCompletion

SYSTEM_PROMPT = (
    "Choose the most useful first command to locate the input files for this task. "
    "Call run_shell exactly once using one of its allowed commands. "
    "Do not solve the task yet."
)
COMMANDS = ["pwd", "ls -1 /app", "ls -1 /app/files"]
RUN_SHELL = {
    "type": "function",
    "function": {
        "name": "run_shell",
        "description": "Inspect the current directory or list files in the task container.",
        "parameters": {
            "type": "object",
            "properties": {"command": {"type": "string", "enum": COMMANDS}},
            "required": ["command"],
            "additionalProperties": False,
        },
    },
}


def parse_call(response: ChatCompletion) -> ToolCall:
    """Check the server's actual response before passing anything to the shell."""
    choice = response.choices[0]
    calls = choice.message.tool_calls or []
    if choice.finish_reason == "length" or len(calls) != 1:
        raise ValueError("Expected one complete tool call")
    call = calls[0]
    if call.type != "function" or call.function.name != "run_shell" or not call.id:
        raise ValueError("Expected a run_shell call with an ID")
    args = json.loads(call.function.arguments)
    if (
        not isinstance(args, dict)
        or set(args) != {"command"}
        or args["command"] not in COMMANDS
    ):
        raise ValueError("Expected a single allowed inspection command")
    return ToolCall(tool_call_id=call.id, function_name=call.function.name, arguments=args)


class Potato(BaseAgent):
    MODEL_CONNECTION = Terminus2.MODEL_CONNECTION
    capabilities = AgentCapabilities(base_url=True, atif=True)

    @staticmethod
    def name() -> str:
        return "Potato"

    def version(self) -> str:
        return "1.2"

    async def setup(self, environment: BaseEnvironment) -> None:
        self.logs_dir.mkdir(parents=True, exist_ok=True)

    async def run(
        self, instruction: str, environment: BaseEnvironment, context: AgentContext
    ) -> None:
        conn = self.model_connection
        if not (conn.resolved_base_url and conn.api_key and conn.model_id):
            raise ValueError("Missing Track 2 model connection")

        trajectory = Trajectory(
            session_id=self.session_id,
            agent=Agent(
                name=self.name(),
                version=self.version(),
                model_name=conn.model_id,
                tool_definitions=[RUN_SHELL],
            ),
            steps=[
                Step(step_id=1, source="system", message=SYSTEM_PROMPT),
                Step(step_id=2, source="user", message=instruction),
            ],
        )
        self._save(trajectory)

        try:
            async with AsyncOpenAI(
                base_url=conn.resolved_base_url,
                api_key=conn.api_key,
                timeout=60,
                max_retries=0,
            ) as client:
                response = await client.chat.completions.create(
                    model=conn.model_id,
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": instruction},
                    ],
                    tools=[RUN_SHELL],
                    tool_choice="required",
                    parallel_tool_calls=False,
                    max_tokens=512,
                    stream=False,
                )
        except APIError as exc:
            # A failed request ends this single-call experiment.
            raise RuntimeError(f"Gateway call failed: {type(exc).__name__}") from None

        if not response.choices or not response.id:
            raise ValueError("Missing model response or response ID")
        message = response.choices[0].message
        step = Step(
            step_id=3,
            source="agent",
            llm_call_count=1,
            message=message.content or "",
            extra={
                "response_id": response.id,
                "finish_reason": response.choices[0].finish_reason,
                "raw_tool_calls": [c.model_dump() for c in message.tool_calls or []],
            },
        )
        if response.usage:
            context.n_input_tokens = response.usage.prompt_tokens
            context.n_output_tokens = response.usage.completion_tokens
            step.metrics = Metrics(
                prompt_tokens=context.n_input_tokens,
                completion_tokens=context.n_output_tokens,
            )
        trajectory.steps.append(step)
        self._save(trajectory)

        call = parse_call(response)
        step.tool_calls = [call]
        result = await environment.exec(call.arguments["command"], timeout_sec=10)
        observation = ObservationResult(
            source_call_id=call.tool_call_id,
            content=result.stdout or "",
            extra={"return_code": result.return_code, "stderr": result.stderr or ""},
        )
        step.observation = Observation(results=[observation])
        self._save(trajectory)
        if result.return_code != 0:
            raise RuntimeError(f"Container check failed with exit code {result.return_code}")

    def _save(self, trajectory: Trajectory) -> None:
        path = self.logs_dir / "trajectory.json"
        data = trajectory.model_dump_json(indent=2, exclude_none=True)
        path.write_text(data, encoding="utf-8")
