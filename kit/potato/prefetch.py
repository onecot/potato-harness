"""Opt-in prefetch: list and read the task inputs before the first model call."""

import asyncio
import json
import re
import shlex
from pathlib import Path, PurePosixPath
from time import monotonic
from typing import NamedTuple

from harbor.environments.base import BaseEnvironment

from .documents import DocumentReader
from .outputs import output_paths
from .verify import rule_documents
from .web import SITE_TEXTS, fetch_documents, map_site, origin, read_site, web_get
from .web_reader import _dump, _fit_map

APP_ROOT = "/app"
TIME_LIMIT = 75
INLINE_CHARS = 16_000
OTHER_LIMIT = 40  # Files and pages beyond which only /app/files and light folders are read.
LIGHT_BYTES = 1024 * 1024  # A light folder has no scans or pictures, few files and at most this size.
LIGHT_CHARS = 6000  # What the files of light folders show together then.
SAMPLES = 3  # Files of each type that are read of a folder with more data.
AHEAD_FILES, AHEAD_PAGES = 80, 120  # The other folders are read beside the first calls up to here.
COUNT_LIMIT = 200  # Beyond so many files their pages are not counted.
UNREAD = re.compile(r"^Not read yet: .*\n?", re.M)
PAGE_CHARS = 2500
MAX_LINKS = 40
MAX_URLS = 2
MAX_DOCUMENTS = 5
DOCUMENT_TYPES = (".pdf", ".docx", ".png", ".jpg", ".jpeg")
PAGE_WAIT = 30  # How long local documents wait for links found on the site.
SITE_PAGES = 120  # More document pages than this are not transcribed.
SITE_LIMIT = 75  # Seconds for the site documents, in the background.
SITE_PARALLEL = 5
SITE_DATA = (
    "Site data, already in the run_python variable `site` ({list name: [record, ...]}). "
    "One entry per list, with one sample row and its record page:"
)
SITE_ROWS = (
    "Rows of `site`: short lists whole; of long lists the rows that the task names, that belong to "
    "them or that are in a rare state. Lines with + come from the record page. The scope is still "
    "yours to decide: check the other rows of `site` in code."
)
SITE_WHOLE = (
    "The whole site was read: it has no other lists. What the task calls by another name, such as a "
    "personnel file or a customer record, is in the details of these record pages. Never guess URLs."
)
# Site documents up to this size together are shown whole. Printing them takes several calls,
# and the old results are shortened again before the work is done.
SITE_DOCUMENT_CHARS = 32_000
SITE_MAP = "Site pages (each with one sample record):"
READ_ALL = "Read all records you need with web_pages(urls) in run_python."
HEADER = "Inputs read by the harness before your first call. Do not read them again"
WORKBOOKS = (".xlsx", ".xlsm")
WHEELS = Path(__file__).with_name("wheels")  # openpyxl and the one package it needs.
WHEEL_FOLDER = "/tmp/potato-wheels"
# Both packages are plain Python, so unpacking is all that pip would do. pip itself may be missing or refuse.
_UNPACK = r"""
import glob, os, site, sys, zipfile
for wheel in glob.glob(os.path.join(sys.argv[1], "*.whl")):
    zipfile.ZipFile(wheel).extractall(site.getsitepackages()[0])
"""

# Lists the input files without opening them, except to count PDF pages.
_LIST = r"""
import importlib.util, json, os, re, shutil, subprocess, sys, time

root, count_limit = sys.argv[1], int(sys.argv[2])
deadline = time.monotonic() + 10
folders, total = [], 0
for folder, subfolders, names in os.walk(root):
    subfolders[:] = sorted(
        n for n in subfolders
        if not n.startswith(".") and not (folder == root and n == "output"))
    files = []
    for name in sorted(names):
        path = os.path.join(folder, name)
        if not name.startswith(".") and not os.path.islink(path) and os.path.isfile(path):
            files.append({"name": name, "size": os.path.getsize(path), "pages": 0})
    if files:
        folders.append({"path": folder, "files": files})
        total += len(files)
    if total >= 1000:
        break
if total <= count_limit:
    for folder in folders:
        for item in folder["files"]:
            lower = item["name"].lower()
            if lower.endswith((".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff")):
                item["pages"] = 1
            elif lower.endswith(".pdf"):
                item["pages"] = 1
                if not shutil.which("pdfinfo") or time.monotonic() > deadline:
                    continue
                try:
                    info = subprocess.run(
                        ["pdfinfo", os.path.join(folder["path"], item["name"])],
                        capture_output=True, timeout=3)
                    found = re.search(rb"^Pages:\s+(\d+)", info.stdout, re.M)
                    item["pages"] = int(found.group(1)) if found else 1
                except subprocess.TimeoutExpired:
                    pass
print(json.dumps({"folders": folders, "total": total,
                  "session": os.path.isfile(os.path.join(root, ".session")),
                  "missing": [name for name in ("PIL", "cv2", "numpy", "pandas", "docx", "fitz")
                              if not importlib.util.find_spec(name)]}))
"""

_LINKS = r"""
import json, sys

with open(sys.argv[1], encoding="utf-8") as f:
    links = json.load(f)["links"]
unique = list({(l["text"], l["url"]): l for l in links}.values())
print(json.dumps([{"text": l["text"][:100], "url": l["url"]}
                  for l in unique[:int(sys.argv[2])] if len(l["url"]) <= 500], ensure_ascii=False))
"""


async def _script(environment, script: str, *args: str, timeout: int = 15):
    command = shlex.join(["python3", "-I", "-c", script, *args])
    result = await environment.exec(command, timeout_sec=timeout)
    if result.return_code:
        raise RuntimeError("Container step failed")
    return json.loads(result.stdout or "")


def _size(size: int) -> str:
    return f"{size} B" if size < 1024 else f"{size / 1024:.0f} KB"


def file_list(listing: dict) -> str:
    lines, entries = ["Files:"], 0
    for folder in listing["folders"]:
        files = folder["files"]
        if entries >= 150:
            break
        lines.append(f"{folder['path']}/ ({len(files)} files)")
        visible = files[:10] if len(files) > 25 else files
        for item in visible[: 150 - entries]:
            lines.append(f"  {item['name']} ({_size(item['size'])})")
            entries += 1
        if len(files) > 25:
            lines.append(f"  ... {len(files)} files in total")
    if entries >= 150 and listing["total"] > entries:
        lines.append(f"List cut at 150 entries; {listing['total']} files in total.")
    if listing["session"]:
        lines.append(f"{APP_ROOT}/.session (session cookie: use it in requests, never print it)")
    if listing.get("missing"):
        lines.append(f"Not in Python here, and nothing can be installed: {', '.join(listing['missing'])}")
    return "\n".join(lines)


class Choice(NamedTuple):
    """What is read before the first call."""

    paths: list[str]
    unread: list[str]  # Folders with too many pages.
    sampled: list[str]  # Folders with much data, of which some files are read.
    everything: bool


def _samples(files: list[dict]) -> list[dict]:
    kinds = {}
    for item in files:
        kinds.setdefault(PurePosixPath(item["name"]).suffix.lower(), []).append(item)
    return [item for items in kinds.values() for item in items[:SAMPLES]]


def documents_to_read(listing: dict) -> Choice:
    folders = listing["folders"]
    pages = sum(item["pages"] for folder in folders for item in folder["files"])
    everything = listing["total"] <= OTHER_LIMIT and pages <= OTHER_LIMIT
    choice = Choice([], [], [], everything)
    for folder in folders:
        files = folder["files"]
        if not everything and folder["path"] != f"{APP_ROOT}/files":
            if listing["total"] > COUNT_LIMIT or any(item["pages"] for item in files):
                choice.unread.append(folder["path"])
                continue
            if len(files) > OTHER_LIMIT or sum(item["size"] for item in files) > LIGHT_BYTES:
                choice.sampled.append(folder["path"])
                files = _samples(files)
        choice.paths.extend(f"{folder['path']}/{item['name']}" for item in files)
    return choice


def can_read_ahead(listing: dict, unread: list[str]) -> bool:
    files = [item for folder in listing["folders"] if folder["path"] in unread for item in folder["files"]]
    return (
        listing["total"] <= COUNT_LIMIT and len(files) <= AHEAD_FILES
        and 0 < sum(item["pages"] for item in files) <= AHEAD_PAGES
    )


def document_text(result: dict) -> str:
    rules = rule_documents(result)
    lines = ["Documents:"]
    for item in sorted(result["files"], key=lambda item: item["path"] not in rules):
        label = f"{item['url']} (saved {item['path']})" if "url" in item else item["path"]
        head = f"[{label} | {item['kind']} | pages: {item['pages']}"
        head += " | shortened]" if item.get("shortened") else "]"
        lines.append(head)
        if item["text"]:
            lines.append(item["text"])
        if "note" in item:
            lines.append(f"Note: {item['note']}")
    for error in result["errors"]:
        lines.append(f"Error: {error.get('path', '')} {error['error']}".replace("  ", " "))
    lines.append("Transcriptions can contain small reading errors; check a doubtful page.")
    return "\n".join(lines)


def _only_navigation(result: dict) -> bool:
    labels = sum(len(link["text"]) for link in result.get("links", []))
    return (
        not result.get("table_count")
        and not result.get("form_count")
        and len(result.get("text", "")) - labels < 200
    )


def task_ids(instruction: str) -> list[str]:
    """IDs in the task text, such as DH-10720 or SP595954."""
    found = re.findall(r"(?<![\w/-])(?=[A-Z0-9-]*\d)[A-Z][A-Z0-9-]{2,}(?![\w/-])", instruction)
    return list(dict.fromkeys(found))[:40]


def site_text(summary: dict) -> str:
    """One entry per list of `site`, the rows worth seeing, and how to use it."""
    pages = {
        "all": 'row["_page"] is there for every row',
        "rows only": 'row["_page"] is read when you first use it: select the rows first',
        "none": "rows have no record page",
    }
    whole = {item["name"] for item in summary.get("shown", ()) if item["rows"] == item["count"]}
    sections = []
    for item in summary["lists"]:
        section = {
            "site": item["name"],
            "url": item["url"],
            "records": item["count"],
            "headers": item["columns"],
            "sample": item["sample"],
            "pages": pages[item["record_pages"]],
        }
        if "values" in item:
            section["values"] = item["values"]
        if item["name"] in whole:
            del section["sample"]
        if "record" in item:
            section["record"] = item["record"]
        if "forms" in item:
            section["forms on the list page"] = item["forms"]
        if item["documents"]:
            section["documents"] = item["documents"]
        if "text" in item:
            section["text"] = item["text"]
        for key in ("incomplete", "failed"):
            if item.get(key):
                section[key] = item[key]
        sections.append(section)
    first = next((item for item in summary["lists"] if item["documents"]), summary["lists"][0])
    record = (
        'row["_page"]["json"]' if summary.get("app")
        else 'row["_page"]["details"], row["_page"]["tables"][0]["rows"]'
    )
    files = ', row["_files"][0]["text"]' if first["documents"] else ""
    name, column = _dump(first["name"]), _dump(first["columns"][0] if first["columns"] else "id")
    kept = _fit_map(sections)
    lines = [SITE_DATA, *(_dump(section) for section in kept)]
    lines += [_dump(page) for page in summary.get("form_pages", ())]
    if dropped := [item["name"] for item in summary["lists"][len(kept):]]:
        lines.append(f"Also in site: {_dump(dropped)}")
    lines += [f"Not read: {problem}" for problem in summary.get("problems", [])]
    if summary.get("shown"):
        lines.append(SITE_ROWS)
    for item in summary.get("shown", ()):
        lines.append(f"### site[{_dump(item['name'])}], {item['rows']} of {item['count']} rows")
        lines.append(item["text"])
    if summary.get("complete"):
        lines.append(SITE_WHOLE)
    lines += [
        f"site[{name}] is a list of dicts: row[{column}], {record}{files}.",
        "These lists and record pages were read before your first call: do not fetch them again, "
        "except where marked above.",
        "It is a snapshot: after your changes read the changed records back with web_pages.",
    ]
    return "\n".join(lines)


async def site_documents(summary: dict, reader, environment, origins) -> str:
    """Transcribe the documents of the record pages; what to add to the first message."""
    end = monotonic() + SITE_LIMIT
    wanted = [url for url, *_ in summary["documents"]]
    owners = {url: name for url, _, name in summary["documents"]}
    items = await fetch_documents(wanted, origins, environment, 30)
    saved = {item["path"]: item["url"] for item in items if "path" in item}
    total = sum(item.get("pages", 1) for item in items if "path" in item)
    missing = "row[\"_files\"] has name and url; read the ones you need with read_documents."
    if total > SITE_PAGES:
        return (
            f"Site documents: {len(saved)} files with {total} pages, too many to read in advance. "
            f"{missing}"
        )
    if not saved:
        return f"Site documents: none could be downloaded. {missing}"
    result = await reader.read(
        list(saved), environment, inline_chars=SITE_DOCUMENT_CHARS + 1, limit=end - monotonic(),
        aliases=saved, parallel=SITE_PARALLEL,
    )
    if "error" in result:
        return f"Site documents: not read ({result['error']}) {missing}"
    await environment.exec(
        shlex.join(["cp", result["result_path"], SITE_TEXTS]), timeout_sec=10
    )
    read = [item for item in result["files"] if item["text"].strip()]
    lines = [
        f"Site documents: {len(read)} of {len(wanted) + summary['left_out']} read; the full text is "
        'in row["_files"][i]["text"] of `site`.'
    ]
    if result["errors"] or len(read) < len(wanted) or summary["left_out"]:
        lines.append(f"Where text is empty: {missing}")
    if sum(len(item["text"]) for item in read) <= SITE_DOCUMENT_CHARS:
        for item in read:
            lines.append(f"[{item['path']} | site[{_dump(owners.get(item['path']))}]]\n{item['text']}")
        return "\n".join(lines)
    samples = {}
    for item in read:
        samples.setdefault(owners.get(item["path"]), item)
    for name, item in samples.items():
        lines.append(f"Sample of site[{_dump(name)}] ({item['path']}):\n{item['text'][:500]}")
    return "\n".join(lines)


async def _entry_page(
    url, origins, environment, web_post: bool = True, links=None, site: list | None = None, names=()
) -> str:
    result = await web_get(
        url, origins, environment, 30, web_batch=False, web_python=True, web_post=web_post
    )
    if "error" in result:
        return f"Entry page {url}: {result['error']}"
    if "text" in result:
        result["text"] = result["text"][:PAGE_CHARS]
    if result.get("kind") == "html" and "data_path" in result:
        try:
            result["links"] = await _script(
                environment, _LINKS, result["data_path"], str(MAX_LINKS)
            )
        except (RuntimeError, TimeoutError, ValueError):
            pass  # The shorter link list from web_get remains.
    if site is not None and result.get("kind") == "html":
        if summary := await read_site(url, origins, environment, names=names):
            site.append(summary)
            if links is not None:
                links += summary.get("links", [])
            listed = {item["url"] for item in summary["lists"]}
            # The lists show the page's links, tables and forms.
            keep = ["url", "title", "data_path", "app"]
            if result.get("url") not in listed and not _only_navigation(result):
                keep.append("text")
            for item in result.get("app", {}).get("lists", []):
                names = [x["name"] for x in summary["lists"] if x["url"] == item["url"]]
                if names:
                    item["site"] = names[0]
                    item.pop("sample", None)  # The site entry shows both.
                    item.pop("keys", None)
            result = {key: result[key] for key in keep if key in result}
            return f"Entry page {url}:\n{_dump(result)}\n{site_text(summary)}"
    sections = []
    if result.get("kind") == "html" and "app" not in result:
        sections = await map_site(url, origins, environment)
    if links is not None:
        links += [
            document["url"]
            for section in sections
            for document in section.get("documents", [])
        ]
    if any(section["url"] == result.get("url") for section in sections):
        result.pop("text", None)  # The map already shows this page.
    if sections and _only_navigation(result):  # The map says where its links lead.
        result = {key: result[key] for key in ("url", "title", "data_path") if key in result}
    text = f"Entry page {url}:\n{json.dumps(result, ensure_ascii=False)}"
    if sections:
        lines = (json.dumps(s, ensure_ascii=False, separators=(",", ":")) for s in sections)
        text += "\n" + "\n".join([SITE_MAP, *lines])
    return text


async def _openpyxl(environment) -> str:
    """In round 2 the container has no network, so the package comes with the harness."""
    check = 'python3 -c "import openpyxl"'
    result = await environment.exec(check, timeout_sec=20)
    if result.return_code:
        await environment.exec(f"mkdir -p {WHEEL_FOLDER}", timeout_sec=10)
        for wheel in sorted(WHEELS.glob("*.whl")):
            await environment.upload_file(wheel, f"{WHEEL_FOLDER}/{wheel.name}")
        unpack = shlex.join(["python3", "-I", "-c", _UNPACK, WHEEL_FOLDER])
        result = await environment.exec(
            f"{unpack} && {check}; code=$?; rm -rf {WHEEL_FOLDER}; exit $code", timeout_sec=30
        )
    return f"openpyxl: {'not available' if result.return_code else 'available'}"


def entry_urls(instruction: str, origins: tuple) -> list[str]:
    urls = []
    for url in re.findall(r"https?://[^\s`<>\"'()]+", instruction):
        url = url.rstrip(".,;")
        try:
            if origin(url) in origins and url not in urls:
                urls.append(url)
        except ValueError:
            continue
    return urls[:MAX_URLS]


async def read_inputs(
    instruction: str,
    environment: BaseEnvironment,
    reader: DocumentReader | None,
    origins: tuple,
    web_post: bool = True,
    site_data: bool = False,
    tasks: list | None = None,  # Gets the background read of the site documents.
) -> tuple[str, dict | None]:
    """The extra first message, and the read_documents result if one was made.

    A part that fails or runs out of time becomes one line. It never fails the trial."""
    end = monotonic() + TIME_LIMIT
    documents = None

    async def part(name: str, work) -> str:
        try:
            return await asyncio.wait_for(work, max(0.01, end - monotonic()))
        except TimeoutError:
            return f"{name}: timed out."
        except Exception as exc:  # noqa: BLE001 - prefetch is optional help
            return f"{name}: failed ({type(exc).__name__})."

    async def read(paths: list[str], sources: dict[str, str], everything: bool) -> str:
        nonlocal documents
        result = await reader.read(
            paths,
            environment,
            inline_chars=INLINE_CHARS,
            limit=end - monotonic() - 1,
            first=f"{APP_ROOT}/files/",
            other_chars=0 if everything else LIGHT_CHARS,
        )
        if "error" in result:
            return f"Documents: {result['error']}"
        for item in result["files"]:
            if item["path"] in sources:
                item["url"] = sources[item["path"]]
        documents = result
        return document_text(result)

    async def inputs() -> list[str]:
        listing, unread = None, []

        async def list_files() -> str:
            nonlocal listing
            found = await _script(environment, _LIST, APP_ROOT, str(COUNT_LIMIT))
            listing = found
            return file_list(found)

        sections = [await part("File list", list_files())]
        names = [
            item["name"].lower()
            for folder in (listing or {}).get("folders", [])
            for item in folder["files"]
        ] + [path.lower() for path in output_paths(instruction)]
        work = []
        if any(name.endswith(WORKBOOKS) for name in names):
            work.append(part("openpyxl", _openpyxl(environment)))
        if reader is not None:
            choice = documents_to_read(listing or {"folders": [], "total": 0})
            if unread := choice.unread:
                sections.append(
                    f"Not read yet: {', '.join(unread)}. Use read_documents for them."
                )
            if choice.sampled:
                sections.append(
                    f"Much data: {', '.join(choice.sampled)}. Below are samples only; read all files in code."
                )
            # Documents linked on the site are read together with the local files.
            if entries:
                await asyncio.wait(entries, timeout=max(0.01, min(PAGE_WAIT, end - monotonic())))
            urls = [
                url
                for url in dict.fromkeys(links)
                if url.lower().split("?")[0].endswith(DOCUMENT_TYPES)
            ][:MAX_DOCUMENTS]
            sources = {}
            if urls:
                for item in await fetch_documents(urls, origins, environment):
                    if "path" in item:
                        sources[item["path"]] = item["url"]
                    else:
                        sections.append(f"Document {item['url']}: not downloaded ({item['error']}).")
            if choice.paths or sources:
                work.append(part("Documents", read([*choice.paths, *sources], sources, choice.everything)))
        done = await asyncio.gather(*work)
        if reader is not None and unread and can_read_ahead(listing, unread):
            reader.read_ahead(unread, environment)
        return sections + done

    links: list[str] = []
    site: list[dict] = []
    entries = [
        asyncio.ensure_future(
            part(
                f"Entry page {url}",
                _entry_page(
                    url, origins, environment, web_post, links,
                    site if site_data and not number else None, task_ids(instruction),
                ),
            )
        )
        for number, url in enumerate(entry_urls(instruction, origins))
    ]
    listed, *pages = await asyncio.gather(inputs(), *entries)
    first = (
        f"{HEADER}; full texts are in {documents['result_path']} (JSON path -> text)."
        if documents
        else f"{HEADER}."
    )
    if any(SITE_MAP in page for page in pages):
        pages.append(READ_ALL)
    if site and site[0]["documents"] and reader is not None and tasks is not None:
        tasks.append(asyncio.create_task(site_documents(site[0], reader, environment, origins)))
    return "\n\n".join([first, *listed, *pages]), documents
