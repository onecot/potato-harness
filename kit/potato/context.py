"""Build a smaller view of the history without editing the original observations."""

import base64
import json
import re
import struct
from copy import deepcopy
from functools import lru_cache

from .outputs import checkpoint_note, output_note, post_write_note
from .verify import MAX_RULE_CHARS, rule_documents
from .vision import compact_vision_facts

RECENT_PAIRS = 5
OLD_TEXT_LIMIT = 500
# Extended mode keeps results by size instead of a fixed number of calls. The budget
# leaves room in a 64K-token context for the prompt, tools, images and 8,192 output tokens.
EXTENDED_HISTORY_CHARS = 20_000
# Documents have their own budget for some calls after they were read, so that the model does not print them again.
DOCUMENT_HISTORY_CHARS = 32_000
DOCUMENT_CALLS = 4
OLD_CODE_LIMIT = 1200
MAX_REQUEST_IMAGES = 12
# A desktop request keeps as many pictures as fit into this many tokens.
PICTURE_TOKENS = 10_000
DOCUMENT_TOKENS = 5_000  # The part for documents such as the rules, which are opened early.
DOCUMENT_LABEL = "Document that"
DOCUMENT_LABELS = (DOCUMENT_LABEL, "The whole document of this panel")
DOCUMENT_TEXT_MARKER = "The text of this document, read by another model."
PAGE_TEXT_MARKER = "The text of this page, read by another model."
LIST_TEXT_MARKER = "The rows of the list in this window, read by another model."
SCREEN_TEXT_MARKERS = (DOCUMENT_TEXT_MARKER, PAGE_TEXT_MARKER, LIST_TEXT_MARKER)
MAX_NOTES = 12_000  # Characters of all desktop notes together.
# The smallest form of a request, after the server refused the larger ones.
BARE_TASK_CHARS = 40_000
BARE_CHARS = 4000
PICTURE_REFUSED = "[The model server refused this picture. Read it another way, such as in smaller parts.]"
_IMAGE_LABEL = re.compile(r"\[image: (.*?)(?: page (\d+))?\]")


def picture_tokens(part: dict) -> int:
    """VNPT API v1.2: about one token per 1,024 pixels."""
    head = base64.b64decode(part["image_url"]["url"].split(",", 1)[1][:80_000])
    if head.startswith(b"\x89PNG"):
        width, height = struct.unpack(">II", head[16:24])
        return width * height // 1024 + 1
    at = 2  # A JPEG file names its size in the first frame header.
    while head[at : at + 1] == b"\xff" and at + 9 <= len(head):
        if 0xC0 <= head[at + 1] <= 0xCF and head[at + 1] not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack(">HH", head[at + 5 : at + 9])
            return width * height // 1024 + 1
        at += 2 + int.from_bytes(head[at + 2 : at + 4], "big")
    return 1500


def kept_pictures(history: list[dict]) -> set[tuple[int, int]]:
    """Places of the pictures to send: the latest result, then documents, then the newest ones."""
    places = []
    for i, message in enumerate(history):
        if isinstance(message.get("content"), list):
            label = ""
            for j, part in enumerate(message["content"]):
                if part["type"] == "image_url":
                    places.append((i, j, picture_tokens(part), any(tag in label for tag in DOCUMENT_LABELS)))
                label = part.get("text", "")
    if not places:
        return set()
    last = places[-1][0]
    kept = {(i, j): size for i, j, size, _ in places if i == last}
    room = DOCUMENT_TOKENS
    for i, j, size, document in places:
        if document and (i, j) not in kept and size <= room:
            kept[i, j] = size
            room -= size
    room = PICTURE_TOKENS - sum(kept.values())
    for i, j, size, _ in reversed(places):
        if (i, j) not in kept:
            room -= size
            if room < 0:
                break
            kept[i, j] = size
    return set(kept)


def _compact_screen_text(text: str) -> str:
    if len(text) <= OLD_TEXT_LIMIT:
        return text
    if text.startswith((PAGE_TEXT_MARKER, LIST_TEXT_MARKER)):
        return text[:300] + "\n[older page transcription shortened; use your notes]\n" + text[-150:]
    return text


def without_old_pictures(
    message: dict, index: int, kept: set[tuple[int, int]], *, compact_page_text: bool = False
) -> dict:
    parts = []
    for j, part in enumerate(message["content"]):
        if part["type"] == "image_url" and (index, j) not in kept:
            parts.append({"type": "text", "text": "[older picture removed; use your notes]"})
        elif compact_page_text and part["type"] == "text":
            parts.append({**part, "text": _compact_screen_text(part.get("text", ""))})
        else:
            parts.append(part)
    return {**message, "content": parts}


def _subject(line: str) -> str:
    """What a line of notes is about: the words before its first colon."""
    return re.sub(r"[\W_]+", " ", line.split(":", 1)[0][:80]).strip().lower()


@lru_cache(maxsize=256)
def joined_notes(plans: tuple[str, ...]) -> tuple[str, ...]:
    """The lines of all notes so far. A line that repeats most of an earlier one takes its place."""
    if not plans:
        return ()
    lines = list(joined_notes(plans[:-1]))
    for line in filter(None, map(str.strip, plans[-1].splitlines())):
        words = set(re.findall(r"\w+", line.lower()))
        for index, old in enumerate(lines):
            before = set(re.findall(r"\w+", old.lower()))
            if _subject(old) == _subject(line) and len(before & words) >= 0.6 * len(before):
                lines[index] = line
                break
        else:
            lines.append(line)
    while sum(map(len, lines)) > MAX_NOTES and len(lines) > 1:
        del lines[len(lines) // 3]  # The rules at the beginning and the latest facts matter most.
    return tuple(lines)


def _text_size(message: dict) -> int:
    content = message.get("content")
    if isinstance(content, str):
        size = len(content)
    elif isinstance(content, list):
        size = sum(len(part.get("text", "")) for part in content if part.get("type") == "text")
    else:
        size = 0
    return size + sum(
        len(call["function"]["arguments"]) for call in message.get("tool_calls") or []
    )


def extended_start(history: list[dict]) -> int:
    """Index of the oldest call kept in full. The latest pair always stays."""
    start, used, documents = len(history), 0, 0
    while start > 3:
        size = _text_size(history[start - 1]) + _text_size(history[start - 2])
        calls = history[start - 2].get("tool_calls") or [{}]
        reading = calls[0].get("function", {}).get("name") == "read_documents"
        if reading and len(history) - start <= 2 * DOCUMENT_CALLS and documents + size <= DOCUMENT_HISTORY_CHARS:
            documents += size
        else:
            used += size
        if used > EXTENDED_HISTORY_CHARS and start < len(history):
            break
        start -= 2
    return start


def compact_code(message: dict) -> dict:
    """Shorten long code in old calls. Arguments remain valid JSON for the API."""
    args = json.loads(message["tool_calls"][0]["function"]["arguments"])
    if not isinstance(args, dict):
        return message
    changed = False
    for key in ("code", "command"):
        text = args.get(key)
        if isinstance(text, str) and len(text) > OLD_CODE_LIMIT:
            args[key] = text[:700] + "\n# [older code shortened by harness]\n" + text[-300:]
            changed = True
    if not changed:
        return message
    message = deepcopy(message)
    message["tool_calls"][0]["function"]["arguments"] = json.dumps(args, ensure_ascii=False)
    return message


def compact_result(result: dict) -> str:
    """Keep exit codes and short output previews for older shell calls."""
    for key in ("rule_review", "hint"):
        result.pop(key, None)
    for key in ("stdout", "stderr"):
        text = result.get(key, "")
        if len(text) > OLD_TEXT_LIMIT:
            result[key] = text[:300] + "\n[older output shortened]\n" + text[-150:]
    return json.dumps(result, ensure_ascii=False)


def _action_signature(message: dict) -> tuple[str, str] | None:
    try:
        call = message["tool_calls"][0]["function"]
        arguments = json.loads(call["arguments"])
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    if not isinstance(arguments, dict):
        return None
    arguments.pop("plan", None)
    return call.get("name", ""), json.dumps(arguments, sort_keys=True, ensure_ascii=False)


def _failure_signature(content: object) -> tuple | None:
    if not isinstance(content, str):
        return None
    try:
        result = json.loads(content)
    except ValueError:
        return None
    if not isinstance(result, dict):
        return None
    if isinstance(result.get("error"), str) and result["error"].strip():
        return ("error", result["error"])
    if type(result.get("return_code")) is int and result["return_code"]:
        return ("return_code", result["return_code"], result.get("stderr", ""))
    if type(result.get("failed")) is int and result["failed"] > 0:
        return ("failed", result["failed"], json.dumps(result.get("errors", []), sort_keys=True))
    return None


def _repeated_failure(history: list[dict]) -> bool:
    if len(history) < 6 or history[-1]["role"] != "tool" or history[-3]["role"] != "tool":
        return False
    current_action = _action_signature(history[-2])
    previous_action = _action_signature(history[-4])
    current_failure = _failure_signature(history[-1]["content"])
    previous_failure = _failure_signature(history[-3]["content"])
    if not current_failure or not previous_failure:
        return False
    repeated = current_action == previous_action or current_failure == previous_failure
    if not repeated:
        return False
    # One hint per consecutive failure streak; further repeats do not grow the note.
    if len(history) >= 8:
        older_action = _action_signature(history[-6])
        older_failure = _failure_signature(history[-5]["content"])
        if older_failure and (
            older_action == current_action or older_failure == current_failure
        ):
            return False
    return True


def progress_note(used: int, left: int) -> str:
    if left == 1:
        return (
            "FINAL ACTION. No further calls. If files are still missing, use run_python or run_shell now "
            "to write the actual files at the requested paths. Printing results is insufficient."
        )
    if left <= 4:
        return (
            f"{left} actions left. Save the requested outputs to disk now. "
            "Verify saved files and completed actions before finish."
        )
    if used == 3 or used == 10:
        return (
            f"{left} actions left. Batch remaining reads and processing in run_python. "
            "Reuse existing variables and functions. Send only new or corrected code."
        )
    return ""


def omitted_images(content: list[dict], call: dict) -> str:
    """Name the files and pages already seen so they are not rendered again."""
    seen = {}
    for part in content:
        label = _IMAGE_LABEL.fullmatch(part.get("text", ""))
        if label:
            pages = seen.setdefault(label[1], [])
            if label[2]:
                pages.append(label[2])
    if not seen:
        try:
            path = json.loads(call["tool_calls"][0]["function"]["arguments"]).get("path")
        except (KeyError, IndexError, ValueError, AttributeError):
            path = None
        if not isinstance(path, str):
            return "Older image omitted. Reopen if needed."
        seen = {path: []}
    viewed = "; ".join(
        f"{path} pages {', '.join(pages)}" if pages else path for path, pages in seen.items()
    )
    return f"Older images omitted. Already viewed: {viewed}. Use your notes; reopen only if needed."


def plain_messages(history: list[dict], turns_left: int) -> list[dict]:
    """The task and the latest calls as they are, for the case that request_messages breaks."""
    first = f"{history[0]['content']}\nYou have {turns_left} calls left including this one and finish."
    return [{**history[0], "content": first}, history[1], *history[2:][-2 * RECENT_PAIRS:]]


def _text_only(content: list[dict]) -> str:
    return "\n".join(part.get("text", PICTURE_REFUSED) for part in content)


def drop_pictures(messages: list[dict]) -> None:
    """Take all pictures out of the history for good. The server refuses every request with one of them."""
    for message in messages:
        if isinstance(message.get("content"), list):
            message["content"] = _text_only(message["content"])


def bare_messages(messages: list[dict]) -> list[dict]:
    """A request without pictures and with the ends of long texts only."""
    bare = []
    for index, message in enumerate(messages):
        content = message.get("content")
        if isinstance(content, list):
            content = _text_only(content)
        limit = BARE_TASK_CHARS if index == 1 else BARE_CHARS
        if index and isinstance(content, str) and len(content) > limit:
            content = f"{content[: limit * 2 // 3]}\n[...]\n{content[-limit // 3 :]}"
        bare.append(message if content is None else {**message, "content": content})
    return bare


def request_messages(
    history: list[dict],
    turns_left: int,
    python_names: list[str] | None = None,
    missing: list[str] | None = None,
    *,
    planning: bool = False,
    desktop: bool = False,
    report_status: str | None = None,
    pressed: str = "",
    checkpoint: bool = False,
    output_statuses: list[dict[str, str]] | None = None,
    structural_issues: list[str] | None = None,
    post_write_check: dict | None = None,
    delivery_planning: bool = False,
    delivery_focus: bool = False,
    extended: bool = False,
    news: str = "",
    seconds_left: int | None = None,
) -> list[dict]:
    """Keep the task, all assistant calls and a matching result for each ID."""
    time_hint = f" (about {seconds_left}s remaining)" if seconds_left is not None else ""
    budget = f"\nYou have {turns_left} calls left{time_hint} including this one and finish."
    if turns_left == 1:
        budget = f"\nOnly one action remains{time_hint}. Use it to complete the task."
    messages = history.copy()
    messages[0] = {**history[0], "content": history[0]["content"] + budget}

    # PDF instructions can still matter when the model writes the final files.
    documents_left = 2
    latest_plan = None
    plans: list[str] = []
    seen_image = False
    images_sent = 0
    pictures = kept_pictures(history) if desktop else None
    image_start = len(history) - 2 * RECENT_PAIRS
    recent_start = extended_start(history) if extended else image_start
    if desktop and isinstance(history[1]["content"], list):
        messages[1] = without_old_pictures(history[1], 1, pictures, compact_page_text=1 < recent_start)
    for i in range(len(history) - 1, 1, -1):
        message = history[i]
        if planning and message["role"] == "assistant":
            # Walk backwards through validated calls. Replay only the newest checklist
            # next to the latest observation, leaving the trajectory and history intact.
            args = json.loads(message["tool_calls"][0]["function"]["arguments"])
            if "plan" in args:
                plan = args.pop("plan")
                if latest_plan is None:
                    latest_plan = plan
                if isinstance(plan, str):
                    plans.append(plan)
                messages[i] = deepcopy(message)
                messages[i]["tool_calls"][0]["function"]["arguments"] = json.dumps(
                    args, ensure_ascii=False
                )
            if extended and i < recent_start:
                messages[i] = compact_code(messages[i])
            continue
        if message["role"] != "tool":
            if extended and message["role"] == "assistant" and i < recent_start:
                messages[i] = compact_code(message)
            continue
        content = message["content"]
        if isinstance(content, list):
            count = sum(part.get("type") == "image_url" for part in content)
            if pictures is not None:
                messages[i] = without_old_pictures(
                    message, i, pictures, compact_page_text=i < recent_start
                )
            elif seen_image and (i < image_start or images_sent + count > MAX_REQUEST_IMAGES):
                messages[i] = {**message, "content": omitted_images(content, history[i - 1])}
            else:
                images_sent += count
            seen_image = True
        elif content.startswith("{") and len(content) > OLD_TEXT_LIMIT:
            result = json.loads(content)
            if result.get("source") == "pdftotext" and documents_left:
                documents_left -= 1
            elif i < recent_start and result.get("source") == "read_documents":
                summary = {
                    key: result[key]
                    for key in ("source", "result_path", "count", "usage")
                    if key in result
                }
                # The rules still matter at the end; other texts can be loaded from result_path.
                rules, kept = rule_documents(result), {}
                for path, text in rules.items():
                    if sum(map(len, kept.values())) + len(text) <= MAX_RULE_CHARS:
                        kept[path] = text
                summary["files"] = [
                    {key: item[key] for key in ("path", "kind", "pages")}
                    | ({"text": kept[item["path"]]} if item["path"] in kept else {})
                    for item in result.get("files", [])
                ]
                messages[i] = {**message, "content": json.dumps(summary, ensure_ascii=False)}
            elif i < recent_start and result.get("source") == "vision_facts":
                messages[i] = {
                    **message,
                    "content": compact_vision_facts(content, OLD_TEXT_LIMIT),
                }
            elif i < recent_start and result.get("source") == "web_submit":
                summary = {
                    key: result[key]
                    for key in (
                        "source", "url", "title", "http_status", "needs_confirmation",
                        "confirm_actions", "data_path", "outcome", "error",
                    )
                    if key in result
                }
                messages[i] = {**message, "content": json.dumps(summary, ensure_ascii=False)}
            elif i < recent_start and result.get("source") == "web_get" and (
                "data_path" in result or "result_path" in result
            ):
                summary = {
                    key: result[key]
                    for key in (
                        "source", "url", "title", "data_path", "result_path", "count", "ok", "failed"
                    )
                    if key in result
                }
                if app := result.get("app"):  # Still needed to read and change records.
                    summary["app"] = {
                        "scripts": app.get("scripts"),
                        "send": app.get("send"),
                        "lists": [item["url"] for item in app.get("lists", [])],
                    }
                messages[i] = {**message, "content": json.dumps(summary, ensure_ascii=False)}
            elif i < recent_start:
                messages[i] = {**message, "content": compact_result(result)}
    # The note belongs to this request only. Do not accumulate reminders in history.
    used = (len(history) - 2) // 2
    if desktop:
        notes_out = []
        if seconds_left is not None and seconds_left <= 180 and not pressed:
            notes_out.append(
                f"About {seconds_left}s left and no saved action is recorded yet. Start saving verified "
                "records in small batches now instead of waiting until every read is finished."
            )
        low_time = seconds_left is not None and seconds_left <= 120
        if report_status is not None and (used >= 8 or turns_left <= 4 or low_time):
            if report_status:
                saved = report_status if len(report_status) <= 1500 else "(see your last save_report)"
                notes_out.append(
                    f"Saved report: {saved}. If a result is missing or wrong, call save_report again with "
                    "the whole report matching only changes actually saved on screen. "
                    "Finish when every record in scope is done and reported."
                )
            else:
                reminder = (
                    "answer.json is not written yet. Call save_report as soon as all decisions are clear."
                )
                if turns_left <= 3 or (seconds_left is not None and seconds_left <= 90):
                    reminder += (
                        " Little time is left: call save_report now with only the results verified as saved on screen."
                    )
                notes_out.append(reminder)
        elif turns_left <= 4 or low_time:
            notes_out.append(
                "Few calls or little time left. Save verified records in small batches, verify them on screen, "
                "write any requested report matching only saved results, then finish."
            )
        note = " ".join(notes_out)
    elif post_write_check is not None:
        note = post_write_note(post_write_check)
    elif checkpoint:
        note = checkpoint_note(output_statuses, structural_issues, used, turns_left)
    else:
        note = output_note(missing, used, turns_left) or progress_note(used, turns_left)
    if planning:
        checklist = f"Your prior plan (unverified): {latest_plan}. " if latest_plan else ""
        guidance = (
            "Update a concise plan from verified results: requested deliverable/state change; "
            "necessary evidence remaining; actual write/readback path or missing prerequisite. "
            "If plan metadata is omitted, continue from the prior plan. "
            if delivery_planning
            else "Update plan from this result. Check pending items before finish. "
        )
        if desktop:
            notes = "\n".join(joined_notes(tuple(reversed(plans))))
            checklist = f"All your notes so far:\n{notes}\n" if notes else ""
            if pressed:
                checklist += (
                    f"Log of the harness, every button you pressed so far:\n{pressed}\n"
                    "Do not change these records again unless the screen shows that a change was not saved.\n"
                )
            guidance = (
                "Write in plan only what this result adds or corrects. These notes stay. "
                if notes else "Write your notes in plan. "
            )
        note = (checklist + guidance + note).strip()
    if python_names:
        available = ", ".join(python_names)
        note = (
            f"Already available in run_python: {available}. "
            "Reuse these names directly. Only redefine what needs fixing. " + note
        ).strip()
    if checkpoint and desktop:
        note = (note + " " + checkpoint_note(output_statuses, structural_issues, used, turns_left)).strip()
    last = messages[-1]
    if delivery_planning:
        if _repeated_failure(history):
            note = (
                "The same failed action or structured error recurred. Change approach; before any "
                "state-changing retry, read current state to confirm it did not succeed. " + note
            ).strip()
    elif (
        len(history) >= 8
        and isinstance(last["content"], str)
        and len(last["content"]) > 160
        and last["content"] == history[-3]["content"] == history[-5]["content"]
    ):
        note = (
            "The last three results are identical. Stop this approach. Use only links and IDs "
            "present in the task or observed pages. Move on to the next required input. " + note
        ).strip()
    if delivery_focus:
        note = (
            note + " Final-budget focus: use verified facts and the latest output/state checks above. "
            "Resolve only the decision-critical blocker; if evidence and authorization suffice, use "
            "the available write/save path and existing readback checks. Otherwise obtain only the "
            "missing prerequisite. Do not force finish or repeat an uncertain mutation."
        ).strip()
    note = f"{news} {note}".strip()
    if note and last["role"] == "tool":
        content = last["content"]
        if isinstance(content, list):
            content = [*content, {"type": "text", "text": note}]
        elif content.startswith("{"):
            content = json.dumps({**json.loads(content), "harness_note": note}, ensure_ascii=False)
        else:
            content = f"{content}\n{note}"
        messages[-1] = {**last, "content": content}
    return messages
