"""V1.1 smoke test for the Harbor agent lifecycle, without model calls."""

from harbor.agents.base import AgentCapabilities, BaseAgent
from harbor.agents.terminus_2.terminus_2 import Terminus2
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from harbor.models.trajectories import (
    Agent,
    Observation,
    ObservationResult,
    Step,
    ToolCall,
    Trajectory,
)


class Potato(BaseAgent):
    MODEL_CONNECTION = Terminus2.MODEL_CONNECTION
    capabilities = AgentCapabilities(base_url=True)

    @staticmethod
    def name() -> str:
        return "Potato"

    def version(self) -> str:
        return "1.1"

    async def setup(self, environment: BaseEnvironment) -> None:
        self.logs_dir.mkdir(parents=True, exist_ok=True)

    async def run(
        self, instruction: str, environment: BaseEnvironment, context: AgentContext
    ) -> None:
        context.n_input_tokens = 0
        context.n_output_tokens = 0
        trajectory = Trajectory(
            session_id=self.session_id,
            agent=Agent(name=self.name(), version=self.version()),
            steps=[Step(step_id=1, source="user", message=instruction)],
        )
        self._save(trajectory)

        # The first action is fixed until we add the model loop.
        command = "pwd && ls -1 /app/files"
        result = await environment.exec(command, timeout_sec=10)
        call = ToolCall(
            tool_call_id="shell-1", function_name="run_shell", arguments={"command": command}
        )
        observation = ObservationResult(
            source_call_id=call.tool_call_id,
            content=result.stdout or "",
            extra={"return_code": result.return_code, "stderr": result.stderr or ""},
        )
        trajectory.steps.append(
            Step(
                step_id=2,
                source="agent",
                llm_call_count=0,
                message="Inspect the working directory and available input files.",
                tool_calls=[call],
                observation=Observation(results=[observation]),
            )
        )
        self._save(trajectory)
        if result.return_code != 0:
            raise RuntimeError(f"Container check failed with exit code {result.return_code}")

    def _save(self, trajectory: Trajectory) -> None:
        path = self.logs_dir / "trajectory.json"
        path.write_text(trajectory.model_dump_json(indent=2, exclude_none=True), encoding="utf-8")
