"""Round 2 on this machine: the harness runs inside the image, on tasks of round 1.

Copy simulate.py and simulate_inside.py next to track2/ in a kit folder, then

    ROUND2_IMAGE=potato-round2:v1 track2 run -p tasks/examples --agent-import-path simulate:ImageAgent

Harbor starts and grades the task as always. This class starts the image with the limits of the guide
(section 6): no network, read-only files, uid 65534, 2 CPUs, 4 GB. The harness reaches the task and the
models only through this class, which holds the key and refuses what the gateway of round 2 refuses.
The counts of a run are in agent/round2.json.
"""

import asyncio
import base64
import collections
import json
import os
import re
import tempfile
import time
import uuid
from pathlib import Path

import httpx
from harbor.agents.base import AgentCapabilities, BaseAgent
from harbor.agents.terminus_2.terminus_2 import Terminus2

IMAGE = os.environ.get("ROUND2_IMAGE", "potato-round2:v1")
AGENT = json.loads(os.environ.get("ROUND2_SUBMISSION") or '{"agent_import_path": "potato.final:FinalPotato"}')
MODELS = [f"vnptai-hackathon-2026/{name}" for name in ("v-flash", "v-swift", "v-pro")]
INSIDE = Path(__file__).with_name("simulate_inside.py")
LIMITS = """--rm -i --network none --read-only --user 65534:65534 --tmpfs /tmp:size=1g --tmpfs /work:size=1g
-e HOME=/work --cap-drop ALL --security-opt no-new-privileges --memory 4g --cpus 2
-e LITELLM_LOCAL_MODEL_COST_MAP=True -e VNPTAI_API_KEY=simulated --entrypoint python""".split()
PATHS = {("POST", "/v1/chat/completions"), ("GET", "/v1/models")}
MAX_OPEN, MAX_REQUESTS, MAX_TOKENS = 5, 30, 300_000  # At once, and per minute.


class Model:
    """The model connection of one task, with its limits."""

    def __init__(self, base_url: str, key: str, send):
        self.base_url, self.key, self.send = base_url.rstrip("/"), key, send
        self.http = httpx.AsyncClient(timeout=600)
        self.requests, self.tokens = collections.Counter(), collections.Counter()  # By minute.
        self.open = self.most = 0
        self.statuses = collections.Counter()

    def facts(self) -> dict:
        return {
            "requests": sum(self.requests.values()), "tokens": sum(self.tokens.values()),
            "most_open": self.most, "most_requests_per_minute": max(self.requests.values(), default=0),
            "most_tokens_per_minute": max(self.tokens.values(), default=0), "statuses": dict(self.statuses),
        }

    def refusal(self, method: str, path: str, minute: int) -> tuple[int, str] | None:
        if (method, path) not in PATHS:
            return 403, "path"
        if self.open >= MAX_OPEN:
            return 429, "open requests"
        if self.requests[minute] >= MAX_REQUESTS:
            return 429, "requests per minute"
        if self.tokens[minute] >= MAX_TOKENS:
            return 429, "tokens per minute"
        return None

    async def answer(self, number: int, method: str, path: str, body: bytes) -> None:
        minute = int(time.time() // 60)
        if refused := self.refusal(method, path, minute):
            status, reason = refused
            self.statuses[f"{status} {reason}"] += 1
            error = json.dumps({"error": {"message": f"Refused by the simulator: {reason}", "code": str(status)}})
            self.send(id=number, status=status, type="application/json")
            self.send(id=number, data=base64.b64encode(error.encode()).decode())
            self.send(id=number, end=True)
            return
        self.requests[minute] += 1
        self.open += 1
        self.most = max(self.most, self.open)
        try:
            async with self.http.stream(
                method, self.base_url + path.removeprefix("/v1"), content=body,
                headers={"authorization": f"Bearer {self.key}", "content-type": "application/json"},
            ) as response:
                self.statuses[str(response.status_code)] += 1
                self.send(id=number, status=response.status_code, type=response.headers.get("content-type", ""))
                last = b""
                async for part in response.aiter_bytes():
                    self.send(id=number, data=base64.b64encode(part).decode())
                    last = (last + part)[-5000:]
                if used := re.findall(rb'"total_tokens":\s*(\d+)', last):
                    self.tokens[int(time.time() // 60)] += int(used[-1])
        except httpx.HTTPError as exc:
            self.statuses[type(exc).__name__] += 1
        finally:
            self.open -= 1
            self.send(id=number, end=True)


class ImageAgent(BaseAgent):
    MODEL_CONNECTION = Terminus2.MODEL_CONNECTION
    capabilities = AgentCapabilities(base_url=True, atif=True)

    @staticmethod
    def name() -> str:
        return "Round2Image"

    def version(self) -> str:
        return IMAGE

    async def setup(self, environment) -> None:
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.chmod(0o777)  # The harness writes here as uid 65534.

    async def run(self, instruction: str, environment, context) -> None:
        name = f"round2-{uuid.uuid4().hex[:12]}"
        started = time.monotonic()
        with open(self.logs_dir / "round2.log", "wb") as log:
            process = await asyncio.create_subprocess_exec(
                "docker", "run", "--name", name, *LIMITS, "-e", f"VNPTAI_MODELS={','.join(MODELS)}",
                "-v", f"{INSIDE}:/simulate_inside.py:ro", "-v", f"{self.logs_dir.resolve()}:/logs",
                IMAGE, "/simulate_inside.py",
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=log, limit=1 << 28,
            )

        def send(**message) -> None:
            if not process.stdin.is_closing():
                process.stdin.write(json.dumps(message).encode() + b"\n")

        connection = self.model_connection
        model = Model(connection.execution_base_url, connection.api_key, send)
        send(instruction=instruction, agent=AGENT["agent_import_path"], model=MODELS[0])
        work: dict[int, asyncio.Task] = {}
        end = {"failed": "The container ended without a result"}
        try:
            while line := await process.stdout.readline():
                message = json.loads(line)
                number = message.get("id")
                if message.get("cancel"):
                    if number in work:
                        work.pop(number).cancel()
                elif "http" in message:
                    body = base64.b64decode(message["body"])
                    work[number] = asyncio.create_task(model.answer(number, *message["http"], body))
                elif "call" in message:
                    work[number] = asyncio.create_task(self.act(send, environment, **message))
                else:
                    end = message
                    break
        finally:
            for task in work.values():
                task.cancel()
            await asyncio.gather(*work.values(), return_exceptions=True)
            await model.http.aclose()
            killing = await asyncio.create_subprocess_exec(
                "docker", "rm", "-f", name, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL
            )
            await killing.wait()
            facts = {
                **model.facts(), "seconds": round(time.monotonic() - started, 1),
                **{name: end.get(name) for name in ("load_sec", "memory_mb", "cpu_sec", "failed")},
            }
            (self.logs_dir / "round2.json").write_text(json.dumps(facts, indent=2), encoding="utf-8")
        if end.get("failed"):
            raise RuntimeError(f"The harness ended with an error: {end['failed']}")
        for field, value in type(context).model_validate(end["context"]):
            setattr(context, field, value)

    @staticmethod
    async def act(send, environment, id: int, call: str, args: dict) -> None:
        try:
            if call == "exec":
                result = (await environment.exec(**args)).model_dump()
            elif call == "upload_file":
                with tempfile.NamedTemporaryFile(prefix="round2-") as file:
                    file.write(base64.b64decode(args["data"]))
                    file.flush()
                    os.chmod(file.name, 0o644)
                    result = await environment.upload_file(file.name, args["target_path"])
            else:
                raise RuntimeError(f"{call} is not simulated")
            send(id=id, result=result)
        except Exception as exc:  # noqa: BLE001 - the harness must see it
            send(id=id, error=[type(exc).__name__, str(exc)[:500]])
