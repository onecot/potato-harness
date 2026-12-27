"""Keeps the output as it was at a finish that a review held back.

A review may start a rebuild of all files. When the time ends in the middle of it, the work that was
complete before is gone. Then the kept copy goes back. An output that is only different stays.
"""

import json
import shlex

OUTPUT = "/app/output"
COPY = "/tmp/potato-kept"
MAX_BYTES = 200_000_000
MAX_FILES = 5000

_SCRIPT = r"""
import json, os, shutil, sys
mode, output, copy, max_bytes, max_files = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5])

def files(root):
    found = {}
    for folder, _, names in os.walk(root):
        for name in names:
            path = os.path.join(folder, name)
            found[os.path.relpath(path, root)] = os.path.getsize(path) if os.path.isfile(path) else 0
    return found

def usable(path):
    if not os.path.isfile(path) or not os.path.getsize(path):
        return False
    if path.endswith(".json"):
        try:
            with open(path, encoding="utf-8-sig") as file:
                json.load(file)
        except ValueError:
            return False
    return True

if mode == "keep":
    held = files(output)
    if not held or len(held) > max_files or sum(held.values()) > max_bytes:
        print("skipped")
    else:
        fresh = copy + ".new"
        shutil.rmtree(fresh, ignore_errors=True)
        shutil.copytree(output, fresh, symlinks=True)
        shutil.rmtree(copy, ignore_errors=True)
        os.rename(fresh, copy)
        print("kept")
else:
    held = [name for name in files(copy) if usable(os.path.join(copy, name))]
    lost = [name for name in held if not usable(os.path.join(output, name))]
    reports = [name for name in lost if os.sep not in name and name.endswith(".json")]
    if not held or not (reports or 2 * len(lost) >= len(held)):
        print("whole")
    else:
        os.makedirs(output, exist_ok=True)
        for name in os.listdir(output):
            path = os.path.join(output, name)
            if os.path.isdir(path) and not os.path.islink(path):
                shutil.rmtree(path)
            else:
                os.remove(path)
        shutil.copytree(copy, output, symlinks=True, dirs_exist_ok=True)
        print("restored")
"""


class KeptOutput:
    def __init__(self, environment, output: str = OUTPUT, copy: str = COPY):
        self.environment, self.output, self.copy = environment, output, copy
        self.kept = False

    async def _run(self, mode: str, timeout_sec: int) -> str:
        if timeout_sec < 1:
            return ""
        command = ["python3", "-I", "-c", _SCRIPT, mode, self.output, self.copy, str(MAX_BYTES), str(MAX_FILES)]
        try:
            result = await self.environment.exec(shlex.join(command), timeout_sec=timeout_sec)
        except (RuntimeError, TimeoutError):
            return ""
        return "" if result.return_code else (result.stdout or "").strip()

    async def keep(self, timeout_sec: int) -> None:
        """Copy the output. A copy that failed leaves the earlier one in place."""
        self.kept = await self._run("keep", timeout_sec) == "kept" or self.kept

    async def restore(self, timeout_sec: int) -> bool:
        """Put the copy back if a report or at least half of the files are gone or broken."""
        return self.kept and await self._run("restore", timeout_sec) == "restored"
