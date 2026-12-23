"""Read-only progress checks for explicit output files in the task instructions."""

import math
import re
import shlex

from harbor.environments.base import BaseEnvironment


def output_paths(instruction: str) -> list[str]:
    """Track literal filenames only. Directory and template tasks keep their usual workflow."""
    paths = re.findall(r"`(/app/output/[\w-][\w.-]*\.\w+)`", instruction)
    return list(dict.fromkeys(paths))


def write_target(max_turns: int) -> int:
    return math.ceil(max_turns * 0.6)


async def missing_outputs(
    environment: BaseEnvironment, paths: list[str], timeout_sec: int
) -> list[str] | None:
    """One probe per code action. Unknown status must not be treated as a missing file."""
    command = (
        f"for file in {shlex.join(paths)}; do "
        'if [ -f "$file" ] && [ ! -L "$file" ] && [ -s "$file" ]; '
        "then echo present; else echo missing; fi; done"
    )
    try:
        result = await environment.exec(command, timeout_sec=timeout_sec)
    except (RuntimeError, TimeoutError):
        return None
    flags = (result.stdout or "").split()
    if result.return_code or len(flags) != len(paths) or set(flags) - {"present", "missing"}:
        return None
    return [path for path, flag in zip(paths, flags, strict=True) if flag == "missing"]


def output_note(missing: list[str] | None, used: int, left: int) -> str:
    if missing is None:
        return ""
    if not missing:
        return (
            "Output files exist and are nonempty. Check their saved contents against the inputs "
            "and rules. Fix errors, avoid repeating completed actions, then finish."
        )
    total = used + left
    if used < total // 4 and left > 4:
        return ""
    prefix = "Missing or empty: " + ", ".join(missing) + ". "
    if left == 1:
        return prefix + "FINAL ACTION. Write the real results now. Do not just print them."
    if used >= total // 2 or left <= 4:
        return prefix + (
            "Use the next call to process the actual inputs and write all requested files "
            "together. Reuse existing work. No placeholders, guessed data or unchecked actions."
        )
    return prefix + (
        f"Aim to save a complete first solution by call {write_target(total)}. "
        "Batch the remaining work. Focus on cases present in the inputs."
    )
