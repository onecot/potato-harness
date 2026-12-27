"""Tool definitions, argument checks and execution in the Harbor task container."""

import asyncio
import base64
import binascii
import json
import re
import shlex
from contextlib import suppress
from copy import deepcopy
from pathlib import Path
from time import monotonic

import cv2
from harbor.environments.base import BaseEnvironment, ExecResult
from harbor.models.trajectories import (
    ContentPart,
    ImageSource,
    ObservationResult,
    ToolCall,
)
from openai.types.chat import ChatCompletion

from .context import (
    DOCUMENT_LABEL,
    DOCUMENT_LABELS,
    DOCUMENT_TEXT_MARKER,
    LIST_TEXT_MARKER,
    PAGE_TEXT_MARKER,
)
from .desktop import Desktop, Reply
from .documents import FULL_PIXELS, MAX_PATHS, READ_DOCUMENTS, DocumentReader, picture_url, slice_tall_png
from .pictures import MAX_FILE_BYTES, MAX_IMAGE_BYTES, as_jpeg, clear, decoded, sendable
from .python_session import PythonSession
from .web import (
    WEB_GET,
    WEB_GET_BATCH,
    WEB_GET_URLS,
    WEB_SUBMIT,
    WEB_SUBMIT_JSON,
    PageGuard,
    web_get,
    web_submit,
)

MAX_BATCH_IMAGES = 6  # Together at most MAX_IMAGE_BYTES.
ZOOM_SIDE = 1400  # Pixels of the longer side of an enlarged part.
MAX_ZOOM = 6
PAGE_SIDE = 2400  # Pixels of the longer side of a PDF page of which a part is enlarged.
PDF_CHARS = 8000
OUTPUT_CHARS = 2000
EXTENDED_OUTPUT_CHARS = 8000  # Used with --ak extended=true.

RUN_SHELL = {
    "type": "function",
    "function": {
        "name": "run_shell",
        "description": (
            "Run a fresh shell in the task container for commands. Packages cannot be installed. "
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
        "description": (
            "View PNG or JPEG files in the task container by absolute path. "
            "Use paths to view several images in one call, and regions to see enlarged parts of "
            "images or PDF pages, such as handwriting or small print. No code is needed to crop or enlarge."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "paths": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                    "maxItems": MAX_BATCH_IMAGES,
                    "description": "Use instead of path for several images.",
                },
                "regions": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"},
                            "box": {
                                "type": "array",
                                "items": {"type": "number"},
                                "minItems": 4,
                                "maxItems": 4,
                                "description": (
                                    "[left, top, right, bottom] as fractions of the width and height, "
                                    "such as [0, 0.4, 1, 0.55]."
                                ),
                            },
                            "page": {"type": "integer", "minimum": 1, "description": "Page of a PDF."},
                        },
                        "required": ["path", "box"],
                        "additionalProperties": False,
                    },
                    "minItems": 1,
                    "maxItems": MAX_BATCH_IMAGES,
                    "description": "Use instead of path for enlarged parts of one or several images.",
                },
            },
            "required": [],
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
            "For longer documents, pass next_offset as offset to continue reading. "
            "Scanned PDFs return page images directly. Use pages to see other pages."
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
                "page": {
                    "type": "integer",
                    "minimum": 1,
                    "description": "Optional 1-based page number to view as an image.",
                },
                "pages": {
                    "type": "array",
                    "items": {"type": "integer", "minimum": 1},
                    "minItems": 1,
                    "maxItems": MAX_BATCH_IMAGES,
                    "uniqueItems": True,
                    "description": "1-based page numbers to view as images in one call.",
                },
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    },
}
COPY_FILES = {
    "type": "function",
    "function": {
        "name": "copy_files",
        "description": (
            "Copy unchanged task input files to declared /app/output paths. "
            "Treat only copied or already_present item results as successful; read those outputs back "
            "and include them in task-defined relationships only."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "files": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 20,
                    "items": {
                        "type": "object",
                        "properties": {
                            "source": {"type": "string"},
                            "destination": {"type": "string"},
                        },
                        "required": ["source", "destination"],
                        "additionalProperties": False,
                    },
                }
            },
            "required": ["files"],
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
PLAN = "Short checklist before this action: verified, pending, conditions."
# Older pictures leave the request, so the facts read from them have to be written down.
DESKTOP_PLAN_LIMIT = 3000
DESKTOP_PLAN = (
    "New lines for your notes, because older pictures disappear. The harness keeps all earlier notes, so "
    "never repeat them. One line per rule or record, beginning with its name and a colon: each condition "
    "of the rules with limits, code and priority, and the rules of calculation; all records in scope; for "
    "each record the facts read, the decision and whether its saved status was seen. Leave plan out when "
    "nothing is new."
)


def tool_definitions(
    planning: bool,
    desktop: Desktop | None = None,
    *,
    web: bool = False,
    web_batch: bool = True,
    pdf_render: bool = True,
    file_copy: bool = False,
    output_paths: list[str] | None = None,
    web_forms: bool = True,
    documents: bool = False,
    web_python: bool = False,
) -> list[dict]:
    """Request a checklist alongside the action without spending a separate turn."""
    copy_enabled = file_copy and bool(output_paths) and desktop is None
    documents = documents and (desktop is None or desktop.local_files)
    if not planning and not desktop and not web and pdf_render and not copy_enabled and not documents:
        return TOOLS
    tools = TOOLS
    if desktop:
        # Keep the HTTP bearer file out of reach of general-purpose execution tools.
        local = TOOLS[:-1] if desktop.local_files else []
        tools = [*desktop.definitions(), *local, FINISH]
    elif web:
        forms = [WEB_SUBMIT_JSON if web_python else WEB_SUBMIT] if web_forms else []
        get = WEB_GET_BATCH if web_batch else WEB_GET
        tools = [*TOOLS[:-1], WEB_GET_URLS if web_python else get, *forms, FINISH]
    tools = deepcopy(tools)
    read_pdf_tool = next(
        (tool for tool in tools if tool["function"]["name"] == "read_pdf"), None
    )
    if read_pdf_tool and not pdf_render:
        read_pdf_tool["function"]["description"] = (
            "Extract a PDF in the container. Read the layout-preserving text in stdout. "
            "Use text_path in scripts for the complete UTF-8 text, including tables. "
            "For longer documents, pass next_offset as offset to continue reading."
        )
        for key in ("page", "pages"):
            read_pdf_tool["function"]["parameters"]["properties"].pop(key, None)
    if documents:
        after = next(i for i, t in enumerate(tools) if t["function"]["name"] == "read_pdf")
        reading = deepcopy(READ_DOCUMENTS)
        if web_python:
            reading["function"]["description"] += (
                " paths may also hold http(s) URLs of the task site: they are downloaded with the "
                "session cookie, and result_path maps each URL to its text."
            )
        tools.insert(after + 1, reading)
    if copy_enabled:
        tools.insert(-1, deepcopy(COPY_FILES))
    if not planning:
        return tools
    for tool in tools:
        function = tool["function"]
        if function["name"] != "finish":
            params = function["parameters"]
            params["properties"]["plan"] = {
                "type": "string",
                "description": DESKTOP_PLAN if desktop else PLAN,
                "minLength": 1,
                "maxLength": DESKTOP_PLAN_LIMIT if desktop else PLAN_LIMIT,
            }
            if not desktop:
                params.setdefault("required", []).append("plan")
    return tools


class ToolArgumentsError(ValueError):
    """A complete tool call that names no available tool or does not match its schema."""

    def __init__(self, call: ToolCall):
        super().__init__("Invalid tool arguments")
        self.call = call


def parse_call(
    response: ChatCompletion, *, planning: bool = False, desktop: Desktop | None = None,
    web: bool = False, web_batch: bool = True, pdf_render: bool = True,
    file_copy: bool = False, output_paths: list[str] | None = None,
    web_forms: bool = True, documents: bool = False, web_python: bool = False,
) -> ToolCall:
    """Validate the actual response before dispatching a tool."""
    if not response.choices:
        raise ValueError("Expected an answer")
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
    if web and web_forms and not desktop:
        # Seen with V Pro: a form request under the name of the tool used before, fields as JSON text.
        if name == "run_python" and "code" not in args and {"url", "fields"} <= args.keys():
            name = "web_submit"
        if name == "web_submit" and isinstance(args.get("fields"), str):
            with suppress(ValueError):
                fields = json.loads(args["fields"])
                args["fields"] = fields if isinstance(fields, dict) else args["fields"]
    if name == "view_image" and isinstance(args.get("regions"), list) and isinstance(args.get("path"), str):
        path = args.pop("path")  # Also seen: the path beside the regions, not in each of them.
        for region in args["regions"]:
            if isinstance(region, dict):
                region.setdefault("path", path)
    if desktop:
        name, args = desktop.tidy(name, args)
        if name == "finish":
            args.pop("plan", None)
    tool_call = ToolCall(tool_call_id=call.id, function_name=name, arguments=args)
    if desktop and desktop.accepts(name):
        # Desktop.run checks the arguments and the live screen, and returns recoverable errors.
        return tool_call
    if "plan" in args:
        plan = args["plan"]
        if (
            not planning
            or name == "finish"
            or not isinstance(plan, str)
            or not plan.strip()
            or len(plan) > (DESKTOP_PLAN_LIMIT if desktop else PLAN_LIMIT)
            or "\x00" in plan
        ):
            raise ToolArgumentsError(tool_call)
    if desktop and not desktop.local_files and name != "finish":
        raise ToolArgumentsError(tool_call)
    copy_enabled = file_copy and bool(output_paths) and desktop is None
    if name == "copy_files" and not copy_enabled:
        raise ToolArgumentsError(tool_call)
    if name in ("run_shell", "run_python", "view_image", "read_pdf", "copy_files") or (
        name == "web_get" and web and desktop is None
    ):
        if name == "web_get" and (web_batch or web_python):
            sources = {"url", "urls", "file"}
            allowed = sources | {"plan"} if planning else sources
            if set(args) - allowed or len(sources & args.keys()) != 1:
                raise ToolArgumentsError(tool_call)
            key = next(iter(sources & args.keys()))
            value = args[key]
            if key == "urls":
                if not isinstance(value, list) or not value or not all(
                    isinstance(item, str) and item.strip() and "\x00" not in item
                    for item in value
                ):
                    raise ToolArgumentsError(tool_call)
            elif not isinstance(value, str) or not value.strip() or "\x00" in value:
                raise ToolArgumentsError(tool_call)
        else:
            key = {
                "run_shell": "command", "run_python": "code", "web_get": "url",
                "copy_files": "files",
            }.get(name, "path")
            if name == "view_image":  # Passing two of them is rejected below.
                key = next((k for k in ("regions", "paths") if k in args), key)
            allowed = {key, "offset"} if name == "read_pdf" else {key}
            if name == "read_pdf" and pdf_render:
                allowed.update(("page", "pages"))
            if planning:
                # Some gateways omit required metadata. Keep a valid action and reuse
                # the last checklist rather than losing the entire trial.
                allowed.add("plan")
            if key not in args or set(args) - allowed:
                raise ToolArgumentsError(tool_call)
            if "offset" in args and (type(args["offset"]) is not int or args["offset"] < 0):
                raise ToolArgumentsError(tool_call)
            if "pages" in args and ("page" in args or not _valid_pages(args["pages"])):
                raise ToolArgumentsError(tool_call)
            value = args[key]
            if key == "paths":
                if not isinstance(value, list) or not 1 <= len(value) <= MAX_BATCH_IMAGES or not all(
                    isinstance(item, str) and item.strip() and "\x00" not in item for item in value
                ):
                    raise ToolArgumentsError(tool_call)
            elif key == "regions":
                if not isinstance(value, list) or not 1 <= len(value) <= MAX_BATCH_IMAGES or not all(
                    isinstance(item, dict) and set(item) - {"page"} == {"path", "box"}
                    and type(item.get("page", 1)) is int and item.get("page", 1) >= 1
                    and isinstance(item["path"], str) and item["path"].strip() and "\x00" not in item["path"]
                    and _valid_box(item["box"])
                    for item in value
                ):
                    raise ToolArgumentsError(tool_call)
            elif name == "copy_files":
                if (
                    not isinstance(value, list) or not 1 <= len(value) <= 20
                    or any(
                        not isinstance(item, dict)
                        or set(item) != {"source", "destination"}
                        or any(
                            not isinstance(item[k], str) or not item[k].strip() or "\x00" in item[k]
                            for k in ("source", "destination")
                        )
                        for item in value
                    )
                ):
                    raise ToolArgumentsError(tool_call)
            elif not isinstance(value, str) or not value.strip() or "\x00" in value:
                raise ToolArgumentsError(tool_call)
    elif name == "read_documents" and documents:
        allowed = {"paths"} | ({"plan"} if planning else set())
        paths = args.get("paths")
        if (
            set(args) - allowed
            or not isinstance(paths, list) or not 1 <= len(paths) <= MAX_PATHS
            or not all(
                isinstance(p, str) and "\x00" not in p
                and p.startswith(("/", "http://", "https://") if web_python else "/")
                for p in paths
            )
        ):
            raise ToolArgumentsError(tool_call)
    elif name == "web_submit" and web and web_forms and desktop is None:
        allowed = {"url", "fields", "method"} | ({"plan"} if planning else set())
        allowed |= {"json"} if web_python else set()
        url, fields = args.get("url"), args.get("fields")
        as_json = args.get("json", False)
        if (
            set(args) - allowed
            or not isinstance(url, str) or not url.strip() or "\x00" in url
            or not isinstance(fields, dict)
            or args.get("method", "POST") not in ("POST", "GET")
            or type(as_json) is not bool
            or (as_json and args.get("method", "POST") != "POST")
            or not as_json and not all(
                isinstance(item, (str, int, float))
                for value in fields.values()
                for item in (value if isinstance(value, list) else [value])
            )
        ):
            raise ToolArgumentsError(tool_call)
    elif name == "finish":
        if set(args) - {"reason"} or not isinstance(args.get("reason", ""), str):
            raise ToolArgumentsError(tool_call)
    else:
        raise ToolArgumentsError(tool_call)
    return tool_call


def _valid_box(box: object) -> bool:
    return (
        isinstance(box, list)
        and len(box) == 4
        and all(type(side) in (int, float) and side >= 0 for side in box)
        and box[0] < box[2]
        and box[1] < box[3]
    )


def _valid_pages(pages: object) -> bool:
    return (
        isinstance(pages, list)
        and 1 <= len(pages) <= MAX_BATCH_IMAGES
        and all(type(page) is int and page >= 1 for page in pages)
        and len(set(pages)) == len(pages)
    )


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
        missing = text[half:-half]
        return (
            f"{text[:half]}\n[truncated]\n{text[-half:]}\n[harness] Too long: {len(missing)} characters "
            f"({missing.count(chr(10)) + 1} lines) are missing at [truncated]. Print that part before you "
            "decide about anything in it, with fewer words for each item."
        )
    return text


async def view_image(
    path: str, environment: BaseEnvironment, timeout_sec: int, *, pdf_render: bool = True
) -> bytes | str:
    """Read bounded bytes through Harbor, or return a recoverable error for the model."""
    if not path.startswith("/"):
        return "Use an absolute image path in the task container."
    if path.lower().endswith(".pdf"):
        if pdf_render:
            return "Use read_pdf with pages=[1] to view PDF pages."
        return "Use read_pdf for text, or render a page with pdftoppm -png first."

    # Read one byte past the limit so an oversized image is never sent partially.
    quoted = shlex.quote(path)
    command = f"test -f {quoted} && head -c {MAX_FILE_BYTES + 1} -- {quoted} | base64 -w 0"
    result = await environment.exec(command, timeout_sec=timeout_sec)
    if result.return_code != 0 or not result.stdout:
        return "Cannot read the image. Check the file path and permissions."
    try:
        data = base64.b64decode(result.stdout.strip(), validate=True)
    except (ValueError, binascii.Error):
        return "Image transfer failed. Try saving the image as a new PNG."
    if len(data) > MAX_FILE_BYTES:
        return "This picture is larger than 40 MiB and cannot be shown."
    return sendable(data) or "This file is not a picture that can be shown (PNG, JPEG, WebP, BMP, GIF, TIFF)."


async def pdf_page(path: str, page: int, environment: BaseEnvironment, timeout_sec: int) -> bytes | str:
    """One PDF page as a picture, sharp enough to enlarge parts of it."""
    command = (
        f"d=$(mktemp -d /tmp/potato-page-XXXXXX) && pdftoppm -f {page} -l {page} -singlefile -scale-to {PAGE_SIDE} "
        f"-gray -jpeg -jpegopt quality=85 {shlex.quote(path)} $d/p >/dev/null 2>&1; "
        f"head -c {MAX_IMAGE_BYTES + 1} $d/p.jpg 2>/dev/null | base64 -w 0; rm -rf $d"
    )
    result = await environment.exec(command, timeout_sec=timeout_sec)
    with suppress(ValueError, binascii.Error):
        data = base64.b64decode((result.stdout or "").strip(), validate=True)
        if data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9"):
            return data
    return f"Cannot show page {page} of this PDF. Check the path and the page number."


def enlarged(image: bytes, box: list[float]) -> bytes | str:
    """A part of a picture, larger. The box holds fractions of its size, or pixels."""
    picture = decoded(image)
    if picture is None:
        return "Cannot decode the image."
    height, width = picture.shape[:2]
    if max(box) <= 1:
        box = [box[0] * width, box[1] * height, box[2] * width, box[3] * height]
    left, top, right, bottom = (int(round(side)) for side in box)
    part = picture[top : min(bottom, height), left : min(right, width)]
    if min(part.shape[:2], default=0) < 4:
        return f"This part is empty or too small. The image has {width} x {height} pixels."
    factor = min(MAX_ZOOM, ZOOM_SIDE / max(part.shape[:2]))
    if factor > 1:
        part = cv2.resize(part, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC)
    return as_jpeg(part)


async def view_regions(
    regions: list[dict], environment: BaseEnvironment, timeout_sec: int
) -> tuple[list[tuple[str, bytes]], list[dict]]:
    """Enlarged parts of images and PDF pages. Each picture is read once."""
    pictures = [
        (region["path"], region.get("page", 1) if region["path"].lower().endswith(".pdf") else 0)
        for region in regions
    ]
    deadline = monotonic() + timeout_sec
    files: dict[tuple[str, int], bytes | str] = {}
    for path, page in dict.fromkeys(pictures):
        left = int(deadline - monotonic())
        try:
            if left < 1:
                files[path, page] = "Time limit reached."
            elif page:
                files[path, page] = await pdf_page(path, page, environment, left)
            else:
                files[path, page] = await view_image(path, environment, left)
        except (RuntimeError, TimeoutError):
            files[path, page] = "Image read timed out or the container command failed."
    images, errors = [], []
    for region, (path, page) in zip(regions, pictures):
        box, part = region["box"], files[path, page]
        if isinstance(part, bytes):
            part = enlarged(part, box)
        if isinstance(part, str):
            errors.append({"path": path, "box": box, "error": part})
        else:
            images.append((f"[image: {path}{f' page {page}' if page else ''}] Enlarged part {box}", part))
    return images, errors


async def view_images(
    paths: list[str], environment: BaseEnvironment, timeout_sec: int, *, pdf_render: bool = True
) -> tuple[list[tuple[str, bytes]], list[dict]]:
    """Read several images under one size and time budget, reporting each failure."""
    images, errors, used = [], [], 0
    deadline = monotonic() + timeout_sec
    for path in paths:
        left = int(deadline - monotonic())
        if left < 1:
            errors.append({"path": path, "error": "Skipped: time limit reached."})
            continue
        try:
            image = await view_image(path, environment, left, pdf_render=pdf_render)
        except (RuntimeError, TimeoutError):
            image = "Image read timed out or the container command failed."
        if isinstance(image, str):
            errors.append({"path": path, "error": image})
            continue
        image = clear(image)
        if used + len(image) > MAX_IMAGE_BYTES:
            errors.append({"path": path, "error": "Omitted: total exceeds 4 MiB. View it separately."})
        else:
            used += len(image)
            images.append((f"[image: {path}]", image))
    return images, errors


# Run inside the task container. Keep text extraction and rendering in private /tmp paths.
_PDF_PROCESS = r"""
import base64, json, os, re, shutil, subprocess, sys, tempfile, time

source, offset, size, requested, render_enabled, seconds = sys.argv[1:]
offset, size, render_enabled = int(offset), int(size), render_enabled == "1"
deadline = time.monotonic() + int(seconds)
LIMIT = 4 * 1024 * 1024
text_path = None
window = ""
text_error = None
scanned = False
breaks = 0

def limit(seconds):
    return max(0.1, min(seconds, deadline - time.monotonic()))

if not requested and not shutil.which("pdftotext"):
    text_error = "pdftotext is not installed."
elif not requested:
    fd, text_path = tempfile.mkstemp(prefix="potato-pdf-", dir="/tmp")
    os.close(fd)
    try:
        result = subprocess.run(
            ["pdftotext", "-layout", "-enc", "UTF-8", source, text_path],
            capture_output=True, text=True, timeout=limit(20),
        )
        if result.returncode:
            text_error = result.stderr.strip()[:300] or "pdftotext failed."
            os.unlink(text_path)
            text_path = None
        else:
            with open(text_path, encoding="utf-8") as f:
                skip = offset
                while skip:
                    chunk = f.read(min(skip, 65536))
                    if not chunk:
                        break
                    skip -= len(chunk)
                window = f.read(size + 1)
            scanned = True
            with open(text_path, encoding="utf-8") as f:
                for chunk in iter(lambda: f.read(65536), ""):
                    breaks += chunk.count("\f")
                    scanned = scanned and not chunk.strip()
    except subprocess.TimeoutExpired:
        text_error = "pdftotext timed out."
        os.unlink(text_path)
        text_path = None

page_count = 0
if shutil.which("pdfinfo"):
    try:
        info = subprocess.run(["pdfinfo", source], capture_output=True, timeout=limit(5))
        found = re.search(rb"^Pages:\s+(\d+)", info.stdout, re.M)
        page_count = int(found.group(1)) if found else 0
    except subprocess.TimeoutExpired:
        pass
page_count = page_count or breaks

wanted = [int(n) for n in requested.split(",") if n]
if not wanted and render_enabled and scanned:
    wanted = list(range(1, min(page_count or 4, 4) + 1))

render = {"status": "not_requested"}
if wanted and not shutil.which("pdftoppm"):
    render = {"status": "unavailable", "diagnostic": "pdftoppm is not installed."}
elif wanted:
    folder = tempfile.mkdtemp(prefix="potato-pdf-render-", dir="/tmp")
    pages, errors, omitted, used = [], [], [], 0
    for page in wanted:
        prefix = os.path.join(folder, "page-%d" % page)
        image = prefix + ".jpg"
        status, detail = "failed", None
        if time.monotonic() >= deadline:
            status, detail = "timeout", "Skipped: time limit reached."
        else:
            try:
                result = subprocess.run(
                    ["pdftoppm", "-f", str(page), "-l", str(page), "-singlefile",
                     "-scale-to", "1600", "-gray", "-jpeg", "-jpegopt", "quality=80",
                     source, prefix],
                    capture_output=True, text=True, timeout=limit(20),
                )
                if result.returncode or not os.path.isfile(image):
                    detail = result.stderr.strip()[:240] or "pdftoppm produced no image."
                else:
                    with open(image, "rb") as f:
                        data = f.read(LIMIT + 1)
                    if not data.startswith(b"\xff\xd8\xff") or not data.endswith(b"\xff\xd9"):
                        detail = "pdftoppm did not produce a complete JPEG."
                    elif used + len(data) > LIMIT:
                        omitted.append(page)
                        os.unlink(image)
                        continue
                    else:
                        used += len(data)
                        pages.append({"page": page, "image_path": image,
                                      "data": base64.b64encode(data).decode("ascii")})
                        continue
            except subprocess.TimeoutExpired:
                status, detail = "timeout", "pdftoppm timed out."
        errors.append({"page": page, "status": status, "diagnostic": detail})
    if pages:
        render = {"status": "rendered", "pages": pages}
    elif errors:
        render = {"status": errors[0]["status"], "diagnostic": errors[0]["diagnostic"]}
    else:
        render = {"status": "failed", "diagnostic": "Rendered image exceeds 4 MiB."}
    render.update(errors=errors, omitted=omitted)
    if not pages:
        shutil.rmtree(folder, ignore_errors=True)
print(json.dumps({"text_path": text_path, "window": window, "scanned": scanned,
                  "page_count": page_count, "text_error": text_error,
                  "render": render}, ensure_ascii=False))
"""


def _render_fields(data: dict) -> tuple[dict, list[dict]]:
    """Split the renderer report into model-visible fields and the image bytes."""
    render = data.get("render", {})
    fields = {"page_count": data["page_count"]} if data.get("page_count") else {}
    images = []
    for item in render.get("pages", []):
        try:
            image = base64.b64decode(item["data"], validate=True)
        except (KeyError, TypeError, ValueError):
            continue
        images.append({"page": item["page"], "image_path": item["image_path"], "data": image})
    if len(images) == 1:
        fields.update(image_path=images[0]["image_path"], page=images[0]["page"])
    elif images:
        fields["rendered_pages"] = [
            {"page": item["page"], "image_path": item["image_path"]} for item in images
        ]
    if render.get("errors") and images:
        fields["page_errors"] = [
            {"page": e["page"], "diagnostic": e["diagnostic"]} for e in render["errors"]
        ]
    if render.get("omitted"):
        fields["omitted_pages"] = render["omitted"]
        fields["omitted_note"] = "Over the 4 MiB limit. Request these pages separately."
    if images:
        fields["images"] = images
    return fields, images


async def read_pdf(
    path: str, environment: BaseEnvironment, timeout_sec: int, offset: int = 0,
    page: int | None = None, *, pages: list[int] | None = None, render_enabled: bool = True,
) -> dict:
    """Keep text pagination intact and return page images for scans or requested pages."""
    if not path.startswith("/"):
        return {"error": "Use an absolute PDF path in the task container."}
    if page is not None and (type(page) is not int or page < 1):
        return {"error": "page must be a positive integer."}
    if pages is not None and (page is not None or not _valid_pages(pages)):
        return {"error": f"pages must be 1-{MAX_BATCH_IMAGES} unique positive integers, without page."}
    wanted = pages if pages is not None else [page] if page is not None else []
    if not render_enabled and wanted:
        return {"error": "Page rendering is disabled."}
    command = shlex.join([
        "python3", "-I", "-c", _PDF_PROCESS, path, str(offset), str(PDF_CHARS),
        ",".join(map(str, wanted)), "1" if render_enabled else "0",
        str(max(1, min(timeout_sec - 2, 45))),
    ])
    try:
        result = await environment.exec(command, timeout_sec=timeout_sec)
    except (RuntimeError, TimeoutError):
        return {"error": "PDF read timed out or the container command failed."}
    if result.return_code != 0:
        return {
            "error": "PDF extraction failed. Check the path and Poppler utilities.",
            "stderr": shell_output(result.stderr),
        }
    try:
        data = json.loads(result.stdout or "")
    except ValueError:
        return {"error": "PDF text transfer failed. Try pdftotext -layout with run_shell."}
    if not isinstance(data, dict):
        return {"error": "PDF text transfer failed."}
    text_path, window = data.get("text_path"), data.get("window", "")
    text_error, render = data.get("text_error"), data.get("render", {})
    fields, images = _render_fields(data)
    if text_error and not (wanted and images):
        return {
            "error": "PDF extraction failed. Check the path and pdftotext.",
            "stderr": shell_output(text_error),
        }
    if text_path is None:
        if not render_enabled and not wanted:
            return {"error": "No extractable text. Render with pdftoppm -png and use view_image."}
        return {
            "render_status": render.get("status"),
            **fields,
            **({"diagnostic": text_error or render.get("diagnostic")}
               if text_error or render.get("diagnostic") else {}),
        }
    scanned = data.get("scanned") or (not offset and len(window) <= PDF_CHARS and not window.strip())
    if scanned and not images:
        if not render_enabled:
            return {"error": "No extractable text. Render with pdftoppm -png and use view_image."}
        return {
            "error": "No extractable text.",
            "scanned": True,
            **fields,
            "render_status": render.get("status"),
            **({"diagnostic": render["diagnostic"]} if render.get("diagnostic") else {}),
        }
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
    if scanned:
        payload = {
            "source": "pdf_scan",
            "scanned": True,
            "usage": "No text layer. Read the page images below and note facts in Python variables.",
        }
        if data.get("page_count", 0) > len(images):
            payload["more_pages"] = "Call read_pdf with pages=[...] (up to 6) for other pages."
    elif len(window) > PDF_CHARS:
        payload["next_offset"] = offset + PDF_CHARS
    payload.update(fields)
    if not images and render.get("status") not in (None, "not_requested"):
        payload["render_status"] = render["status"]
        if render.get("diagnostic"):
            payload["render_diagnostic"] = render["diagnostic"]
    return payload


COPY_SOURCE_ROOT = "/app/files"
COPY_OUTPUT_ROOT = "/app/output"

_COPY_FILES_SCRIPT = r"""
import json, os, pathlib, re, stat, sys, tempfile

pairs = json.loads(sys.argv[1])
declared = json.loads(sys.argv[2])
inputs = json.loads(sys.argv[3])
output_root = sys.argv[4]
MAX_FILES, MAX_FILE_BYTES, MAX_TOTAL_BYTES = 20, 8 * 1024 * 1024, 24 * 1024 * 1024
results, seen, total = [], set(), 0

def parts(path):
    if not isinstance(path, str) or not path.startswith("/") or "\x00" in path:
        raise ValueError("absolute path required")
    bits = path.split("/")[1:]
    if not bits or any(bit in ("", ".", "..") for bit in bits):
        raise ValueError("non-canonical path")
    return bits

def no_symlink(path, allow_missing=False):
    current = "/"
    missing = False
    for bit in pathlib.PurePosixPath(path).parts[1:]:
        current = os.path.join(current, bit)
        try:
            info = os.lstat(current)
        except FileNotFoundError:
            if allow_missing:
                missing = True
                continue
            raise ValueError("path does not exist")
        if missing:
            continue
        if stat.S_ISLNK(info.st_mode):
            raise ValueError("symlink paths are not allowed")
    return current

def inside(path, root):
    return path == root or path.startswith(root.rstrip("/") + "/")

def allowed_path(path, declarations):
    for raw in declarations:
        is_dir = raw.endswith("/")
        root = raw.rstrip("/")
        parts(root)
        if (is_dir and path != root and inside(path, root)) or (not is_dir and path == root):
            return True
    return False

for index, item in enumerate(pairs):
    if index >= MAX_FILES:
        results.append({"source": str(item.get("source", "")), "destination": str(item.get("destination", "")), "status": "failed", "reason": "limit is 20 files"})
        continue
    src, dest = item.get("source"), item.get("destination")
    record = {"source": src, "destination": dest}
    try:
        src_parts = parts(src)
        parts(dest)
        output_base = output_root.rstrip("/")
        if not allowed_path(src, inputs):
            raise ValueError("source must be inside /app/files or explicitly declared as a task input")
        if any(bit.startswith(".") for bit in src_parts) or any(
            re.search(r"(^|[._-])(session|token|credentials?|secrets?|cookies?|passwords?|passwd|auth|authorization|api[._-]?key|private[._-]?key)([._-]|$)", bit.casefold())
            for bit in src_parts
        ):
            raise ValueError("hidden or authentication files are not allowed")
        if not inside(dest, output_base) or dest == output_base or not allowed_path(dest, declared):
            raise ValueError("destination is not a declared output path")
        canonical = os.path.normpath(dest)
        if canonical in seen:
            raise ValueError("duplicate destination")
        seen.add(canonical)
        no_symlink(src)
        info = os.stat(src, follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("source is not a regular file")
        if info.st_size > MAX_FILE_BYTES:
            raise ValueError("file exceeds 8 MiB")
        if total + info.st_size > MAX_TOTAL_BYTES:
            raise ValueError("copy budget exceeds 24 MiB")
        total += info.st_size
        source_fd = os.open(src, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(source_fd, "rb") as source:
            data = source.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES or len(data) != info.st_size:
            raise ValueError("source changed or exceeds size limit")
        parent = os.path.dirname(dest)
        base_parent = os.path.dirname(output_base)
        no_symlink(base_parent)
        current = base_parent
        for bit in pathlib.PurePosixPath(os.path.relpath(parent, base_parent)).parts:
            current = os.path.join(current, bit)
            try:
                os.mkdir(current)
            except FileExistsError:
                pass
            if stat.S_ISLNK(os.lstat(current).st_mode) or not os.path.isdir(current):
                raise ValueError("destination parent is not a directory")
        no_symlink(parent)
        try:
            existing = os.lstat(dest)
        except FileNotFoundError:
            existing = None
        if existing:
            if stat.S_ISLNK(existing.st_mode) or not stat.S_ISREG(existing.st_mode):
                raise ValueError("destination is not a regular file")
            with open(dest, "rb") as target:
                same = target.read(MAX_FILE_BYTES + 1) == data
            if same:
                record.update(status="already_present", bytes=len(data))
            else:
                raise ValueError("different destination already exists")
        else:
            fd, temp = tempfile.mkstemp(prefix=".potato-copy-", dir=parent)
            try:
                with os.fdopen(fd, "wb") as target:
                    target.write(data)
                    target.flush()
                    os.fsync(target.fileno())
                try:
                    os.link(temp, dest)
                except FileExistsError:
                    with open(dest, "rb") as target:
                        if target.read(MAX_FILE_BYTES + 1) == data:
                            record.update(status="already_present", bytes=len(data))
                        else:
                            raise ValueError("different destination already exists")
                else:
                    record.update(status="copied", bytes=len(data))
            finally:
                try:
                    os.unlink(temp)
                except FileNotFoundError:
                    pass
    except (OSError, ValueError, TypeError) as exc:
        record.update(status="failed", reason=str(exc)[:160] or "copy failed")
    results.append(record)
print(json.dumps({"results": results, "copied": sum(r["status"] == "copied" for r in results),
                  "already_present": sum(r["status"] == "already_present" for r in results),
                  "failed": sum(r["status"] == "failed" for r in results)}, ensure_ascii=False))
"""


async def copy_files(
    files: list[dict], environment: BaseEnvironment, timeout_sec: int,
    declared_outputs: list[str], *, declared_inputs: list[str] | None = None,
) -> dict:
    """Copy only ordinary task inputs into explicitly declared output paths."""
    if not isinstance(files, list) or not 1 <= len(files) <= 20:
        return {"error": "Provide between 1 and 20 source/destination pairs."}
    command = shlex.join([
        "python3", "-I", "-c", _COPY_FILES_SCRIPT,
        json.dumps(files, ensure_ascii=False), json.dumps(declared_outputs, ensure_ascii=False),
        json.dumps([f"{COPY_SOURCE_ROOT}/", *(declared_inputs or [])], ensure_ascii=False),
        COPY_OUTPUT_ROOT,
    ])
    try:
        result = await environment.exec(command, timeout_sec=min(timeout_sec, 10))
    except (RuntimeError, TimeoutError):
        return {"error": "File copy timed out or the container command failed."}
    try:
        payload = json.loads(result.stdout or "")
    except ValueError:
        payload = None
    if result.return_code or not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        return {"error": "File copy failed. No success was verified."}
    return payload


def execution_feedback(
    result: ExecResult, *, document: bool = False, limit: int = OUTPUT_CHARS
) -> str:
    """Apply the same output limits and redaction to both execution tools."""
    payload = {
        "return_code": result.return_code,
        "stdout": shell_output(result.stdout, limit=max(limit, 4000) if document else limit),
        "stderr": shell_output(result.stderr),
    }
    if document and payload["stdout"]:
        payload["source"] = "pdftotext"
    return json.dumps(payload, ensure_ascii=False)


def _image_part(image: bytes, target: Path) -> tuple[dict, ContentPart]:
    """Write one image for the trajectory and build its inline API part."""
    target.write_bytes(image)
    source = ImageSource(media_type=f"image/{target.suffix[1:]}", path=target.name)
    encoded = base64.b64encode(image).decode("ascii")
    url = f"data:{source.media_type};base64,{encoded}"
    return {"type": "image_url", "image_url": {"url": url}}, ContentPart(type="image", source=source)


def _extension(image: bytes) -> str:
    return "png" if image.startswith(b"\x89PNG") else "jpeg"


def image_feedback(
    image: bytes, logs_dir: Path, step_id: int, call_id: str, caption: str = ""
) -> tuple[list[dict], ObservationResult]:
    """Send the image inline, but store a relative file reference in the trajectory."""
    item, part = _image_part(image, logs_dir / f"step-{step_id}.{_extension(image)}")
    feedback, parts = [item], [part]
    if caption:
        parts.append(ContentPart(type="text", text=caption))
        feedback.append({"type": "text", "text": caption})
    return feedback, ObservationResult(source_call_id=call_id, content=parts)


DOCUMENT_TEXT = (
    f"{DOCUMENT_TEXT_MARKER} It saw a larger picture. Take the exact words, names and numbers from it. "
    "If you read an accent in another way, the reading that makes a usual word or a known name is right. "
    "Judge signatures, stamps and marks only by the picture:\n"
)
PAGE_TEXT = (
    f"{PAGE_TEXT_MARKER} Compare IDs, codes, dates and amounts with the picture; "
    "when matching or checking lists of long codes or numbers, verify them in calculate instead "
    "of comparing by eye:\n"
)


def _picture_urls(parts: list[tuple[int, bytes]], pixels: int = 0) -> list[str]:
    """The pictures in bands. Small ones grow, but all bands of a picture to at most this many pixels."""
    urls = []
    for _, image in parts:
        bands = slice_tall_png(image)
        for band in bands:
            urls.append(
                picture_url(band, pixels // len(bands)) or "" if pixels
                else "data:image/png;base64," + base64.b64encode(band).decode()
            )
    return urls


def _is_full_page_label(label: str) -> bool:
    tail = label.rsplit(": ", 1)[-1]
    return tail == "Current page" or tail.startswith("Current page, part ")


async def document_texts(pictures: list[tuple[str, bytes]], reader: DocumentReader) -> dict[int, str]:
    """The text of every document that a desktop step opened, by the number of its last picture."""
    documents: dict[str, list[tuple[int, bytes]]] = {}
    for number, (label, image) in enumerate(pictures, 1):
        if any(tag in label for tag in DOCUMENT_LABELS):
            documents.setdefault(label.split(", part ")[0], []).append((number, image))
    urls = [_picture_urls(parts, FULL_PIXELS) for parts in documents.values()]
    texts = await asyncio.gather(*map(reader.read_pictures, urls))
    return {parts[-1][0]: DOCUMENT_TEXT + text for parts, text in zip(documents.values(), texts) if text}


async def browser_texts(
    pictures: list[tuple[str, bytes]], reader: DocumentReader, *, skip_last_page: bool = False
) -> dict[int, str]:
    """Independent text transcriptions for both opened documents and newly read full browser pages."""
    groups: list[tuple[str, list[tuple[int, bytes]]]] = []
    by_key: dict[tuple[str, str], list[tuple[int, bytes]]] = {}
    for number, (label, image) in enumerate(pictures, 1):
        if any(tag in label for tag in DOCUMENT_LABELS):
            kind = "doc"
        elif _is_full_page_label(label):
            kind = "page"
        else:
            continue
        key = (kind, label.split(", part ")[0])
        if key not in by_key:
            by_key[key] = []
            groups.append((kind, by_key[key]))
        by_key[key].append((number, image))
    if skip_last_page:
        for idx in range(len(groups) - 1, -1, -1):
            if groups[idx][0] == "page":
                groups.pop(idx)
                break
    if not groups:
        return {}
    # The print of a page is sharp, and its size is known. Only files can have small print.
    urls = [_picture_urls(parts, FULL_PIXELS if kind == "doc" else 0) for kind, parts in groups]
    texts = await asyncio.gather(*map(reader.read_pictures, urls))
    out: dict[int, str] = {}
    for (kind, parts), text in zip(groups, texts):
        if text:
            prefix = DOCUMENT_TEXT if kind == "doc" else PAGE_TEXT
            out[parts[-1][0]] = prefix + text
    return out


LIST_TEXT = (
    f"{LIST_TEXT_MARKER} Compare them with your own reading. "
    "Where a date, name, number or sign differs, look at that row again before you decide:\n"
)


async def list_text(pictures: list[tuple[str, bytes]], desktop: Desktop, reader: DocumentReader) -> dict[int, str]:
    """The text of a list that a program window shows for the first time, attached to the window picture."""
    image = desktop.new_list()
    if image is None:
        return {}
    text = await reader.read_pictures(_picture_urls([(1, image)], FULL_PIXELS))
    if not text:
        return {}
    slot = next(
        (i for i, (lbl, _) in enumerate(pictures, 1) if lbl in ("Current window", "The window now")),
        len(pictures),
    )
    return {slot: LIST_TEXT + text}


def images_feedback(
    images: list[tuple[str, bytes]], summary: str, logs_dir: Path, step_id: int, call_id: str,
    texts: dict[int, str] | None = None,
) -> tuple[list[dict], ObservationResult]:
    """Send a summary and labelled images, one log file per image. texts: number of an image -> its text."""
    feedback, parts = [], []
    if summary:
        feedback.append({"type": "text", "text": summary})
        parts.append(ContentPart(type="text", text=summary))
    for number, (label, image) in enumerate(images, 1):
        suffix = f"-{number}" if len(images) > 1 else ""
        item, part = _image_part(image, logs_dir / f"step-{step_id}{suffix}.{_extension(image)}")
        feedback += [{"type": "text", "text": label}, item]
        parts += [ContentPart(type="text", text=label), part]
        if texts and number in texts:
            feedback.append({"type": "text", "text": texts[number]})
            parts.append(ContentPart(type="text", text=texts[number]))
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
    web_python: bool = False,
    web_post: bool = True,
    pdf_render: bool = True,
    declared_outputs: list[str] | None = None,
    declared_inputs: list[str] | None = None,
    vision=None,
    reader: DocumentReader | None = None,
    guard: PageGuard | None = None,
    output_limit: int = OUTPUT_CHARS,
) -> tuple[str | list[dict], ObservationResult]:
    """Return the API payload and its matching ATIF observation."""
    if desktop and desktop.accepts(call.function_name):
        args = {k: v for k, v in call.arguments.items() if k != "plan"}
        result = await desktop.run(call.function_name, args, environment, timeout_sec)
        if isinstance(result, Reply) and result.pictures:
            texts = None
            if reader:
                if desktop.kind == "http":
                    skip_last = call.function_name != "read_records" and desktop.page_already_transcribed()
                    texts = await browser_texts(result.pictures, reader, skip_last_page=skip_last)
                    if (
                        call.function_name != "read_records"
                        and not skip_last
                        and any(t.startswith(PAGE_TEXT_MARKER) for t in texts.values())
                    ):
                        desktop.mark_page_transcribed()
                else:
                    doc_t, list_t = await asyncio.gather(
                        document_texts(result.pictures, reader),
                        list_text(result.pictures, desktop, reader),
                    )
                    texts = dict(doc_t)
                    for idx, txt in list_t.items():
                        texts[idx] = f"{texts[idx]}\n\n{txt}" if idx in texts else txt
            return images_feedback(
                result.pictures, result.note, logs_dir, step_id, call.tool_call_id, texts
            )
        text = result.note if isinstance(result, Reply) else result
        return text, ObservationResult(source_call_id=call.tool_call_id, content=text)
    if call.function_name == "run_python":
        result = await python.run(call.arguments["code"], timeout_sec)
        feedback = execution_feedback(result, limit=output_limit)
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
        try:
            result = await environment.exec(command, timeout_sec=timeout_sec)
        except (RuntimeError, TimeoutError):
            result = ExecResult(
                return_code=124,
                stderr=f"No result within {timeout_sec} seconds. The command may still be running, or a part "
                "of it is done. Check the state before you go on. Never wait for input.",
            )
        document = command.lstrip().startswith("pdftotext ") and result.return_code == 0
        feedback = execution_feedback(result, document=document, limit=output_limit)
    elif call.function_name == "web_get" and web_origins and desktop is None:
        target = call.arguments.get("urls", call.arguments.get("url"))
        if web_python and isinstance(target, list) and len(target) == 1:
            target = target[0]  # One page keeps the richer single-page result.
        blocked = guard.before_read(target) if guard else None
        payload = {"error": blocked} if blocked else await web_get(
            target,
            web_origins,
            environment,
            timeout_sec,
            file=call.arguments.get("file"),
            web_batch=web_batch or web_python,
            web_python=web_python,
            web_post=web_post,
        )
        feedback = json.dumps(payload, ensure_ascii=False)
    elif call.function_name == "web_submit" and web_origins and desktop is None:
        payload = await web_submit(
            call.arguments["url"],
            call.arguments["fields"],
            web_origins,
            environment,
            timeout_sec,
            method=call.arguments.get("method", "POST"),
            log=web_python,
            as_json=call.arguments.get("json", False),
        )
        advice = guard.after_submit(call.arguments["url"]) if guard else None
        if advice and "error" not in payload:
            payload["next"] = advice
        feedback = json.dumps(payload, ensure_ascii=False)
    elif call.function_name == "read_documents" and reader is not None:
        payload = await reader.read(call.arguments["paths"], environment)
        feedback = json.dumps(payload, ensure_ascii=False)
    elif (
        call.function_name in ("read_pdf", "view_image")
        and reader is not None
        and "path" in call.arguments
        and (stored := await reader.stored_text(call.arguments, environment))
    ):
        feedback = json.dumps(stored, ensure_ascii=False)
    elif call.function_name == "read_pdf":
        payload = await read_pdf(
            call.arguments["path"], environment, timeout_sec,
            offset=call.arguments.get("offset", 0), page=call.arguments.get("page"),
            render_enabled=pdf_render,
            **({"pages": call.arguments["pages"]} if "pages" in call.arguments else {}),
        )
        images = payload.pop("images", [])
        feedback = json.dumps(payload, ensure_ascii=False)
        if images:
            path = call.arguments["path"]
            return images_feedback(
                [(f"[image: {path} page {item['page']}]", item["data"]) for item in images],
                feedback, logs_dir, step_id, call.tool_call_id,
            )
    elif call.function_name == "copy_files":
        payload = await copy_files(
            call.arguments["files"], environment, timeout_sec, declared_outputs or [],
            declared_inputs=declared_inputs,
        )
        feedback = json.dumps(payload, ensure_ascii=False)
    elif call.function_name == "view_image" and "path" not in call.arguments:
        if "regions" in call.arguments:
            images, errors = await view_regions(call.arguments["regions"], environment, timeout_sec)
        else:
            images, errors = await view_images(
                call.arguments["paths"], environment, timeout_sec, pdf_render=pdf_render
            )
        feedback = json.dumps({"errors": errors}, ensure_ascii=False) if errors else ""
        if images:
            return images_feedback(images, feedback, logs_dir, step_id, call.tool_call_id)
    elif call.function_name == "view_image":
        image = await view_image(call.arguments["path"], environment, timeout_sec, pdf_render=pdf_render)
        if isinstance(image, bytes):
            if vision is not None:
                facts = await vision.facts(image, call.arguments["path"])
                if facts is not None:
                    return facts, ObservationResult(
                        source_call_id=call.tool_call_id, content=facts
                    )
            return image_feedback(clear(image), logs_dir, step_id, call.tool_call_id)
        feedback = image
    else:
        raise ValueError("Expected an executable tool")
    return feedback, ObservationResult(source_call_id=call.tool_call_id, content=feedback)
