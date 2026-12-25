"""Find codes that no input contains, such as a reason code copied with a wrong name."""

import ast
import json
import re
import shlex
from difflib import SequenceMatcher

from harbor.environments.base import BaseEnvironment

from .outputs import output_paths

_PATTERN = r"(?<![A-Za-z0-9_])[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+(?![A-Za-z0-9_])"
CODE = re.compile(_PATTERN)
CLOSE = 0.6
CLEAR_LEAD = 0.15  # The best match is this much better than the second one.
SCAN_SECONDS = 4
SCAN_BYTES = 20_000_000
ROOT = "/app"
_OUTPUT_TYPES = (".json", ".csv", ".txt", ".md", ".xlsx")
_NOT_TEXT = (".png", ".jpg", ".jpeg", ".pdf", ".zip", ".tar", ".tgz", ".bin", ".db", ".sqlite")

# Executed inside the task container in isolated mode. It only reads: codes of the output files
# that are neither in spec["known"] nor in the inputs, pages and documents stored there.
_SCAN_SCRIPT = r"""
import gzip, json, os, re, sys, time, zipfile

spec = json.loads(sys.argv[1])
end = time.monotonic() + spec["seconds"]
CODE = re.compile(spec["pattern"])

def codes_of(path):
    lower = path.lower()
    if lower.endswith((".xlsx", ".docx")):
        with zipfile.ZipFile(path) as archive:
            parts = [archive.read(n).decode("utf-8", "ignore") for n in archive.namelist() if n.endswith(".xml")]
        text = "\n".join(re.findall(r"<(?:w:)?t(?: [^>]*)?>([^<]*)<", "\n".join(parts)))
    else:
        with (gzip.open(path) if lower.endswith(".gz") else open(path, "rb")) as source:
            text = source.read(spec["bytes"]).decode("utf-8", "ignore")
    text = re.sub(r"\\[nrt]", " ", text)
    return set(CODE.findall(text)) | set(CODE.findall(re.sub(r"(?<=_)\s+|\s+(?=_)", "", text)))

def sources():
    for name in sorted(os.listdir("/tmp")):
        path = "/tmp/" + name
        if not name.startswith("potato-") or name == "potato-posts.jsonl":
            continue
        if os.path.isdir(path):
            yield from (entry.path for entry in os.scandir(path) if entry.is_file())
        elif os.path.isfile(path):
            yield path
    for folder, names, files in os.walk(spec["root"]):
        if folder == spec["root"]:
            names[:] = [name for name in names if name != "output"]
        for name in files:
            if not name.startswith(".") and not name.lower().endswith(tuple(spec["skip"])):
                yield os.path.join(folder, name)

left = {}
for path in spec["outputs"]:
    try:
        for code in sorted(codes_of(path) - set(spec["known"])):
            left.setdefault(code, path)
    except Exception:
        pass
seen = set()
for path in sources() if left else ():
    if time.monotonic() > end:
        left = {}
        break
    try:
        found = codes_of(path)
    except Exception:
        continue
    seen |= found if len(seen) < 3000 else set()
    left = {code: place for code, place in left.items() if code not in found}
    if not left:
        break
print(json.dumps({"left": left, "seen": sorted(seen) if left else []}))
"""


def find_codes(text: str) -> set[str]:
    """Codes in a text, also those broken over two lines at an underscore."""
    text = re.sub(r"\\[nrt]", " ", text)  # Line breaks of JSON strings.
    return set(CODE.findall(text)) | set(CODE.findall(re.sub(r"(?<=_)\s+|\s+(?=_)", "", text)))


def closest(code: str, known: set[str]) -> list[str]:
    """The best match, or the two best ones when neither is clearly better."""
    rated = sorted(((SequenceMatcher(None, code, name).ratio(), name) for name in known), reverse=True)
    best = [(rate, name) for rate, name in rated[:2] if rate >= CLOSE]
    if len(best) == 2 and best[0][0] - best[1][0] > CLEAR_LEAD:
        best = best[:1]
    return [name for _, name in best]


def correct_codes(text: str, source: str) -> str:
    """Rules that a model wrote from the source, with wrongly copied codes put right or named."""
    known, used = find_codes(source), set(CODE.findall(text))
    doubtful = []
    for code in sorted(used - known):
        match closest(code, known):
            case [name] if name not in used:
                text = re.sub(rf"(?<![A-Za-z0-9_]){code}(?![A-Za-z0-9_])", name, text)
            case [_, *_] as names:
                doubtful.append(f"{code} (the documents have {' and '.join(names)})")
    if doubtful:
        text += "\n\nNo document contains these codes, take the right one from its clause: " + "; ".join(doubtful)
    return text


def _texts(value: object) -> list[str]:
    if isinstance(value, dict):
        value = [*value.keys(), *value.values()]
    if isinstance(value, list):
        return [text for item in value for text in _texts(item)]
    return [value] if isinstance(value, str) else []


def _constants(code: str) -> list[str]:
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError):
        return []
    return [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


class KnownCodes:
    """Codes of the task, its documents, pages and data. What the model typed is no evidence."""

    def __init__(self, *texts: str) -> None:
        self.known: set[str] = set()
        self.typed: set[str] = set()
        self.hinted: set[str] = set()
        self.reported: set[str] = set()
        self.add(*texts)

    def add(self, *texts: str) -> None:
        for text in texts:
            self.known |= find_codes(text) - self.typed

    def read(self, call, feedback: object) -> None:
        """Learn the codes that a tool result shows for the first time."""
        for text in _texts(call.arguments):
            self.typed |= find_codes(text)
        if isinstance(feedback, str):
            self.add(feedback)

    def hint(self, call) -> str:
        """A note about codes in a call that look like a known code but differ from it."""
        if call.function_name == "run_python":
            texts = _constants(call.arguments.get("code", ""))
        else:
            texts = _texts({key: value for key, value in call.arguments.items() if key != "plan"})
        used = {code for text in texts for code in CODE.findall(text)}
        found = []
        for code in sorted(used - self.known - self.hinted):
            if names := closest(code, self.known):
                self.hinted.add(code)
                found.append(f"{code} (closest: {' or '.join(names)})")
        if not found:
            return ""
        return (
            f"This call uses codes that no document, page or input seen so far contains: {', '.join(found)}. "
            "Compare them with the source text and correct a wrong name everywhere, also in saved files. "
            "Ignore this for a label that only your code uses."
        )

    async def output_issues(
        self, instruction: str, environment: BaseEnvironment, timeout_sec: int
    ) -> list[str]:
        """Codes in the output files that no input contains. Each one is reported once."""
        paths = [p for p in output_paths(instruction) if p.lower().endswith(_OUTPUT_TYPES)]
        if not paths or timeout_sec < 2:
            return []
        spec = {
            "outputs": paths, "known": sorted(self.known), "pattern": _PATTERN, "root": ROOT,
            "seconds": min(SCAN_SECONDS, timeout_sec - 1), "bytes": SCAN_BYTES, "skip": _NOT_TEXT,
        }
        command = shlex.join(["python3", "-I", "-c", _SCAN_SCRIPT, json.dumps(spec)])
        try:
            result = await environment.exec(command, timeout_sec=timeout_sec)
            found = json.loads(result.stdout) if not result.return_code else {"left": {}}
        except (RuntimeError, TimeoutError, TypeError, ValueError):
            return []
        issues = []
        for code, path in found["left"].items():
            if code in self.reported:
                continue
            self.reported.add(code)
            names = closest(code, self.known | set(found["seen"]))
            hint = f" The inputs have {' and '.join(names)}." if names else ""
            issues.append(
                f"{path}: no document, page or input file contains the code {code}.{hint} "
                "Write the code exactly as its source does."
            )
        return issues
