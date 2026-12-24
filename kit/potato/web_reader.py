"""Standard-library HTTP reader executed inside a Track 2 task container."""

import http.client
import json
import mimetypes
import re
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from time import monotonic
from urllib.parse import quote, urldefrag, urljoin, urlsplit

MAX_BYTES = 16 * 1024 * 1024
MAX_BATCH_URLS = 25
MAX_BATCH_FILE_BYTES = 64 * 1024
MAX_BATCH_BYTES = 32 * 1024 * 1024
BATCH_SECONDS = 20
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
            connection.request("GET", path, headers={"Cookie": cookie})
            with connection.getresponse() as response:
                location = response.getheader("Location")
                if response.status in (301, 302, 303, 307, 308) and location:
                    url = urldefrag(resolve_url(url, location)).url
                    if deadline is not None and monotonic() >= deadline:
                        raise WebReadError("Batch time limit reached.")
                    continue
                if not 200 <= response.status < 300:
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
                return url, response.headers, data
        finally:
            connection.close()
    raise WebReadError("Too many redirects.")


def save(data: bytes, suffix: str) -> str:
    with tempfile.NamedTemporaryFile(
        prefix="potato-web-", suffix=suffix, delete=False
    ) as file:
        file.write(data)
        return file.name


def preview(snapshot: dict) -> dict:
    links = list(
        {(link["text"], link["url"]): link for link in snapshot["links"]}.values()
    )
    return {
        "title": snapshot["title"][:180],
        "text": snapshot["text"][:900],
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


def _read_web(
    url: str,
    allowed: set[tuple[str, str, int]],
    cookie: str,
    *,
    max_bytes: int = MAX_BYTES,
    deadline: float | None = None,
) -> tuple[dict, int]:
    if max_bytes == MAX_BYTES and deadline is None:
        url, headers, data = fetch(url, allowed, cookie)
    else:
        url, headers, data = fetch(
            url, allowed, cookie, max_bytes=max_bytes, deadline=deadline
        )
    media_type = headers.get_content_type() if headers.get("Content-Type") else ""
    if media_type in ("", "application/octet-stream"):
        name = headers.get_filename() or urlsplit(url).path
        media_type = mimetypes.guess_type(name)[0] or media_type
    if media_type in ("text/html", "application/xhtml+xml") or (
        not media_type
        and re.match(rb"\s*<(?:!doctype\s+html|html\b)", data, re.IGNORECASE)
    ):
        page = Page(url)
        document = data.decode(
            headers.get_content_charset() or "utf-8-sig", errors="replace"
        )
        page.feed(document)
        page.close()
        snapshot = page.snapshot(url)
        # The app may echo the request header or a session identifier in HTML.
        encoded = json.dumps(snapshot, ensure_ascii=False)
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
        snapshot = json.loads(encoded)
        return (
            {
                "kind": "html",
                "url": snapshot["url"],
                "data_path": save(encoded.encode(), ".json"),
                **preview(snapshot),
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


def read_web(url: str, allowed: set[tuple[str, str, int]], cookie: str) -> dict:
    return _read_web(url, allowed, cookie)[0]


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


def read_batch(
    urls: list[str] | None,
    file_path: str | None,
    allowed: set[tuple[str, str, int]],
    cookie: str,
    *,
    budget_sec: float = BATCH_SECONDS,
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
            results.append(entry)
        except (
            WebReadError,
            TimeoutError,
            OSError,
            http.client.HTTPException,
            LookupError,
            ValueError,
        ) as exc:
            if isinstance(exc, WebReadError):
                message = str(exc)
            elif isinstance(exc, TimeoutError):
                message = "Timed out reading this URL. Retry it in a smaller batch."
            else:
                message = "Could not read the authorized HTTP response."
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
    summary["result_path"] = save(
        json.dumps(batch_doc, ensure_ascii=False).encode("utf-8"), ".json"
    )
    summary["errors"] = errors
    return summary


def main():
    try:
        if sys.argv[1] == "--batch":
            payload = json.loads(sys.argv[2])
            allowed = {tuple(item) for item in json.loads(sys.argv[3])}
            if not isinstance(payload, dict):
                raise WebReadError("Invalid batch request.")
            cookie = Path("/app/.session").read_text(encoding="utf-8").strip()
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
            )
        else:
            target = sys.argv[1]
            allowed = {tuple(item) for item in json.loads(sys.argv[2])}
            if origin(target) not in allowed:
                raise WebReadError("Use an origin named in the task.")
            cookie = Path("/app/.session").read_text(encoding="utf-8").strip()
            if not cookie or any(ord(char) < 32 for char in cookie):
                print(
                    json.dumps(
                        {"error": "The task session cookie is missing or invalid."}
                    )
                )
                return
            result = read_web(target, allowed, cookie)
    except WebReadError as exc:
        result = {"error": str(exc)}
    except (OSError, http.client.HTTPException, LookupError, ValueError):
        result = {"error": "Could not read the authorized HTTP response."}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
