"""One Python interpreter per trial, started lazily inside the task container."""

import json
import shlex
from contextlib import suppress
from uuid import uuid4

from harbor.environments.base import BaseEnvironment, ExecResult

# Harbor exec starts a fresh shell each time. A local Unix socket connects each
# short-lived client to the same interpreter. Only JSON crosses this boundary.
_WORKER = r"""
import ast, json, os, signal, socket, sys, tempfile, traceback, types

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
predefined = {n: f for n, f in namespace.items() if type(f) is types.FunctionType and n[0] != "_"}

def parse(code):
    # An own version of a predefined helper has replaced a tested one by a wrong one, so it is left out.
    tree, names = ast.parse(code, "<run_python>"), []
    for node in list(tree.body):
        if isinstance(node, ast.FunctionDef) and node.name in predefined:
            if len(node.args.args) == predefined[node.name].__code__.co_argcount:
                tree.body.remove(node)
                names.append(node.name)
    return tree, names

PARSER = set(
    "Decimal Exception InvalidOperation TypeError ValueError all any bool compile endswith findall float "
    "format fullmatch group groups int isdigit isinstance isnumeric join len lower lstrip match max min "
    "number re replace round rsplit rstrip search split startswith str strip sub sum translate maketrans "
    "tuple list upper".split()
)

def used(code):
    names = set(code.co_names)
    for value in code.co_consts:
        if type(value) is types.CodeType:
            names |= used(value)
    return names

def wrong_parser(before):
    # Try new functions that turn text into a number on two amounts. Only known names, so no side effects.
    if "number" not in predefined:
        return ""
    for name, value in list(namespace.items()):
        if type(value) is not types.FunctionType or before.get(name) is value or value in predefined.values():
            continue
        code, names = value.__code__, used(value.__code__)
        if code.co_argcount - len(value.__defaults__ or ()) != 1 or not names <= PARSER:
            continue
        if not names & {"replace", "sub", "translate", "findall", "join"} or not names & {"float", "int", "Decimal"}:
            continue
        for text, right in (("2.650.000 \u20ab", 2650000), ("975.000 \u20ab", 975000)):
            try:
                result = value(text)
                if isinstance(result, bool) or float(result) == right:
                    continue
            except Exception:
                break
            return (
                f"[harness] Wrong amounts: your {name}({text!r}) returns {result!r}, but the amount is {right}. "
                "Everything computed with it is wrong. Use the predefined number(text) and compute again."
            )
    return ""

LIBRARIES = {"collections", "datetime", "pathlib", "pathlib._local"}  # Classes imported by the setup.

def live_names():
    # Prefer reusable definitions over loop counters. Never inspect or print values.
    functions, tables, other = [], [], []
    for name, value in reversed(namespace.items()):
        if type(name) is not str or len(name) > 32 or name.startswith("_") or not name.isidentifier():
            continue
        if type(value) is types.FunctionType:
            functions.append(name)
        elif isinstance(value, (dict, list, set)):
            tables.append(name)
        elif type(value) is not types.ModuleType and getattr(value, "__module__", "") not in LIBRARIES:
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
        before = dict(namespace)
        signal.alarm(timeout)
        try:
            tree, ignored = parse(code)
            for name in ignored:
                print(f"[harness] {name}() is predefined and tested. Your own version of it was not used.")
            exec(compile(tree, "<run_python>", "exec"), namespace)
        except BaseException:
            traceback.print_exc()
            status = 1
        try:
            if warning := wrong_parser(before):
                print(warning)
        except BaseException:
            pass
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
        try:
            result = await self.environment.exec(command, timeout_sec=timeout_sec)
        except (RuntimeError, TimeoutError):
            result = ExecResult(return_code=1)  # Hangs, or the environment failed.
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
