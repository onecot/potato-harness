"""Standard-library HTTP reader executed inside a Track 2 task container."""

import http.client
import json
import mimetypes
import re
import signal
import sys
import tempfile
import unicodedata
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from time import monotonic
from urllib.parse import quote, urldefrag, urlencode, urljoin, urlsplit, urlunsplit

MAX_BYTES = 16 * 1024 * 1024
MAX_BATCH_URLS = 25
MAX_BATCH_FILE_BYTES = 64 * 1024
MAX_BATCH_BYTES = 32 * 1024 * 1024
BATCH_SECONDS = 20
MAX_SUBMIT_BYTES = 64 * 1024
SUBMIT_TEXT_CHARS = 3000
CONFIRM_WORDS = re.compile(r"xác nhận|\bconfirm(ation)?\b", re.IGNORECASE)
DONE_WORDS = re.compile(r"(đã|được) xác nhận|thành công|success|confirmed", re.IGNORECASE)
SESSION_PATH = "/app/.session"
PAGE_TEXT_CHARS = 3000  # One page, when the web_python option is on.
BATCH_TEXT_CHARS = 6000  # All inline texts of one batch together.
MAX_SESSION_URLS = 200
SESSION_SECONDS = 40
FILE_TYPES = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "text/csv": ".csv",
    "application/json": ".json",
    "text/plain": ".txt",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
}


class WebReadError(ValueError):
    """An error safe to show without exposing HTTP internals."""


def origin(url: str) -> tuple[str, str, int]:
    if any(c.isspace() or ord(c) < 32 or c == "\\" for c in url):
        raise ValueError("Invalid URL characters.")
    parsed = urlsplit(url)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port == 0
    ):
        raise ValueError("Use an absolute HTTP(S) URL without credentials.")
    return (
        parsed.scheme,
        parsed.hostname,
        parsed.port or (443 if parsed.scheme == "https" else 80),
    )


def clean(parts: list[str]) -> str:
    return " ".join("".join(parts).split())


def resolve_url(base: str, reference: str) -> str:
    """Resolve HTML links and encode Unicode and spaces for an HTTP request line."""
    return quote(urljoin(base, reference.strip()), safe=":/?#[]@!$&'()*+,;=%")


class Page(HTMLParser):
    """Extract static HTML in document order, with table rows ready for Python."""

    def __init__(self, url: str):
        super().__init__(convert_charrefs=True)
        self.base = url
        self.base_seen = False
        self.title = []
        self.text = []
        self.inside_title = False
        self.hidden = None
        self.links = []
        self.link = None
        self.forms = []
        self.form = None
        self.select = None
        self.option = None
        self.textarea = None
        self.headings = []
        self.heading = None
        self.tables = []
        self.stack = []

    def handle_starttag(self, tag, attrs):
        attrs = {key: value or "" for key, value in attrs}
        if self.hidden:
            return
        if tag in ("script", "style", "template"):
            self.hidden = tag
        elif tag == "title":
            self.inside_title = True
        elif tag in ("h1", "h2", "h3"):
            self.heading = []
            self.headings.append(self.heading)
        elif tag == "base" and not self.base_seen and "href" in attrs:
            self.base = resolve_url(self.base, attrs["href"])
            self.base_seen = True
        elif tag == "a" and "href" in attrs:
            self.handle_endtag("a")
            self.link = {"href": attrs["href"], "parts": []}
        elif tag == "form":
            self.form = {
                "action": attrs.get("action", ""),
                "method": attrs.get("method", "get").upper(),
                "fields": [],
            }
            self.forms.append(self.form)
        elif self.form is not None and tag in ("input", "button", "select", "textarea"):
            if attrs.get("name") and "disabled" not in attrs:
                field = {
                    "name": attrs["name"],
                    "type": attrs.get(
                        "type", {"input": "text", "button": "submit"}.get(tag, tag)
                    ),
                }
                if "value" in attrs and field["type"].lower() != "password":
                    field["value"] = attrs["value"]
                if "checked" in attrs:
                    field["checked"] = True
                if tag == "select":
                    field["options"] = []
                    self.select = field
                elif tag == "textarea":
                    self.textarea = (field, [])
                self.form["fields"].append(field)
        elif tag == "option" and self.select is not None:
            self.handle_endtag("option")
            self.option = (attrs.get("value"), "selected" in attrs, [])
        elif tag == "table":
            table = {"headers": [], "rows": []}
            self.tables.append(table)
            self.stack.append((table, [], []))
        elif self.stack and tag in ("tr", "td", "th"):
            if tag == "tr":
                self.handle_endtag("tr")
            else:
                self.handle_endtag("td")
                self.stack[-1][2].append((tag, []))
        if tag in ("br", "p", "div", "tr", "li", "td", "th", "h1", "h2", "pre"):
            self.handle_data(" ")

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden:
                self.hidden = None
            return
        if tag in ("textarea", "form") and self.textarea is not None:
            field, parts = self.textarea
            field["value"] = "".join(parts)
            self.textarea = None
        if tag in ("h1", "h2", "h3"):
            self.heading = None
        if tag == "title":
            self.inside_title = False
        elif tag == "a" and self.link is not None:
            self.links.append(
                {"text": clean(self.link["parts"]), "href": self.link["href"]}
            )
            self.link = None
        elif tag in ("option", "select", "form"):
            if self.option is not None and self.select is not None:
                value, selected, parts = self.option
                label = clean(parts)
                self.select["options"].append(
                    {
                        "text": label,
                        "value": label if value is None else value,
                        "selected": selected,
                    }
                )
                self.option = None
            if tag in ("select", "form"):
                self.select = None
            if tag == "form":
                self.form = None
        elif self.stack and tag in ("td", "th", "tr", "table"):
            table, row, cells = self.stack[-1]
            if cells:
                row.extend(cells)
                cells.clear()
            if tag in ("tr", "table") and row:
                values = [clean(parts) for _, parts in row]
                if (
                    all(kind == "th" for kind, _ in row)
                    and not table["rows"]
                    and not table["headers"]
                ):
                    table["headers"] = values
                else:
                    table["rows"].append(values)
                row.clear()
            if tag == "table":
                self.stack.pop()
        if tag in ("p", "div", "tr", "li", "h1", "h2", "pre"):
            self.handle_data("\n")

    def handle_data(self, value):
        if self.hidden:
            return
        if self.inside_title:
            self.title.append(value)
            return
        self.text.append(value)
        if self.textarea is not None:
            self.textarea[1].append(value)
        if self.heading is not None:
            self.heading.append(value)
        if self.link is not None:
            self.link["parts"].append(value)
        if self.stack and self.stack[-1][2]:
            self.stack[-1][2][-1][1].append(value)
        if self.option is not None:
            self.option[2].append(value)

    def snapshot(self, url: str) -> dict:
        self.handle_endtag("a")
        while self.stack:
            self.handle_endtag("table")
        for link in self.links:
            link["url"] = resolve_url(self.base, link.pop("href"))
        for form in self.forms:
            action = form["action"]
            form["action"] = resolve_url(self.base, action) if action else url
        return {
            "url": url,
            "title": clean(self.title),
            "text": "\n".join(
                filter(
                    None, (clean([line]) for line in "".join(self.text).splitlines())
                )
            ),
            "links": self.links,
            "forms": self.forms,
            "tables": self.tables,
        }


def fetch(
    url: str,
    allowed: set[tuple[str, str, int]],
    cookie: str,
    *,
    max_bytes: int = MAX_BYTES,
    deadline: float | None = None,
):
    _, _, url, headers, data = _request(
        url, allowed, cookie, max_bytes=max_bytes, deadline=deadline
    )
    return url, headers, data


def _request(
    url: str,
    allowed: set[tuple[str, str, int]],
    cookie: str,
    *,
    method: str = "GET",
    body: bytes | None = None,
    check_status: bool = True,
    max_bytes: int = MAX_BYTES,
    deadline: float | None = None,
):
    """Return (status, final method, url, headers, data). Never resends on failure."""
    for _ in range(6):
        target = origin(url)
        if target not in allowed:
            raise WebReadError(
                "URL or redirect is outside the origins named in the task."
            )
        scheme, host, port = target
        parsed = urlsplit(url)
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        timeout: float | int = 12
        if deadline is not None:
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise WebReadError("Batch time limit reached.")
            timeout = min(12.0, remaining)
        connect = (
            http.client.HTTPSConnection
            if scheme == "https"
            else http.client.HTTPConnection
        )
        connection = connect(host, port, timeout=timeout)
        try:
            if body is None:
                connection.request(method, path, headers={"Cookie": cookie})
            else:
                content_type = "application/x-www-form-urlencoded; charset=utf-8"
                connection.request(
                    method,
                    path,
                    body=body,
                    headers={"Cookie": cookie, "Content-Type": content_type},
                )
            with connection.getresponse() as response:
                location = response.getheader("Location")
                if response.status in (301, 302, 303, 307, 308) and location:
                    url = urldefrag(resolve_url(url, location)).url
                    # 307/308 keep the method and body; the others continue as GET.
                    if response.status < 307:
                        method, body = "GET", None
                    if deadline is not None and monotonic() >= deadline:
                        raise WebReadError("Batch time limit reached.")
                    continue
                if check_status and not 200 <= response.status < 300:
                    raise WebReadError(
                        f"HTTP {response.status}. Check the URL and the session."
                    )
                data = response.read(max_bytes + 1)
                if len(data) > max_bytes:
                    if max_bytes >= MAX_BYTES:
                        raise WebReadError(
                            "Response exceeds 16 MiB. Try a more selective page."
                        )
                    raise WebReadError(
                        "Response exceeds the remaining batch byte limit. Read this URL alone."
                    )
                return response.status, method, url, response.headers, data
        finally:
            connection.close()
    raise WebReadError("Too many redirects.")


def save(data: bytes, suffix: str) -> str:
    with tempfile.NamedTemporaryFile(
        prefix="potato-web-", suffix=suffix, delete=False
    ) as file:
        file.write(data)
        return file.name


def preview(snapshot: dict, text_chars: int = 900) -> dict:
    links = list(
        {(link["text"], link["url"]): link for link in snapshot["links"]}.values()
    )
    return {
        "title": snapshot["title"][:180],
        "text": snapshot["text"][:text_chars],
        "links": [
            {"text": link["text"][:100], "url": link["url"]}
            for link in links[:18]
            if len(link["url"]) <= 500
        ],
        "link_count": len(links),
        "forms": [
            {
                "method": form["method"],
                "action": form["action"],
                "field_names": [field["name"][:80] for field in form["fields"][:30]],
            }
            for form in snapshot["forms"][:5]
            if len(form["action"]) <= 500
        ],
        "form_count": len(snapshot["forms"]),
        "tables": [
            {
                "headers": [cell[:100] for cell in table["headers"][:18]],
                "row_count": len(table["rows"]),
                "sample": [
                    [cell[:90] for cell in row[:18]] for row in table["rows"][:3]
                ],
            }
            for table in snapshot["tables"][:4]
        ],
        "table_count": len(snapshot["tables"]),
    }


def redact(document: dict, cookie: str) -> str:
    """JSON text with the session cookie removed; the app may echo it in HTML."""
    encoded = json.dumps(document, ensure_ascii=False)
    secrets = {cookie}
    for pair in cookie.split(";"):
        name, separator, value = pair.strip().partition("=")
        if separator and value:
            secrets.add(name + "=" + value)
            if len(value) >= 8:
                secrets.add(value)
    for value in sorted(secrets, key=len, reverse=True):
        encoded = encoded.replace(
            json.dumps(value, ensure_ascii=False)[1:-1], "[redacted]"
        )
    return encoded


def media_type_of(url: str, headers) -> str:
    media_type = headers.get_content_type() if headers.get("Content-Type") else ""
    if media_type in ("", "application/octet-stream"):
        name = headers.get_filename() or urlsplit(url).path
        media_type = mimetypes.guess_type(name)[0] or media_type
    return media_type


def parse_html(url: str, headers, data: bytes, media_type: str) -> Page | None:
    if media_type not in ("text/html", "application/xhtml+xml") and not (
        not media_type
        and re.match(rb"\s*<(?:!doctype\s+html|html\b)", data, re.IGNORECASE)
    ):
        return None
    page = Page(url)
    page.feed(
        data.decode(headers.get_content_charset() or "utf-8-sig", errors="replace")
    )
    page.close()
    return page


def _read_web(
    url: str,
    allowed: set[tuple[str, str, int]],
    cookie: str,
    *,
    max_bytes: int = MAX_BYTES,
    deadline: float | None = None,
    text_chars: int = 900,
) -> tuple[dict, int]:
    if max_bytes == MAX_BYTES and deadline is None:
        url, headers, data = fetch(url, allowed, cookie)
    else:
        url, headers, data = fetch(
            url, allowed, cookie, max_bytes=max_bytes, deadline=deadline
        )
    media_type = media_type_of(url, headers)
    page = parse_html(url, headers, data, media_type)
    if page is not None:
        encoded = redact(page.snapshot(url), cookie)
        snapshot = json.loads(encoded)
        return (
            {
                "kind": "html",
                "url": snapshot["url"],
                "data_path": save(encoded.encode(), ".json"),
                **preview(snapshot, text_chars),
            },
            len(data),
        )
    suffix = FILE_TYPES.get(media_type)
    if suffix is None:
        suffix = PurePosixPath(
            headers.get_filename() or urlsplit(url).path
        ).suffix.lower()
        if suffix not in FILE_TYPES.values():
            suffix = ".bin"
    return (
        {
            "kind": "file",
            "content_type": media_type,
            "file_path": save(data, suffix),
            "size": len(data),
        },
        len(data),
    )


def read_web(
    url: str, allowed: set[tuple[str, str, int]], cookie: str, *, text_chars: int = 900
) -> dict:
    return _read_web(url, allowed, cookie, text_chars=text_chars)[0]


def _batch_urls(
    urls: list[str] | None, file_path: str | None
) -> list[object]:
    if isinstance(urls, str):
        items: list[object] = [urls]
    else:
        items = list(urls or [])
    if file_path is not None:
        if (
            not isinstance(file_path, str)
            or not file_path.startswith("/")
            or len(file_path) > 4096
            or "\x00" in file_path
        ):
            raise WebReadError("Use an absolute JSON list file path in the container.")
        try:
            path = Path(file_path)
            if not path.is_file():
                raise OSError("Expected a regular file")
            with path.open("rb") as handle:
                raw = handle.read(MAX_BATCH_FILE_BYTES + 1)
        except OSError:
            raise WebReadError(
                "Could not read the URL list file. Check the absolute path in the container."
            ) from None
        if len(raw) > MAX_BATCH_FILE_BYTES:
            raise WebReadError("URL list file exceeds 64 KiB.")
        try:
            loaded = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise WebReadError(
                'URL list file must contain UTF-8 JSON, for example ["http://..."].'
            ) from None
        if not isinstance(loaded, list):
            raise WebReadError("URL list file must contain a JSON list of URLs.")
        items.extend(loaded)
    if not items:
        raise WebReadError(
            "No URLs to read. Provide a URL or a JSON list file with at least one URL."
        )
    if len(items) > MAX_BATCH_URLS:
        raise WebReadError(
            f"Too many URLs ({len(items)}); the batch limit is {MAX_BATCH_URLS}."
        )
    text_bytes = sum(
        len(item.encode("utf-8")) for item in items if isinstance(item, str)
    )
    if text_bytes > MAX_BATCH_FILE_BYTES:
        raise WebReadError("URLs in one batch exceed 64 KiB; split the batch.")
    return items


def _load_snapshot(data_path: str) -> dict:
    return json.loads(Path(data_path).read_text(encoding="utf-8"))


def _error_message(exc: Exception) -> str:
    if isinstance(exc, WebReadError):
        return str(exc)
    if isinstance(exc, TimeoutError):
        return "Timed out reading this URL. Retry it in a smaller batch."
    return "Could not read the authorized HTTP response."


def inline_pages(results: list[dict]) -> list[dict]:
    """Page contents short enough to return directly from a batch."""
    pages = []
    for entry in results:
        if entry.get("kind") == "html":
            pages.append(
                {
                    "url": entry["url"],
                    "title": entry["title"][:180],
                    "text": entry["text"].split("\n"),
                }
            )
        elif entry.get("kind") == "file":
            pages.append({key: entry[key] for key in ("url", "file_path", "content_type")})
    texts = [page for page in pages if "text" in page]
    # Leading lines shared by every page are site navigation.
    if len({tuple(page["text"]) for page in texts}) > 1:
        common = 0
        for lines in zip(*(page["text"] for page in texts)):
            if len(set(lines)) > 1:
                break
            common += 1
        for page in texts:
            page["text"] = page["text"][common:]
    for page in texts:
        page["text"] = "\n".join(page["text"])
    # Short pages leave their unused share to the longer ones.
    budget = BATCH_TEXT_CHARS
    for left, page in zip(
        range(len(texts), 0, -1), sorted(texts, key=lambda page: len(page["text"]))
    ):
        share = budget // left
        if len(page["text"]) > share:
            page.update(text=page["text"][:share], shortened=True)
        budget -= len(page["text"])
    return pages


def page_reader(allowed: list, session_path: str = SESSION_PATH):
    """Build the web_pages function that is predefined in run_python."""
    origins = {tuple(item) for item in allowed}

    def web_pages(urls) -> list[dict]:
        items = [urls] if isinstance(urls, str) else list(urls)
        if len(items) > MAX_SESSION_URLS:
            raise ValueError(f"web_pages reads at most {MAX_SESSION_URLS} URLs per call.")
        try:
            cookie = Path(session_path).read_text(encoding="utf-8").strip()
        except (OSError, ValueError):
            cookie = ""
        if not cookie or any(ord(char) < 32 for char in cookie):
            cookie = ""
        seconds = SESSION_SECONDS
        # Stop before the run_python alarm would end the whole interpreter.
        if hasattr(signal, "getitimer"):
            left = signal.getitimer(signal.ITIMER_REAL)[0]
            if left:
                seconds = min(seconds, left - 2)
        deadline = monotonic() + seconds
        done: dict[str, dict] = {}
        total_bytes = 0
        for item in items:
            url = item if isinstance(item, str) else str(item)
            if url in done:
                continue
            try:
                if not cookie:
                    raise WebReadError("The task session cookie is missing or invalid.")
                if not isinstance(item, str) or not url or len(url) > 4096:
                    raise WebReadError("Each URL must be an absolute HTTP(S) URL string.")
                try:
                    origin(url)
                except ValueError as exc:
                    raise WebReadError(str(exc)) from None
                if monotonic() >= deadline:
                    raise WebReadError("Time limit reached. Call web_pages again for this URL.")
                remaining = MAX_BATCH_BYTES - total_bytes
                if remaining <= 0:
                    raise WebReadError("Byte limit reached. Call web_pages again for this URL.")
                payload, size = _read_web(
                    url,
                    origins,
                    cookie,
                    max_bytes=min(MAX_BYTES, remaining),
                    deadline=deadline,
                )
                total_bytes += size
                if payload["kind"] == "html":
                    done[url] = _load_snapshot(payload["data_path"])
                    Path(payload["data_path"]).unlink()
                else:
                    done[url] = {
                        "url": url,
                        **{key: payload[key] for key in ("file_path", "content_type", "size")},
                    }
            except (
                WebReadError,
                OSError,
                http.client.HTTPException,
                LookupError,
                ValueError,
            ) as exc:
                message = _error_message(exc)
                if monotonic() >= deadline:
                    message = "Time limit reached. Call web_pages again for this URL."
                done[url] = {"url": url, "error": message}
        results = [done[item if isinstance(item, str) else str(item)] for item in items]
        if cookie:
            results = json.loads(redact({"results": results}, cookie))["results"]
        errors = [page for page in results if "error" in page]
        if errors:
            first = "; ".join(
                f"{page['url'][:120]}: {page['error']}" for page in errors[:3]
            )
            print(f"web_pages: {len(errors)} of {len(results)} URLs failed. {first}")
        return results

    return web_pages


def read_batch(
    urls: list[str] | None,
    file_path: str | None,
    allowed: set[tuple[str, str, int]],
    cookie: str,
    *,
    budget_sec: float = BATCH_SECONDS,
    full_pages: bool = False,
) -> dict:
    items = _batch_urls(urls, file_path)
    deadline = monotonic() + max(0.1, budget_sec)
    results = []
    errors = []
    total_bytes = 0
    for index, item in enumerate(items):
        try:
            if (
                not isinstance(item, str)
                or not item.strip()
                or len(item) > 4096
                or "\x00" in item
            ):
                raise WebReadError(
                    "Each URL must be a nonempty absolute HTTP(S) URL string."
                )
            try:
                origin(item)
            except ValueError as exc:
                raise WebReadError(str(exc)) from None
            if monotonic() >= deadline:
                raise WebReadError(
                    "Batch time limit reached. Retry the remaining URLs in another call."
                )
            remaining = MAX_BATCH_BYTES - total_bytes
            if remaining <= 0:
                raise WebReadError(
                    "Batch byte limit reached. Read the remaining URLs in another call."
                )
            payload, size = _read_web(
                item,
                allowed,
                cookie,
                max_bytes=min(MAX_BYTES, remaining),
                deadline=deadline,
            )
            total_bytes += size
            entry: dict = {"index": index, "ok": True}
            if payload["kind"] == "html":
                entry.update(
                    {
                        "kind": "html",
                        "final_url": payload["url"],
                        "data_path": payload["data_path"],
                        "title": payload["title"],
                        "link_count": payload["link_count"],
                        "form_count": payload["form_count"],
                        "table_count": payload["table_count"],
                    }
                )
            else:
                entry.update(
                    {
                        "kind": "file",
                        "file_path": payload["file_path"],
                        "content_type": payload["content_type"],
                        "size": payload["size"],
                    }
                )
            if full_pages:
                if payload["kind"] == "html":
                    entry.update(_load_snapshot(payload["data_path"]))
                else:
                    entry["url"] = item
            results.append(entry)
        except (
            WebReadError,
            TimeoutError,
            OSError,
            http.client.HTTPException,
            LookupError,
            ValueError,
        ) as exc:
            message = _error_message(exc)
            error = {"index": index, "error": message}
            errors.append(error)
            results.append({**error, "ok": False})
    ok = sum(1 for entry in results if entry["ok"])
    summary = {
        "count": len(results),
        "ok": ok,
        "failed": len(results) - ok,
    }
    batch_doc = {**summary, "results": results}
    encoded = json.dumps(batch_doc, ensure_ascii=False)
    if full_pages:
        encoded = redact(batch_doc, cookie)
    summary["result_path"] = save(encoded.encode("utf-8"), ".json")
    summary["errors"] = errors
    if full_pages:
        summary["pages"] = inline_pages(json.loads(encoded)["results"])
        summary["usage"] = (
            "pages = json.load(open(result_path))['results']; "
            "pages[0]['text'], pages[0]['tables'][0]['rows']"
        )
    return summary


def form_pairs(fields: dict) -> list[tuple[str, str]]:
    pairs = []
    for name, value in fields.items():
        for item in value if isinstance(value, list) else [value]:
            text = str(item).lower() if isinstance(item, bool) else str(item)
            pairs.append((name, text))
    return pairs


def _plain(value: str) -> str:
    return unicodedata.normalize("NFC", value).replace("\r\n", "\n")


def confirm_actions(
    forms: list[dict], headings: list[str], sent: list[tuple[str, str]], *, echo: bool
) -> list[str]:
    """Actions of POST forms that suggest the submitted change is still pending."""
    posts = [
        form
        for form in forms
        if form["method"] == "POST" and not re.search(r"log[-_]?(out|off)", form["action"])
    ]
    titled = any(
        CONFIRM_WORDS.search(text) and not DONE_WORDS.search(text)
        for text in map(_plain, headings)
    )
    values = {
        _plain(value)
        for name, value in sent
        if value and not re.search(r"csrf|token|submit|^_", name, re.IGNORECASE)
    }
    actions = []
    for form in posts:
        hidden, editable = set(), False
        for field in form["fields"]:
            kind = field["type"].lower()
            if kind == "hidden":
                hidden.add(_plain(field.get("value", "")))
            elif kind not in ("submit", "button", "reset", "image", "checkbox", "password"):
                editable = True
        # A replay form holds every sent value and asks for no new input.
        if titled or (echo and values and not editable and values <= hidden):
            actions.append(form["action"])
    return list(dict.fromkeys(actions))


def compact_forms(forms: list[dict]) -> list[dict]:
    result = []
    for form in forms[:8]:
        fields = []
        for field in form["fields"][:100]:
            field = dict(field)
            if len(field.get("value", "")) > 4000:
                field.update(value=field["value"][:4000], truncated=True)
            if len(field.get("options", [])) > 40:
                field.update(option_count=len(field["options"]), options=field["options"][:40])
            fields.append(field)
        result.append({**form, "fields": fields})
    return result


def submit_web(
    url: str,
    fields: dict,
    method: str,
    allowed: set[tuple[str, str, int]],
    cookie: str,
) -> dict:
    if origin(url) not in allowed:
        raise WebReadError("Use an origin named in the task.")
    sent = form_pairs(fields)
    encoded_fields = urlencode(sent)
    body = None
    if method == "POST":
        body = encoded_fields.encode("ascii")
    else:  # Like a browser, a GET form replaces the query of its action.
        url = urlunsplit(urlsplit(url)._replace(query=encoded_fields, fragment=""))
    try:
        status, final_method, url, headers, data = _request(
            url, allowed, cookie, method=method, body=body, check_status=False
        )
    except (WebReadError, OSError, http.client.HTTPException, ValueError) as exc:
        reason = str(exc) if isinstance(exc, WebReadError) else "No complete response."
        return unknown_outcome(url, reason)
    media_type = media_type_of(url, headers)
    page = parse_html(url, headers, data, media_type)
    pending = []
    if page is not None:
        snapshot = page.snapshot(url)
        if method == "POST" and 200 <= status < 300:
            headings = [snapshot["title"], *(clean(parts) for parts in page.headings)]
            # After a redirect to GET the page is a result view, not a replay form.
            pending = confirm_actions(
                snapshot["forms"], headings, sent, echo=final_method == "POST"
            )
    else:
        readable = media_type.startswith("text/") or media_type.endswith("json")
        text = data.decode("utf-8", errors="replace") if readable else ""
        snapshot = {"url": url, "title": "", "text": text, "forms": []}
    snapshot = json.loads(redact({**snapshot, "confirm_actions": pending}, cookie))
    pending = snapshot.pop("confirm_actions")
    text = snapshot["text"]
    if len(text) > SUBMIT_TEXT_CHARS:
        text = text[:2000] + "\n[...]\n" + text[-900:]
    result = {
        "http_status": status,
        "url": snapshot["url"],
        "title": snapshot["title"][:180],
        "needs_confirmation": bool(pending),
        "text": text,
        "forms": compact_forms(snapshot["forms"]),
        "data_path": save(json.dumps(snapshot, ensure_ascii=False).encode(), ".json"),
    }
    if pending:
        result["confirm_actions"] = pending
        result["next_step"] = (
            "Not applied yet. web_submit the confirmation form's action with all its "
            "fields, then web_get the record to verify."
        )
    elif status >= 400:
        result["next_step"] = (
            "The request failed. Read the message, check current state and fix the fields."
        )
    return result


def unknown_outcome(url: str, reason: str) -> dict:
    return {
        "url": url,
        "outcome": "unknown",
        "error": (
            f"{reason} The request may have been applied. Do not resend it until web_get "
            "shows the current state."
        ),
    }


def main():
    try:
        if sys.argv[1] == "--submit":
            request = json.loads(sys.argv[2])
            allowed = {tuple(item) for item in json.loads(sys.argv[3])}
            cookie = Path(SESSION_PATH).read_text(encoding="utf-8").strip()
            if not cookie or any(ord(char) < 32 for char in cookie):
                print(
                    json.dumps(
                        {"error": "The task session cookie is missing or invalid."}
                    )
                )
                return
            result = submit_web(
                request["url"], request["fields"], request["method"], allowed, cookie
            )
        elif sys.argv[1] == "--batch":
            payload = json.loads(sys.argv[2])
            allowed = {tuple(item) for item in json.loads(sys.argv[3])}
            if not isinstance(payload, dict):
                raise WebReadError("Invalid batch request.")
            cookie = Path(SESSION_PATH).read_text(encoding="utf-8").strip()
            if not cookie or any(ord(char) < 32 for char in cookie):
                print(
                    json.dumps(
                        {"error": "The task session cookie is missing or invalid."}
                    )
                )
                return
            result = read_batch(
                payload.get("urls"),
                payload.get("file"),
                allowed,
                cookie,
                budget_sec=float(sys.argv[4]),
                full_pages=bool(payload.get("pages")),
            )
        else:
            target = sys.argv[1]
            allowed = {tuple(item) for item in json.loads(sys.argv[2])}
            if origin(target) not in allowed:
                raise WebReadError("Use an origin named in the task.")
            cookie = Path(SESSION_PATH).read_text(encoding="utf-8").strip()
            if not cookie or any(ord(char) < 32 for char in cookie):
                print(
                    json.dumps(
                        {"error": "The task session cookie is missing or invalid."}
                    )
                )
                return
            text_chars = PAGE_TEXT_CHARS if sys.argv[3:] == ["--pages"] else 900
            result = read_web(target, allowed, cookie, text_chars=text_chars)
    except WebReadError as exc:
        result = {"error": str(exc)}
    except (OSError, http.client.HTTPException, LookupError, ValueError):
        result = {"error": "Could not read the authorized HTTP response."}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
