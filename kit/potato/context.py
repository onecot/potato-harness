"""Build a smaller view of the history without editing the original observations."""

import json
from copy import deepcopy

from .outputs import output_note

RECENT_PAIRS = 5
OLD_TEXT_LIMIT = 500


def compact_result(result: dict) -> str:
    """Keep exit codes and short output previews for older shell calls."""
    for key in ("stdout", "stderr"):
        text = result.get(key, "")
        if len(text) > OLD_TEXT_LIMIT:
            result[key] = text[:300] + "\n[older output shortened]\n" + text[-150:]
    return json.dumps(result, ensure_ascii=False)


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


def request_messages(
    history: list[dict],
    turns_left: int,
    python_names: list[str] | None = None,
    missing: list[str] | None = None,
    *,
    planning: bool = False,
    desktop: bool = False,
) -> list[dict]:
    """Keep the task, all assistant calls and a matching result for each ID."""
    budget = f"\nYou have {turns_left} calls left including this one and finish."
    if turns_left == 1:
        budget = "\nOnly one action remains. Use it to complete the task."
    messages = history.copy()
    messages[0] = {**history[0], "content": history[0]["content"] + budget}

    # PDF instructions can still matter when the model writes the final files.
    documents_left = 2
    latest_plan = None
    seen_image = False
    recent_start = len(history) - 2 * RECENT_PAIRS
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
                messages[i] = deepcopy(message)
                messages[i]["tool_calls"][0]["function"]["arguments"] = json.dumps(
                    args, ensure_ascii=False
                )
            continue
        if message["role"] != "tool":
            continue
        content = message["content"]
        if isinstance(content, list):
            if seen_image and i < recent_start:
                messages[i] = {**message, "content": "Older image omitted. Reopen if needed."}
            seen_image = True
        elif content.startswith("{") and len(content) > OLD_TEXT_LIMIT:
            result = json.loads(content)
            if result.get("source") == "pdftotext" and documents_left:
                documents_left -= 1
            elif i < recent_start:
                messages[i] = {**message, "content": compact_result(result)}
    # The note belongs to this request only. Do not accumulate reminders in history.
    used = (len(history) - 2) // 2
    if desktop:
        note = ""
        if turns_left <= 4:
            note = "Verify saved changes on screen and any requested report. Do not repeat actions."
    else:
        note = output_note(missing, used, turns_left) or progress_note(used, turns_left)
    if planning:
        checklist = f"Your prior plan (unverified): {latest_plan}. " if latest_plan else ""
        note = (
            checklist + "Update plan from this result. Check pending items before finish. " + note
        ).strip()
    if python_names:
        available = ", ".join(python_names)
        note = (
            f"Already available in run_python: {available}. "
            "Reuse these names directly. Only redefine what needs fixing. " + note
        ).strip()
    last = messages[-1]
    # A sequence of different commands can still lead to the same error page.
    if (
        len(history) >= 8
        and isinstance(last["content"], str)
        and len(last["content"]) > 160
        and last["content"] == history[-3]["content"] == history[-5]["content"]
    ):
        note = (
            "The last three results are identical. Stop this approach. Use only links and IDs "
            "present in the task or observed pages. Move on to the next required input. " + note
        ).strip()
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
