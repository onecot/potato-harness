"""Standard-library HTTP reader executed inside a Track 2 task container."""

import hashlib
import http.client
import json
import mimetypes
import os
import re
import signal
import sys
import subprocess
import tempfile
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from itertools import islice
from pathlib import Path, PurePosixPath
from time import monotonic
from urllib.parse import (
    parse_qsl,
    quote,
    unquote,
    urldefrag,
    urlencode,
    urljoin,
    urlsplit,
    urlunsplit,
)

MAX_BYTES = 16 * 1024 * 1024
MAX_BATCH_URLS = 25
MAX_BATCH_FILE_BYTES = 64 * 1024
MAX_BATCH_BYTES = 32 * 1024 * 1024
BATCH_SECONDS = 20
MAX_SUBMIT_BYTES = 64 * 1024
SUBMIT_TEXT_CHARS = 3000
LONG_VALUE = 120  # Characters. Longer values are the text of a record, not what it is about.
CONFIRM_WORDS = re.compile(r"xác nhận|\bconfirm(ation)?\b", re.IGNORECASE)
DONE_WORDS = re.compile(r"(đã|được) xác nhận|thành công|success|confirmed", re.IGNORECASE)
SESSION_PATH = "/app/.session"
PAGE_TEXT_CHARS = 3000  # One page, when the web_python option is on.
BATCH_TEXT_CHARS = 6000  # All inline texts of one batch together.
PAGE_USAGE = (
    "Next, in run_python: page = web_pages(url)[0]; rows = page['tables'][0]['rows'] has every row "
    "as a list in header order; page['details'] has the label: value pairs of a record page; "
    "page['links'] has text and url. Read all needed records in one "
    "call: pages = web_pages([url for ...]) with the URLs built in code."
)
MAX_SESSION_URLS = 200
MAX_ATTACHMENT_TEXT = 256 * 1024
SESSION_SECONDS = 40
POST_LOG = "/tmp/potato-posts.jsonl"  # One container per trial. Never holds the cookie.
POST_LOG_READ_BYTES = 200_000
JSON_INLINE_CHARS = 4000
JSON_USAGE = (
    'Read it with web_pages(url)[0]["json"] in run_python. '
    "Follow nextOffset/next in a loop until it is null."
)
# Pages built by JavaScript: their scripts are saved here and their API is listed.
APP_DIR = "/tmp"
APP_SCRIPTS = 3
APP_SCRIPT_BYTES = 1024 * 1024
APP_READS = 30
APP_SECONDS = 10
APP_CHARS = 12_000
APP_NOTE = (
    "This page is built by JavaScript from a JSON API. Read data with "
    'web_pages(api_url)[0]["json"]. Send values as strings like the page\'s own inputs do unless '
    "the code converts them. Read a changed record back. send lists the POST calls with the exact names of "
    'their body fields. Only for an entry without {...} call web_code("<path part>") first to see them,'
)
SKIP_READS = re.compile(r"logout|sign.?out|dang-xuat|delete|remove|export", re.IGNORECASE)
RECORD_KEYS = ("items", "data", "results", "records", "rows")
APP_SEND_POST = "then send with web_post(url, {...}, json=True)."
APP_SEND_OTHER = (
    "then send changes the way the system prompt describes (the web_submit tool with json=true "
    "if it is listed, else your own request in run_python)."
)
# web_rows: every record of one list.
ROWS_PAGES = 200
ROWS_SECONDS = 120
PAGE_PARAM = re.compile(r"p|pg|page|trang|so_trang|pageno|page_?number|page_?index", re.IGNORECASE)
# Linked documents that the harness may download before the first call.
DOCUMENT_PATH = re.compile(r"\.(?:pdf|docx|xlsx|png|jpe?g)$", re.IGNORECASE)
DOCUMENT_BYTES = 3 * 1024 * 1024
DOCUMENT_COUNT = 5
PAGE_RUN = re.compile(
    r"(?:\b(?:trang|page)\s+)?(?<![\d/])\d+(?:\s+(?:\d+|…|\.\.\.|[←→«»‹›]))+(?![\d/])", re.IGNORECASE
)
# The site map read once before the first model call.
MAP_SECTIONS = 8
MAP_SECONDS = 12
MAP_CHARS = 9000
ARROWS = re.compile(r"[\d\s←→«»‹›<>.…|-]*")
NEXT_LINK = re.compile(
    r"\d+|(?:next|sau|tiếp|trang sau)?\s*[→»›>]+|next|tiếp theo|trang sau", re.IGNORECASE
)
# site_data: the whole site read once, kept for the run_python variable `site`.
SITE_PATH = "/tmp/potato-site.json"
SITE_TEXTS = "/tmp/potato-site-texts.json"  # URL -> document text, written after the read.
SITE_SECONDS = 20
SITE_SECTIONS = 12
SITE_MORE_SECTIONS = 8  # Parts that only a list page links to.
SITE_RECORDS = 600  # Record pages in total.
SITE_ROWS_ONLY = 300  # Longer lists keep their rows only.
SITE_WORKERS = 4
SITE_FILES = 60  # Documents downloaded for reading.
SITE_VALUES = 8  # A column with at most so many different values is a state or a type.
SITE_OPEN_ROWS = 40  # Rows of a long list that are probably the work; also the size of a short list.
SITE_SHOWN = 10_000  # Characters of rows in the first message, and for one list.
SITE_SHOWN_LIST = 5000
SITE_CELL = 600
SITE_FILE = re.compile(r"\.(?:pdf|png|jpe?g|docx|xlsx|xml|csv|txt)$", re.IGNORECASE)
SITE_TEXT_FILE = re.compile(r"\.(?:xml|csv|txt|json)$", re.IGNORECASE)
FILE_ROUTE = re.compile(r"attach|file|scan|document|download|dinh-kem|tep|chung-tu", re.IGNORECASE)
# A text block without a label: a mail body or the content of a ticket.
FREE_TEXT = re.compile(r"(?<!\S)(?:noi-?dung|message-body|mail-body)(?!\S)", re.IGNORECASE)
BUTTON_TYPES = ("submit", "button", "reset", "image")
# Tags that may split a word. All others keep neighbouring labels and values apart.
WORD_TAGS = ("b", "strong", "i", "em", "u", "s", "mark", "font", "sub", "sup", "wbr")
LINE_TAGS = ("p", "div", "tr", "li", "h1", "h2", "pre", "dd")
SILENT_INPUTS = ("hidden", "password", "submit", "button", "reset", "image", "file")
DETAIL = re.compile(r"([^:]{1,40}?)\s*:(?:\s+(.*))?")
CANCEL_WORDS = re.compile(r"cancel|back|hủy|huỷ|quay lại", re.IGNORECASE)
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


def line_details(text: str) -> dict[str, str]:
    """The "label: value" pairs of a record page. The first use of a label wins."""
    details: dict[str, str] = {}
    for line in text.splitlines():
        label = None
        for part in line.split(" · "):
            match = DETAIL.fullmatch(part.strip())
            if match:
                label = match[1] if match[1] not in details else None
                if label:
                    details[label] = match[2] or ""
            elif label:
                details[label] += " · " + part.strip()
    return details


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
        self.cell_links = []  # Per link: the table whose data cell holds it, or None.
        self.link = None
        self.forms = []
        self.form = None
        self.select = None
        self.option = None
        self.textarea = None
        self.shown = None  # (label parts, selected) of each option in an open select.
        self.multiple = False
        self.term = None  # Where an open <dt> starts in self.text.
        self.plain = []  # The text outside tables.
        self.details = {}
        self.field_cells = set()  # Cells that hold an input or a textarea.
        self.field_rows = []
        self.images = []
        self.block = None  # [tag, depth, parts] of the open free text block.
        self.free = ""
        self.table_heads = []  # Per table: the heading above it.
        self.headings = []
        self.heading = None
        self.tables = []
        self.stack = []

    def handle_starttag(self, tag, attrs):
        attrs = {key: value or "" for key, value in attrs}
        if self.hidden:
            return
        if tag not in WORD_TAGS:
            self.handle_data("\n" if tag in ("br", "dt") else " ")
        if tag == "img" and not attrs.get("src", "data:").startswith("data:"):
            self.images.append((attrs["src"], clean([attrs.get("alt", "")])))
        if self.block:
            if tag == self.block[0]:
                self.block[1] += 1
            elif tag in ("table", "form", "input", "textarea", "dl", "h1", "h2", "h3"):
                self.block = None  # A layout container, not a text.
        elif not self.free and (
            tag == "pre" or tag == "div" and FREE_TEXT.search(attrs.get("class", ""))
        ):
            self.block = [tag, 1, []]
        if (
            tag in ("input", "textarea")
            and attrs.get("type", "text").lower() not in ("hidden", "submit", "button", "reset", "image")
            and self.stack
            and self.stack[-1][2]
        ):
            self.field_cells.add(id(self.stack[-1][2][-1][1]))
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
            self.link_table = None
            if self.stack and self.stack[-1][2] and self.stack[-1][2][-1][0] == "td":
                table = self.stack[-1][0]
                number = next(i for i, item in enumerate(self.tables) if item is table)
                self.link_table = (number, len(table["rows"]))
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
        elif tag in ("dt", "dd"):
            self.handle_endtag("dt")
            self.term = len(self.text) if tag == "dt" else None
        elif tag == "table":
            table = {"headers": [], "rows": []}
            self.tables.append(table)
            self.table_heads.append(clean(self.headings[-1]) if self.headings else "")
            self.stack.append((table, [], []))
        elif self.stack and tag in ("tr", "td", "th"):
            if tag == "tr":
                self.handle_endtag("tr")
            else:
                self.handle_endtag("td")
                self.stack[-1][2].append((tag, []))
        if tag == "select":
            self.shown, self.multiple = [], "multiple" in attrs
        elif tag == "option" and self.shown is not None:
            self.shown.append(([], "selected" in attrs))
        elif tag == "input":
            kind = attrs.get("type", "text").lower()
            if kind in ("checkbox", "radio"):
                self.handle_data("[x] " if "checked" in attrs else "[ ] ")
            elif kind not in SILENT_INPUTS:
                self.handle_data(attrs.get("value", "") + " ")

    def close_select(self):
        """Show what a browser shows: the chosen option, not the whole list."""
        if self.shown is None:
            return
        self.handle_endtag("option")
        labels = [clean(parts) for parts, selected in self.shown if selected]
        if not labels and self.shown and not self.multiple:
            labels = [clean(self.shown[0][0])]
        self.shown = None
        self.handle_data(" " + ", ".join(labels) + " ")

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden:
                self.hidden = None
            return
        if tag in ("select", "form", "table"):
            self.close_select()
        elif tag == "dt" and self.term is not None:
            label = clean(self.text[self.term :])
            self.term = None
            if label and not label.endswith(":"):
                self.handle_data(":")
        if tag in ("textarea", "form") and self.textarea is not None:
            field, parts = self.textarea
            field["value"] = "".join(parts)
            self.textarea = None
        if tag in ("h1", "h2", "h3"):
            self.heading = None
        if self.block and tag == self.block[0]:
            self.block[1] -= 1
            if not self.block[1]:
                lines = "".join(self.block[2]).strip().splitlines()
                self.free = "\n".join(line.rstrip() for line in lines)
                self.block = None
        if tag == "title":
            self.inside_title = False
        elif tag == "a" and self.link is not None:
            self.links.append(
                {"text": clean(self.link["parts"]), "href": self.link["href"]}
            )
            self.cell_links.append(self.link_table)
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
                if [kind for kind, _ in row] == ["th", "td"]:
                    label = values[0].rstrip(" :")
                    if id(row[1][1]) in self.field_cells:
                        self.field_rows.append((label, values[1]))
                    else:
                        self.details.setdefault(label, values[1])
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
        if tag not in WORD_TAGS:
            self.handle_data("\n" if tag in LINE_TAGS else " ")

    def handle_data(self, value):
        if self.hidden:
            return
        if self.inside_title:
            self.title.append(value)
            return
        if self.option is not None:
            self.option[2].append(value)
        if self.shown is not None:
            if self.shown:
                self.shown[-1][0].append(value)
            return
        self.text.append(value)
        if self.block:
            self.block[2].append(value)
        if not self.stack:
            self.plain.append(value)
        if self.textarea is not None:
            self.textarea[1].append(value)
        if self.heading is not None:
            self.heading.append(value)
        if self.link is not None:
            self.link["parts"].append(value)
        if self.stack and self.stack[-1][2]:
            self.stack[-1][2][-1][1].append(value)

    def snapshot(self, url: str) -> dict:
        self.close_select()
        self.handle_endtag("a")
        while self.stack:
            self.handle_endtag("table")
        for link in self.links:
            link["url"] = resolve_url(self.base, link.pop("href"))
        for form in self.forms:
            action = form["action"]
            form["action"] = resolve_url(self.base, action) if action else url
        text, plain = (
            "\n".join(filter(None, (clean([line]) for line in "".join(parts).splitlines())))
            for parts in (self.text, self.plain)
        )
        details = {**line_details(plain), **self.details}
        for label, value in self.field_rows:  # A reply form must not hide the record.
            if value and label not in details:
                details[label] = value
        if self.free and not details.get("Nội dung"):
            details["Nội dung"] = self.free
        known = {link["url"] for link in self.links}
        for source, alt in self.images:
            target = resolve_url(self.base, source)
            if target not in known:
                known.add(target)
                name = alt or unquote(PurePosixPath(urlsplit(target).path).name)
                self.links.append({"text": name, "url": target, "image": True})
                self.cell_links.append(None)
        return {
            "url": url,
            "title": clean(self.title),
            "text": text,
            "details": details,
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
    as_json: bool = False,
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
                headers = {
                    "Cookie": cookie,
                    "Content-Type": "application/x-www-form-urlencoded; charset=utf-8",
                }
                if as_json:
                    headers["Content-Type"] = "application/json; charset=utf-8"
                    headers["Accept"] = "application/json"
                connection.request(method, path, body=body, headers=headers)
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
                        f"HTTP {response.status}. "
                        + (
                            "There is no such page: do not guess URLs, use the links that pages show."
                            if response.status == 404 else "Check the URL and the session."
                        )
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


def is_json_type(media_type: str) -> bool:
    return media_type == "application/json" or media_type.endswith("+json")


def redact_value(value, cookie: str):
    return json.loads(redact({"value": value}, cookie))["value"]


def _dump(value) -> str:
    return json.dumps(value, ensure_ascii=False)


_REGEX_AFTER = re.compile(r"(?:^|[(,=:\[!&|?{};+\-*<>~^%]|\b(?:return|typeof|case))\s*$")


def scan_js(source: str) -> tuple[str, list[tuple[int, int, str]]]:
    """Source with strings, comments and regexes blanked, and its string literals.

    Each literal is (start, end, value); ${...} in a template becomes {name}."""
    masked = list(source)
    literals: list[tuple[int, int, str]] = []
    size = len(source)

    def blank(start: int, end: int) -> None:
        for index in range(start, min(end, size)):
            if masked[index] != "\n":
                masked[index] = " "

    def quoted(index: int) -> int:
        quote_char, start, parts = source[index], index, []
        index += 1
        while index < size and source[index] != quote_char:
            if source[index] == "\\":
                parts.append(source[index + 1 : index + 2])
                index += 2
            elif quote_char == "`" and source.startswith("${", index):
                first = len(literals)
                end = code(index + 2, "}")
                expression = "".join(masked[index + 2 : end])
                # A "?..." or "#..." choice is a suffix, not a path part.
                if not any(value[:1] in ("?", "#") for _, _, value in literals[first:]):
                    names = re.findall(r"[A-Za-z_$][\w$]*", expression)
                    parts.append("{%s}" % (names[-1] if names else "id"))
                index = end + 1
            elif quote_char != "`" and source[index] == "\n":
                break
            else:
                parts.append(source[index])
                index += 1
        literals.append((start, index + 1, "".join(parts)))
        blank(start + 1, index)
        return index + 1

    def code(index: int, closing: str = "") -> int:
        depth = 0
        while index < size:
            char = source[index]
            if char in "\"'`":
                index = quoted(index)
                continue
            if source.startswith("//", index) or source.startswith("/*", index):
                line = source[index + 1] == "/"
                end = source.find("\n" if line else "*/", index + 2)
                end = size if end < 0 else end + (0 if line else 2)
                blank(index, end)
                index = end
                continue
            if char == "/" and _REGEX_AFTER.search(source[max(0, index - 20) : index]):
                end, in_class = index + 1, False
                while end < size and source[end] != "\n" and (in_class or source[end] != "/"):
                    in_class = source[end] == "[" or (in_class and source[end] != "]")
                    end += 2 if source[end] == "\\" else 1
                blank(index + 1, end)
                index = end + 1
                continue
            if char == "{":
                depth += 1
            elif char == closing and depth == 0:
                return index
            elif char == "}":
                depth -= 1
            index += 1
        return size

    code(0)
    return "".join(masked), literals


def _closing(masked: str, opening: int) -> int:
    depth = 0
    for index in range(opening, len(masked)):
        if masked[index] in "([{":
            depth += 1
        elif masked[index] in ")]}":
            depth -= 1
            if depth == 0:
                return index
    return len(masked)


def _wrappers(source: str, masked: str) -> set[str]:
    """Functions of the script that POST with fetch, such as api(path, body)."""
    names = set()
    pattern = (
        r"(?:\bfunction\s+([\w$]+)\s*(?=\()"
        r"|\b([\w$]+)\s*[=:]\s*(?:async\s+)?(?:function\s*[\w$]*\s*)?(?=\())"
    )
    for match in re.finditer(pattern, masked):
        after = _closing(masked, match.end()) + 1
        opening = re.match(r"\s*(?:=>)?\s*\{", masked[after : after + 40])
        if not opening:
            continue
        start = after + opening.end() - 1
        body = source[start : _closing(masked, start) + 1]
        if "fetch(" in body and re.search(r"[\"'`]POST[\"'`]", body):
            names.add(match.group(1) or match.group(2))
    return names


_FIELD_NAME = re.compile(r"\bname\s*:\s*([\"'])([\w.-]+)\1")


def _spec_fields(source: str, masked: str, start: int, end: int) -> list[str]:
    """Input names in the field lists of a dialog, such as [{ name: "note", label: "Note" }]."""
    fields = []
    for match in _FIELD_NAME.finditer(source, start, end):
        opening = masked.rfind("{", start, match.start())
        if opening < 0:
            continue
        spec = source[opening : _closing(masked, opening) + 1]
        options = re.search(r"\boptions\s*:\s*([\w$.]+)\s*[,}]", spec)
        hint = re.search(r"\bhint\s*:\s*([\"'])(.*?)\1", spec)
        fields.append(
            match.group(2)
            + (f"={options.group(1)}" if options else "")
            + (f" ({hint.group(2)[:90]})" if hint else "")
        )
    return fields


def _literal_fields(source: str, masked: str, opening: int) -> list[str]:
    """The keys of the object literal at opening. A list built just before is described too."""
    keys, depth, index = [], 0, opening
    closing = _closing(masked, opening)
    while index < closing:
        char = masked[index]
        depth += (char in "([{") - (char in ")]}")
        if depth == 1 and char in "{,":
            if key := re.match(r"[{,]\s*([\w$]+)\s*([:,}])", masked[index : index + 80]):
                name, after = key.groups()
                if after != ":":
                    made = [m.end() for m in re.finditer(rf"\b{re.escape(name)}\s*=\s*", masked[:opening])]
                    literal = masked.find("{", made[-1], opening) if made else -1
                    if literal >= 0 and opening - made[-1] < 800:
                        name += f": [{{{', '.join(_literal_fields(source, masked, literal))}}}]"
                keys.append(name)
        index += 1
    return keys


def _body_fields(source: str, masked: str, call: int, start: int, end: int) -> str:
    """The body of the POST call at source[start:end] as {field, field}, or "" when unclear."""
    if made := re.search(r"\bJSON\s*\.\s*stringify\s*\(", masked[start:end]):
        start += made.end()
    elif re.search(r"\bfetch\s*$", masked[max(0, call - 20) : call]):
        return ""  # The second argument holds options, not the body.
    while start < end and masked[start].isspace():
        start += 1
    if masked[start : start + 1] == "{":
        return "{" + ", ".join(_literal_fields(source, masked, start)) + "}"
    if not re.fullmatch(r"[\w$]+\s*", masked[start:end]):
        return ""
    # The values of a dialog: its field list is an argument of a call around this one.
    index, depth, levels = call, 0, 0
    while index > max(0, call - 3000) and levels < 6:
        index -= 1
        depth += (masked[index] in ")]}") - (masked[index] in "([{")
        if depth >= 0:
            continue
        depth, levels = 0, levels + 1
        if masked[index] != "(" or not re.search(r"[\w$]\s*$", masked[max(0, index - 40) : index]):
            continue
        if fields := _spec_fields(source, masked, index, call):
            return "{" + ", ".join(fields) + "}"
        first = max(0, index - 3000)
        for name in re.findall(r"[(,]\s*([\w$]+)\s*(?=,)", masked[index:call]):
            pattern = rf"\b{re.escape(name)}\s*(?:=\s*(?=\[)|\.push(?=\())"
            for made in re.finditer(pattern, masked[first:index]):
                opening = first + made.end()
                fields += _spec_fields(source, masked, opening, _closing(masked, opening))
            if fields:
                return "{" + ", ".join(dict.fromkeys(fields)) + "}"
    return ""


def script_urls(source: str, origin_url: str) -> tuple[list[str], list[str], dict[str, str]]:
    """URL templates the script reads, those it POSTs to, and the body fields of these."""
    masked, literals = scan_js(source)
    wrappers = _wrappers(source, masked)
    base = "{0.scheme}://{0.netloc}".format(urlsplit(origin_url))
    read, send, bodies = [], [], {}
    for start, end, value in literals:
        if value.startswith(base + "/"):
            value = value[len(base) :]
        if not value.startswith("/") or value.startswith("//") or any(c.isspace() for c in value):
            continue
        if value.endswith("/") and masked[end:].lstrip().startswith("+"):
            value += "{id}"
        value = re.sub(r"\?\{[^{}]*\}$", "", value.split("#")[0])
        call = re.search(r"([\w$.]+)\s*\(\s*$", masked[max(0, start - 80) : start])
        callee = call.group(1) if call else ""
        if "api" not in value.split("?")[0].split("/") and callee != "fetch":
            continue
        sends = False
        if call:
            opening = masked.rfind("(", 0, start)
            close = _closing(masked, opening)
            depth, comma = 0, None
            for index in range(end, close):
                depth += (masked[index] in "([{") - (masked[index] in ")]}")
                if masked[index] == "," and depth == 0:
                    comma = index
                    break
            rest = source[comma + 1 : close] if comma is not None else ""
            if callee == "fetch":
                sends = bool(re.search(r"method[\"']?\s*:\s*[\"'`]POST", rest))
            else:
                sends = callee.endswith(".post") or (callee in wrappers and bool(rest.strip()))
        (send if sends else read).append(value)
        if sends and not bodies.get(value):
            bodies[value] = _body_fields(source, masked, opening, comma + 1, close)
    return list(dict.fromkeys(read)), list(dict.fromkeys(send)), bodies


def _describe(url: str, value, app: dict) -> None:
    """File one API answer under lists (records) or data."""
    records, total = None, None
    if isinstance(value, list) and value and isinstance(value[0], dict):
        records, total = value, len(value)
    elif isinstance(value, dict):
        for key, item in value.items():
            rest = [v for k, v in value.items() if k != key]
            if isinstance(item, list) and (
                key in RECORD_KEYS
                or item
                and isinstance(item[0], dict)
                and not any(isinstance(v, (dict, list)) for v in rest)
            ):
                records, total = item, value.get("total", len(item))
                break
    if records is None:
        dumped = _dump(value)
        app["data"][url] = value if len(dumped) <= 3000 else dumped[:3000]
        return
    first = records[0] if records else {}
    app["lists"].append(
        {
            "first": first,  # Removed once its record has been read.
            "url": url,
            "total": total,
            "keys": list(first)[:30] if isinstance(first, dict) else [],
            "sample": _dump(first)[:300] if records else "",
        }
    )


def _fit_app(app: dict) -> dict:
    """Keep the app description below APP_CHARS, dropping the least needed first."""

    def big() -> bool:
        return len(_dump(app)) >= APP_CHARS

    for limit in (100, 0):
        for item in app["lists"] if big() else []:
            item["sample"] = item["sample"][:limit]
            if "record" in item:
                item["record"] = item["record"][: 2 * limit]
    for item in app["lists"] if big() else []:
        item["keys"] = item["keys"][:8]
    for url, value in list(app["data"].items()) if big() else []:
        dumped = _dump(value)
        if len(dumped) > 800:
            app["data"][url] = dumped[:800]
    for part in (app["data"], app["lists"], app["read"], app["send"]):
        while big() and part:
            part.popitem() if isinstance(part, dict) else part.pop()
    return app


def _record_id(first) -> str | None:
    if not isinstance(first, dict) or not first:
        return None
    for key in ("id", "code", next(iter(first))):
        value = first.get(key)
        if isinstance(value, (str, int)) and str(value):
            return quote(str(value), safe="")
    return None


def discover_app(
    url: str,
    data: bytes,
    snapshot: dict,
    allowed: set[tuple[str, str, int]],
    cookie: str,
    deadline: float | None = None,
    post: bool = True,
) -> dict | None:
    """For an almost empty page: save its own scripts and read the API they name."""
    if (
        snapshot["forms"]
        or snapshot["tables"]
        or sum(not link.get("image") for link in snapshot["links"]) > 2
        or len(snapshot["text"]) >= 400
    ):
        return None
    sources = re.findall(
        r"<script\b[^>]*?\ssrc\s*=\s*[\"']([^\"']+)", data.decode("utf-8", errors="replace"), re.I
    )
    limit = monotonic() + APP_SECONDS
    deadline = limit if deadline is None else min(limit, deadline)
    scripts, read, send, bodies = [], [], [], {}
    for source in list(dict.fromkeys(sources))[:APP_SCRIPTS]:
        try:
            script = resolve_url(url, source)
            if origin(script) != origin(url):
                continue
            _, _, content = fetch(
                script, allowed, cookie, max_bytes=APP_SCRIPT_BYTES, deadline=deadline
            )
            text = redact_value(content.decode("utf-8", errors="replace"), cookie)
            name = hashlib.sha256(content).hexdigest()[:12]
            path = f"{APP_DIR}/potato-app-{name}.js"
            Path(path).write_text(text, encoding="utf-8")
            found = script_urls(text, url)
        except (OSError, http.client.HTTPException, ValueError, RecursionError):
            continue
        scripts.append(path)
        read += found[0]
        send += found[1]
        bodies.update(found[2])
    if not scripts:
        return None
    base = "{0.scheme}://{0.netloc}".format(urlsplit(url))
    read, send = list(dict.fromkeys(read)), list(dict.fromkeys(send))
    app = {
        "note": APP_NOTE + " " + (APP_SEND_POST if post else APP_SEND_OTHER),
        "scripts": scripts,
        "lists": [],
        "data": {},
    }
    plain = [path for path in read if "{" not in path and not SKIP_READS.search(path)]
    missing = []

    def get(path: str):
        """The JSON answer of one API path, or None."""
        try:
            target = resolve_url(url, base + path)
            final, headers, content = fetch(target, allowed, cookie, deadline=deadline)
            if is_json_type(media_type_of(final, headers)):
                return target, redact_value(json.loads(content.decode("utf-8-sig")), cookie)
        except WebReadError as exc:
            if re.match(r"HTTP [45]", str(exc)):
                missing.append(path)
        except (OSError, http.client.HTTPException, LookupError, ValueError, RecursionError):
            pass
        return None

    requests = 0
    for path in plain[:APP_READS]:
        if monotonic() >= deadline:
            break
        requests += 1
        if answer := get(path):
            _describe(*answer, app)

    def active(path: str) -> bool:
        # A module that answered with an error is switched off, with everything below it.
        return not any(path == gone or path.startswith((gone + "/", gone + "?")) for gone in missing)

    read, send = list(filter(active, read)), list(filter(active, send))
    for item in app["lists"]:
        first = item.pop("first")
        key = _record_id(first)
        path = item["url"][len(base) :]
        template = re.compile(re.escape(path) + r"/\{[^{}/]*\}")
        if (
            key is None
            or requests >= APP_READS
            or monotonic() >= deadline
            or not any(template.fullmatch(entry) for entry in read)
        ):
            continue
        requests += 1
        if answer := get(f"{path}/{key}"):
            item["record"] = _dump(answer[1])[:500]
    app["read"] = read[:60]
    app["send"] = [f"POST {path} {bodies.get(path, '')}".rstrip() for path in send[:60]]
    return _fit_app(app)


def code_search(directory: str = APP_DIR):
    """Build the web_code function that is predefined in run_python."""

    def web_code(text: str, before: int = 10, after: int = 3) -> None:
        output = []
        for path in sorted(Path(directory).glob("potato-app-*.js")):
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            windows: list[list[int]] = []
            for number, line in enumerate(lines):
                if text.lower() not in line.lower():
                    continue
                start, end = max(0, number - before), min(len(lines), number + after + 1)
                if windows and start <= windows[-1][1]:
                    windows[-1][1] = end
                else:
                    windows.append([start, end])
            for start, end in windows:
                output.append(f"--- {path.name} line {start + 1}")
                for line in lines[start:end]:
                    at = line.lower().find(text.lower())
                    skip = max(0, at - 200) if len(line) > 400 else 0
                    output.append(line[skip : skip + 400])
        joined = "\n".join(output)
        print(joined[:12_000] if joined else "web_code: no match in the saved page scripts.")

    return web_code


def _lines(parts: list[str]) -> list[str]:
    return list(filter(None, (clean([line]) for line in "".join(parts).splitlines())))


def _once_per_row(fields: list[dict]) -> list[tuple[dict, str]]:
    """(field, note): of the fields that an editable list repeats for every row only the first."""
    kinds: dict[tuple, list] = {}
    for field in fields:
        kind = re.sub(r"\[[^\]]*\]|\d+", "*", field["name"])
        kinds.setdefault((kind, field["type"].lower()), []).append(field)
    result = []
    for field in fields:
        alike = kinds[re.sub(r"\[[^\]]*\]|\d+", "*", field["name"]), field["type"].lower()]
        rows = len(alike) > 3 and (
            len({item["name"] for item in alike}) == 1
            or sum(bool(re.search(r"\d", item["name"])) for item in alike) * 2 > len(alike)
        )
        if not rows:
            result.append((field, ""))
        elif field is alike[0]:
            result.append((field, " (one per row)"))
    return result


def _short_forms(forms: list[dict]) -> list[dict]:
    result = []
    for form in forms:
        fields, inputs = [], []
        for field, note in _once_per_row(form["fields"]):
            kind, name = field["type"].lower(), field["name"]
            if kind not in BUTTON_TYPES:
                inputs.append(kind)
            if kind == "hidden":
                fields.append(f"{name}={field.get('value', '')[:40]}{note}")
            elif "options" in field:
                values = [option["value"][:30] for option in field["options"][:8]]
                fields.append(f"{name}={'|'.join(values)}{note}")
            else:
                fields.append(name + note)
        if form["method"] == "GET" and inputs in (["text"], ["search"]):
            continue
        if len(fields) > 12:
            fields[12:] = [f"... {len(fields) - 12} more"]
        result.append({"method": form["method"], "action": form["action"], "fields": fields})
    return result[:4]


def _fit_map(sections: list[dict]) -> list[dict]:
    """Keep the map below MAP_CHARS. Samples go first, whole sections last."""

    def big() -> bool:
        return len(_dump(sections)) >= MAP_CHARS

    records = [section["record"] for section in sections if "record" in section]
    for limit in (30, 0):
        if not big():
            return sections
        for section in sections:
            if "sample" in section:
                section["sample"] = [cell[:limit] for cell in section["sample"]] if limit else []
        for record in records:
            for table in record["tables"]:
                table["row"] = [cell[:limit] for cell in table["row"]] if limit else []
            record["details"] = {k: v[: limit or 20] for k, v in record["details"].items()}
    for section in sections if big() else []:
        if "text" in section:
            section["text"] = section["text"][:80]
    for part in ("links", "tables", "forms", "details"):
        for record in records if big() else []:
            record.pop(part, None)
    while big() and sections:
        sections.pop()
    return sections


def _usable(start: str, link: str) -> bool:
    try:
        return origin(link) == origin(start) and not SKIP_READS.search(link)
    except ValueError:
        return False


def _module_links(url: str, home: dict, cells: list) -> list[str]:
    """The pages that the entry page's navigation leads to."""
    targets = []
    for link, cell in zip(home["links"], cells):
        target = urldefrag(link["url"]).url
        if (
            cell is None
            and not link.get("image")
            and not ARROWS.fullmatch(link["text"])
            and _usable(url, target)
            and not DOCUMENT_PATH.search(urlsplit(target).path)
            and target not in (urldefrag(url).url, home["url"])
            and target not in targets
        ):
            targets.append(target)
    return targets


def _section_links(target: str, page: dict, inside: set[str]) -> list[str]:
    """Links beside the list at target that lead to other parts of the site, not to its rows."""
    path, base = _query(target)
    found = []
    for link in page.get("links", []):
        address = urldefrag(link["url"]).url
        there, query = _query(address)
        part = there == path and all(query.get(key) == value for key, value in base.items())
        if (
            address not in inside
            and not part  # A page, a filter or a record of this list.
            and not link.get("image")
            and not ARROWS.fullmatch(link["text"])
            and not re.search(r"\d", link["text"])
            and _usable(target, address)
            and not DOCUMENT_PATH.search(there)
            and address not in found
        ):
            found.append(address)
    return found


def map_site(url: str, allowed: set[tuple[str, str, int]], cookie: str) -> dict:
    """Each module list of an HTML site with one sample record. Failures leave parts out."""
    deadline = monotonic() + MAP_SECONDS

    def read(target: str):
        try:
            final, headers, data = fetch(target, allowed, cookie, deadline=deadline)
            page = parse_html(final, headers, data, media_type_of(final, headers))
            if page is None:
                return None
            snapshot = json.loads(redact(page.snapshot(final), cookie))
            plain = [redact_value(line, cookie) for line in _lines(page.plain)]
            return snapshot, plain, page.cell_links
        except (OSError, http.client.HTTPException, LookupError, ValueError, RecursionError):
            return None

    def document(link: dict) -> bool:
        return bool(DOCUMENT_PATH.search(urlsplit(link["url"]).path))

    listed: set[str] = set()

    def documents(page: dict) -> list[dict]:
        found = []
        for link in page["links"]:
            if usable(link["url"]) and document(link) and link["url"] not in listed:
                listed.add(link["url"])
                found.append({"text": link["text"][:80], "url": link["url"]})
        return found[:DOCUMENT_COUNT]

    def usable(link: str) -> bool:
        return _usable(url, link)

    entry = read(url)
    if entry is None:
        return {"sections": []}
    home, home_plain, home_cells = entry
    targets = _module_links(url, home, home_cells)
    pages = [(home["url"], entry)] if home["tables"] else []
    pages += [(target, None) for target in targets[:MAP_SECTIONS]]
    sections, seen = [], []
    for target, found in pages:
        if monotonic() >= deadline:
            break
        found = found or read(target)
        if found is None:
            continue
        page, plain, cells = found
        table = page["tables"][0] if page["tables"] else {"headers": [], "rows": []}
        identity = (page["title"], table)
        if identity in seen:
            continue
        seen.append(identity)
        if target != home["url"]:  # Lines of the entry page are navigation.
            plain = [line for line in plain if line not in home_plain]
        plain = list(filter(None, (PAGE_RUN.sub("", line).strip(" ·|") for line in plain)))
        more = next(
            (
                link["url"]
                for link, cell in zip(page["links"], cells)
                if cell is None
                and (target == home["url"] or link not in home["links"])  # Not navigation.
                and NEXT_LINK.fullmatch(link["text"])
                and urldefrag(link["url"]).url != target
            ),
            None,
        )
        section = {
            "url": target,
            "title": page["title"][:120],
            "text": " | ".join(plain)[:250],
            "headers": [cell[:60] for cell in table["headers"][:18]],
            "rows": len(table["rows"]),
            "sample": [cell[:80] for cell in table["rows"][0][:18]] if table["rows"] else [],
            **({"more": more} if more else {}),
            "forms": _short_forms(page["forms"]),
        }
        if found_documents := documents(page):
            section["documents"] = found_documents
        sections.append(section)
        first = next(
            (
                link["url"]
                for link, cell in zip(page["links"], cells)
                if cell is not None and cell[0] == 0 and usable(link["url"]) and not document(link)
            ),
            None,
        )
        record = read(first) if first and monotonic() < deadline else None
        if record is None:
            continue
        detail = record[0]
        known = {link["url"] for link in page["links"] + home["links"]}
        section["record"] = {
            "url": first,
            "title": detail["title"][:120],
            "details": {k[:60]: v[:80] for k, v in list(detail["details"].items())[:30]},
            "tables": [
                {
                    "headers": [cell[:60] for cell in item["headers"][:18]],
                    "row": [cell[:80] for cell in item["rows"][0][:18]] if item["rows"] else [],
                }
                for item in detail["tables"][:3]
            ],
            "forms": _short_forms(detail["forms"]),
            "links": [
                {"text": link["text"][:60], "url": link["url"]}
                for link in detail["links"]
                if link["url"] not in known
            ][:5],
        }
    if found_documents := documents(home):  # The entry page is not a section of its own.
        sections.append({"url": home["url"], "documents": found_documents})
    return {"sections": _fit_map(sections)}


def fetch_documents(urls: list[str], allowed: set[tuple[str, str, int]], cookie: str) -> dict:
    """Save linked documents for the document reader, under their own file names."""
    deadline = monotonic() + MAP_SECONDS
    folder = tempfile.mkdtemp(prefix="potato-doc-")
    files = []
    for index, url in enumerate(urls[:SITE_FILES]):
        try:
            final, headers, data = fetch(
                url, allowed, cookie, max_bytes=DOCUMENT_BYTES + 1, deadline=deadline
            )
            if len(data) > DOCUMENT_BYTES:
                raise WebReadError("Larger than 3 MiB.")
            if parse_html(final, headers, data, media_type_of(final, headers)) is not None:
                raise WebReadError("The server returned a web page, not the document.")
            name = re.sub(r"[^\w.-]+", "_", _file_name(url))
            path = Path(folder, str(index), name[-100:].lstrip(".") or "document")
            path.parent.mkdir()
            path.write_bytes(data)
            files.append({"url": url, "path": str(path), "pages": _page_count(path, data)})
        except (WebReadError, OSError, http.client.HTTPException, LookupError, ValueError) as exc:
            message = str(exc) if isinstance(exc, WebReadError) else type(exc).__name__
            if "batch byte limit" in message:
                message = "Larger than 3 MiB."
            files.append({"url": url, "error": message})
    return {"files": files}


def _read_web(
    url: str,
    allowed: set[tuple[str, str, int]],
    cookie: str,
    *,
    max_bytes: int = MAX_BYTES,
    deadline: float | None = None,
    text_chars: int = 900,
    rich: bool = False,
    post: bool = True,
    row_links: list | None = None,
    heads: dict | None = None,
) -> tuple[dict, int]:
    requested = url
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
        payload = {
            "kind": "html",
            "url": snapshot["url"],
            "data_path": save(encoded.encode(), ".json"),
            **preview(snapshot, text_chars),
        }
        if rich and heads is not None:
            heads[requested] = [redact_value(head, cookie) for head in page.table_heads]
        if rich and row_links is not None:
            row_links.extend(
                (cell, redact_value(link["url"], cookie))
                for link, cell in zip(page.links, page.cell_links)
                if cell is not None
            )
        if rich:
            app = discover_app(url, data, snapshot, allowed, cookie, deadline, post)
            if app is not None:
                payload["app"] = app
        return payload, len(data)
    if rich and is_json_type(media_type):
        try:
            value = redact_value(json.loads(data.decode("utf-8-sig")), cookie)
        except (ValueError, RecursionError):
            pass  # Not JSON after all; keep it as a file.
        else:
            return (
                {
                    "kind": "json",
                    "url": url,
                    "data_path": save(_dump(value).encode("utf-8"), ".json"),
                    "content_type": media_type,
                    "size": len(data),
                    "json": value,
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
    payload = {
        "kind": "file",
        "content_type": media_type,
        "file_path": save(data, suffix),
        "size": len(data),
    }
    if rich:
        payload["final_url"] = url
    return payload, len(data)


def read_web(
    url: str,
    allowed: set[tuple[str, str, int]],
    cookie: str,
    *,
    text_chars: int = 900,
    rich: bool = False,
    post: bool = True,
) -> dict:
    result = _read_web(url, allowed, cookie, text_chars=text_chars, rich=rich, post=post)[0]
    if result["kind"] == "json":
        result["usage"] = JSON_USAGE
        dumped = _dump(result["json"])
        if len(dumped) > JSON_INLINE_CHARS:
            del result["json"]
            result.update(preview=dumped[:3000], chars=len(dumped))
    return result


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
        elif entry.get("kind") == "json":
            pages.append({"url": entry["url"], "text": _dump(entry["json"]).split("\n")})
        elif entry.get("kind") == "file":
            pages.append({key: entry[key] for key in ("url", "file_path", "content_type")})
    texts = [page for page in pages if "text" in page]
    html = [page for page in texts if "title" in page]
    # Leading lines shared by every page are site navigation.
    if len({tuple(page["text"]) for page in html}) > 1:
        common = 0
        for lines in zip(*(page["text"] for page in html)):
            if len(set(lines)) > 1:
                break
            common += 1
        for page in html:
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


def _plain_text(path: Path) -> dict:
    """The text of a small XML, CSV, JSON or text attachment. Empty for other files."""
    with open(path, "rb") as handle:
        data = handle.read(MAX_ATTACHMENT_TEXT + 1)
    if len(data) > MAX_ATTACHMENT_TEXT or b"\0" in data or data.startswith(b"%PDF"):
        return {}
    try:
        return {"text": data.decode("utf-8-sig")}
    except UnicodeDecodeError:
        return {}


def _failed_page(url, message: str) -> dict:
    """The page shape with nothing in it, so that a loop over pages does not crash."""
    return {
        "ok": False,
        "url": url,
        "final_url": url,
        "error": message,
        "title": "",
        "text": "",
        "details": {},
        "tables": [],
        "links": [],
        "forms": [],
    }


# The column with the title of the table, where a page has several tables with the same headers.
HEADING = "table heading"


def _column_names(headers: list[str], width: int) -> list[str]:
    """One distinct name per column, so that no cell is lost in a dict."""
    names: list[str] = []
    for index in range(width):
        base = headers[index] if index < len(headers) else ""
        base = base or f"Col {index + 1}"
        name, copy = base, 1
        while name in names or name == "_url":
            copy += 1
            name = f"{base} {copy}"
        names.append(name)
    return names


def _query(url: str) -> tuple[str, dict]:
    parsed = urlsplit(url)
    return parsed.path or "/", {k: v for k, v in parse_qsl(parsed.query) if v}


def _page_link(start: str, link: dict) -> tuple[str, int] | None:
    """(parameter, number) when the link is another page of the list at start."""
    try:
        if origin(link["url"]) != origin(start):
            return None
    except ValueError:
        return None
    path, query = _query(link["url"])
    start_path, base = _query(start)
    if path != start_path:
        return None
    changed = [key for key in set(query) | set(base) if query.get(key) != base.get(key)]
    named = [key for key in changed if PAGE_PARAM.fullmatch(key)]
    if len(changed) != 1:
        return None
    key = changed[0]
    value = query.get(key, "1" if named else "0")
    if not value.isdigit() or not (named or NEXT_LINK.fullmatch(link["text"])) or key == "id":
        return None
    return key, int(value)


def _with_param(url: str, key: str, value) -> str:
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != key]
    return urlunsplit(parts._replace(query=urlencode([*query, (key, value)]), fragment=""))


def _records(value) -> tuple[list | None, object]:
    """The record list of a JSON answer and its total."""
    if isinstance(value, list):
        return value, len(value)
    if isinstance(value, dict):
        for key in RECORD_KEYS:
            if isinstance(value.get(key), list):
                return value[key], value.get("total")
        lists = [item for item in value.values() if isinstance(item, list)]
        if len(lists) == 1 and lists[0] and isinstance(lists[0][0], dict):
            return lists[0], value.get("total")
    return None, None


def _list_tables(read, url: str, deadline: float, column: str | None = None) -> tuple:
    """(pages read, problems, tables) of one list; a table is {headers, columns, rows, heading}.

    The paged table comes first. A JSON list is one table without headers."""
    problems: list[str] = []
    links: dict[str, list] = {}
    heads: dict[str, list] = {}

    def fail(pages: int = 0) -> tuple:
        return pages, problems, []

    def pages_of(urls: list) -> list:
        return read(urls, links, deadline, heads)

    first = pages_of([url])[0]
    if not first["ok"]:
        problems.append(first["error"])
        return fail()
    if "json" in first:
        page, pages, seen, rows = first, 0, {url}, []
        while True:
            records, total = _records(page["json"])
            if records is None:
                problems.append("this JSON answer holds no record list")
                break
            rows.extend(records)
            pages += 1
            value = page["json"] if isinstance(page["json"], dict) else {}
            current = dict(parse_qsl(urlsplit(page["url"]).query))
            target = None
            if "nextOffset" in value:
                if value["nextOffset"] is not None:
                    target = _with_param(page["url"], "offset", value["nextOffset"])
            elif isinstance(value.get("next"), str) and value["next"]:
                target = resolve_url(page["url"], value["next"])
            elif isinstance(total, int) and len(rows) < total and records:
                if "offset" in value:
                    target = _with_param(page["url"], "offset", value["offset"] + len(records))
                elif "page" in value:
                    number = int(current.get("page", value["page"]))
                    target = _with_param(page["url"], "page", number + 1)
            if target is None:
                if isinstance(total, int) and len(rows) < total:
                    problems.append(f"the server reports {total} records")
                break
            if target in seen or pages >= ROWS_PAGES or monotonic() >= deadline:
                problems.append("page or time limit reached")
                break
            seen.add(target)
            page = pages_of([target])[0]
            if not page["ok"] or "json" not in page:
                problems.append(f"{target}: {page.get('error', 'not JSON')}")
                break
        keys = list(rows[0]) if rows and isinstance(rows[0], dict) else []
        table = {"headers": [], "columns": keys, "rows": rows, "heading": ""}
        return pages, problems, [table] if pages else []

    tables = [t for t in first.get("tables", []) if t["headers"]]
    if not tables:
        problems.append(
            "no table with headers on this page (for a JavaScript page pass its list API URL)"
        )
        return fail()
    # Page number -> fetched page. The start URL is whatever number its query names.
    start_query = _query(url)[1]
    param = next((k for k in start_query if PAGE_PARAM.fullmatch(k)), None)
    numbers: dict[int, str] = {}
    fetched: dict[int, dict] = {}
    fetched_number = int(start_query[param]) if param and start_query[param].isdigit() else None

    def collect(page: dict) -> None:
        nonlocal param
        for link in page["links"]:
            if found := _page_link(url if param is None else _with_param(url, param, 1), link):
                if param is None:
                    param = found[0]
                if found[0] == param:
                    numbers.setdefault(found[1], urldefrag(link["url"]).url)

    collect(first)
    if fetched_number is None:
        named = bool(param and PAGE_PARAM.fullmatch(param))
        fetched_number = 1 if named or param is None else 0
    fetched[fetched_number] = first
    while True:
        if param and PAGE_PARAM.fullmatch(param) and numbers:
            # "1 2 3 … 48": fill the numbers in between.
            for number in range(1, min(max(numbers), ROWS_PAGES) + 1):
                numbers.setdefault(number, _with_param(url, param, number))
        waiting = [n for n in sorted(numbers) if n not in fetched]
        if not waiting:
            break
        if len(fetched) >= ROWS_PAGES:
            problems.append(f"the limit of {ROWS_PAGES} pages was reached")
            break
        if monotonic() >= deadline:
            problems.append(f"time limit reached after {len(fetched)} pages")
            break
        batch = waiting[: min(10, ROWS_PAGES - len(fetched))]
        for number, page in zip(batch, pages_of([numbers[n] for n in batch])):
            fetched[number] = page
            if page["ok"]:
                collect(page)
            else:
                problems.append(f"page {number}: {page['error']}")
    # A page can hold several tables, and the page links belong to only one of them.
    groups: dict[tuple, list] = {}
    several: set[tuple] = set()  # Headers that tables of one page share, such as one per warehouse.
    for number in sorted(fetched):
        page, found = fetched[number], set()
        for index, table in enumerate(page.get("tables", [])):
            key = tuple(table["headers"])
            if table["headers"]:
                if key in found:
                    several.add(key)
                found.add(key)
                groups.setdefault(key, []).append((page, index, table["rows"]))
    for key, parts in groups.items():
        of_page: dict[int, list] = {}
        for page, _, table_rows in parts:
            of_page.setdefault(id(page), []).append(table_rows)
        same = list(of_page.values())
        if len(same) > 1 and all(item == same[0] for item in same):
            groups[key] = parts[: len(same[0])]  # The same rows on every page: not the paged table.
    sizes = {key: sum(len(part[2]) for part in parts) for key, parts in groups.items()}
    if column is not None:
        sizes = {key: size for key, size in sizes.items() if column in key}
        if not sizes:
            problems.append(f"no table with a column {column!r} on this page")
            return fail()
    tables = []
    for key in sorted(groups, key=lambda key: -sizes.get(key, -1)):
        headers, columns, rows = list(key), [], []
        titles = [
            (heads.get(page["url"], [])[index : index + 1] or [""])[0]
            for page, index, _ in groups[key]
        ]
        if key in several and len(set(titles)) < 2:
            titles = [f"table {index + 1}" for _, index, _ in groups[key]]
        for (page, index, table_rows), title in zip(groups[key], titles):
            records = {}
            for (at, row), target in links.get(page["url"], []):
                if at == index and _usable(url, target):
                    records.setdefault(row, target)
            for row, cells in enumerate(table_rows):
                if len(cells) == 1 and len(headers) > 1:
                    continue  # "No data" and group rows spanning the table.
                names = _column_names(headers, max(len(headers), len(cells)))
                columns = names if len(names) > len(columns) else columns
                record = {n: cells[i] if i < len(cells) else "" for i, n in enumerate(names)}
                if key in several:
                    record[HEADING] = title
                if row in records:
                    record["_url"] = records[row]
                rows.append(record)
        columns = columns or _column_names(headers, len(headers))
        tables.append(
            {
                "headers": headers,
                "columns": [*columns, HEADING] if key in several else columns,
                "rows": rows,
                "pages": len({id(page) for page, _, _ in groups[key]}),
                "heading": "" if key in several else titles[0],
            }
        )
    return tables[0]["pages"], problems, tables


def _rows_reader(read):
    """web_rows on top of the function that reads pages for web_pages."""

    def web_rows(url: str, column: str | None = None) -> list[dict]:
        seconds = ROWS_SECONDS
        if hasattr(signal, "getitimer"):
            left = signal.getitimer(signal.ITIMER_REAL)[0]
            if left:
                seconds = min(seconds, left - 3)
        pages, problems, tables = _list_tables(read, url, monotonic() + seconds, column)
        table = tables[0] if tables else {"columns": [], "rows": []}
        rows = table["rows"]
        for other in tables[1:]:
            only = next(
                (name for name in other["headers"] if name and name not in table["headers"]), None
            )
            if only and column is None:
                print(
                    f"web_rows: another table here has {len(other['rows'])} rows "
                    f"({', '.join(other['headers'])[:200]}): web_rows(url, column={only!r})"
                )
        print(
            f"web_rows: {len(rows)} rows from {pages} pages; "
            f"columns: {', '.join(table['columns'])}"
        )
        if problems:
            print(f"web_rows: WARNING, the list is INCOMPLETE: {'; '.join(problems[:3])}")
        return records(rows, read)

    return web_rows


class Row(list):
    """The cells of a table row, by position or by column name like the rows of web_rows."""

    def __init__(self, cells, names):
        super().__init__(cells)
        self.names = names

    def __getitem__(self, key):
        if not isinstance(key, str):
            return super().__getitem__(key)
        if key not in self.names:
            raise KeyError(f"{key!r}; the columns are {self.names}")
        return super().__getitem__(self.names.index(key))

    def get(self, key, default=None):
        return self[key] if key in self.names else default

    def keys(self):
        return list(self.names)

    def items(self):
        return list(zip(self.names, self))


def named_rows(page: dict) -> dict:
    """Give the rows of the page's tables their column names, where every cell has one."""
    for table in page.get("tables") or ():
        names = table.get("headers") or []
        table["rows"] = [
            Row(row, names) if type(row) is list and len(row) == len(names) else row
            for row in table.get("rows") or ()
        ]
    return page


class Record(dict):
    """A row of a list. Its record page, row["_page"], is read when it is first used."""

    def __init__(self, row: dict, load):
        super().__init__(row)
        self.load = load

    def __missing__(self, key):
        if key == "_page" and "_url" in self:
            self.load(self)
            return self[key]
        raise KeyError(f"{key!r}; this row has {list(self)}")

    def get(self, key, default=None):
        return self[key] if key in self or key == "_page" and "_url" in self else default


def records(rows: list[dict], read) -> list[Record]:
    """The rows as Records. The first page is read alone, the next ones 200 at a time."""
    result: list[Record] = []
    used = False

    def load(row: Record) -> None:
        nonlocal used
        todo = [row]
        if used:
            start = next((i + 1 for i, item in enumerate(result) if item is row), len(result))
            later = (item for item in result[start:] if "_url" in item and "_page" not in item)
            todo += islice(later, MAX_SESSION_URLS - 1)
        used = True
        pages = read([item["_url"] for item in todo])
        for item, page in zip(todo, pages):
            if page["ok"]:
                item["_page"] = page
        if not pages[0]["ok"]:
            raise KeyError(f"'_page'; {pages[0]['url']}: {pages[0]['error']}")

    result.extend(Record(row, load) for row in rows)
    return result


class Pages(list):
    """The pages in request order; also readable as a dict keyed by the requested URL."""

    def _by_url(self) -> dict:
        return {page["url"]: page for page in self}

    def __getitem__(self, key):
        return self._by_url()[key] if isinstance(key, str) else super().__getitem__(key)

    def __contains__(self, key):
        return key in self._by_url() if isinstance(key, str) else super().__contains__(key)

    def get(self, key, default=None):
        return self._by_url().get(key, default)

    def keys(self):
        return self._by_url().keys()

    def values(self):
        return self._by_url().values()

    def items(self):
        return self._by_url().items()


def _file_name(url: str) -> str:
    """The document's name: from a query value such as ?ten=a.pdf, else from the path."""
    parts = urlsplit(url)
    for _, value in parse_qsl(parts.query):
        if SITE_FILE.search(value):
            return PurePosixPath(value).name
    return unquote(PurePosixPath(parts.path).name)


def _page_count(path: Path, data: bytes) -> int:
    if not data.startswith(b"%PDF"):
        return 1
    try:
        info = subprocess.run(["pdfinfo", str(path)], capture_output=True, timeout=3)
        found = re.search(rb"^Pages:\s+(\d+)", info.stdout, re.M)
        return int(found[1]) if found else 1
    except (OSError, subprocess.SubprocessError):
        return 1


def _is_document(url: str) -> bool:
    return bool(SITE_FILE.search(_file_name(url)))


def _file_route(templates: list[str], field: str) -> str | None:
    """The script's read template that serves a file named in a record field."""
    routes = [
        route for route in templates if len(re.findall(r"\{[^{}]*\}", route)) == 1
        and (FILE_ROUTE.search(route) or re.search(r"\{(?:\w*name|file|ten)\}", route, re.I))
    ]
    named = [route for route in routes if field.lower().rstrip("s") in route.lower()]
    return (named or routes or [None])[0]


def _strings(value, field: str = ""):
    """(field, string) for every string in a JSON value."""
    if isinstance(value, str):
        yield field, value
    elif isinstance(value, dict):
        for key, item in value.items():
            if key not in ("_page", "_url", "_files"):
                yield from _strings(item, key)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item, field)


def _record_files(record: dict, navigation: set, templates: list, base: str) -> list[dict]:
    """The documents that one record links to or shows."""
    found: dict[str, str] = {}
    page = record.get("_page")
    if page and page.get("ok"):
        if "file_path" in page and "json" not in page:
            found[record["_url"]] = _file_name(record["_url"])
        for link in page.get("links", []):
            target = urldefrag(link["url"]).url
            if target not in navigation and _usable(base, target):
                if link.get("image") or _is_document(target):
                    found.setdefault(target, _file_name(target) or link["text"])
    value = page.get("json") if page else None
    if templates:
        for field, text in _strings(value if value is not None else record):
            if len(text) > 200 or "\n" in text or not SITE_FILE.search(text):
                continue
            if text.startswith("/"):
                target = resolve_url(base, text)
            else:
                route = _file_route(templates, field)
                if route is None or "://" in text:
                    continue
                target = resolve_url(base, re.sub(r"\{[^{}]*\}", quote(text, safe=""), route))
            if _usable(base, target):
                found.setdefault(target, PurePosixPath(text).name)
    return [{"name": name, "url": url, "text": ""} for url, name in found.items()]


def _list_names(titles: list[str]) -> list[str]:
    """Page titles without the site name that most of them share."""
    split = [re.split(r"\s+[-–—|·]\s+", title) for title in titles]
    counts: dict[str, int] = {}
    for parts in split:
        for part in set(parts) if len(parts) > 1 else ():
            counts[part] = counts.get(part, 0) + 1
    common = {part for part, count in counts.items() if count > 1 and count * 2 >= len(titles)}
    return [" - ".join(p for p in parts if p not in common) or parts[0] for parts in split]


def _unique(name: str, taken) -> str:
    result, number = name, 1
    while result in taken:
        number += 1
        result = f"{name} ({number})"
    return result


def _cell(value) -> str:
    return "" if value is None else re.sub(r"\s+", " ", str(value)).strip()


def _states(rows: list[dict], columns: list[str]) -> dict[str, dict[str, int]]:
    """Columns with few different values, such as states and types: {column: {value: rows}}."""
    found = {}
    for column in columns:
        counts: dict[str, int] = {}
        for row in rows:
            value = _cell(row.get(column))
            counts[value] = counts.get(value, 0) + 1
            if len(counts) > SITE_VALUES or len(value) > 40:
                break
        else:
            if 1 < len(counts) and len(rows) >= 2 * len(counts):
                found[column] = dict(sorted(counts.items(), key=lambda item: -item[1]))
    return found


def _open_rows(rows: list[dict], states: dict, ids: set[str]) -> list[dict]:
    """Rows that the task names or that are in a rare state: usually the ones to work on."""
    chosen = {i for i, row in enumerate(rows) if any(_cell(v) in ids for v in row.values())}
    rare = sorted(
        (count, column, value)
        for column, counts in states.items()
        for value, count in counts.items()
        if value and count * 20 <= len(rows)
    )
    for _, column, value in rare:
        more = {i for i, row in enumerate(rows) if _cell(row.get(column)) == value}
        if len(chosen | more) <= SITE_OPEN_ROWS:
            chosen |= more
    return [rows[i] for i in sorted(chosen)][:SITE_OPEN_ROWS]


def _facts(row: dict, columns: list[str]) -> list[tuple[str, str]]:
    """What the row's cells do not show: other fields, its record page and its files."""
    page = row.get("_page") or {}
    record = page.get("json")
    fields = {k: v for k, v in row.items() if k not in columns and not k.startswith("_")}
    if isinstance(record, dict):
        fields |= record
    found = [
        (k, (_dump(v) if isinstance(v, (dict, list)) else _cell(v))[:SITE_CELL])
        for k, v in fields.items()
        if v not in (None, "", [], {}) and not (k in columns and _cell(v) == _cell(row.get(k)))
    ]
    if record is None:
        found += [(k, _cell(v)[:SITE_CELL]) for k, v in page.get("details", {}).items() if v]
        for table in page.get("tables", [])[:3]:
            lines = " / ".join(" | ".join(map(_cell, cells)) for cells in table["rows"])
            found.append((" | ".join(map(_cell, table["headers"])), lines[:SITE_CELL]))
        text = _cell(page.get("text"))
        for column in columns:  # The list cuts long texts, such as what a customer wrote.
            cell = _cell(row.get(column))
            start = cell.rstrip("….")
            if len(start) < 30 or start not in text or any(v.startswith(start) for _, v in found):
                continue
            whole = text[text.index(start):][:SITE_CELL]
            # Text after a whole sentence is usually only the next button.
            if len(whole) > len(start) + (30 if cell[-1] in ".!?" and cell[-3:] != "..." else 1):
                found.append((column, whole))
        if page.get("ok") and not page.get("details") and not page.get("tables"):
            found.append(("text", text[:SITE_CELL]))
    return found + [("file", file["name"]) for file in row.get("_files", [])]


def _shown(rows: list[dict], columns: list[str], limit: int = SITE_SHOWN_LIST) -> str:
    """Rows as text: one line each, and a line with what only the record page has."""
    facts = [_facts(row, columns) for row in rows]
    same = set(facts[0]).intersection(*facts[1:]) if len(rows) > 1 else set()
    lines = [" | ".join(columns)]
    if same:
        lines.append(
            "(the same on all their record pages: "
            + "; ".join(f"{k}: {v}" for k, v in facts[0] if (k, v) in same) + ")"
        )
    used = sum(map(len, lines))
    for number, (row, extra) in enumerate(zip(rows, facts)):
        cells = [_cell(row.get(column))[:SITE_CELL] for column in columns]
        text = " | ".join(cells)
        more = "; ".join(f"{k}: {v}" for k, v in extra if (k, v) not in same and v not in cells)
        text += f"\n  + {more}" if more else ""
        if used + len(text) > limit:
            lines.append(f"({len(rows) - number} more rows are in `site`)")
            return "\n".join(lines) if number else ""
        used += len(text) + 1
        lines.append(text)
    return "\n".join(lines)


def read_site(
    url: str,
    allowed: set[tuple[str, str, int]],
    session_path: str = SESSION_PATH,
    path: str = SITE_PATH,
    ids: list[str] = (),  # Those in the task text.
) -> dict:
    """Read every list, record page and small text file; save them and return a summary."""
    deadline = monotonic() + SITE_SECONDS
    read = page_reader([list(item) for item in allowed], session_path).read
    links: dict[str, list] = {}
    home = read([url], links, deadline)[0]
    if not home["ok"]:
        return {"lists": []}
    base = "{0.scheme}://{0.netloc}".format(urlsplit(home["final_url"]))
    app = home.get("app")
    templates: list[str] = []
    record_urls: dict[str, str] = {}  # List URL -> record URL prefix (JavaScript app).
    navigation = {urldefrag(link["url"]).url for link in home["links"]}
    if app:
        for item in app["lists"]:
            route = item["url"][len(base) :].split("?")[0]
            if any(re.fullmatch(re.escape(route) + r"/\{[^{}/]*\}", t) for t in app.get("read", [])):
                record_urls[item["url"]] = item["url"].split("?")[0]
        templates = [t for t in app.get("read", []) if not any(
            t.startswith(prefix[len(base) :] + "/{") for prefix in record_urls.values())]
        targets = [item["url"] for item in app["lists"]]
    else:
        cells = [None] * len(home["links"])
        for (table, _), target in links.get(url, []):
            for index, link in enumerate(home["links"]):
                if link["url"] == target and cells[index] is None:
                    cells[index] = table
                    break
        targets = _module_links(url, home, cells)[:SITE_SECTIONS]
        if home["tables"]:
            targets.insert(0, url)

    lists, seen, problems, form_pages = [], [], [], []
    complete = len(targets) <= SITE_SECTIONS + 1
    targets = targets[: SITE_SECTIONS + 1]
    known = {urldefrag(link).url for link in (url, home["url"], home["final_url"], *targets)}
    room = SITE_MORE_SECTIONS
    for target in targets:  # Grows while the lists name more parts of the site.
        if monotonic() >= deadline:
            problems.append(f"time limit: {target} not read")
            continue
        found: dict[str, list] = {}

        def reader(urls, row_links=None, until=None, heads=None, first=target):
            pages = read(urls, row_links, until, heads)
            if not found and pages and pages[0]["url"] == first:
                found["page"] = pages[0]
                found["inside"] = {t for _, t in (row_links or {}).get(first, [])}
            return pages

        _, issues, tables = _list_tables(reader, target, deadline)
        page = found.get("page")
        if not page or not page["ok"]:
            continue
        forms = [form for form in page.get("forms", []) if form["method"] != "GET"]
        if not app:
            more = [link for link in _section_links(target, page, found["inside"]) if link not in known]
            complete = complete and len(more) <= room
            targets += more[:room]
            known.update(more[:room])
            room -= len(more[:room])
            if forms and not tables:
                form_pages.append((page.get("title") or "", target, forms))
        if not tables:
            continue
        # Links outside the data cells are navigation.
        navigation |= {
            urldefrag(link["url"]).url
            for link in page.get("links", [])
            if link["url"] not in found["inside"]
        }
        title = page.get("title") or ""
        for number, table in enumerate(tables):
            identity = json.dumps([table["headers"], table["rows"]], ensure_ascii=False)
            if identity in seen or not table["rows"]:
                continue
            seen.append(identity)
            rows = table["rows"]
            if app:
                rows = [dict(row) for row in rows if isinstance(row, dict)]
                for row in rows:
                    row.pop("_url", None)
                    key = _record_id(row)
                    if target in record_urls and key:
                        row["_url"] = f"{record_urls[target]}/{key}"
                name = PurePosixPath(urlsplit(target).path).name
                columns = [c for c in table["columns"] if c != "_url"]
            else:
                name, columns = "", table["columns"]
            lists.append(
                {
                    "name": name,
                    "title": title,
                    "heading": table["heading"] if number else "",
                    "number": number,
                    "url": target,
                    "columns": columns,
                    "rows": rows,
                    "incomplete": "; ".join(issues[:2]),
                    "forms": [] if number or app else forms,
                }
            )
    if not app:
        titles = [home["title"], *(item["title"] for item in lists), *(page[0] for page in form_pages)]
        names = _list_names(titles)[1:]
        for item, name in zip(lists, names):
            heading = item["heading"]
            item["name"] = heading if heading and heading != name else name or "List"
    taken: list[str] = []
    for item in lists:
        item["name"] = _unique(item["name"], taken)
        taken.append(item["name"])

    # Rows to show: short lists whole; of long lists the probable work and the records it names.
    for item in lists:
        item["states"] = _states(item["rows"], item["columns"])
        item["show"] = (
            item["rows"] if len(item["rows"]) <= SITE_OPEN_ROWS
            else _open_rows(item["rows"], item["states"], set(ids))
        )
    named = {  # Also a code in the middle of a message.
        word for item in lists for row in item["show"] for key, value in row.items() if key != "_url"
        for word in re.findall(r"\w[\w./-]*\w", _dump(value) if isinstance(value, (dict, list)) else _cell(value))
    }
    for item in lists:
        if len(item["rows"]) > SITE_OPEN_ROWS and item["columns"]:
            key = item["columns"][0]
            linked = [
                row for row in item["rows"]
                if row not in item["show"] and _cell(row.get(key)) in named
                and re.search(r"\d", _cell(row.get(key)))
            ]
            if len(item["show"]) + len(linked) <= SITE_OPEN_ROWS:
                item["show"] = item["show"] + linked

    # Record pages, small lists first.
    wanted: list[str] = []
    for item in sorted(lists, key=lambda item: len(item["rows"])):
        urls = dict.fromkeys(row["_url"] for row in item["rows"] if row.get("_url"))
        fresh = [u for u in urls if u not in wanted]
        item["pages"] = len(item["rows"]) <= SITE_ROWS_ONLY and len(wanted) + len(fresh) <= SITE_RECORDS
        if item["pages"]:
            wanted += fresh
        else:  # The shown rows, and the first one as a sample.
            few = [row["_url"] for row in [*item["show"], *item["rows"][:1]] if row.get("_url")]
            wanted += [u for u in dict.fromkeys(few) if u not in wanted]
    with ThreadPoolExecutor(SITE_WORKERS) as pool:
        pages = dict(zip(wanted, pool.map(lambda u: read([u], None, deadline)[0], wanted)))
        documents: dict[str, str] = {}
        owners: dict[str, str] = {}  # Document -> the first list that has it.
        for item in lists:
            for row in item["rows"]:
                if row.get("_url") in pages:
                    row["_page"] = dict(pages[row["_url"]])
                row["_files"] = _record_files(row, navigation, templates, base)
                if "_page" in row:
                    row["_page"]["links"] = [
                        link for link in row["_page"].get("links", [])
                        if urldefrag(link["url"]).url not in navigation
                    ]
                for f in row["_files"]:
                    documents[f["url"]] = f["name"]
                    owners.setdefault(f["url"], item["name"])
        small = [u for u, name in documents.items() if SITE_TEXT_FILE.search(name)]
        texts = {
            u: page.get("text", "")
            for u, page in zip(small, pool.map(lambda u: read([u], None, deadline)[0], small))
            if page["ok"]
        }
    for item in lists:
        for row in item["rows"]:
            for file in row["_files"]:
                file["text"] = texts.get(file["url"], "")

    cookie = Path(session_path).read_text(encoding="utf-8").strip()
    site = {item["name"]: item["rows"] for item in lists}
    Path(path).write_text(redact(site, cookie), encoding="utf-8")

    def short(value) -> str:
        return str(value)[:80]

    summary = []
    for item in lists:
        rows = item["rows"]
        page = next((r["_page"] for r in rows if r.get("_page", {}).get("ok")), None)
        entry = {
            "name": item["name"],
            "url": item["url"],
            "count": len(rows),
            "columns": item["columns"][:18],
            "sample": [short(rows[0].get(c, "")) for c in item["columns"][:18]],
            "record_pages": "all" if item["pages"] and any("_page" in r for r in rows) else
                            "none" if not any(r.get("_url") for r in rows) else "rows only",
            "failed": sum(not r["_page"]["ok"] for r in rows if "_page" in r),
            "documents": len({f["url"] for r in rows for f in r["_files"]}),
        }
        if item["states"]:
            entry["values"] = dict(list(item["states"].items())[:6])
        if item["incomplete"]:
            entry["incomplete"] = item["incomplete"][:200]
        if item["forms"]:
            entry["forms"] = _short_forms(item["forms"])
        if text := next((f["text"] for r in rows for f in r["_files"] if f["text"]), ""):
            entry["text"] = text[:500]
        if page and "json" not in page:
            entry["record"] = {
                "url": page["url"],
                "title": page["title"][:120],
                "details": {k[:60]: short(v) for k, v in list(page["details"].items())[:30]},
                "tables": [
                    {
                        "headers": [short(c) for c in t["headers"][:18]],
                        "row": [short(c) for c in t["rows"][0][:18]] if t["rows"] else [],
                    }
                    for t in page["tables"][:3]
                ],
                "forms": _short_forms(page["forms"]),
            }
        summary.append(entry)
    shown, room = {}, SITE_SHOWN  # The shortest first, so that most lists fit.
    texts_of = {item["name"]: _shown(item["show"], item["columns"]) for item in lists if item["show"]}
    for name, text in sorted(texts_of.items(), key=lambda pair: len(pair[1])):
        if text and len(text) <= room:
            shown[name] = text
            room -= len(text)
    pending = [[u, name, owners[u]] for u, name in documents.items() if u not in texts]
    result = {
        "app": bool(app),
        "lists": summary,
        "shown": [
            {"name": item["name"], "rows": len(item["show"]), "count": len(item["rows"]),
             "text": shown[item["name"]]}
            for item in lists if item["name"] in shown
        ],
        "complete": not problems and complete,
        "form_pages": [
            {"form page": name, "url": target, "forms": _short_forms(forms)}
            for name, (_, target, forms) in zip(names[len(lists):] if not app else (), form_pages)
        ],
        "documents": pending[:SITE_FILES],
        "left_out": max(0, len(pending) - SITE_FILES),
        "links": [
            link["url"] for link in home["links"] if DOCUMENT_PATH.search(urlsplit(link["url"]).path)
        ][:DOCUMENT_COUNT],
        "problems": problems[:5],
    }
    return json.loads(redact(result, cookie))


def page_reader(allowed: list, session_path: str = SESSION_PATH, post: bool = True):
    """Build the web_pages function that is predefined in run_python."""
    origins = {tuple(item) for item in allowed}

    def read(
        urls, row_links: dict | None = None, until: float | None = None, heads: dict | None = None
    ) -> Pages:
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
        if until is not None:
            deadline = min(deadline, until)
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
                cells: list = []
                payload, size = _read_web(
                    url,
                    origins,
                    cookie,
                    max_bytes=min(MAX_BYTES, remaining),
                    deadline=deadline,
                    rich=True,
                    post=post,
                    row_links=None if row_links is None else cells,
                    heads=heads,
                )
                if row_links is not None:
                    row_links[url] = cells
                total_bytes += size
                done[url] = page = {"ok": True, "url": url, "final_url": url}
                if payload["kind"] == "html":
                    snapshot = _load_snapshot(payload["data_path"])
                    Path(payload["data_path"]).unlink()
                    page.update(snapshot, url=url, final_url=snapshot["url"])
                    if "app" in payload:
                        page["app"] = payload["app"]
                elif payload["kind"] == "json":
                    page.update(
                        final_url=payload["url"],
                        file_path=payload["data_path"],
                        **{key: payload[key] for key in ("content_type", "size", "json")},
                    )
                else:
                    page.update(
                        {key: payload[key] for key in ("file_path", "content_type", "size")},
                        final_url=payload["final_url"],
                        **_plain_text(Path(payload["file_path"])),
                    )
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
                done[url] = _failed_page(url, message)
        results = [done[item if isinstance(item, str) else str(item)] for item in items]
        if cookie:
            results = json.loads(redact({"results": results}, cookie))["results"]
        for page in results:
            named_rows(page)
        errors = [page for page in results if not page["ok"]]
        if errors:
            first = "; ".join(
                f"{page['url'][:120]}: {page['error']}" for page in errors[:3]
            )
            if row_links is None and until is None:
                print(f"web_pages: {len(errors)} of {len(results)} URLs failed. {first}")
        return Pages(results)

    def web_pages(urls) -> list[dict]:
        return read(urls)

    web_pages.read = read
    web_pages.rows = _rows_reader(read)
    return web_pages


def _json_body(fields) -> str:
    return json.dumps(fields, ensure_ascii=False, allow_nan=False)


def _post_key(url: str, fields: dict, as_json: bool = False) -> str:
    body = (
        "json\n" + json.dumps(fields, ensure_ascii=False, sort_keys=True)
        if as_json
        else urlencode(form_pairs(fields))
    )
    request = resolve_url(url, url) + "\n" + body
    return hashlib.sha256(request.encode("utf-8", errors="replace")).hexdigest()


def _append_log(path: str, record: dict, cookie: str) -> None:
    line = redact(record, cookie) + "\n"
    descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(descriptor, "ab") as handle:
        handle.write(line.encode("utf-8", errors="replace"))


def _log_records(data: bytes):
    for line in data.split(b"\n"):
        try:
            record = json.loads(line)
        except ValueError:
            continue  # A killed process may leave a partial line.
        if isinstance(record, dict):
            yield record


def logged_submit(
    url: str,
    fields: dict,
    method: str,
    allowed: set[tuple[str, str, int]],
    cookie: str,
    *,
    by: str,
    log_path: str = POST_LOG,
    as_json: bool = False,
) -> dict:
    """submit_web with an "attempt" line before sending and a "result" line after."""
    key = _post_key(url, fields, as_json)
    record = {"by": by, "key": key, "url": url, "fields": fields}
    if as_json:
        record["json"] = True
    logged = True
    try:
        _append_log(log_path, {"event": "attempt", **record}, cookie)
    except OSError:
        # Without the log web_post cannot promise a single send. web_submit still can.
        if by == "web_post":
            return {"url": url, "error": "Not sent: the request log cannot be written."}
        logged = False
    result = submit_web(url, fields, method, allowed, cookie, as_json=as_json)
    if logged:
        try:
            _append_log(log_path, {"event": "result", **record, "result": result}, cookie)
        except OSError:
            pass  # The attempt line alone already means "unknown".
    return result


def _previous_result(url: str, key: str, log_path: str) -> dict | None:
    """What an identical earlier request means now. None allows sending."""
    try:
        data = Path(log_path).read_bytes()
    except FileNotFoundError:
        return None
    last = None
    for record in _log_records(data):
        if record.get("key") == key:
            last = record
    if last is None:
        return None
    result = last.get("result") or {}
    status = result.get("http_status")
    if isinstance(status, int):
        return None if status >= 400 else {**result, "already_sent": True}
    return {
        **unknown_outcome(url, "No answer to an earlier identical request."),
        "note": "Check the current state with web_pages. repeat=True sends it again.",
        "already_sent": True,
    }


def _split_long(fields: dict) -> tuple[dict, dict]:
    """The short values, which say what a record is, and the long texts such as the body of a letter."""
    long = {k: v for k, v in fields.items() if isinstance(v, str) and ("\n" in v or len(v) > LONG_VALUE)}
    return {k: v for k, v in fields.items() if k not in long}, long


def _same_record(url: str, fields: dict, log_path: str) -> dict | None:
    """An accepted request that differs only in its long text: probably the same letter or note again."""
    short, long = _split_long(fields)
    if not short or not long:
        return None
    try:
        data = Path(log_path).read_bytes()
    except FileNotFoundError:
        return None
    for record in _log_records(data):
        result = record.get("result") or {}
        if record.get("url") != url or not isinstance(record.get("fields"), dict) or result.get("needs_confirmation"):
            continue
        if not isinstance(result.get("http_status"), int) or result["http_status"] >= 400:
            continue
        old_short, old_long = _split_long(record["fields"])
        if old_short == short and old_long.keys() == long.keys():
            return {
                "error": (
                    f"Not sent: the server has already accepted this form with the same {', '.join(short)}; only "
                    f"{', '.join(long)} differs. Sending it again would create a second record. A form that comes back "
                    "empty is ready for the next record and does not show what was saved. Look for the saved record in "
                    "the lists first. Only if the first answer reported an error or two records are wanted: repeat=True."
                ),
                "earlier": {key: result[key] for key in ("http_status", "title", "text") if key in result},
            }
    return None


def _emptied(forms: list[dict], sent: list[tuple[str, str]]) -> list[str]:
    """Fields that were sent with a text and are empty in the same form of the answer."""
    values = {name: value for name, value in sent if value}
    for form in forms:
        fields = {f["name"]: f for f in form["fields"] if f.get("name")}
        if form["method"] == "POST" and len(values.keys() & fields.keys()) >= max(2, len(values) - 1):
            return [
                name for name in values
                if name in fields and fields[name]["type"].lower() in ("text", "textarea", "number")
                and not fields[name].get("value")
            ]
    return []


def _form_values(form: dict) -> dict | None:
    """What a browser would send for this form, or None if input is still needed."""
    if len(form["fields"]) >= 100:  # compact_forms may have cut some off.
        return None
    pairs, buttons, radios, chosen = [], [], set(), set()
    for field in form["fields"]:
        kind, name = field["type"].lower(), field["name"]
        value = field.get("value", "")
        if field.get("truncated") or kind in ("file", "password"):
            return None
        if kind == "hidden":
            pairs.append((name, value))
        elif kind in BUTTON_TYPES:
            if kind == "submit" and not CANCEL_WORDS.search(f"{name} {value}"):
                buttons.append((name, value))
        elif kind == "radio":
            radios.add(name)
            if field.get("checked"):
                chosen.add(name)
                pairs.append((name, value or "on"))
        elif kind == "checkbox":
            if not field.get("checked"):
                return None
            pairs.append((name, value or "on"))
        else:
            if "options" in field:
                selected = [o["value"] for o in field["options"] if o["selected"]]
                value = selected[-1] if selected else ""
            if not value:
                return None
            pairs.append((name, value))
    # With several buttons the choice between them belongs to the caller.
    if radios - chosen or len(buttons) > 1:
        return None
    values: dict[str, list[str]] = {}
    for name, value in pairs + buttons:
        if "[redacted]" in value:
            return None
        values.setdefault(name, []).append(value)
    return {name: item[0] if len(item) == 1 else item for name, item in values.items()}


def confirm_request(result: dict) -> dict | None:
    actions = result.get("confirm_actions") or []
    if not result.get("needs_confirmation") or len(actions) != 1:
        return None
    forms = [
        form
        for form in result.get("forms", [])
        if form["action"] == actions[0] and form["method"] == "POST"
    ]
    fields = _form_values(forms[0]) if len(forms) == 1 else None
    return None if fields is None else {"url": actions[0], "fields": fields}


def _form_kind(action: str) -> str:
    """The same for one form on the pages of all records."""
    return re.sub(r"[^/?&=]*\d[^/?&=]*", "#", urlsplit(action)._replace(scheme="", netloc="").geturl())


def post_sender(
    allowed: list, session_path: str = SESSION_PATH, log_path: str = POST_LOG
):
    """Build the web_post function that is predefined in run_python."""
    origins = {tuple(item) for item in allowed}
    lock = threading.Lock()
    known: set[str] = set()

    def show_next_forms(url, result):
        """A new record often takes its lines on its own page. Scripts that print only the title miss that."""
        known.add(_form_kind(url))
        for form in result.get("forms", []):
            names = [f["name"] for f in form["fields"] if f.get("name") and f["type"].lower() not in ("hidden", "submit")]
            kind = _form_kind(form["action"])
            if form["method"] != "POST" or not names or kind in known or form["action"] in result.get("confirm_actions", []):
                continue
            known.add(kind)
            print(
                f"web_post: the page that came back, {result.get('title') or url!r}, also has this form: "
                f"POST {form['action']} with {', '.join(names)}"
            )

    def send(url, fields, repeat, as_json):
        try:
            if not isinstance(url, str) or len(url) > 4096 or origin(url) not in origins:
                return {"error": "Not sent: use an absolute URL on an origin named in the task."}
        except ValueError:
            return {"error": "Not sent: use an absolute HTTP(S) URL without credentials."}
        if as_json:
            try:
                if not isinstance(fields, (dict, list)):
                    raise TypeError
                size = len(_json_body(fields).encode("utf-8"))
                _post_key(url, fields, True)
            except (TypeError, ValueError, RecursionError):
                return {"error": "Not sent: a JSON body must be a dict or list of JSON values."}
        elif not isinstance(fields, dict) or not all(
            isinstance(name, str)
            and all(
                isinstance(item, (str, int, float))
                for item in (value if isinstance(value, list) else [value])
            )
            for name, value in fields.items()
        ):
            return {"error": "Not sent: fields must map names to values or lists of values."}
        else:
            size = len(urlencode(form_pairs(fields)))
        if size > MAX_SUBMIT_BYTES:
            return {"error": "Not sent: form data exceeds 64 KiB."}
        try:
            cookie = Path(session_path).read_text(encoding="utf-8").strip()
        except (OSError, ValueError):
            cookie = ""
        if not cookie or any(ord(char) < 32 for char in cookie):
            return {"error": "Not sent: the task session cookie is missing or invalid."}
        if not repeat:
            previous = _previous_result(url, _post_key(url, fields, as_json), log_path)
            if previous is not None:
                return previous
            if not as_json and (previous := _same_record(url, fields, log_path)) is not None:
                return previous
        if hasattr(signal, "getitimer"):
            left = signal.getitimer(signal.ITIMER_REAL)[0]
            if left and left < 3:
                return {"error": "Not sent: run_python time is almost over. Call again."}
        return logged_submit(
            url, fields, "POST", origins, cookie,
            by="web_post", log_path=log_path, as_json=as_json,
        )

    def web_post(url, fields, json=False, repeat=False) -> dict:
        with lock:  # Threads must not send the same request side by side.
            result = send(url, fields, repeat, bool(json))
            if not result.get("error"):
                show_next_forms(url, result)
        return {**result, "confirm": confirm_request(result)}

    return web_post


def read_posts(offset: int, log_path: str = POST_LOG) -> dict:
    """New web_post results, reduced to what confirmation tracking needs."""
    try:
        with open(log_path, "rb") as handle:
            handle.seek(offset)
            data = handle.read()
    except FileNotFoundError:
        data = b""
    posts, size = [], 0
    for line in data.splitlines(keepends=True):
        if not line.endswith(b"\n"):
            break
        for record in _log_records(line):
            if record.get("event") != "result" or record.get("by") != "web_post":
                continue
            result = record["result"]
            actions = result.get("confirm_actions", [])
            post = {
                **({"json": True} if record.get("json") else {}),
                **({"error": str(result["error"])[:200]} if result.get("error") else {}),
                "url": record["url"],
                "fields": record["fields"],
                "result": {
                    "http_status": result.get("http_status"),
                    "needs_confirmation": result.get("needs_confirmation", False),
                    "confirm_actions": actions,
                    "forms": [
                        {
                            "action": form["action"],
                            "fields": [
                                field
                                for field in form["fields"]
                                if field["type"].lower() == "hidden"
                            ],
                        }
                        for form in result.get("forms", [])
                        if form["action"] in actions
                    ],
                },
            }
            size += len(json.dumps(post))
            if posts and size > POST_LOG_READ_BYTES:
                return {"offset": offset, "posts": posts}
            posts.append(post)
        offset += len(line)
    return {"offset": offset, "posts": posts}


def read_batch(
    urls: list[str] | None,
    file_path: str | None,
    allowed: set[tuple[str, str, int]],
    cookie: str,
    *,
    budget_sec: float = BATCH_SECONDS,
    full_pages: bool = False,
    post: bool = True,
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
                rich=full_pages,
                post=post,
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
            elif payload["kind"] == "json":
                entry.update(
                    {key: payload[key] for key in ("kind", "data_path", "content_type", "size")}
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
                entry["final_url"] = payload.get("final_url") or payload.get("url") or item
                if payload["kind"] == "html":
                    entry.update(_load_snapshot(payload["data_path"]))
                    if "app" in payload:
                        entry["app"] = payload["app"]
                elif "json" in payload:
                    entry["json"] = payload["json"]
                else:
                    entry.update(_plain_text(Path(payload["file_path"])))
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
            if full_pages:
                results.append({"index": index, **_failed_page(item, message)})
            else:
                results.append({**error, "ok": False})
    ok = sum(1 for entry in results if entry["ok"])
    summary = {
        "count": len(results),
        "ok": ok,
        "failed": len(results) - ok,
    }
    batch_doc = {**summary, "pages" if full_pages else "results": results}
    encoded = json.dumps(batch_doc, ensure_ascii=False)
    if full_pages:
        encoded = redact(batch_doc, cookie)
    summary["result_path"] = save(encoded.encode("utf-8"), ".json")
    summary["errors"] = errors
    if full_pages:
        summary["pages"] = inline_pages(json.loads(encoded)["pages"])
        summary["usage"] = (
            "These pages in run_python: pages = json.load(open(result_path))['pages'], or "
            "pages = web_pages(urls) for these and more URLs built in code. Each page has text, "
            "details, tables, forms and links."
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
    *,
    as_json: bool = False,
) -> dict:
    if origin(url) not in allowed:
        raise WebReadError("Use an origin named in the task.")
    sent = [] if as_json else form_pairs(fields)
    encoded_fields = urlencode(sent)
    body = None
    if as_json:
        body = _json_body(fields).encode("utf-8")
    elif method == "POST":
        body = encoded_fields.encode("ascii")
    else:  # Like a browser, a GET form replaces the query of its action.
        url = urlunsplit(urlsplit(url)._replace(query=encoded_fields, fragment=""))
    try:
        status, final_method, url, headers, data = _request(
            url, allowed, cookie, method=method, body=body, as_json=as_json,
            check_status=False,
        )
    except (WebReadError, OSError, http.client.HTTPException, ValueError) as exc:
        reason = str(exc) if isinstance(exc, WebReadError) else "No complete response."
        return unknown_outcome(url, reason)
    media_type = media_type_of(url, headers)
    if as_json:
        return _json_answer(status, url, data, cookie)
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
    elif method == "POST" and (empty := _emptied(result["forms"], sent)):
        result["next_step"] = (
            f"The answer shows the form again with {', '.join(empty)} empty: this is the form for the next record. "
            "It does not mean that your text was lost. Read the message on the page and look for the new record in "
            "the lists. Do not send it a second time."
        )
    return result


def _json_answer(status: int, url: str, data: bytes, cookie: str) -> dict:
    """The answer to a JSON POST. It never asks for a confirmation step."""
    text = data.decode("utf-8", errors="replace")
    result = {"http_status": status, "ok": status < 400, "needs_confirmation": False}
    try:
        value = json.loads(text)
        result["json"] = value
    except (ValueError, RecursionError):
        value = None
        result["text"] = text[:SUBMIT_TEXT_CHARS]
    if status >= 400:
        message = None
        if isinstance(value, dict):
            message = value.get("error") or value.get("message")
        result["error"] = str(message or text or f"HTTP {status}")[:500]
    result = redact_value({"url": url, **result}, cookie)
    result["data_path"] = save(_dump(result).encode("utf-8"), ".json")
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
        if sys.argv[1] == "--posts":
            result = read_posts(int(sys.argv[2]))
        elif sys.argv[1] == "--submit":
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
            args = (request["url"], request["fields"], request["method"], allowed, cookie)
            as_json = bool(request.get("json"))
            if sys.argv[4:] == ["--log"] and request["method"] == "POST":
                result = logged_submit(*args, by="web_submit", as_json=as_json)
            else:
                result = submit_web(*args, as_json=as_json)
            if "json" in result and len(_dump(result["json"])) > SUBMIT_TEXT_CHARS:
                dumped = _dump(result.pop("json"))
                result.update(preview=dumped[:SUBMIT_TEXT_CHARS], chars=len(dumped))
        elif sys.argv[1] == "--map":
            allowed = {tuple(item) for item in json.loads(sys.argv[3])}
            cookie = Path(SESSION_PATH).read_text(encoding="utf-8").strip()
            if not cookie or any(ord(char) < 32 for char in cookie):
                cookie = ""
            result = map_site(sys.argv[2], allowed, cookie) if cookie else {"sections": []}
        elif sys.argv[1] == "--site":
            allowed = {tuple(item) for item in json.loads(sys.argv[3])}
            result = read_site(sys.argv[2], allowed, ids=json.loads(sys.argv[4]))
        elif sys.argv[1] == "--fetch":
            allowed = {tuple(item) for item in json.loads(sys.argv[3])}
            cookie = Path(SESSION_PATH).read_text(encoding="utf-8").strip()
            if not cookie or any(ord(char) < 32 for char in cookie):
                raise WebReadError("The task session cookie is missing or invalid.")
            result = fetch_documents(json.loads(sys.argv[2]), allowed, cookie)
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
                post=payload.get("post", True),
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
            session = "--pages" in sys.argv[3:]
            text_chars = PAGE_TEXT_CHARS if session else 900
            result = read_web(
                target, allowed, cookie, text_chars=text_chars, rich=session,
                post="--no-post" not in sys.argv[3:],
            )
            if session and (result.get("table_count") or result.get("link_count")):
                result["usage"] = PAGE_USAGE
    except WebReadError as exc:
        result = {"error": str(exc)}
    except (OSError, http.client.HTTPException, LookupError, ValueError):
        result = {"error": "Could not read the authorized HTTP response."}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
