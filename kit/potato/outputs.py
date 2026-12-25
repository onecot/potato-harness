"""Read-only progress checks for explicit output paths in the task instructions."""

import json
import math
import re
import shlex

from harbor.environments.base import BaseEnvironment

_OUTPUT_STATUS_SCRIPT = """
import hashlib, json, os, stat, sys

MAX_ENTRIES = 500
MAX_DEPTH = 8
MAX_JSON_BYTES = 1024 * 1024

def metadata(path, info):
    return (path, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_ino)

def inspect(target):
    path, wants_directory = target["path"], target["directory"]
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return {"path": path, "status": "missing", "fingerprint": "missing", "complete": True}
    except OSError:
        return {"path": path, "status": "unknown", "complete": False}
    if stat.S_ISLNK(info.st_mode):
        return {"path": path, "status": "wrong_kind", "fingerprint": "wrong_kind", "complete": True}
    if not wants_directory:
        if not stat.S_ISREG(info.st_mode):
            return {"path": path, "status": "wrong_kind", "fingerprint": "wrong_kind", "complete": True}
        item = {"path": path, "status": "file" if info.st_size else "empty_file",
                "size": info.st_size, "mtime_ns": info.st_mtime_ns,
                "fingerprint": repr(metadata("", info)), "complete": True}
        if path.lower().endswith(".json") and info.st_size <= MAX_JSON_BYTES:
            try:
                with open(path, encoding="utf-8") as source:
                    text = source.read(MAX_JSON_BYTES + 1)
                if len(text) <= MAX_JSON_BYTES:
                    data = json.loads(text)
                    if isinstance(data, list):
                        item["array_length"] = len(data)
                    elif isinstance(data, dict):
                        arrays = {}
                        for key, value in data.items():
                            if len(key) <= 120 and isinstance(value, list):
                                arrays[key] = len(value)
                                if len(arrays) == 16:
                                    break
                        if arrays:
                            item["array_lengths"] = arrays
            except (OSError, UnicodeError, ValueError, RecursionError):
                pass
        return item
    if not stat.S_ISDIR(info.st_mode):
        return {"path": path, "status": "wrong_kind", "fingerprint": "wrong_kind", "complete": True}
    pending, records = [(path, 0)], []
    file_count = directory_count = symlink_count = other_count = entry_count = 0
    complete = True
    while pending:
        folder, depth = pending.pop()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if entry_count >= MAX_ENTRIES:
                        complete = False
                        pending.clear()
                        break
                    entry_count += 1
                    try:
                        child = entry.stat(follow_symlinks=False)
                    except OSError:
                        complete = False
                        continue
                    rel = os.path.relpath(entry.path, path)
                    records.append(metadata(rel, child))
                    if stat.S_ISREG(child.st_mode):
                        file_count += 1
                    elif stat.S_ISDIR(child.st_mode):
                        directory_count += 1
                        if depth >= MAX_DEPTH:
                            complete = False
                        else:
                            pending.append((entry.path, depth + 1))
                    elif stat.S_ISLNK(child.st_mode):
                        symlink_count += 1
                    else:
                        other_count += 1
        except OSError:
            complete = False
    try:
        with os.scandir(path) as entries:
            empty = next(entries, None) is None
    except OSError:
        return {"path": path, "status": "unknown", "complete": False}
    digest = hashlib.sha256(repr(sorted(records)).encode()).hexdigest()
    return {"path": path, "status": "empty_directory" if empty else "directory",
            "size": info.st_size, "mtime_ns": info.st_mtime_ns,
            "file_count": file_count, "directory_count": directory_count,
            "symlink_count": symlink_count, "other_count": other_count,
            "entry_count": entry_count, "truncated": not complete,
            "fingerprint": digest if complete else digest + "?", "complete": complete}

statuses = [inspect(target) for target in json.loads(sys.argv[1])]
print(json.dumps(statuses))
"""


_OUTPUT_STATUS_SCRIPT_LEGACY = """
import json, os, stat, sys

statuses = []
for target in json.loads(sys.argv[1]):
    path, wants_directory = target["path"], target["directory"]
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        status = "missing"
    except OSError:
        status = "unknown"
    else:
        if stat.S_ISLNK(info.st_mode):
            status = "wrong_kind"
        elif wants_directory and stat.S_ISDIR(info.st_mode):
            try:
                with os.scandir(path) as entries:
                    status = "directory" if next(entries, None) else "empty_directory"
            except OSError:
                status = "unknown"
        elif not wants_directory and stat.S_ISREG(info.st_mode):
            status = "file" if info.st_size else "empty_file"
        else:
            status = "wrong_kind"
    statuses.append({"path": path, "status": status})
print(json.dumps(statuses))
"""


def output_paths(instruction: str, *, legacy: bool = False) -> list[str]:
    """Find explicit, safe file or directory paths under /app/output/ in backticks."""
    if legacy:
        return list(dict.fromkeys(re.findall(r"`(/app/output/[\w-][\w.-]*\.\w+)`", instruction)))
    paths = []
    for raw in re.findall(r"`(/app/output/[^`\r\n]+)`", instruction):
        path = raw.rstrip("/")
        parts = path.split("/")[3:]
        if (
            path != "/app/output"
            and parts
            and all(part not in ("", ".", "..") and re.fullmatch(r"[\w .-]+", part) for part in parts)
        ):
            paths.append(raw if raw.endswith("/") else path)
    return list(dict.fromkeys(paths))


def copy_input_paths(instruction: str) -> list[str]:
    """Accept literal task data paths in addition to the standard files directory."""
    inputs = []
    for raw in re.findall(r"`(/app/[^`\r\n]+)`", instruction):
        normalized = raw.rstrip("/")
        parts = normalized.split("/")[2:]
        if parts and parts[0] != "output" and all(
            re.fullmatch(r"[\w -][\w .-]*", part) for part in parts
        ):
            inputs.append(raw)
    return list(dict.fromkeys(inputs))


def write_target(max_turns: int) -> int:
    return math.ceil(max_turns * 0.6)


def checkpoint_turns(max_turns: int) -> set[int]:
    """Four bounded checkpoints, reserving calls for reconciliation when possible."""
    latest = max(1, max_turns - 2)
    return {
        min(latest, math.ceil(max_turns * fraction))
        for fraction in (0.25, 0.5, 0.75, 0.85)
    }


async def inspect_output_snapshot(
    environment: BaseEnvironment, paths: list[str], timeout_sec: int
) -> list[dict] | None:
    """Read bounded metadata and directory counts; None means unavailable or malformed."""
    if not paths or timeout_sec < 1:
        return None
    targets = [{"path": path.rstrip("/"), "directory": path.endswith("/")} for path in paths]
    command = shlex.join(
        ["python3", "-I", "-c", _OUTPUT_STATUS_SCRIPT, json.dumps(targets, ensure_ascii=False)]
    )
    try:
        result = await environment.exec(command, timeout_sec=timeout_sec)
    except (RuntimeError, TimeoutError):
        return None
    if result.return_code or not (result.stdout or "").strip():
        return None
    try:
        statuses = json.loads(result.stdout)
    except ValueError:
        return None
    valid = {"file", "empty_file", "directory", "empty_directory", "missing", "wrong_kind", "unknown"}
    if (
        not isinstance(statuses, list)
        or len(statuses) != len(paths)
        or any(
            not isinstance(item, dict)
            or item.get("path") != path.rstrip("/")
            or item.get("status") not in valid
            or not isinstance(item.get("complete"), bool)
            for item, path in zip(statuses, paths, strict=True)
        )
    ):
        return None
    return statuses


async def inspect_outputs(
    environment: BaseEnvironment, paths: list[str], timeout_sec: int
) -> list[dict[str, str]] | None:
    """Read statuses only; None means the probe was unavailable or malformed."""
    if not paths or timeout_sec < 1:
        return None
    targets = [{"path": path.rstrip("/"), "directory": path.endswith("/")} for path in paths]
    command = shlex.join(
        ["python3", "-I", "-c", _OUTPUT_STATUS_SCRIPT_LEGACY, json.dumps(targets, ensure_ascii=False)]
    )
    try:
        result = await environment.exec(command, timeout_sec=timeout_sec)
    except (RuntimeError, TimeoutError):
        return None
    if result.return_code or not (result.stdout or "").strip():
        return None
    try:
        statuses = json.loads(result.stdout)
    except ValueError:
        return None
    valid = {"file", "empty_file", "directory", "empty_directory", "missing", "wrong_kind", "unknown"}
    if (
        not isinstance(statuses, list)
        or len(statuses) != len(paths)
        or any(
            not isinstance(item, dict)
            or item.get("path") != path.rstrip("/")
            or item.get("status") not in valid
            for item, path in zip(statuses, paths, strict=True)
        )
    ):
        return None
    return statuses


def compare_output_snapshots(before: list[dict] | None, after: list[dict] | None) -> dict:
    """Report observed changes without treating incomplete scans as unchanged."""
    if before is None or after is None:
        return {"status": "unknown", "changed_paths": []}
    old = {item["path"]: item for item in before}
    changed, unknown = [], False
    for current in after:
        previous = old.get(current["path"])
        if (
            previous is None
            or previous["status"] == "unknown"
            or current["status"] == "unknown"
            or not previous.get("complete")
            or not current.get("complete")
        ):
            unknown = True
        elif previous.get("fingerprint") != current.get("fingerprint"):
            changed.append(current["path"])
    if changed:
        return {"status": "changed", "changed_paths": changed}
    return {"status": "unknown" if unknown else "unchanged", "changed_paths": []}


def post_write_note(check: dict) -> str:
    """Keep the next-turn prompt to compact observations, never saved content."""
    if check["status"] == "unknown":
        parts = ["Post-write output check is unknown; the bounded metadata probe was unavailable or incomplete."]
        outputs = check.get("outputs", [])
        if outputs:
            parts.append("Last observed output status: " + "; ".join(
                f"{item['path']}={item['status']}" for item in outputs
            ) + ".")
        directories = check.get("directories", [])
        reports = check.get("reports", [])
        if directories and reports:
            counts = "; ".join(
                f"{item['path']}: {item.get('file_count', 'unknown')} files"
                + (" (count may be incomplete)" if not item.get("complete", False) else "")
                for item in directories
            )
            arrays = "; ".join(
                f"{item['path']}: " + (
                    f"{item['array_length']} items" if "array_length" in item else
                    ", ".join(f"{key}={length}" for key, length in item.get("array_lengths", {}).items())
                )
                for item in reports if "array_length" in item or item.get("array_lengths")
            )
            if arrays:
                parts.append(f"Last observed counts: {counts}; report arrays: {arrays}.")
        parts.append("Keep prior observations and do not claim verification.")
        return " ".join(parts)
    if check["status"] != "changed":
        return ""
    parts = ["Post-write check observed changes at " + ", ".join(check["changed_paths"]) + "."]
    outputs = check.get("outputs", [])
    if outputs:
        parts.append("Current output status: " + "; ".join(
            f"{item['path']}={item['status']}" for item in outputs
        ) + ".")
    directories = check.get("directories", [])
    reports = check.get("reports", [])
    if directories and reports:
        counts = "; ".join(
            f"{item['path']}: {item.get('file_count', 'unknown')} files"
            + (" (count bounded/incomplete)" if not item.get("complete", False) else "")
            for item in directories
        )
        arrays = "; ".join(
            f"{item['path']}: " + (
                f"{item['array_length']} items" if "array_length" in item else
                ", ".join(f"{key}={length}" for key, length in item.get("array_lengths", {}).items())
            )
            for item in reports if "array_length" in item or item.get("array_lengths")
        ) or "no top-level JSON arrays could be counted"
        parts.append(
            f"Read-only cross-check: {counts}; report array lengths: {arrays}. "
            "Compare these with the task; an empty array beside files is not itself an error unless the task requires a relation."
        )
    if check.get("structural_status") == "unknown":
        parts.append("File-structure check is unknown; do not claim the artifacts are valid.")
    elif check.get("structural_issues"):
        parts.append("Existing file-shape checks found: " + " ".join(check["structural_issues"]))
    else:
        parts.append("Existing file-shape checks found no issue; semantic correctness still needs reconciliation.")
    return " ".join(parts)


async def missing_outputs(
    environment: BaseEnvironment, paths: list[str], timeout_sec: int
) -> list[str] | None:
    """Compatibility view for the legacy per-action reminder."""
    statuses = await inspect_outputs(environment, paths, timeout_sec)
    if statuses is None or any(item["status"] == "unknown" for item in statuses):
        return None
    return [
        item["path"]
        for item in statuses
        if item["status"] in {"missing", "wrong_kind", "empty_file"}
    ]


def output_note(missing: list[str] | None, used: int, left: int) -> str:
    if missing is None:
        return ""
    if not missing:
        return (
            "Output files exist and are nonempty. If their saved contents were already checked against "
            "the inputs and rules, finish now. Otherwise check them once, fix errors, then finish."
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


def checkpoint_note(
    statuses: list[dict[str, str]] | None,
    structural_issues: list[str] | None,
    used: int,
    left: int,
) -> str:
    total = used + left
    lines = [f"Progress checkpoint after call {used} of {total}."]
    if statuses is None:
        lines.append("Output status is unknown: the bounded read-only probe was unavailable.")
    else:
        labels = {
            "file": "observed nonempty file",
            "empty_file": "observed empty file",
            "directory": "observed nonempty directory",
            "empty_directory": "observed empty directory (factual observation, not an invalid verdict)",
            "missing": "observed missing",
            "wrong_kind": "observed wrong path type or symlink",
            "unknown": "status unknown",
        }
        lines.extend(f"{item['path']}: {labels[item['status']]}" for item in statuses)
    if structural_issues is None:
        lines.append("File structure check is unknown; no semantic correctness is inferred.")
    elif structural_issues:
        lines.append(
            "Read-only file-structure check found: "
            + " ".join(structural_issues)
            + " This checks shape only, not semantic correctness."
        )
    elif statuses and any(item["status"] in {"file", "empty_file"} for item in statuses):
        lines.append("Available file-structure checks found no shape issue; semantic correctness is not established.")
    lines.append(
        "Persist each verified increment now: write actual required artifacts or save only already-authorized "
        "state changes, then read them back. Do not fabricate placeholders or repeat uncertain mutations. "
        "Keep the remaining calls for reconciliation and final checks; report missing or unknown items honestly."
    )
    return " ".join(lines)
