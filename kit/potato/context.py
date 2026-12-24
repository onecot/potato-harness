"""Build a smaller view of the history without editing the original observations."""

import json
from copy import deepcopy

from .outputs import output_note

RECENT_PAIRS = 5
OLD_TEXT_LIMIT = 500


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
    browser: bool = False,
    report_status: str | None = None,
    form_views: tuple[int, ...] = (),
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
    retained = browser_images(history) if browser else None
    if retained is not None:
        if turns_left == 1 and form_views:
            # The final report is about changes made in this session. A later
            # search result can include unrelated records in the same state.
            retained.clear()
        retained.update(form_views[-2:])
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
            omit = i not in retained if retained is not None else seen_image and i < recent_start
            if omit:
                messages[i] = {**message, "content": "Older image omitted. Reopen if needed."}
            seen_image = True
        elif content.startswith("{") and len(content) > OLD_TEXT_LIMIT:
            result = json.loads(content)
            if result.get("source") == "pdftotext" and documents_left:
                documents_left -= 1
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
