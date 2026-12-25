"""One Python interpreter per trial, started lazily inside the task container."""

import json
import shlex
from contextlib import suppress
from uuid import uuid4

from harbor.environments.base import BaseEnvironment, ExecResult

# Harbor exec starts a fresh shell each time. A local Unix socket connects each
# short-lived client to the same interpreter. Only JSON crosses this boundary.
_WORKER = r"""
import json, os, signal, socket, sys, tempfile, traceback, types

listener = socket.socket(fileno=int(sys.argv[1]))
listener.settimeout(600)
setup = sys.argv[2:]
sys.argv = ["run_python"]
namespace = {"__name__": "__main__"}
for source in setup:
    try:
        exec(compile(source, "<setup>", "exec"), namespace)
    except Exception:
        pass  # The session still works without the predefined helpers.

def live_names():
    # Prefer reusable definitions over loop counters. Never inspect or print values.
    functions, tables, other = [], [], []
    for name, value in reversed(namespace.items()):
        if type(name) is not str or len(name) > 32 or name.startswith("_") or not name.isidentifier():
            continue
        if type(value) is types.FunctionType:
            functions.append(name)
        elif type(value) is dict or type(value) is list or type(value) is set:
            tables.append(name)
        elif type(value) is not types.ModuleType:
            other.append(name)
    return (functions + tables + other)[:12]

def output(stream):
    # Bound the bytes sent back to Harbor, including output from subprocesses.
    size = stream.tell()
    stream.seek(0)
    if size <= 16384:
        data = stream.read()
    else:
        data = stream.read(8192)
        stream.seek(-8192, 2)
        data += b"\n[truncated]\n" + stream.read(8192)
    return data.decode("utf-8", errors="replace")

def execute(code, timeout):
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        os.dup2(out.fileno(), 1)
        os.dup2(err.fileno(), 2)
        status = 0
        signal.alarm(timeout)
        try:
            exec(compile(code, "<run_python>", "exec"), namespace)
        except BaseException:
            traceback.print_exc()
            status = 1
        finally:
            signal.alarm(0)
            sys.stdout.flush()
            sys.stderr.flush()
        return [status, output(out), output(err), live_names()]

while True:
    conn, _ = listener.accept()
    with conn:
        code, timeout = json.load(conn.makefile("rb"))
        if not code:
            break
        conn.sendall(json.dumps(execute(code, timeout)).encode())
"""

_CLIENT = r"""
import json, os, socket, subprocess, sys

path, worker, code, timeout, *setup = sys.argv[1:]
if worker:
    with socket.socket(socket.AF_UNIX) as listener:
        previous = os.umask(0o077)
        listener.bind(path)
        os.umask(previous)
        listener.listen(1)
        fd = listener.fileno()
        subprocess.Popen(
            [sys.executable, "-u", "-c", worker, str(fd), *setup], pass_fds=(fd,),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
with socket.socket(socket.AF_UNIX) as client:
    client.settimeout(int(timeout) + 1)
    client.connect(path)
    client.sendall(json.dumps([code, int(timeout)]).encode())
    client.shutdown(socket.SHUT_WR)
    sys.stdout.buffer.write(client.makefile("rb").read())
"""


class PythonSession:
    def __init__(self, environment: BaseEnvironment, *, setup: str | None = None):
        self.environment = environment
        self.setup = setup  # Runs in the namespace each time an interpreter starts.
        self.path: str | None = None
        self.names: list[str] = []

    async def run(self, code: str, timeout_sec: int) -> ExecResult:
        if timeout_sec < 3:
            return ExecResult(return_code=1, stderr="Insufficient time to run Python.")
        worker = "" if self.path else _WORKER
        if not self.path:
            self.path = f"/tmp/potato-{uuid4().hex}.sock"
        setup = [self.setup] if worker and self.setup else []
        command = shlex.join(
            ["python3", "-c", _CLIENT, self.path, worker, code, str(timeout_sec - 2), *setup]
        )
        result = await self.environment.exec(command, timeout_sec=timeout_sec)
        if result.return_code == 0 and result.stdout:
            with suppress(ValueError):
                match json.loads(result.stdout):
                    case [int(status), str(stdout), str(stderr), list(names)]:
                        self.names = names
                        return ExecResult(return_code=status, stdout=stdout, stderr=stderr)

        # The cell might already have changed files. Never replay it automatically.
        await self.close()
        return ExecResult(
            return_code=1,
            stderr="Python session lost or timed out. Next call starts empty. Check files before retrying.",
        )

    async def close(self) -> None:
        self.names = []
        if self.path is None:
            return
        path, self.path = self.path, None
        stop = shlex.join(["python3", "-c", _CLIENT, path, "", "", "1"])
        # Cleanup must not replace the original error when Harbor has stopped the container.
        with suppress(Exception):
            await self.environment.exec(f"{stop} 2>/dev/null; rm -f {path}", timeout_sec=3)
