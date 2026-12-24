"""Expose the HTTP reader only for tasks with an explicit session and origin."""

import json
import re
import shlex
from pathlib import Path

from harbor.environments.base import BaseEnvironment

from .web_reader import (
    BATCH_SECONDS,
    MAX_BATCH_FILE_BYTES,
    MAX_BATCH_URLS,
    origin,
)

WEB_GET = {
    "type": "function",
    "function": {
        "name": "web_get",
        "description": (
            "GET an absolute URL on a site named in the task, using its session cookie. "
            "For HTML, returns links, forms and table samples plus data_path for the "
            "complete page data as JSON. For attachments, returns a local file_path."
        ),
        "parameters": {
            "type": "object",
            "properties": {"url": {"type": "string", "maxLength": 4096}},
            "required": ["url"],
            "additionalProperties": False,
        },
    },
}

WEB_GET_BATCH = {
    "type": "function",
    "function": {
        "name": "web_get",
        "description": (
            "GET one or more absolute URLs on sites named in the task, using the session "
            "cookie. Pass url for one page, urls for an array, or file with an absolute container "
            f"path to a JSON list of URLs (max {MAX_BATCH_URLS} URLs per call). HTML items "
            "have data_path with links, forms, tables and page text; attachments have "
            "file_path. Batch calls save per-URL results to result_path and return compact "
            "counts and errors."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "maxLength": 4096},
                "urls": {
                    "type": "array",
                    "items": {"type": "string", "maxLength": 4096},
                    "minItems": 1,
                    "maxItems": MAX_BATCH_URLS,
                },
                "file": {
                    "type": "string",
                    "maxLength": 4096,
                    "description": "Absolute path in the container to a JSON list of URLs.",
                },
            },
            "anyOf": [{"required": ["url"]}, {"required": ["urls"]}, {"required": ["file"]}],
            "additionalProperties": False,
        },
    },
}

SCRIPT = Path(__file__).with_name("web_reader.py").read_text(encoding="utf-8")


def web_origins(instruction: str) -> tuple[tuple[str, str, int], ...]:
    if not re.search(r"/app/\.session(?![\w/-]|\.[\w.])", instruction):
        return ()
    allowed = set()
    for url in re.findall(r"https?://[^\s`<>\"'()]+", instruction):
        try:
            allowed.add(origin(url.rstrip(".,;")))
        except ValueError:
            continue
    return tuple(sorted(allowed))


async def _single_web_get(
    url: str,
    allowed: tuple[tuple[str, str, int], ...],
    environment: BaseEnvironment,
    timeout_sec: int,
) -> dict:
    try:
        if len(url) > 4096 or origin(url) not in allowed:
            return {"error": "Use an absolute URL on an origin named in the task."}
    except ValueError:
        return {"error": "Use an absolute HTTP(S) URL without credentials."}
    command = shlex.join(["python3", "-I", "-c", SCRIPT, url, json.dumps(allowed)])
    try:
        result = await environment.exec(command, timeout_sec=min(timeout_sec, 30))
        data = json.loads(result.stdout or "")
        if result.return_code == 0 and isinstance(data, dict):
            return {"source": "web_get", **data}
    except (ValueError, TimeoutError, RuntimeError):
        pass
    return {
        "error": "The page could not be read. Check the URL and try again if needed."
    }


async def web_get(
    url: str | list[str] | None,
    allowed: tuple[tuple[str, str, int], ...],
    environment: BaseEnvironment,
    timeout_sec: int,
    *,
    file: str | None = None,
    web_batch: bool = True,
) -> dict:
    if not web_batch:
        if file is not None or not isinstance(url, str):
            return {"error": "Batch web_get is disabled. Provide one absolute URL."}
        return await _single_web_get(url, allowed, environment, timeout_sec)
    if file is None and isinstance(url, str):
        return await _single_web_get(url, allowed, environment, timeout_sec)

    if url is None:
        urls: list[str] = []
    elif isinstance(url, str):
        urls = [url]
    elif isinstance(url, list):
        if not all(isinstance(item, str) for item in url):
            return {"error": "url must be a string or an array of URL strings."}
        urls = list(url)
    else:
        return {"error": "Provide url as a string or array, and/or file."}
    if file is not None and (
        not isinstance(file, str)
        or not file.startswith("/")
        or len(file) > 4096
        or "\x00" in file
    ):
        return {"error": "Use an absolute JSON list file path in the container."}
    if not urls and file is None:
        return {"error": "Provide a URL, a URL array, or a JSON list file."}
    if len(urls) > MAX_BATCH_URLS:
        return {"error": f"Too many URLs (max {MAX_BATCH_URLS} per batch)."}
    if sum(len(item.encode("utf-8")) for item in urls) > MAX_BATCH_FILE_BYTES:
        return {"error": "URLs in one batch exceed 64 KiB; split the batch."}

    budget = min(BATCH_SECONDS, timeout_sec - 1)
    if budget < 1:
        return {"error": "Not enough time left for a batch request."}
    payload = json.dumps({"urls": urls, "file": file}, ensure_ascii=False)
    command = shlex.join(
        [
            "python3",
            "-I",
            "-c",
            SCRIPT,
            "--batch",
            payload,
            json.dumps(allowed),
            str(budget),
        ]
    )
    try:
        result = await environment.exec(
            command, timeout_sec=min(timeout_sec, budget + 2)
        )
        data = json.loads(result.stdout or "")
        if result.return_code == 0 and isinstance(data, dict):
            return {"source": "web_get", **data}
    except (ValueError, TimeoutError, RuntimeError):
        pass
    return {
        "error": "The batch could not be read. Check the URLs and try again if needed."
    }
