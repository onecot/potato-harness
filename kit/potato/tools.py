"""Tool definitions, argument checks and execution in the Harbor task container."""

import base64
import binascii
import json
import re
import shlex
from copy import deepcopy
from pathlib import Path

from harbor.environments.base import BaseEnvironment, ExecResult
from harbor.models.trajectories import (
    ContentPart,
    ImageSource,
    ObservationResult,
    ToolCall,
)
from openai.types.chat import ChatCompletion

from .desktop import ACTIONS, Desktop
from .python_session import PythonSession
from .web import WEB_GET, WEB_GET_BATCH, web_get

MAX_IMAGE_BYTES = 4 * 1024 * 1024
PDF_CHARS = 8000

RUN_SHELL = {
    "type": "function",
    "function": {
        "name": "run_shell",
        "description": (
            "Run a fresh shell in the task container for commands and package installation. "
            "Use run_python for Python code that needs to keep state."
        ),
        "parameters": {
            "type": "object",
            "properties": {"command": {"type": "string"}},
            "required": ["command"],
            "additionalProperties": False,
        },
    },
}
RUN_PYTHON = {
    "type": "function",
    "function": {
        "name": "run_python",
        "description": (
            "Run Python 3 in the same task container. Imports, variables and functions persist "
            "across run_python calls. Send only new code. Use print() to see results. "
            "If a cell raises, earlier assignments may still exist."
        ),
        "parameters": {
            "type": "object",
            "properties": {"code": {"type": "string"}},
            "required": ["code"],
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
READ_PDF = {
    "type": "function",
    "function": {
        "name": "read_pdf",
        "description": (
            "Extract a PDF in the container. Read the layout-preserving text in stdout. "
            "Use text_path in scripts for the complete UTF-8 text, including tables. "
            "For longer documents, pass next_offset as offset to continue reading."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute PDF path in the container."},
                "offset": {
                    "type": "integer",
                    "minimum": 0,
                    "description": "Character offset, default 0.",
                },
            },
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
TOOLS = [RUN_SHELL, RUN_PYTHON, VIEW_IMAGE, READ_PDF, FINISH]
PLAN_LIMIT = 400


def tool_definitions(
    planning: bool,
    desktop: Desktop | None = None,
    *,
    web: bool = False,
    web_batch: bool = True,
) -> list[dict]:
    """Request a checklist alongside the action without spending a separate turn."""
    if not planning and not desktop and not web:
        return TOOLS
    tools = TOOLS
    if desktop:
        # Keep the HTTP bearer file out of reach of general-purpose execution tools.
        local = [] if desktop.backend.name == "http" else TOOLS[:-1]
        tools = [*desktop.definitions(), *local, FINISH]
    elif web:
        tools = [*TOOLS[:-1], WEB_GET_BATCH if web_batch else WEB_GET, FINISH]
    tools = deepcopy(tools)
    if not planning:
        return tools
    for tool in tools:
        function = tool["function"]
        if function["name"] != "finish":
            params = function["parameters"]
            params["properties"]["plan"] = {
                "type": "string",
                "description": "Short checklist before this action: verified, pending, conditions.",
                "minLength": 1,
                "maxLength": PLAN_LIMIT,
            }
            params.setdefault("required", []).append("plan")
    return tools


def parse_call(
    response: ChatCompletion, *, planning: bool = False, desktop: Desktop | None = None,
    web: bool = False, web_batch: bool = True,
) -> ToolCall:
    """Validate the actual response before dispatching a tool."""
    choice = response.choices[0]
    calls = choice.message.tool_calls or []
    if choice.finish_reason == "length" or len(calls) != 1:
        raise ValueError("Expected one complete tool call")
    call = calls[0]
    if call.type != "function" or not call.id:
        raise ValueError("Expected a function call with an ID")
    name = call.function.name
    args = json.loads(call.function.arguments)
    if not isinstance(args, dict):
        raise TypeError("Expected an object of tool arguments")
    if "plan" in args and (planning or name != "screenshot"):
        plan = args["plan"]
        if (
            not planning
            or name == "finish"
            or not isinstance(plan, str)
            or not plan.strip()
            or len(plan) > PLAN_LIMIT
            or "\x00" in plan
        ):
            raise ValueError("Invalid plan")
    if desktop and (name in ACTIONS or name in desktop.actions):
        # Desktop.run checks the live frame and returns recoverable errors.
        return ToolCall(tool_call_id=call.id, function_name=name, arguments=args)
    if desktop and desktop.backend.name == "http" and name != "finish":
        raise ValueError("Only desktop tools are available for this task")
    if name in ("run_shell", "run_python", "view_image", "read_pdf") or (
        name == "web_get" and web and desktop is None
    ):
        if name == "web_get" and web_batch:
            sources = {"url", "urls", "file"}
            allowed = sources | {"plan"} if planning else sources
            if set(args) - allowed or len(sources & args.keys()) != 1:
                raise ValueError(f"Invalid arguments for {name}")
            key = next(iter(sources & args.keys()))
            value = args[key]
            if key == "urls":
                if not isinstance(value, list) or not value or not all(
                    isinstance(item, str) and item.strip() and "\x00" not in item
                    for item in value
                ):
                    raise ValueError("Invalid urls")
            elif not isinstance(value, str) or not value.strip() or "\x00" in value:
                raise ValueError(f"Invalid {key}")
        else:
            key = {"run_shell": "command", "run_python": "code", "web_get": "url"}.get(name, "path")
            allowed = {key, "offset"} if name == "read_pdf" else {key}
            if planning:
                # Some gateways omit required metadata. Keep a valid action and reuse
                # the last checklist rather than losing the entire trial.
                allowed.add("plan")
            if key not in args or set(args) - allowed:
                raise ValueError(f"Invalid arguments for {name}")
            if "offset" in args and (type(args["offset"]) is not int or args["offset"] < 0):
                raise ValueError("Expected a non-negative integer offset")
            value = args[key]
            if not isinstance(value, str) or not value.strip() or "\x00" in value:
                raise ValueError(f"Invalid {key}")
    elif name == "finish":
        if set(args) - {"reason"} or not isinstance(args.get("reason", ""), str):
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
        return "Use read_pdf for text, or render a page with pdftoppm -png first."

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


# Run inside the task container. Only transfer one window and one lookahead character.
_PDF_WINDOW = """
import json, sys
path, offset, size = sys.argv[1:]
with open(path, encoding="utf-8") as f:
    skip = int(offset)
    while skip:
        chunk = f.read(min(skip, 65536))
        if not chunk:
            break
        skip -= len(chunk)
    print(json.dumps([path, f.read(int(size) + 1)], ensure_ascii=False))
"""


async def read_pdf(
    path: str, environment: BaseEnvironment, timeout_sec: int, offset: int = 0
) -> dict:
    """Keep the full extraction available to scripts without clipping the middle of a page."""
    if not path.startswith("/"):
        return {"error": "Use an absolute PDF path in the task container."}
    command = f"""
text=$(mktemp /tmp/potato-pdf-XXXXXXXX) || exit 1
pdftotext -layout -enc UTF-8 {shlex.quote(path)} "$text" || {{ rm -f "$text"; exit 1; }}
python3 -c {shlex.quote(_PDF_WINDOW)} "$text" {offset} {PDF_CHARS}
"""
    result = await environment.exec(command, timeout_sec=timeout_sec)
    if result.return_code != 0:
        return {
            "error": "PDF extraction failed. Check the path and pdftotext.",
            "stderr": shell_output(result.stderr),
        }
    try:
        text_path, window = json.loads(result.stdout or "")
    except ValueError:
        return {"error": "PDF text transfer failed. Try pdftotext -layout with run_shell."}
    if not offset and len(window) <= PDF_CHARS and not window.strip():
        return {"error": "No extractable text. Render with pdftoppm -png and use view_image."}
    payload = {
        "source": "pdftotext",
        "text_path": text_path,
        "stdout": shell_output(window[:PDF_CHARS], limit=PDF_CHARS),
        "usage": (
            f"In Python: text = open({text_path!r}, encoding='utf-8').read()\n"
            "For lookup tables, parse entries from this text in code. Never transcribe "
            "the table into a dictionary by hand. Check parsed entries against the source."
        ),
    }
    if len(window) > PDF_CHARS:
        payload["next_offset"] = offset + PDF_CHARS
    return payload


def execution_feedback(result: ExecResult, *, document: bool = False) -> str:
    """Apply the same output limits and redaction to both execution tools."""
    payload = {
        "return_code": result.return_code,
        "stdout": shell_output(result.stdout, limit=4000 if document else 2000),
        "stderr": shell_output(result.stderr),
    }
    if document and payload["stdout"]:
        payload["source"] = "pdftotext"
    return json.dumps(payload, ensure_ascii=False)


def image_feedback(
    image: bytes, logs_dir: Path, step_id: int, call_id: str, caption: str = ""
) -> tuple[list[dict], ObservationResult]:
    """Send the image inline, but store a relative file reference in the trajectory."""
    extension = "png" if image.startswith(b"\x89PNG") else "jpeg"
    target = logs_dir / f"step-{step_id}.{extension}"
    target.write_bytes(image)
    source = ImageSource(media_type=f"image/{extension}", path=target.name)
    parts = [ContentPart(type="image", source=source)]
    encoded = base64.b64encode(image).decode("ascii")
    url = f"data:{source.media_type};base64,{encoded}"
    feedback = [{"type": "image_url", "image_url": {"url": url}}]
    if caption:
        parts.append(ContentPart(type="text", text=caption))
        feedback.append({"type": "text", "text": caption})
    return feedback, ObservationResult(source_call_id=call_id, content=parts)


async def execute_tool(
    call: ToolCall,
    environment: BaseEnvironment,
    timeout_sec: int,
    logs_dir: Path,
    step_id: int,
    python: PythonSession,
    desktop: Desktop | None = None,
    *,
    web_origins: tuple[tuple[str, str, int], ...] = (),
    web_batch: bool = True,
) -> tuple[str | list[dict], ObservationResult]:
    """Return the API payload and its matching ATIF observation."""
    if desktop and (call.function_name in ACTIONS or call.function_name in desktop.actions):
        args = {k: v for k, v in call.arguments.items() if k != "plan"}
        result = await desktop.run(call.function_name, args, environment, timeout_sec)
        if isinstance(result, bytes):
            return image_feedback(
                result, logs_dir, step_id, call.tool_call_id, desktop.caption()
            )
        return result, ObservationResult(source_call_id=call.tool_call_id, content=result)
    if desktop and call.function_name in ("run_shell", "run_python"):
        desktop.invalidate()
    if call.function_name == "run_python":
        result = await python.run(call.arguments["code"], timeout_sec)
        feedback = execution_feedback(result)
    elif call.function_name == "run_shell":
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
        feedback = execution_feedback(result, document=document)
    elif call.function_name == "web_get" and web_origins and desktop is None:
        payload = await web_get(
            call.arguments.get("urls", call.arguments.get("url")),
            web_origins,
            environment,
            timeout_sec,
            file=call.arguments.get("file"),
            web_batch=web_batch,
        )
        feedback = json.dumps(payload, ensure_ascii=False)
    elif call.function_name == "read_pdf":
        payload = await read_pdf(
            call.arguments["path"], environment, timeout_sec, offset=call.arguments.get("offset", 0)
        )
        feedback = json.dumps(payload, ensure_ascii=False)
    elif call.function_name == "view_image":
        image = await view_image(call.arguments["path"], environment, timeout_sec)
        if isinstance(image, bytes):
            return image_feedback(image, logs_dir, step_id, call.tool_call_id)
        feedback = image
    else:
        raise ValueError("Expected an executable tool")
    return feedback, ObservationResult(source_call_id=call.tool_call_id, content=feedback)
