"""Compare texts that the task wants exactly as their source has them with the inputs.

A note such as "`so_hieu` (đúng như ghi trong văn bản)" is easy to miss when a document prescribes
another form of the same text for another place, such as a file name. Only a clear case is named:
the inputs have the same letters and digits, but with other signs, accents or capitals.
"""

import json
import re
import shlex

from harbor.environments.base import BaseEnvironment

from .codes import NOT_TEXT, SCAN_BYTES, SCAN_SECONDS, SOURCES
from .outputs import output_paths
from .shape import NOTE, part_about

ROOT = "/app"
EXAMPLES = 3
NOTE_CHARS = 160
AS_WRITTEN = re.compile(
    r"\bnguyên văn\b|\by (?:nguyên|hệt)\b|\bchép (?:lại )?(?:đúng|nguyên)\b"
    r"|\b(?:đúng|hệt|giống|nguyên) như (?:đã |được )?(?:ghi|in|viết|trong|trên|ở)\b"
    r"|\bnhư (?:đã |được )?(?:ghi|in|viết) (?:trong|trên|ở)\b"
    r"|\bgiữ nguyên (?:các |phần )?(?:chữ số 0|số 0|cách viết|cách ghi|dạng|dấu|mã|tên|số hiệu)\b(?! (?:tệp|tập tin|file|sheet|cột|bảng|và thứ tự))"
    r"|\bverbatim\b|\bexactly as\b|\bas (?:written|printed|shown|it appears) (?:in|on)\b",
    re.I,
)
_NAME = r"[^\W\d][\w-]*"
_KINDS = (".json", ".csv", ".txt", ".xlsx")

# Executed inside the task container in isolated mode. It only reads: values of the output files
# that no source has, although one has the same letters and digits.
_QUOTE_SCRIPT = SOURCES + r"""
import csv, html, io, itertools, unicodedata

SAME = {ord(sign): plain for signs, plain in (("–—−‐‑", "-"), ("“”„″", '"'), ("‘’′", "'")) for sign in signs}
TAGS = re.compile(r"</(?:w:)?(?:p|si|is|c|row)>")

def clean(text):
    return " ".join(unicodedata.normalize("NFC", text).translate(SAME).split())

def bare(letter):
    plain = unicodedata.normalize("NFD", letter)[0].lower()[0]
    return "d" if plain == "\u0111" else plain

def loose(text):
    return text.translate({ord(sign): bare(sign) if sign.isalnum() else None for sign in set(text)})

def values(node, name, names):
    if isinstance(node, dict):
        for key, item in node.items():
            yield from values(item, key, names)
    elif isinstance(node, list):
        for item in node:
            yield from values(item, name, names)
    elif isinstance(node, str) and (names is None or name in names):
        yield name, node

def cells(path, names):
    import openpyxl
    for sheet in openpyxl.load_workbook(path, read_only=True, data_only=True).worksheets:
        heads = {}
        for row in sheet.iter_rows(values_only=True):
            if names is not None and not heads:
                heads = {place: str(head).strip() for place, head in enumerate(row) if str(head).strip() in names}
                continue
            for place, value in enumerate(row):
                if isinstance(value, str) and (names is None or place in heads):
                    yield heads.get(place, ""), value

def saved(path, names):
    if path.lower().endswith(".xlsx"):
        yield from cells(path, names)
        return
    with open(path, encoding="utf-8-sig", errors="replace") as source:
        text = source.read(spec["bytes"])
    if path.lower().endswith(".json"):
        yield from values(json.loads(text), "", names)
    elif path.lower().endswith(".csv"):
        rows = [row for row in csv.reader(io.StringIO(text)) if row]
        heads = [head.strip() for head in rows[0]] if rows else []
        for row in rows[names is not None:]:
            for head, value in zip(heads, row):
                if names is None or head in names:
                    yield head if names is not None else "", value
    else:
        for line in text.splitlines():
            name, sign, value = line.partition("=")
            if sign and (names is None or name.strip() in names):
                yield name.strip(), value

def content(path):
    lower = path.lower()
    if lower.endswith((".xlsx", ".docx")):
        with zipfile.ZipFile(path) as archive:
            parts = [archive.read(n).decode("utf-8", "ignore") for n in archive.namelist() if n.endswith(".xml")]
        return "\n".join(
            "".join(re.findall(r"<(?:w:)?t(?: [^>]*)?>([^<]*)<", part)) for text in parts for part in TAGS.split(text))
    with (gzip.open(path) if lower.endswith(".gz") else open(path, "rb")) as source:
        text = source.read(spec["bytes"]).decode("utf-8", "ignore")
    text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda match: chr(int(match[1], 16)), text)
    return re.sub(r"\\[nrt]", " ", text).replace("\\/", "/").replace('\\"', '"')

left = {}
for path, names in spec["outputs"]:
    try:
        for name, value in saved(path, names):
            value = clean(value)
            if 3 <= len(loose(value)) and len(value) <= 200 and re.search(r"[^\W\d_]", value):
                left.setdefault(value, [path, name, ""])
    except Exception:
        pass
names = []
for folder, folders, files in os.walk(spec["root"]) if left else ():
    if folder == spec["root"]:
        folders[:] = [name for name in folders if name != "output"]
    names += files
for path in itertools.chain([None], sources()) if left else ():
    if time.monotonic() > end:
        left = {}
        break
    try:
        text = clean(html.unescape(content(path) if path else "\n".join(names)))
    except Exception:
        continue
    packed = text.replace(" ", "")
    left = {value: item for value, item in left.items() if value.replace(" ", "") not in packed}
    if not left:
        break
    letters, spots = loose(text), None
    for value, item in left.items():
        wanted, start = loose(value), -1
        while not item[2] and (start := letters.find(wanted, start + 1)) >= 0:
            spots = spots or [place for place, sign in enumerate(text) if sign.isalnum()]
            first, last = spots[start], spots[start + len(wanted) - 1] + 1
            whole = not (text[first - 1 : first].isalnum() or text[last : last + 1].isalnum())
            if whole and last - first <= 2 * len(value) + 4:
                item[2] = text[first:last]
print(json.dumps([[*item[:2], value, item[2]] for value, item in left.items() if item[2]][:200]))
"""


def _note(line: str, start: int, end: int) -> tuple[str | None, str]:
    """The field that a note belongs to, if one is named before it, and the words of the note."""
    names = list(re.finditer(rf"`({_NAME})`|[\"“]({_NAME})[\"”]\s*:", line[:start]))
    opened = line.rfind("(", 0, start)
    if opened > line.rfind(")", 0, start):  # The note stands in brackets.
        end = line.find(")", end) + 1 or len(line)
    else:
        opened = 0
        end = min((spot for sign in (". ", "; ") if (spot := line.find(sign, end)) > 0), default=len(line))
    first = names[-1].start() if names else opened
    return next(filter(None, names[-1].groups())) if names else None, line[first:end]


def quoted_fields(instruction: str, path: str, paths: list[str]) -> dict[str | None, str]:
    """Names of fields that must stand as in their source, with the note. None stands for every text."""
    lines = part_about(instruction, path, paths).splitlines()
    fields: dict[str | None, str] = {}
    for number, line in enumerate(lines):
        for match in AS_WRITTEN.finditer(line):
            if line.lstrip().startswith("|"):  # A table that explains each column below its name.
                first = number
                while first and lines[first - 1].lstrip().startswith("|"):
                    first -= 1
                cell = line[:match.start()].count("|")
                heads = lines[first].split("|")
                name = heads[cell].strip().strip("`*") if first < number and cell < len(heads) else ""
                note = line.split("|")[cell]
                if not name:
                    continue
            else:
                start = max(line.rfind(sign, 0, match.start()) for sign in (". ", "; ", ".\t")) + 1
                name, note = _note(line[start:], match.start() - start, match.end() - start)
            fields.setdefault(name, " ".join(note.strip(" -*.").split())[:NOTE_CHARS])
    return fields


def _issues(found: list[list[str]], notes: dict[str, dict[str | None, str]]) -> list[str]:
    groups: dict[tuple[str, str], list[str]] = {}
    for path, name, value, source in found:
        name = name if name in notes[path] else ""
        groups.setdefault((path, name), []).append(f'"{value}" where the inputs have "{source}"')
    issues = []
    for (path, name), pairs in groups.items():
        more = f" and {len(pairs) - EXAMPLES} more like these" if len(pairs) > EXAMPLES else ""
        note = notes[path].get(name) or notes[path].get(None, "")
        field = f" for {name}" if name else ""
        issues.append(f'{path}: {NOTE} says{field}: "{note}". But the file has {", ".join(pairs[:EXAMPLES])}{more}.')
    return issues


async def quote_issues(instruction: str, environment: BaseEnvironment, timeout_sec: int) -> list[str]:
    """Values that the agent changed although the task wants them as in the source."""
    paths = output_paths(instruction)
    notes = {
        path: fields for path in paths
        if path.lower().endswith(_KINDS) and (fields := quoted_fields(instruction, path, paths))
    }
    if not notes or timeout_sec < 2:
        return []
    spec = {
        "outputs": [[path, None if None in fields else list(fields)] for path, fields in notes.items()],
        "root": ROOT, "seconds": min(SCAN_SECONDS, timeout_sec - 1), "bytes": SCAN_BYTES, "skip": NOT_TEXT,
    }
    command = shlex.join(["python3", "-I", "-c", _QUOTE_SCRIPT, json.dumps(spec)])
    try:
        result = await environment.exec(command, timeout_sec=timeout_sec)
        return _issues(json.loads(result.stdout), notes) if not result.return_code else []
    except (KeyError, RuntimeError, TimeoutError, TypeError, ValueError):
        return []
