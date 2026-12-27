"""One independent review of the decisions, before the first change that cannot be undone."""

import json
import re
import shlex
from time import monotonic as _monotonic

from .context import (
    DOCUMENT_TEXT_MARKER,
    LIST_TEXT_MARKER,
    PAGE_TEXT_MARKER,
    SCREEN_TEXT_MARKERS,
    joined_notes,
)
from .model_calls import create_patiently, thoughts

AUDIT_MODEL = "v-pro"
FALLBACK_MODEL = "v-flash"
AUDIT_MAX_TOKENS = 16384
AUDIT_TIMEOUT = 150
AUDIT_MIN_TIMEOUT = 100  # V Pro usually answers within this time.
AUDIT_RESERVE = 90  # Left for the agent to act on the findings.
FALLBACK_TIMEOUT = 45
FALLBACK_MIN_LEFT = 100
FLASH_TIMEOUT = 75  # 17 to 45 seconds are usual.
FLASH_MAX_TOKENS = 12288  # Longer thinking is cut off, then the answer is asked for with what it has.
FLASH_MIN_TIMEOUT = 40
ANSWER_TIMEOUT = 40  # For the answer after thinking that was cut off. 5 to 15 seconds are usual.
ANSWER_MIN_TIMEOUT = 15
AUDIT_MIN_TURNS = 4
CODE_CHARS = 3500
RESULT_CHARS = 3000
SCREEN_RESULT_CHARS = 16_000  # Keep full transcribed browser/X11 tables (e.g. 50-row lists) intact for audit.
LOG_CHARS = 60_000
AUDIT_RULE_CHARS = 30_000
OUTPUT_FILE_CHARS = 5000
ITEM_CHARS = 400
MAX_ITEMS = 8

AUDIT_PROMPT = """You check finished office work done by someone else. Use only the case file. Do not trust its conclusions, its code comments or its own checks.

Part 1, facts. The worker often types dates, times, IDs, names, amounts and limits into code or forms by hand and gets some wrong. Compare every typed fact with the source text in the documents or the log, field by field (whose, which date, which time, which record). Report each one that differs from its source, or that has no source in the case file. Texts of scans, photos and handwriting were read by a program and can have wrong accents or blurry letters; the worker looked at the picture itself. For blurry handwriting or Vietnamese accents on words, if the worker's version is a real word or fits the sums and the numbering, do not report it. Do NOT ignore mismatches in printed IDs, tax codes, account numbers, dates, amounts, or structured codes: compare every digit strictly against the source text, and report transposed or differing digits as wrong. Never second-guess visual signatures or stamps unless the worker's own notes contradict the rule.

Part 2, rules. For every number, list and decision in the answer, write down the rule yourself from the task and the documents, before you look at how the worker did it. For every kind of source record that can matter (orders, refunds, receipts, busy slots, letters and so on), say when ANY such record counts for this item, from the record's own fields and its parent record. Do not start from the worker's selection: when a clause moves or carries over a record from another period, order, page or person, that record counts here too. Then compare with the code or the decision. Report every clause that is not carried out, or that is used for an item it does not cover. The code adds up right, so never add up columns yourself: check for single records, above all those next to a limit, that the code puts them into the right group. If the case file has WORKING RULES, the worker got them before the start: check them against the documents, then check that the code carries out every line.

Part 3, decisions. Decide every item again yourself. For a refused, rejected or unplaced item, check that the quoted condition is really true and that no allowed option was left. For an approved item, check that every condition holds. If items compete for the same resource or the best total is wanted, list all combinations.

If the case file says PLANNED ANSWER, no change has been sent yet; all planned changes follow this review. Never report an action as missing or not done yet. Check only whether each planned decision, record and value is right.

Report only problems. "wrong": the quoted text and the logged facts prove the error. "unsure": a clause or fact that can change the result was not checked by the worker, and the case file does not show the answer. Do not report style, wording, optional checks, or points that cannot change the result. If everything holds, return an empty list.
Reply with JSON only: {"problems":[{"item":"which answer or action","verdict":"wrong|unsure","reason":"clause or source quote against what the worker did","check":"one concrete thing to look up or recompute, with the record selection","mine":"your value or decision, or null"}]}
"""

PLAN_REQUEST = (
    "Not sent. First decide every item of the task and save the planned answer to {path}, and "
    "print the rule and the source facts behind each decision. It is checked once before the "
    "first change. Then send this again."
)
DESKTOP_PLAN_REQUEST = (
    "Not sent. First decide every item of the task and call save_report with the complete planned "
    "result (verify long IDs, codes and calculations in calculate first). It is reviewed once "
    "before the first change. Then send this change again."
)
_FINDINGS = (
    "{state} An independent review of your decisions found the points below. The reviewer can be "
    "wrong. For each point read the rule and the source records again (verify exact codes and "
    "calculations in code), decide, correct the answer or report if needed, then {action}. "
    "This review is shown once.\n{items}"
)

# Executed in the task container in isolated mode; reads the declared outputs only.
_OUTPUTS_SCRIPT = """
import json, pathlib, sys

files, budget = [], 20000
for declared in json.loads(sys.argv[1]):
    root = pathlib.Path(declared)
    found = sorted(root.rglob("*")) if declared.endswith("/") else [root]
    for path in found:
        if len(files) >= 20 or path.is_symlink() or not path.is_file():
            continue
        item = {"path": str(path), "size": path.stat().st_size}
        if path.suffix.lower() in (".csv", ".html", ".json", ".md", ".tsv", ".txt", ".xml", ".yaml"):
            limit = min(int(sys.argv[2]), budget)
            with path.open(encoding="utf-8", errors="replace") as handle:
                text = handle.read(limit + 1)
            if len(text) > limit:
                text = text[:limit] + " [cut]"
            item["text"] = text
            budget -= min(len(text), limit)
        files.append(item)
print(json.dumps(files))
"""


async def read_outputs(environment, paths: list[str], timeout_sec: int) -> list[dict] | None:
    """Existing output files, or None when they could not be read."""
    if not paths:
        return []
    if timeout_sec < 1:
        return None
    command = shlex.join(
        ["python3", "-I", "-c", _OUTPUTS_SCRIPT, json.dumps(paths), str(OUTPUT_FILE_CHARS)]
    )
    try:
        result = await environment.exec(command, timeout_sec=timeout_sec)
        files = json.loads(result.stdout or "")
        if result.return_code == 0 and isinstance(files, list):
            return files
    except Exception:  # The review is optional. Never fail the turn for it.
        pass
    return None


def _ends(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    half = (limit - 7) // 2
    return text[:half] + "\n[...]\n" + text[-half:]


def _call_text(call) -> str:
    args = {key: value for key, value in call.arguments.items() if key != "plan"}
    if call.function_name in ("run_python", "run_shell"):
        text = str(args.get("code", args.get("command", "")))
    else:
        text = json.dumps(args, ensure_ascii=False)
    return _ends(text, CODE_CHARS)


def _result_text(content) -> str:
    if not isinstance(content, str):
        texts = [getattr(part, "text", None) for part in content or []]
        content = "\n".join(text or "[image]" for text in texts)
    if content.startswith("{"):
        try:
            result = json.loads(content)
        except ValueError:
            pass
        else:
            for key in ("usage", "hint", "rule_review"):
                result.pop(key, None)
            content = json.dumps(result, ensure_ascii=False)
    limit = SCREEN_RESULT_CHARS if any(m in content for m in SCREEN_TEXT_MARKERS) else RESULT_CHARS
    return _ends(content, limit)


def _only_reads_rules(call, documents: dict[str, str]) -> bool:
    if call.function_name not in ("read_pdf", "read_documents"):
        return False
    paths = call.arguments.get("paths") or [call.arguments.get("path")]
    return all(path in documents for path in paths)


def _initial_screen_text(message) -> str:
    if isinstance(message, str):
        return "" if message.startswith(DOCUMENT_TEXT_MARKER) else message
    parts = []
    for part in message or []:
        text = getattr(part, "text", None)
        if text is None and isinstance(part, dict):
            text = part.get("text")
        if text and not text.startswith(DOCUMENT_TEXT_MARKER):
            parts.append(text)
    return "\n".join(parts)


def _work_log(steps, documents: dict[str, str]) -> str:
    entries, number = [], 0
    for step in steps:
        if not step.tool_calls or not step.observation:
            # Include initial screen page/list transcriptions captured before turn 1.
            if step.source == "user" and (step.extra or {}).get("harness_context"):
                raw = _initial_screen_text(step.message)
                if any(m in raw for m in (PAGE_TEXT_MARKER, LIST_TEXT_MARKER)):
                    entries.append(f"[0] initial_screen\n-> {_ends(raw, SCREEN_RESULT_CHARS)}")
            continue
        number += 1
        call = step.tool_calls[0]
        if _only_reads_rules(call, documents):
            continue
        result = _result_text(step.observation.results[0].content)
        entries.append(f"[{number}] {call.function_name}\n{_call_text(call)}\n-> {result}")
    kept, size = [], 0
    for entry in reversed(entries):
        size += len(entry) + 2
        if size > LOG_CHARS:
            break
        kept.append(entry)
    return "\n\n".join(reversed(kept))


def _notes(steps, held) -> str:
    """What the worker wrote down so far: facts read from pictures, and the decision about each record."""
    calls = [step.tool_calls[0] for step in steps if step.tool_calls]
    if held not in calls:
        calls.append(held)
    plans = (call.arguments.get("plan") for call in calls)
    return "\n".join(joined_notes(tuple(plan for plan in plans if isinstance(plan, str) and plan.strip())))


def build_case(
    instruction: str, documents: dict[str, str], steps, outputs, held, brief: str = "", notes: str = ""
) -> str:
    """Everything the reviewer sees. outputs comes from read_outputs."""
    rules = "\n\n".join(f"[{path}]\n{text.strip()}" for path, text in documents.items())
    if outputs is None:
        answer = "(could not be read)"
    else:
        answer = "\n\n".join(
            f"[{item['path']}]\n{item['text']}"
            if "text" in item
            else f"[{item['path']}] {item['size']} bytes"
            for item in outputs
        )
    if notes and not answer:
        answer = "(the decisions in the WORKER'S NOTES)"
    finishing = held.function_name == "finish"
    title = "FINAL OUTPUT" if finishing else "PLANNED ANSWER"
    action = "NEXT ACTION" if finishing else "FIRST CHANGE (held for this review, not sent yet)"
    sections = (
        ("TASK", instruction),
        ("TASK DOCUMENTS", rules),
        *([("WORKING RULES (can contain mistakes)", brief)] if brief else []),
        ("WORK LOG", _work_log(steps, documents)),
        *([("WORKER'S NOTES (facts read from pictures and decisions, can contain mistakes)", notes)] if notes else []),
        (title, answer),
        (action, f"{held.function_name}\n{_call_text(held)}"),
    )
    return "\n\n".join(f"# {name}\n{body or '(none)'}" for name, body in sections)


_JSON_ESCAPE = re.compile(r'\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4})|\\')


def _escape_stray_backslashes(text: str) -> str:
    """Double stray backslashes (e.g. \\s, \\d) without corrupting already-escaped pairs (e.g. \\\\d)."""
    return _JSON_ESCAPE.sub(lambda m: m.group(0) if len(m.group(0)) > 1 else r"\\", text)


def _decode_json_object(text: str):
    """Parse JSON from a model reply, tolerating leading prose or stray invalid regex escapes."""
    decoder = json.JSONDecoder()
    candidates = [text]
    for match in re.finditer(r"```(?:json)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE):
        candidates.append(match.group(1).strip())
    for cand in candidates:
        if not cand:
            continue
        try:
            obj, _ = decoder.raw_decode(cand)
            return obj
        except ValueError:
            pass
        # Fix unescaped backslashes (e.g. \s, \d, \w inside regex quotes) and retry.
        fixed = _escape_stray_backslashes(cand)
        if fixed != cand:
            try:
                obj, _ = decoder.raw_decode(fixed)
                return obj
            except ValueError:
                pass
        # Scan for the first JSON object or array after leading prose.
        for start in (m.start() for m in re.finditer(r"[\{\[]", cand)):
            snippet = cand[start:]
            for variant in (snippet, _escape_stray_backslashes(snippet)):
                try:
                    obj, _ = decoder.raw_decode(variant)
                    if isinstance(obj, (dict, list)):
                        return obj
                except ValueError:
                    continue
    raise ValueError("No valid JSON object or array")


def parse_findings(content: str | None) -> list[dict]:
    """Items judged wrong or unsure. Raises on an unusable answer."""
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Empty content")
    text = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", content.strip())
    result = _decode_json_object(text)
    items = result
    if isinstance(result, dict):
        items = result["problems"] if "problems" in result else result["items"]
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise ValueError("Missing items")
    return [
        {key: str(value)[:ITEM_CHARS] for key, value in item.items()}
        for item in items
        if str(item.get("verdict", "")).strip().lower() in ("wrong", "unsure")
    ][:MAX_ITEMS]


class Auditor:
    """Ask V Pro once, then V Flash if that fails and time allows.

    When V Pro did the work, only V Flash is asked. On the same cases it found the same mistakes
    in 17 to 45 seconds, V Pro needed 90 to 150, also with low reasoning effort.
    """

    def __init__(self, client, deadline: float, *, worker: str = "", clock=_monotonic):
        self.client = client
        self.deadline = deadline
        self.flash_only = worker.rsplit("/", 1)[-1] == AUDIT_MODEL
        self.clock = clock
        self.model: str | None = None
        self.records: list[dict] = []

    def take_records(self) -> list[dict]:
        records, self.records = self.records, []
        return records

    def _left(self) -> float:
        return self.deadline - self.clock() - AUDIT_RESERVE

    async def review(self, case: str) -> list[dict] | None:
        if self.flash_only:
            timeout = min(FLASH_TIMEOUT, self._left())
            if timeout < FLASH_MIN_TIMEOUT:
                return None
            return await self._ask_flash(case, timeout)
        timeout = min(AUDIT_TIMEOUT, self._left())
        if timeout >= AUDIT_MIN_TIMEOUT:
            findings = await self._ask(AUDIT_MODEL, case, timeout, reasoning_effort="medium")
            if findings is not None:
                return findings
        if self.deadline - self.clock() < FALLBACK_MIN_LEFT:
            return None
        return await self._ask_flash(case, FALLBACK_TIMEOUT)

    async def _ask_flash(self, case: str, timeout: float) -> list[dict] | None:
        thinking = {"extra_body": {"chat_template_kwargs": {"enable_thinking": True}}}
        return await self._ask(
            FALLBACK_MODEL, case, timeout, max_tokens=FLASH_MAX_TOKENS, **thinking
        )

    async def _ask(
        self, model: str, case: str, timeout: float, max_tokens: int = AUDIT_MAX_TOKENS, **thinking
    ) -> list[dict] | None:
        self.model = model
        messages = [
            {"role": "system", "content": AUDIT_PROMPT},
            {"role": "user", "content": case},
        ]
        for options in (thinking, {}):  # The second time only if the thinking was cut off.
            response, findings, error = None, None, None
            try:
                response, _ = await create_patiently(
                    self.client,
                    model=model,
                    messages=messages,
                    max_tokens=max_tokens,
                    stream=True,  # A long review is normal. Silence shows a request that hangs.
                    timeout=timeout,
                    spare=max(0, self._left() - timeout),
                    **options,
                )
                choice = response.choices[0] if response.choices else None
                content = choice.message.content if choice and choice.message else None
                if not isinstance(content, str) or not content.strip():
                    raise ValueError(
                        "Truncated empty content"
                        if choice and choice.finish_reason == "length"
                        else "Empty content"
                    )
                findings = parse_findings(content)
            except Exception as exc:  # noqa: BLE001 - the review is optional
                error = type(exc).__name__
            if response is not None:
                self.records.append({"response": response, "model": model, "error": error})
            more = thoughts(response) if response is not None and findings is None else []
            timeout = min(ANSWER_TIMEOUT, self._left())
            if not more or timeout < ANSWER_MIN_TIMEOUT:
                break
            messages = [*messages, *more]
        return findings


class AuditGate:
    """Holds the first state change, or finish, until the decisions were reviewed once."""

    def __init__(self, instruction: str, environment, auditor: Auditor, paths: list[str], *, desktop=None):
        self.instruction = instruction
        self.environment = environment
        self.auditor = auditor
        self.paths = paths
        self.desktop = desktop
        self.brief = ""  # The working rules the worker got, if any.
        self.second = None  # A SecondSolution. Its comparison replaces the review of a finished task.
        self.plan_requested = False
        self.done = False

    async def check(self, call, *, steps, documents, turns_left: int, extra: dict) -> str | None:
        """Feedback to send instead of running the call, or None to run it now."""
        if self.done:
            return None
        auditor = self.auditor
        started = auditor.clock()
        left = auditor.deadline - started
        if left < FALLBACK_MIN_LEFT or turns_left < AUDIT_MIN_TURNS:
            self.done = True
            extra["audit"] = {"status": "skipped"}
            return None
        finishing = call.function_name == "finish"
        saving_report = call.function_name == "save_report"
        if saving_report:
            report = call.arguments.get("report")
            if not isinstance(report, dict):
                return None  # Let Desktop._save_report report invalid arguments directly.
            try:
                payload = json.dumps(report, ensure_ascii=False, allow_nan=False)
            except ValueError:
                return None
            if len(payload.encode("utf-8")) > 65536:
                return None
            outputs: list[dict] | None = [{"path": "/app/output/answer.json", "size": len(payload), "text": payload}]
        elif self.desktop is not None and self.desktop.report_status is not None:
            saved = self.desktop.report_status
            outputs = [{"path": "/app/output/answer.json", "size": len(saved), "text": saved}] if saved else []
        else:
            outputs = await read_outputs(self.environment, self.paths, int(min(5, left)))
        if finishing and self.desktop is not None:
            done_log = self.desktop.done()
            if done_log:
                outputs = [*(outputs or []), {"path": "completed_ui_actions", "size": len(done_log), "text": done_log}]
        if finishing and self.second:
            feedback = await self.second.check(extra)
            if feedback is not None:
                self.done = True
                return feedback or None
        if not finishing and not saving_report and self.paths and outputs == [] and not self.plan_requested:
            self.plan_requested = True
            extra["audit"] = {"status": "plan_requested"}
            if self.desktop is not None and "save_report" in self.desktop.tools:
                return DESKTOP_PLAN_REQUEST
            return PLAN_REQUEST.format(path=", ".join(self.paths))
        self.done = True
        try:
            # On a screen a call holds only numbers of controls. The notes say what they stand for.
            notes = _notes(steps, call) if self.desktop is not None else ""
            case = build_case(self.instruction, documents, steps, outputs, call, self.brief, notes)
            findings = await auditor.review(case)
        except Exception:  # noqa: BLE001 - never lose the trial to the review
            findings = None
        status = "no_answer" if findings is None else "findings" if findings else "ok"
        extra["audit"] = {
            "status": status,
            "items": findings or [],
            "model": auditor.model,
            "seconds": round(auditor.clock() - started, 1),
        }
        if not findings:
            return None
        state = "Not finished yet." if finishing else "Not saved yet." if saving_report else "Not sent yet."
        action = (
            "call finish again"
            if finishing
            else "call save_report with the corrected report"
            if saving_report
            else "send the change again"
        )
        return _FINDINGS.format(
            state=state,
            action=action,
            items="\n".join(f"- {json.dumps(item, ensure_ascii=False)}" for item in findings),
        )


def is_state_change(call, *, web_post: bool, desktop=None) -> bool:
    if desktop is not None:
        return desktop.is_mutating_call(call)
    if call.function_name == "web_submit":
        return call.arguments.get("method", "POST") == "POST"
    return (
        web_post
        and call.function_name == "run_python"
        and "web_post(" in call.arguments.get("code", "")
    )
