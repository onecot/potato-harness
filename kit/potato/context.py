"""Build a smaller view of the history without editing the original observations."""

import json
import re
from copy import deepcopy

from .outputs import checkpoint_note, output_note, post_write_note
from .verify import MAX_RULE_CHARS, rule_documents
from .vision import compact_vision_facts

RECENT_PAIRS = 5
OLD_TEXT_LIMIT = 500
# Extended mode keeps results by size instead of a fixed number of calls. The budget
# leaves room in a 64K-token context for the prompt, tools, images and 8,192 output tokens.
EXTENDED_HISTORY_CHARS = 20_000
OLD_CODE_LIMIT = 1200
MAX_REQUEST_IMAGES = 12
_IMAGE_LABEL = re.compile(r"\[image: (.*?)(?: page (\d+))?\]")


def browser_images(history: list[dict]) -> set[int]:
    """Keep the latest transition and the document views before closing a tab."""
    selected = set()
    pinned = False
    for index in range(len(history) - 1, 2, -2):
        if not isinstance(history[index]["content"], list):
            continue
        if len(selected) < 2:
            selected.add(index)
        if not pinned and index + 2 < len(history):
            call = history[index + 1]["tool_calls"][0].get("function", {})
            if (
                call.get("name") == "press_key"
                and json.loads(call["arguments"]).get("key") == "Ctrl+W"
                and isinstance(history[index + 2]["content"], list)
            ):
                selected.add(index)
                # The top of a document often contains conditions or thresholds
                # that scroll out of view before its last section is read.
                start = index
                while start > 3:
                    action = history[start - 1]["tool_calls"][0].get("function", {})
                    if action.get("name") != "scroll" or not isinstance(history[start - 2]["content"], list):
                        break
                    start -= 2
                selected.add(start)
                pinned = True
    return selected


def _text_size(message: dict) -> int:
    size = len(message["content"]) if isinstance(message.get("content"), str) else 0
    return size + sum(
        len(call["function"]["arguments"]) for call in message.get("tool_calls") or []
    )


def extended_start(history: list[dict]) -> int:
    """Index of the oldest call kept in full. The latest pair always stays."""
    start, used = len(history), 0
    while start > 3:
        used += _text_size(history[start - 1]) + _text_size(history[start - 2])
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


def request_messages(
    history: list[dict],
    turns_left: int,
    python_names: list[str] | None = None,
    missing: list[str] | None = None,
    *,
    planning: bool = False,
    desktop: bool = False,
    browser: bool = False,
    report_status: str | None = None,
    form_views: tuple[int, ...] = (),
    checkpoint: bool = False,
    output_statuses: list[dict[str, str]] | None = None,
    structural_issues: list[str] | None = None,
    post_write_check: dict | None = None,
    delivery_planning: bool = False,
    delivery_focus: bool = False,
    extended: bool = False,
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
    images_sent = 0
    retained = browser_images(history) if browser else None
    if retained is not None:
        if turns_left == 1 and form_views:
            # The final report is about changes made in this session. A later
            # search result can include unrelated records in the same state.
            retained.clear()
        retained.update(form_views[-2:])
    image_start = len(history) - 2 * RECENT_PAIRS
    recent_start = extended_start(history) if extended else image_start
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
            if retained is not None:
                if i not in retained:
                    messages[i] = {**message, "content": "Older image omitted. Reopen if needed."}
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
        note = ""
        if browser and report_status is not None and (used >= 8 or turns_left <= 4):
            if report_status:
                saved = report_status if len(report_status) <= 800 else "(xem lần save_report thành công)"
                note = (
                    f"Báo cáo đã lưu lần gần nhất: {saved}. Nếu có kết quả mới, gọi lại "
                    "save_report với toàn bộ kết quả. Nếu đã đủ và khớp, gọi finish."
                )
            else:
                note = (
                    "Chưa ghi answer.json. Khi thấy thông báo thành công, gọi save_report ngay "
                    "với các kết quả đã xác minh. Không đoán. Nếu còn mục khác, cập nhật sau."
                )
                if turns_left <= 3:
                    note += " Sắp hết lượt. Ưu tiên ghi báo cáo ngay, không duyệt lại danh sách."
        elif turns_left <= 4:
            note = "Verify saved changes on screen and any requested report. Do not repeat actions."
    elif post_write_check is not None:
        note = post_write_note(post_write_check)
    elif checkpoint:
        note = checkpoint_note(output_statuses, structural_issues, used, turns_left)
    else:
        note = output_note(missing, used, turns_left) or progress_note(used, turns_left)
    if browser and form_views and report_status is not None:
        note += (
            " Đối chiếu mã, giá trị và trạng thái trên từng ảnh sau khi nút biến mất. "
            "Chỉ tính các mục chính bạn đã xử lý. Không lấy số ở dòng khác."
        )
        if turns_left == 1:
            note += (
                " Lượt cuối chỉ còn save_report và finish. Hãy ghi báo cáo theo đúng mẫu "
                "từ kết quả đã xác minh trong phiên này. Chỉ ghi các mục đã bấm lưu/xác nhận "
                "thành công và thấy trạng thái mới; không ghi mục mới mở xem hoặc chưa kịp lưu. "
                "Loại các mục đã xử lý từ trước, kể cả khi cùng nhóm. Nếu không đủ dữ kiện, "
                "dùng finish nêu rõ phần còn thiếu."
            )
        elif form_views[-1] == len(history) - 1:
            note = (
                "Kiểm tra ảnh vừa nhận. Nếu thấy trạng thái mới đã lưu, gọi save_report ngay "
                "theo mẫu đề bài, cộng dồn với báo cáo đã lưu trong phiên này. Nếu chưa rõ "
                "hoặc đây không phải kết quả thay đổi, gọi screenshot để tiếp tục. " + note
            )
    if planning:
        checklist = f"Your prior plan (unverified): {latest_plan}. " if latest_plan else ""
        guidance = (
            "Update a concise plan from verified results: requested deliverable/state change; "
            "necessary evidence remaining; actual write/readback path or missing prerequisite. "
            "If plan metadata is omitted, continue from the prior plan. "
            if delivery_planning
            else "Update plan from this result. Check pending items before finish. "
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
