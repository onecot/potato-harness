"""Tool definitions, argument checks and execution in the Harbor task container."""

import base64
import binascii
import json
import re
import shlex
from pathlib import Path

from harbor.environments.base import BaseEnvironment
from harbor.models.trajectories import (
    ContentPart,
    ImageSource,
    ObservationResult,
    ToolCall,
)
from openai.types.chat import ChatCompletion

MAX_IMAGE_BYTES = 4 * 1024 * 1024

RUN_SHELL = {
    "type": "function",
    "function": {
        "name": "run_shell",
        "description": (
            "Run a script in the task container. Batch related reads in one command. "
            "For longer work use a heredoc to save a Python script in /tmp and run it."
        ),
        "parameters": {
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
            "additionalProperties": False,
        },
    },
}
VIEW_IMAGE = {
    "type": "function",
    "function": {
        "name": "view_image",
        "description": "View a PNG or JPEG in the task container. Provide an absolute file path.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
            "additionalProperties": False,
        },
    },
}
FINISH = {
    "type": "function",
    "function": {
        "name": "finish",
        "description": "Stop the agent after completing and checking the task.",
        "parameters": {
            "type": "object",
            "properties": {
                "reason": {"type": "string", "description": "Brief completion summary."}
            },
            "additionalProperties": False,
        },
    },
}
TOOLS = [RUN_SHELL, VIEW_IMAGE, FINISH]


def parse_call(response: ChatCompletion) -> ToolCall:
    """Validate the actual response before dispatching either tool."""
    choice = response.choices[0]
    calls = choice.message.tool_calls or []
    if choice.finish_reason == "length" or len(calls) != 1:
        raise ValueError("Expected one complete tool call")
    call = calls[0]
    if call.type != "function" or not call.id:
        raise ValueError("Expected a function call with an ID")
    name = call.function.name
    args = json.loads(call.function.arguments)
    if name in ("run_shell", "view_image"):
        key = "command" if name == "run_shell" else "path"
        if not isinstance(args, dict) or set(args) != {key}:
            raise ValueError(f"{name} expects only {key}")
        value = args[key]
        if not isinstance(value, str) or not value.strip() or "\x00" in value:
            raise ValueError(f"Invalid {key}")
    elif name == "finish":
        if (
            not isinstance(args, dict)
            or set(args) - {"reason"}
            or not isinstance(args.get("reason", ""), str)
        ):
            raise ValueError("finish only accepts an optional text reason")
    else:
        raise ValueError("Unknown tool")
    return ToolCall(tool_call_id=call.id, function_name=name, arguments=args)


def shell_output(text: str | None, limit: int = 2000) -> str:
    """Avoid replaying binary dumps and session cookies on every turn."""
    if not text:
        return ""
    if "\x00" in text and "\ufffd" in text:
        return "[Binary output omitted. Parse the file in code or use view_image for images.]"
    if re.fullmatch(r"(?i)session=[^;\s]+", text.strip()):
        return "session=[redacted] Use the cookie file directly in the container. Do not print it."
    text = re.sub(r"(?i)\bsession=[^;\s]+", "session=[redacted]", text)
    if len(text) > limit:
        half = limit // 2
        return text[:half] + "\n[truncated]\n" + text[-half:]
    return text


async def view_image(path: str, environment: BaseEnvironment, timeout_sec: int) -> bytes | str:
    """Read bounded bytes through Harbor, or return a recoverable error for the model."""
    if not path.startswith("/"):
        return "Use an absolute image path in the task container."
    if path.lower().endswith(".pdf"):
        return "Use pdftotext -layout with run_shell, or render a page with pdftoppm -png first."

    # Read one byte past the limit so an oversized image is never sent partially.
    quoted = shlex.quote(path)
    command = f"test -f {quoted} && head -c {MAX_IMAGE_BYTES + 1} -- {quoted} | base64 -w 0"
    result = await environment.exec(command, timeout_sec=timeout_sec)
    if result.return_code != 0 or not result.stdout:
        return "Cannot read the image. Check the file path and permissions."
    try:
        data = base64.b64decode(result.stdout.strip(), validate=True)
    except (ValueError, binascii.Error):
        return "Image transfer failed. Try saving the image as a new PNG."
    if len(data) > MAX_IMAGE_BYTES:
        return "Image exceeds 4 MiB. Crop or resize it with run_shell and try again."
    if data.startswith(b"\x89PNG\r\n\x1a\n") and data.endswith(b"IEND\xaeB`\x82"):
        return data
    if data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9"):
        return data
    return "Expected a complete PNG or JPEG. Convert the file with run_shell first."


async def execute_tool(
    call: ToolCall, environment: BaseEnvironment, timeout_sec: int, logs_dir: Path, step_id: int
) -> tuple[str | list[dict], ObservationResult]:
    """Return the API payload and its matching ATIF observation."""
    if call.function_name == "run_shell":
        command = call.arguments["command"]
        if re.fullmatch(r"""\s*cat\s+['"]?[^\s'"]*/\.session['"]?\s*""", command) or (
            command.lstrip().startswith("curl ")
            and re.search(r"""(?:-b|--cookie)\s+['"]?[^\s'"]*/\.session['"]?(?:\s|$)""", command)
        ):
            feedback = json.dumps(
                {
                    "error": (
                        "Use the raw cookie string directly in the request. Never print it. "
                        'For example: curl -sS -b "$(cat /app/.session)" "$URL" '
                        "with the authorized URL and file from the task."
                    )
                }
            )
            return feedback, ObservationResult(source_call_id=call.tool_call_id, content=feedback)
        # Encoded dumps bypass the text filter. Keep the cookie in the task container.
        if ".session" in command and re.search(r"\b(?:xxd|od|hexdump|base64)\b", command):
            feedback = json.dumps(
                {"error": "Do not dump session files. Read the cookie inside your request script."}
            )
            return feedback, ObservationResult(source_call_id=call.tool_call_id, content=feedback)
        result = await environment.exec(command, timeout_sec=timeout_sec)
        document = command.lstrip().startswith("pdftotext ") and result.return_code == 0
        payload = {
            "return_code": result.return_code,
            "stdout": shell_output(result.stdout, limit=4000 if document else 2000),
            "stderr": shell_output(result.stderr),
        }
        if document and payload["stdout"]:
            payload["source"] = "pdftotext"
        feedback = json.dumps(payload, ensure_ascii=False)
    elif call.function_name == "view_image":
        image = await view_image(call.arguments["path"], environment, timeout_sec)
        if isinstance(image, bytes):
            # Send the image inline to VNPT, but keep only a file reference in trajectory.json.
            extension = "png" if image.startswith(b"\x89PNG") else "jpeg"
            target = logs_dir / f"step-{step_id}.{extension}"
            target.write_bytes(image)
            source = ImageSource(media_type=f"image/{extension}", path=target.name)
            observation = ObservationResult(
                source_call_id=call.tool_call_id,
                content=[ContentPart(type="image", source=source)],
            )
            encoded = base64.b64encode(image).decode("ascii")
            url = f"data:{source.media_type};base64,{encoded}"
            return [{"type": "image_url", "image_url": {"url": url}}], observation
        feedback = image
    else:
        raise ValueError("Expected an executable tool")
    return feedback, ObservationResult(source_call_id=call.tool_call_id, content=feedback)
