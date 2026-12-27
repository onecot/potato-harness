"""Find typed codes that no input contains, and typed phrases with other accents than their source."""

import ast
import json
import re
import shlex
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from functools import lru_cache

from harbor.environments.base import BaseEnvironment

from .outputs import output_paths

_PATTERN = r"(?<![A-Za-z0-9_])[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+(?![A-Za-z0-9_])"
CODE = re.compile(_PATTERN)
_FIELD = re.compile(r"(?<![\w.-])[A-Za-z_][\w.-]*(?:\[[\w./-]*\])*\[([A-Za-z_][\w.-]*)\]")  # A form field such as NEW[NOTE].
_WORD = re.compile(r"(?<![\w\[.-])[A-Za-z_][\w.-]*(?![\w\]])")
MAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
CLOSE = 0.6
CLOSE_MAIL = 0.85
CLEAR_LEAD = 0.15  # The best match is this much better than the second one.
PHRASE_WORDS = 12  # Longer texts are free text, not names or answers.
SCAN_SECONDS = 4
SCAN_BYTES = 20_000_000
ROOT = "/app"
_OUTPUT_TYPES = (".json", ".csv", ".txt", ".md", ".xlsx")
NOT_TEXT = (".png", ".jpg", ".jpeg", ".pdf", ".zip", ".tar", ".tgz", ".bin", ".db", ".sqlite")

# For scripts inside the task container: the inputs, pages and documents stored there.
SOURCES = r"""
import gzip, json, os, re, sys, time, zipfile

spec = json.loads(sys.argv[1])
end = time.monotonic() + spec["seconds"]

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
"""

# Executed inside the task container in isolated mode. It only reads: codes of the output files
# that are neither in spec["known"] nor in the sources.
_SCAN_SCRIPT = SOURCES + r"""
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


def _mails(text: str) -> set[str]:
    if "@" not in (text or ""):
        return set()
    return {mail.lower() for mail in MAIL.findall(re.sub(r"\\[nrt]", " ", text))}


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


def _keys(code: str) -> set[str]:
    """Keys of the dicts that the code writes out."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError):
        return set()
    keys = [key for n in ast.walk(tree) if isinstance(n, ast.Dict) for key in n.keys]
    return {key.value for key in keys if isinstance(key, ast.Constant) and isinstance(key.value, str)}


@lru_cache(maxsize=4096)
def _bare_letter(letter: str) -> str:
    bare = unicodedata.normalize("NFD", letter)[0].lower()
    return "d" if bare == "đ" else bare if len(bare) == 1 else letter


def _one_line(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def without_accents(text: str) -> str:
    """The same number of letters, small and without accents. The text must be in the form NFC."""
    return "".join(map(_bare_letter, text))


class Spelling:
    """Phrases as the task, the pages and the notes of the model write them."""

    def __init__(self) -> None:
        self.sources: list[tuple[str, str]] = []
        self.hinted: set[str] = set()

    def add(self, *texts: str) -> None:
        for text in texts:
            if text and not text.isascii():
                text = _one_line(re.sub(r"\\[nrt]", " ", text))  # Line breaks of JSON strings.
                self.sources.append((text, without_accents(text)))

    def _forms(self, phrase: str) -> Counter:
        """How the sources write the words of the phrase."""
        bare, forms = without_accents(phrase), Counter()
        for source, plain in self.sources:
            start = plain.find(bare)
            while start >= 0:
                end = start + len(bare)
                if not (plain[start - 1 : start].isalnum() or plain[end : end + 1].isalnum()):
                    forms[source[start:end]] += 1
                start = plain.find(bare, end)
        return Counter({form: count for form, count in forms.items() if not form.isascii()})

    def differences(self, texts: list[str]) -> list[str]:
        """Phrases that are only known with other accents. Each one is named once."""
        found = []
        for text in texts:
            phrase = _one_line(text)
            if phrase.isascii() or not 1 <= phrase.count(" ") < PHRASE_WORDS or phrase in self.hinted:
                continue
            forms = self._forms(phrase)
            if forms and phrase.casefold() not in {form.casefold() for form in forms}:
                self.hinted.add(phrase)
                seen = " or ".join(f'"{form}"' for form, _ in forms.most_common(2))
                found.append(f'"{phrase}" (seen: {seen})')
        return found


class KnownCodes:
    """Codes of the task, its documents, pages and data. What the model typed is no evidence."""

    def __init__(self, *texts: str) -> None:
        self.spelling = Spelling()
        self.known: set[str] = set()
        self.typed: set[str] = set()
        self.hinted: set[str] = set()
        self.reported: set[str] = set()
        self.fields: dict[str, set[str]] = {}  # Last part of a field name -> the full names that pages show.
        self.words: set[str] = set()  # Names that stand alone somewhere.
        self.mails: set[str] = set()
        self.typed_mails: set[str] = set()
        self.add(*texts)

    def add(self, *texts: str) -> None:
        for text in texts:
            self.known |= find_codes(text) - self.typed
            self.mails |= _mails(text) - self.typed_mails
            for match in _FIELD.finditer(text or ""):
                self.fields.setdefault(match[1], set()).add(match[0])
            if "_" in (text or ""):
                self.words |= {word for word in _WORD.findall(text) if "_" in word}
        self.spelling.add(*texts)

    def read(self, call, feedback: object) -> None:
        """Learn the codes that a tool result shows for the first time."""
        for text in _texts(call.arguments):
            self.typed |= find_codes(text)
            self.typed_mails |= _mails(text) - self.mails
        if isinstance(feedback, str):
            self.add(feedback)
        elif isinstance(feedback, list):
            for part in feedback:
                if isinstance(part, dict) and part.get("type") == "text":
                    self.add(part.get("text", ""))

    def hint(self, call) -> str:
        """A note about codes and phrases in a call that differ slightly from a known one."""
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
        notes = []
        if other := self._short_fields(call):
            notes.append(
                f"The pages have no form field with this name: {', '.join(other)}. A server can accept the form "
                "all the same and save an empty value. Use the full name."
            )
        if found:
            notes.append(
                f"This call uses codes that no document, page or input seen so far contains: {', '.join(found)}. "
                "Compare them with the source text and correct a wrong name everywhere, also in saved files. "
                "Ignore this for a label that only your code uses."
            )
        if other := self._other_mails(texts):
            notes.append(
                f"No page or document seen so far has this mail address: {', '.join(other)}. "
                "Copy the address letter by letter from its source."
            )
        if other := self.spelling.differences(texts):
            notes.append(
                f"This call has other accents than the sources or your own notes: {', '.join(other)}. "
                "Look at the source and type exactly what stands there."
            )
        return " ".join(notes)

    def _other_mails(self, texts: list[str]) -> list[str]:
        """Addresses that differ by a few letters from one that was seen. Each one is named once."""
        found = []
        for mail in sorted({mail for text in texts for mail in _mails(text)} - self.mails - self.hinted):
            rated = [(SequenceMatcher(None, mail, name).ratio(), name) for name in self.mails]
            if rated and max(rated)[0] >= CLOSE_MAIL:
                self.hinted.add(mail)
                found.append(f"{mail} (seen: {max(rated)[1]})")
        return found

    def _short_fields(self, call) -> list[str]:
        """Fields sent without the first part of their name, such as NOTE for NEW[NOTE]. Each one is named once."""
        fields = call.arguments.get("fields")
        if call.function_name == "web_submit" and isinstance(fields, dict):
            names = set(fields)
        elif call.function_name == "run_python" and "web_post(" in (code := call.arguments.get("code", "")):
            names = _keys(code)
        else:
            return []
        found = []
        for name in sorted(names & self.fields.keys() - self.words - self.hinted):
            if "_" in name and not self.fields[name] & names:
                self.hinted.add(name)
                found.append(f"{name} (seen: {' or '.join(sorted(self.fields[name])[:3])})")
        return found

    async def output_issues(
        self, instruction: str, environment: BaseEnvironment, timeout_sec: int
    ) -> list[str]:
        """Codes in the output files that no input contains. Each one is reported once."""
        paths = [p for p in output_paths(instruction) if p.lower().endswith(_OUTPUT_TYPES)]
        if not paths or timeout_sec < 2:
            return []
        spec = {
            "outputs": paths, "known": sorted(self.known), "pattern": _PATTERN, "root": ROOT,
            "seconds": min(SCAN_SECONDS, timeout_sec - 1), "bytes": SCAN_BYTES, "skip": NOT_TEXT,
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
