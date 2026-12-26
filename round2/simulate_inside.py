"""The part of the simulator inside the image. Starts the harness; all its traffic goes through stdin and stdout."""

import asyncio
import base64
import importlib
import json
import os
import sys
import time
from functools import partial
from pathlib import Path


class Link:
    """JSON lines to the host. Every request has a number; its answers come back with that number."""

    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.waiting: dict[int, asyncio.Queue] = {}
        self.count = 0

    def send(self, **message) -> None:
        self.writer.write(json.dumps(message).encode() + b"\n")

    def ask(self, **message) -> tuple[int, asyncio.Queue]:
        self.count += 1
        self.waiting[self.count] = asyncio.Queue()
        self.send(id=self.count, **message)
        return self.count, self.waiting[self.count]

    async def read(self) -> None:
        while line := await self.reader.readline():
            message = json.loads(line)
            if message["id"] in self.waiting:
                self.waiting[message["id"]].put_nowait(message)

    async def call(self, name: str, **args):
        number, answers = self.ask(call=name, args=args)
        try:
            answer = await answers.get()
        except asyncio.CancelledError:
            self.send(id=number, cancel=True)
            raise
        finally:
            del self.waiting[number]
        if "error" in answer:
            kind, text = answer["error"]
            raise (TimeoutError if kind == "TimeoutError" else RuntimeError)(text)
        return answer["result"]


class Environment:
    """The methods of the task environment that round 2 offers and this harness uses."""

    def __init__(self, link: Link, result):
        self.link, self.result = link, result

    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None):
        answer = await self.link.call(
            "exec", command=command, cwd=cwd, env=env, timeout_sec=timeout_sec, user=user
        )
        return self.result(**answer)

    async def upload_file(self, source_path, target_path):
        data = base64.b64encode(Path(source_path).read_bytes()).decode()
        await self.link.call("upload_file", data=data, target_path=str(target_path))


async def serve(link: Link, reader, writer) -> None:
    """One request of the client library, passed on to the host."""
    number = None
    try:
        first, *lines = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1").strip().split("\r\n")
        method, path, _ = first.split(" ")
        headers = {name.strip().lower(): value.strip() for name, _, value in (line.partition(":") for line in lines)}
        body = await reader.readexactly(int(headers.get("content-length", 0)))
        number, answers = link.ask(http=[method, path], body=base64.b64encode(body).decode())
        gone = asyncio.create_task(reader.read(1))  # Ends when the client drops the request.
        gone.add_done_callback(lambda task: task.cancelled() or task.exception())  # A reset is an end too.
        begun = False
        while True:
            answer = asyncio.create_task(answers.get())
            await asyncio.wait((answer, gone), return_when=asyncio.FIRST_COMPLETED)
            if not answer.done():
                answer.cancel()
                link.send(id=number, cancel=True)
                return
            message = answer.result()
            if "status" in message:
                begun = True
                writer.write(
                    f"HTTP/1.1 {message['status']} Answer\r\ncontent-type: {message['type']}\r\n"
                    "transfer-encoding: chunked\r\nconnection: close\r\n\r\n".encode()
                )
            elif "data" in message:
                data = base64.b64decode(message["data"])
                writer.write(b"%x\r\n%s\r\n" % (len(data), data))
            else:
                if begun:
                    writer.write(b"0\r\n\r\n")
                break
            await writer.drain()
        gone.cancel()
    except (ConnectionError, asyncio.IncompleteReadError):
        if number is not None:
            link.send(id=number, cancel=True)
    finally:
        link.waiting.pop(number, None)
        writer.close()


def used() -> dict:
    """Memory at its highest and CPU seconds of the container, with everything written to /tmp and /work."""
    facts = {}
    try:
        facts["memory_mb"] = int(Path("/sys/fs/cgroup/memory.peak").read_text()) >> 20
        facts["cpu_sec"] = int(Path("/sys/fs/cgroup/cpu.stat").read_text().split()[1]) // 1_000_000
    except (OSError, ValueError):
        pass
    return facts


async def main() -> None:
    loop = asyncio.get_running_loop()
    out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)  # What the harness prints must not mix with the messages.
    reader = asyncio.StreamReader(limit=1 << 28)
    await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), sys.stdin)
    transport, protocol = await loop.connect_write_pipe(asyncio.streams.FlowControlMixin, out)
    writer = asyncio.StreamWriter(transport, protocol, None, loop)
    task = json.loads(await reader.readline())
    link = Link(reader, writer)
    reading = asyncio.create_task(link.read())
    server = await asyncio.start_server(partial(serve, link), "127.0.0.1", 0, limit=1 << 28)
    port = server.sockets[0].getsockname()[1]

    started = time.monotonic()
    sys.path.insert(0, os.getcwd())
    try:
        from harbor.environments.base import ExecResult
        from harbor.models.agent.context import AgentContext

        module, name = task["agent"].split(":")
        agent = getattr(importlib.import_module(module), name)(
            logs_dir=Path("/logs"), model_name=f"openai/{task['model']}", base_url=f"http://127.0.0.1:{port}/v1",
            model_api_key_name="VNPTAI_API_KEY", model_api_format="openai_chat_completions",
        )
        load_sec = round(time.monotonic() - started, 1)
        environment, context = Environment(link, ExecResult), AgentContext()
        await agent.setup(environment)
        await agent.run(task["instruction"], environment, context)
        link.send(context=context.model_dump(mode="json"), load_sec=load_sec, **used())
    except Exception as exc:  # noqa: BLE001 - the host reports it
        link.send(failed=f"{type(exc).__name__}: {str(exc)[:500]}")
        raise
    finally:
        await writer.drain()
        writer.close()
        reading.cancel()
        server.close()


asyncio.run(main())
