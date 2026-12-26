"""Objective pre-finish verification for requested output files and reports."""

import json
import re
import shlex

from harbor.environments.base import BaseEnvironment

from . import shape
from .outputs import output_paths

MAX_VERIFY_BLOCKS = 2
MAX_RULE_CHARS = 8000


def remember_rules(
    rules: dict[str, str], arguments: dict, feedback: object, limit: int = MAX_RULE_CHARS
) -> None:
    """Keep the text of short PDFs supplied with the task. They usually hold its rules."""
    if "paths" in arguments:
        _remember_documents(rules, feedback, limit)
        return
    path = arguments.get("path", "")
    if not path.startswith("/app/files/") or arguments.get("offset") or not isinstance(feedback, str):
        return
    result = json.loads(feedback)
    text = result.get("stdout", "")
    if result.get("source") != "pdftotext" or "next_offset" in result or not text.strip():
        return
    _keep_rule(rules, path, text, limit)


def _keep_rule(rules: dict[str, str], path: str, text: str, limit: int) -> None:
    if path in rules or sum(map(len, rules.values())) + len(text) <= limit:
        rules[path] = text


# A downloaded document counts as a rule document when its file name says so.
_RULE_NAME = re.compile(
    r"quy[\W_]*(?:trinh|trình|dinh|định|che|chế)|chinh[\W_]*sach|chính[\W_]*sách|"
    r"huong[\W_]*dan|hướng[\W_]*dẫn|the[\W_]*le|thể[\W_]*lệ|noi[\W_]*quy|nội[\W_]*quy|"
    r"dieu[\W_]*khoan|điều[\W_]*khoản|phu[\W_]*luc|phụ[\W_]*lục|thong[\W_]*bao|thông[\W_]*báo|"
    r"policy|rules?(?![a-z])|procedure|guideline",
    re.IGNORECASE,
)


def _rule_place(path: str) -> bool:
    if path.startswith("/tmp/potato-doc-"):
        return bool(_RULE_NAME.search(path.rsplit("/", 1)[-1]))
    return path.startswith("/app/files/") and "/" not in path.removeprefix("/app/files/")


def rule_documents(result: dict) -> dict[str, str]:
    """Complete PDF/DOCX files directly in the task folder, from a read_documents result."""
    incomplete = {item.get("path") for item in result.get("errors", [])}
    return {
        item["path"]: item["text"]
        for item in result.get("files", [])
        if _rule_place(item["path"])
        and item["kind"] in ("pdf", "scan", "docx")
        and not item.get("shortened")
        and item["path"] not in incomplete
        and item["text"].strip()
    }


def _remember_documents(rules: dict[str, str], feedback: object, limit: int) -> None:
    if not isinstance(feedback, str):
        return
    result = json.loads(feedback)
    if result.get("source") == "read_documents":
        for path, text in rule_documents(result).items():
            _keep_rule(rules, path, text, limit)


def rule_review(rules: dict[str, str]) -> str:
    documents = "\n\n".join(f"[{path}]\n{text.strip()}" for path, text in rules.items())
    return (
        "Rule review, shown once before the task can finish. Below are the task documents you read. Go through "
        "every numbered rule and compare it with what your code or actions really did: exclusions, "
        "tie-breaks, cutoff dates, rounding, priority order, and records with several items. In one "
        "run_python call print the evidence for each rule that applies, then correct the outputs if "
        "any differ. Do not repeat changes that were already applied. If everything matches, call "
        "finish again.\n\n" + documents
    )


def _extract_top_keys(block: str) -> list[str]:
    """Extract literal depth-1 object keys from a JSON or pseudo-JSON fenced block."""
    text = block.strip()
    if not text.startswith("{"):
        return []
    keys: list[str] = []
    depth = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == '"':
            j = i + 1
            while j < n and (text[j] != '"' or text[j - 1] == "\\"):
                j += 1
            token = text[i + 1 : j]
            k = j + 1
            while k < n and text[k] in " \t\r\n":
                k += 1
            if (
                depth == 1
                and k < n
                and text[k] == ":"
                and token
                and not any(marker in token for marker in ("...", "<", ">", "*", " "))
                and not shape.is_pattern_key(token)
            ):
                keys.append(token)
            i = j + 1
            continue
        if ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
        i += 1
    return list(dict.fromkeys(keys))


def expected_json_keys(instruction: str, json_path: str, *, legacy: bool = False) -> list[str]:
    """Return literal top-level keys from the output JSON template when unambiguous."""
    json_paths = [p for p in output_paths(instruction, legacy=legacy) if p.lower().endswith(".json")]
    if json_paths != [json_path]:
        return []
    pos = instruction.find(json_path)
    scope = instruction[pos:] if pos != -1 else instruction
    match = re.search(r"```json\s*(.*?)```", scope, re.DOTALL | re.IGNORECASE)
    if not match:
        return []
    return _extract_top_keys(match.group(1))


# Executed inside the task container in isolated mode; read-only inspection only.
_VERIFY_FILES_SCRIPT = """
import csv, json, os, pathlib, sys, zipfile

specs = json.loads(sys.argv[1])
issues, texts = [], {}

def reject_constant(token):
    raise ValueError(f"non-standard JSON constant {token}")

for spec in specs:
    path = pathlib.Path(spec["path"])
    expected_keys = spec["expected_keys"]
    if spec["directory"]:
        if path.is_symlink() or not path.is_dir():
            issues.append(f"{path}: directory is missing or has the wrong type.")
        continue
    if not path.exists() or path.is_symlink() or not path.is_file():
        issues.append(f"{path}: file is missing.")
        continue
    if path.stat().st_size == 0:
        issues.append(f"{path}: file is empty.")
        continue
    ext = path.suffix.lower()
    if ext in (".json", ".csv", ".txt") and path.stat().st_size <= spec["text_bytes"]:
        texts[spec["path"]] = path.read_bytes().decode("utf-8", "replace")
    if ext == ".json":
        try:
            data = json.loads(path.read_text(encoding="utf-8"), parse_constant=reject_constant)
        except Exception as exc:
            issues.append(f"{path}: invalid JSON ({exc}).")
            continue
        if expected_keys:
            if not isinstance(data, dict):
                issues.append(f"{path}: expected a JSON object with keys {expected_keys}.")
            else:
                missing = [k for k in expected_keys if k not in data]
                if missing:
                    issues.append(f"{path}: missing required JSON keys: {', '.join(missing)}.")
    elif ext == ".csv":
        try:
            text = path.read_text(encoding="utf-8-sig")
            rows = [row for row in csv.reader(text.splitlines()) if any(c.strip() for c in row)]
        except Exception as exc:
            issues.append(f"{path}: invalid UTF-8 CSV ({exc}).")
            continue
        if not rows:
            issues.append(f"{path}: CSV has no non-empty rows.")
            continue
        width = len(rows[0])
        bad = [idx for idx, row in enumerate(rows[1:], 2) if len(row) != width]
        if bad:
            issues.append(
                f"{path}: inconsistent CSV column count (header has {width}, mismatch at rows {bad[:5]})."
            )
    elif ext == ".xlsx":
        try:
            if not zipfile.is_zipfile(path):
                raise ValueError("not a valid zip/xlsx archive")
            with zipfile.ZipFile(path) as zf:
                if "xl/workbook.xml" not in zf.namelist():
                    raise ValueError("missing xl/workbook.xml")
        except Exception as exc:
            issues.append(f"{path}: invalid XLSX workbook ({exc}).")
    elif ext == ".txt":
        try:
            if not path.read_text(encoding="utf-8").strip():
                issues.append(f"{path}: text file contains only whitespace.")
        except Exception as exc:
            issues.append(f"{path}: invalid UTF-8 text ({exc}).")

print(json.dumps(issues))
print(json.dumps(texts))
"""


async def inspect_files(
    instruction: str, environment: BaseEnvironment, timeout_sec: int, *, legacy: bool = False
) -> list[str] | None:
    """Return structural issues, or None when a read-only check is unavailable."""
    paths = output_paths(instruction, legacy=legacy)
    if not paths:
        return []
    if timeout_sec < 1:
        return None
    specs = [
        {
            "path": path,
            "directory": path.endswith("/"),
            "expected_keys": expected_json_keys(instruction, path, legacy=legacy)
            if path.lower().endswith(".json")
            else [],
            "text_bytes": 0 if legacy else shape.MAX_ANSWER,
        }
        for path in paths
    ]
    command = shlex.join(["python3", "-I", "-c", _VERIFY_FILES_SCRIPT, json.dumps(specs)])
    try:
        result = await environment.exec(command, timeout_sec=timeout_sec)
    except (RuntimeError, TimeoutError):
        return None
    if result.return_code or not (result.stdout or "").strip():
        return None
    try:
        issues, *more = map(json.loads, result.stdout.splitlines())
        if not isinstance(issues, list):
            return None
        issues = [str(item) for item in issues]
        for path, text in (more[0] if more else {}).items():
            issues += shape_issues(instruction, path, paths, text)
    except (AttributeError, ValueError):
        return None
    return issues


def shape_issues(instruction: str, path: str, paths: list[str], text: str) -> list[str]:
    """Differences from the format in the task. This check may be wrong, so it never stops a run."""
    try:
        return shape.issues(instruction, path, paths, text)
    except Exception:  # noqa: BLE001 - any text can stand in a task
        return []


def new_issues(issues: list[str], shown: set[str]) -> list[str]:
    """Leave out what the agent saw at its last finish and kept: only the task text can settle it."""
    fresh = [issue for issue in issues if shape.NOTE not in issue or issue not in shown]
    shown.update(issues)
    return fresh


async def verify_files(
    instruction: str, environment: BaseEnvironment, timeout_sec: int, *, legacy: bool = False
) -> list[str]:
    """Run read-only structural checks on explicit outputs before finish."""
    return await inspect_files(instruction, environment, timeout_sec, legacy=legacy) or []


def finish_blocked(issues: list[str]) -> str:
    text = "Finish blocked. Fix these verified output issues before calling finish:\n- " + "\n- ".join(issues)
    if any(shape.NOTE in issue for issue in issues):
        text += "\nIf the text of the task asks for exactly what the file has now, keep it and call finish again."
    return text


def verify_browser_report(instruction: str, report_status: str | None) -> list[str]:
    """Verify required HTTP GUI report before finish without touching the container."""
    if report_status is None:
        return []
    if not report_status:
        return [
            (
                "/app/output/answer.json has not been saved yet. "
                "Call save_report with only verified saved results before finish."
            )
        ]
    try:
        data = json.loads(report_status)
    except ValueError as exc:
        return [f"/app/output/answer.json: invalid JSON ({exc})."]
    expected = expected_json_keys(instruction, "/app/output/answer.json")
    if expected:
        if not isinstance(data, dict):
            return [f"/app/output/answer.json: expected a JSON object with keys {expected}."]
        missing = [key for key in expected if key not in data]
        if missing:
            return [f"/app/output/answer.json: missing required JSON keys: {', '.join(missing)}."]
    path = "/app/output/answer.json"
    return shape_issues(instruction, path, output_paths(instruction) or [path], report_status)
