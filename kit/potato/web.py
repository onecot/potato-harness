"""Expose the HTTP reader only for tasks with an explicit session and origin."""

import base64
import json
import re
import shlex
import zlib
from copy import deepcopy
from pathlib import Path

from harbor.environments.base import BaseEnvironment

from .web_reader import (
    BATCH_SECONDS,
    MAX_BATCH_FILE_BYTES,
    MAX_BATCH_URLS,
    MAX_SUBMIT_BYTES,
    POST_LOG,
    SESSION_PATH,
    SITE_PATH,
    SITE_TEXTS,
    form_pairs,
    origin,
    resolve_url,
    unknown_outcome,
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

# With web_python on: a few pages to look at. Longer lists belong in run_python.
WEB_GET_PAGES = 5
WEB_GET_URLS = {
    "type": "function",
    "function": {
        "name": "web_get",
        "description": (
            f"Look at 1 to {WEB_GET_PAGES} pages on sites named in the task, using the session cookie. "
            "One URL returns its links, forms, table samples, text and data_path (complete page "
            "data as JSON), or file_path for an attachment. Several URLs return their page texts. "
            "To read more pages, call web_pages(urls) in run_python."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "urls": {
                    "type": "array",
                    "items": {"type": "string", "maxLength": 4096},
                    "minItems": 1,
                    "maxItems": WEB_GET_PAGES,
                },
            },
            "required": ["urls"],
            "additionalProperties": False,
        },
    },
}

WEB_SUBMIT = {
    "type": "function",
    "function": {
        "name": "web_submit",
        "description": (
            "Send a form to an absolute action URL on a site named in the task, using the "
            "session cookie (application/x-www-form-urlencoded, UTF-8; no file uploads). "
            "Include hidden fields; use an array for a repeated field. Sent exactly once. "
            "Returns status, visible text, forms and needs_confirmation."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "maxLength": 4096},
                "fields": {
                    "type": "object",
                    "additionalProperties": {
                        "anyOf": [
                            {"type": ["string", "number", "boolean"]},
                            {"type": "array", "items": {"type": "string"}},
                        ]
                    },
                },
                "method": {"type": "string", "enum": ["POST", "GET"]},
            },
            "required": ["url", "fields"],
            "additionalProperties": False,
        },
    },
}

# With web_python on: a form or a JSON body.
WEB_SUBMIT_JSON = deepcopy(WEB_SUBMIT)
WEB_SUBMIT_JSON["function"]["description"] += (
    " For a JSON API set json=true: fields is sent as the JSON body and the answer is returned."
)
WEB_SUBMIT_JSON["function"]["parameters"]["properties"].update(
    fields={"type": "object"}, json={"type": "boolean"}
)

SIMILAR_PAGE_CALLS = 3  # web_get calls for pages of one kind before the loop must move to code.


def page_shape(url: str) -> str:
    """The URL with record IDs, page numbers and dates replaced, to tell pages of one kind."""
    path = url.split("#")[0].split("://", 1)[-1].partition("/")[2]
    return re.sub(r"(?<![^/?&=;,])(?!v\d{1,2}(?:/|$))[^/?&=;,]*\d[^/?&=;,]*", "#", path)


LONG_TEXT = 40  # Characters. Shorter fields are the same in many different records.


class PageGuard:
    """Stops loops that open similar pages one call at a time, or the same pages again. One per trial."""

    def __init__(self):
        self.reads: dict[str, int] = {}
        self.submits: dict[str, int] = {}
        self.seen: set[str] = set()  # Read since the last change.
        self.refused: set[str] = set()
        self.sent: list[tuple[str, dict]] = []  # Forms with a longer text that a server has accepted.

    def note_sent(self, arguments: dict, result: dict) -> None:
        """Remember a form that was accepted at once, such as a letter."""
        fields, status = arguments.get("fields"), result.get("http_status")
        if (
            arguments.get("method", "POST") == "POST" and isinstance(fields, dict) and isinstance(status, int)
            and status < 400 and not result.get("error") and not result.get("needs_confirmation")
            and any(len(str(value)) >= LONG_TEXT for value in fields.values())
        ):
            self.sent.append((arguments["url"], {name: str(value) for name, value in fields.items()}))

    def sent_before(self, arguments: dict) -> str | None:
        """The reason not to send this form, or None. A form is named once: then it is sent."""
        fields = arguments.get("fields")
        if arguments.get("method", "POST") != "POST" or not isinstance(fields, dict):
            return None
        fields = {name: str(value) for name, value in fields.items()}
        for item in self.sent:
            url, before = item
            same = before.keys() & fields.keys()
            if (
                url == arguments.get("url") and all(before[name] == fields[name] for name in same)
                and any(len(before[name]) >= LONG_TEXT for name in same)
            ):
                self.sent.remove(item)
                return (
                    "Not sent: you have sent this same text before, and the server accepted it. A second time makes "
                    "a second letter or record. The page of a letter often does not show the answer to it: look at "
                    "the list page and its part with sent items. Repeat this call only if it is not there."
                )
        return None

    def changed(self) -> None:
        """Something was sent: every page can be different now."""
        self.seen.clear()
        self.refused.clear()

    def before_read(self, target) -> str | None:
        """The reason not to run this web_get, or None."""
        if isinstance(target, list) and len(target) > WEB_GET_PAGES:
            return (
                f"Not opened: web_get takes at most {WEB_GET_PAGES} URLs. In run_python call "
                "pages = web_pages(urls) (up to 200 URLs) with a list built in code from the rows "
                "of the list page. Do not type IDs by hand."
            )
        urls = {url for url in (target if isinstance(target, list) else [target]) if isinstance(url, str)}
        if urls and urls <= self.seen and not urls <= self.refused:
            self.refused |= urls
            return (
                "Not opened: you read this before and nothing was sent since, so it is the same. Use the "
                'data you have. How the site sends a change: web_code("<path part>") in run_python, or the '
                "forms of the page. If you must see it once more, repeat this call."
            )
        self.seen |= urls
        url = target[0] if isinstance(target, list) and target else target
        shape = page_shape(url) if isinstance(url, str) else ""
        if "#" not in shape:
            return None
        self.reads[shape] = self.reads.get(shape, 0) + 1
        if self.reads[shape] <= SIMILAR_PAGE_CALLS:
            return None
        return (
            f"Not opened: {SIMILAR_PAGE_CALLS} web_get calls already read pages like /{shape} . "
            "Do not open them call by call. In ONE run_python call read all the pages you still "
            "need: pages = web_pages(urls), with urls built in code from the list page, then "
            "extract the needed fields in a loop and print them compactly."
        )

    def after_submit(self, url: str) -> str | None:
        """Advice for the next similar change, or None."""
        self.changed()
        shape = page_shape(url)
        self.submits[shape] = self.submits.get(shape, 0) + 1
        if self.submits[shape] < SIMILAR_PAGE_CALLS:
            return None
        return (
            "Do the remaining changes of this kind in ONE run_python loop with "
            "web_post(url, fields), with json=True for a JSON API. When a result has "
            "needs_confirmation, send web_post(**r[\"confirm\"])."
        )


_SOURCE = Path(__file__).with_name("web_reader.py").read_bytes().replace(b"\r\n", b"\n")
# The reader travels as one exec argument (limit about 128 KB), so it is sent compressed.
_UNPACK = f"zlib.decompress(base64.b85decode({base64.b85encode(zlib.compress(_SOURCE, 9))!r}))"
SCRIPT = f"import base64,zlib\nexec(compile({_UNPACK},'web_reader','exec'))"


def page_setup(
    allowed: tuple[tuple[str, str, int], ...],
    *,
    post: bool = False,
    session_path: str = SESSION_PATH,
    log_path: str = POST_LOG,
) -> str:
    """Source that predefines web_pages, web_rows, web_code and maybe web_post in run_python."""
    # A module object keeps the reader's names out of the session and skips its main().
    origins = [list(item) for item in allowed]
    names = "web_pages, web_rows, web_code, _named_rows, _records" + (", web_post" if post else "")
    loaded = (
        "reader, reader.rows, module.code_search(), module.named_rows, "
        "lambda rows: module.records(rows, reader.read)"
    )
    if post:
        loaded += f", module.post_sender({origins!r}, {session_path!r}, {log_path!r})"
    return f"""def _load():
    import base64, types, zlib
    module = types.ModuleType("potato_web_reader")
    exec(compile({_UNPACK}, "web_reader", "exec"), module.__dict__)
    reader = module.page_reader({origins!r}, {session_path!r}, post={post})
    return {loaded}
{names} = _load()
del _load
"""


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
    web_python: bool = False,
    web_post: bool = True,
) -> dict:
    try:
        if len(url) > 4096 or origin(url) not in allowed:
            return {"error": "Use an absolute URL on an origin named in the task."}
    except ValueError:
        return {"error": "Use an absolute HTTP(S) URL without credentials."}
    extra = ["--pages"] if web_python else []
    if web_python and not web_post:
        extra.append("--no-post")
    command = shlex.join(
        ["python3", "-I", "-c", SCRIPT, url, json.dumps(allowed), *extra]
    )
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
    web_python: bool = False,
    web_post: bool = True,
) -> dict:
    if not web_batch:
        if file is not None or not isinstance(url, str):
            return {"error": "Batch web_get is disabled. Provide one absolute URL."}
        return await _single_web_get(
            url, allowed, environment, timeout_sec, web_python, web_post
        )
    if file is None and isinstance(url, str):
        return await _single_web_get(
            url, allowed, environment, timeout_sec, web_python, web_post
        )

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
    request = {"urls": urls, "file": file}
    if web_python:
        request["pages"] = True
        if not web_post:
            request["post"] = False
    payload = json.dumps(request, ensure_ascii=False)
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


async def map_site(
    url: str,
    allowed: tuple[tuple[str, str, int], ...],
    environment: BaseEnvironment,
    timeout_sec: int = 20,
) -> list[dict]:
    """Module lists and sample records of an HTML site; empty when unavailable."""
    command = shlex.join(["python3", "-I", "-c", SCRIPT, "--map", url, json.dumps(allowed)])
    try:
        result = await environment.exec(command, timeout_sec=timeout_sec)
        data = json.loads(result.stdout or "")
        if result.return_code == 0:
            return data["sections"]
    except Exception:  # The map is optional help.
        pass
    return []


async def read_site(
    url: str,
    allowed: tuple[tuple[str, str, int], ...],
    environment: BaseEnvironment,
    timeout_sec: int = 30,
    names: list[str] = (),
) -> dict | None:
    """Read the whole site into the container; a summary, or None when unavailable."""
    command = shlex.join(
        ["python3", "-I", "-c", SCRIPT, "--site", url, json.dumps(allowed), json.dumps(list(names))]
    )
    try:
        result = await environment.exec(command, timeout_sec=timeout_sec)
        data = json.loads(result.stdout or "")
        if result.return_code == 0 and data.get("lists"):
            return data
    except Exception:  # The site map is the fallback.
        pass
    return None


# Defines `site` when the harness has read the whole site.
SITE_SETUP = f"""def _load():
    import json
    try:
        with open({SITE_PATH!r}, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    try:
        with open({SITE_TEXTS!r}, encoding="utf-8") as f:
            texts = json.load(f)
    except (OSError, ValueError):
        texts = {{}}
    name_rows = globals().get("_named_rows")
    records = globals().get("_records")
    for name, rows in data.items():
        for row in rows:
            if name_rows and "_page" in row:
                name_rows(row["_page"])
            for file in row["_files"]:
                file["text"] = texts.get(file["url"]) or file["text"]
        if records:
            data[name] = records(rows)
    return data
_site = _load()
if _site is not None:
    site = _site
del _load, _site
"""


async def fetch_documents(
    urls: list[str],
    allowed: tuple[tuple[str, str, int], ...],
    environment: BaseEnvironment,
    timeout_sec: int = 20,
) -> list[dict]:
    """Download linked documents into the container: [{url, path}] or [{url, error}]."""
    command = shlex.join(
        ["python3", "-I", "-c", SCRIPT, "--fetch", json.dumps(urls), json.dumps(allowed)]
    )
    try:
        result = await environment.exec(command, timeout_sec=timeout_sec)
        data = json.loads(result.stdout or "")
        if result.return_code == 0:
            return data["files"]
    except Exception:  # The documents are optional help.
        pass
    return [{"url": url, "error": "download failed"} for url in urls]


async def web_submit(
    url: str,
    fields: dict,
    allowed: tuple[tuple[str, str, int], ...],
    environment: BaseEnvironment,
    timeout_sec: int,
    *,
    method: str = "POST",
    log: bool = False,
    as_json: bool = False,
) -> dict:
    """Run one form request in the container. A lost response is never retried."""
    try:
        if len(url) > 4096 or origin(url) not in allowed:
            return {"error": "Use an absolute URL on an origin named in the task."}
    except ValueError:
        return {"error": "Use an absolute HTTP(S) URL without credentials."}
    request = {"url": url, "fields": fields, "method": method}
    if as_json:
        request["json"] = True
    payload = json.dumps(request, ensure_ascii=False)
    if len(payload.encode("utf-8", errors="replace")) > MAX_SUBMIT_BYTES:
        return {"error": "Form data exceeds 64 KiB."}
    command = shlex.join(
        ["python3", "-I", "-c", SCRIPT, "--submit", payload, json.dumps(allowed)]
        + (["--log"] if log else [])
    )
    try:
        result = await environment.exec(command, timeout_sec=min(timeout_sec, 30))
        data = json.loads(result.stdout or "")
        if result.return_code == 0 and isinstance(data, dict):
            return {"source": "web_submit", **data}
    except (ValueError, TimeoutError, RuntimeError):
        pass
    return {"source": "web_submit", **unknown_outcome(url, "No result.")}


async def read_web_posts(
    environment: BaseEnvironment, offset: int, timeout_sec: int
) -> tuple[list[dict], int]:
    """web_post results logged since offset. A failed read is retried next time."""
    if timeout_sec < 1:
        return [], offset
    command = shlex.join(["python3", "-I", "-c", SCRIPT, "--posts", str(offset)])
    try:
        result = await environment.exec(command, timeout_sec=min(timeout_sec, 5))
        data = json.loads(result.stdout or "")
        if result.return_code == 0:
            return data["posts"], data["offset"]
    except Exception:  # Bookkeeping must never fail the turn.
        pass
    return [], offset


def compact_posts(posts: list[dict]) -> list[dict]:
    """What the trajectory keeps about each web_post."""
    records = []
    for post in posts[:50]:
        fields = post["fields"]
        if not isinstance(fields, dict):
            fields = {"body": fields}
        records.append(
            {
                "url": post["url"],
                "fields": {name: str(value)[:200] for name, value in list(fields.items())[:20]},
                "http_status": post["result"]["http_status"],
                "needs_confirmation": post["result"]["needs_confirmation"],
                **{key: post[key] for key in ("json", "error") if key in post},
            }
        )
    return records


def html_parsing_hint(code: str) -> str:
    """Point hand-written HTML parsing to the data web_get has already extracted."""
    if not re.search(r"re\.\w+\([^\n]*<|HTMLParser|BeautifulSoup|urllib\.request|requests\.get", code):
        return ""
    return (
        "web_get already parses pages: json.load(open(data_path)) has text, links, forms and "
        "tables as {headers, rows}, with every row kept. Prefer it over regex on HTML, which "
        "easily drops rows. Check the number of rows for records with several items."
    )


def track_confirmations(pending: list[dict], arguments: dict, result: dict) -> None:
    """Keep the list of submits that still wait for their confirmation step."""
    status = result.get("http_status")
    method = arguments.get("method", "POST")
    if arguments.get("json"):  # A JSON answer has no confirmation form.
        return
    if method != "POST" or not isinstance(status, int) or status >= 400:
        return
    url = resolve_url(arguments["url"], arguments["url"])
    sent = set(form_pairs(arguments["fields"]))
    # This submit completes the step whose confirmation form it replays. With several
    # operations sharing one action, the hidden values tell them apart.
    same_action = [item for item in pending if url in item["forms"]]
    done = [item for item in same_action if item["forms"][url] <= sent]
    # A form that posts back to the first URL looks the same as a new record. Do not guess.
    if not done and len(same_action) == 1 and url != same_action[0]["request"][0]:
        done = same_action
    done += [item for item in pending if item["request"] == (url, sent)]
    pending[:] = [item for item in pending if item not in done]
    if result.get("needs_confirmation"):
        forms = {
            form["action"]: {
                (field["name"], field.get("value", ""))
                for field in form["fields"]
                if field["type"].lower() == "hidden"
                and not re.search(r"csrf|token|^_", field["name"], re.IGNORECASE)
            }
            for form in result.get("forms", [])
            if form["action"] in result.get("confirm_actions", [])
        }
        pending.append({"request": (url, sent), "forms": forms})


def confirmation_issues(pending: list[dict], *, web_post: bool = False) -> list[str]:
    tool = "web_submit or web_post" if web_post else "web_submit"
    return [
        f"{tool} to {item['request'][0]} is still waiting for confirmation, so the change "
        f"is not applied. Submit the confirmation form ({', '.join(item['forms'])}) and verify "
        "with web_get, or correct the report."
        for item in pending
    ]
