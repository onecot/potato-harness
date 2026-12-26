"""Compare a saved answer with the format that the task shows for it.

Tasks show the format as loose JSON: `{"da_duyet": ["PC-...", ...], "ly_do": "A" | "B" | null}`.
Only what such a sample states clearly is compared: names of fields, kinds of values, listed
choices, the start of codes and the form of dates. Everything unclear passes.
"""

import csv
import json
import re
import unicodedata
from dataclasses import dataclass, field

NOTE = "the format in the task"  # Stands in every message, so that the agent shows each one once.
MAX_ISSUES = 6
EXAMPLES = 4
MAX_ANSWER = 1_000_000

_TOKEN = re.compile(
    r"""\s*(?:
      (?P<skip>//[^\n]*|/\*.*?\*/)
    | (?P<text>"(?:[^"\\]|\\.)*")
    | (?P<free><[^<>]*>)
    | (?P<more>\.{2,}|…)
    | (?P<number>-?\d+(?:\.\d+)?)
    | (?P<word>[^\W\d][\w.-]*)
    | (?P<sign>[{}\[\]:,|])
    )""",
    re.X | re.S,
)
_DATE_PARTS = re.compile(r"YYYY|yyyy|MM|mm|DD|dd|HH|hh|SS|ss")
_NUMBER_NOTE = re.compile(r"\W*(?:số|tổng|int|integer|number|float)\b|.*\bsố (?:nguyên|thực|tiền)\b", re.I | re.S)
_CODE_NOTE = re.compile(r"\bsố (?:hiệu|phiếu|đơn|đề nghị|hóa đơn|hoá đơn|hợp đồng)\b(?! đã)", re.I)
_LIKE_NUMBER = re.compile(r"(?:[-+]?\d[\d.,\s]*(?:đ|đồng|vnd|₫|%)?)?", re.I)
_CODE = re.compile(r"[A-ZĐ][A-Z0-9Đ]*?(?:[-_/.][A-Z0-9Đ]+?)*?[-_/.]?")
_FILE = re.compile(r".*\w\.(?:pdf|docx?|xlsx?|csv|txt|json|xml|png|jpe?g|eml|zip|gz|html?)", re.I | re.S)
# The columns inside a sentence: dòng đầu là `ma,ten,gia`.
_HEADER_NOTE = re.compile(
    r"(?:\b(?:dòng|hàng) (?:đầu(?: tiên)?|1|tiêu đề)\b|\btiêu đề\b|\b(?:các|đúng) cột\b|\bheader\b)[^`\n]{0,60}"
    r"`([^\W\d]\w*(?:, ?[^\W\d]\w*)+)`", re.I,
)
_FILE_NOTE = re.compile(r"\b(?:tệp|tập tin|file|đường dẫn|path)\b", re.I)


@dataclass
class Shape:
    """One value of a sample. An unquoted <note> has the kind "free"."""

    kind: str  # object, list, text, free, number, bool, null
    text: str = ""
    listed: bool = False  # One of several choices: "A" | "B".
    items: list["Shape"] = field(default_factory=list)  # What a list may hold.
    fields: list[tuple["Shape", list["Shape"]]] = field(default_factory=list)


class _Reader:
    def __init__(self, text: str) -> None:
        self.tokens = []
        place, end = 0, len(text.rstrip())
        while place < end:
            match = _TOKEN.match(text, place)
            if not match:
                raise ValueError("not a sample")
            place = match.end()
            if match.lastgroup != "skip":
                self.tokens.append((match.lastgroup, match[match.lastgroup]))
        self.at = 0

    def peek(self) -> tuple[str, str]:
        return self.tokens[self.at] if self.at < len(self.tokens) else ("end", "")

    def take(self) -> tuple[str, str]:
        token = self.peek()
        self.at += 1
        return token

    def sign(self, wanted: str) -> bool:
        if self.peek() == ("sign", wanted):
            self.at += 1
            return True
        return False

    def choices(self) -> list[Shape]:
        found = self.value()
        while self.sign("|"):
            found += self.value() or [Shape("free")]  # "A" | "B" | ... is open.
            for shape in found:
                shape.listed = True
        return found

    def value(self) -> list[Shape]:
        kind, token = self.take()
        if kind == "sign" and token == "{":
            shape = Shape("object")
            while not self.sign("}"):
                name = self.value()
                if self.sign(":"):
                    shape.fields.append((name[0] if name else Shape("free"), self.choices()))
                elif name:
                    raise ValueError("a field without a value")
                self.sign(",")
            return [shape]
        if kind == "sign" and token == "[":
            shape = Shape("list")
            while not self.sign("]"):
                shape.items += self.choices()
                self.sign(",")
            return [shape]
        if kind == "text":
            text = json.loads(token, strict=False)
            parts = [part.strip() for part in text.split("|")]
            if len(parts) > 1 and all(re.fullmatch(r"[^\W\d]\w*", part) for part in parts):
                return [Shape("null") if part == "null" else Shape("text", part, True) for part in parts]
            return [Shape("text", text)]
        if kind == "free":
            return [Shape("free", token[1:-1].strip())]
        if kind == "more":
            return []
        if kind == "number":
            return [Shape("number", token)]
        if kind == "word":
            known = {"true": "bool", "false": "bool", "bool": "bool", "boolean": "bool", "null": "null",
                     "none": "null", "int": "number", "integer": "number", "number": "number", "float": "number"}
            return [Shape(known.get(token.lower(), "free"), token)]
        raise ValueError("not a sample")


def read_sample(text: str) -> Shape | None:
    """The sample as a tree, or None if it is not loose JSON."""
    try:
        reader = _Reader(text)
        found = reader.value()
        if reader.peek()[0] != "end" or not found or found[0].kind not in ("object", "list"):
            return None
        return found[0]
    except (ValueError, RecursionError):
        return None


def is_pattern_key(text: str) -> bool:
    """Whether a sample JSON object key is a pattern/example code rather than a fixed field name."""
    return _is_pattern(text)


def _is_pattern(text: str) -> bool:
    return bool(_start(text) or _date_form(text) or re.fullmatch(r"\W*|.*<.*|.*(?:\.{2,}|…).*", text, re.S))


def _start(text: str) -> str:
    """The letters that a code starts with, such as PC- in "PC-....", "<PC-xxx>" and "PC-0012"."""
    match = re.fullmatch(rf"<?({_CODE.pattern})(?:\.{{2,}}|…|x{{2,}}|X{{2,}}|#{{2,}}|(?<=[-_/])\d{{2,}})>?", text)
    return re.match(r"\D*?[-_/.]|\D*", match[1])[0] if match else ""


def _date_form(text: str) -> re.Pattern | None:
    """The form of "YYYY-MM-DD", "2026-04-12 HH:00" or "12/04/2026". The digits themselves are free."""
    names = _DATE_PARTS.findall(text)
    given = re.search(r"\d{4}-\d\d-\d\d|\d\d/\d\d/\d{4}|\d\d:\d\d", text)
    if len(names) < 2 and not given or re.search(r"[^\W\d_]", _DATE_PARTS.sub("", text).replace("T", "")):
        return None
    form, place = "", 0
    for part in _DATE_PARTS.finditer(text):
        form += re.sub(r"\d", r"\\d", re.escape(text[place:part.start()])) + rf"\d{{{len(part[0])}}}"
        place = part.end()
    return re.compile(form + re.sub(r"\d", r"\\d", re.escape(text[place:])))


def _other_name(note: str, value: str) -> bool:
    """Whether a file name stands where <mã ...> asks for a code, or something else for <tên tệp ...>."""
    if re.match(r"\W*(?:mã|code|id)\b", note, re.I):
        return bool(_FILE.fullmatch(value)) and not _FILE_NOTE.search(note)
    return bool(re.match(r"\W*(?:tên )?(?:tệp|tập tin|file)\b", note, re.I)) and not re.search(r"\.\w{1,8}$", value)


def _fits(shape: Shape, value: str) -> bool:
    """Whether a text can stand where the sample has this one."""
    sample = shape.text
    if re.fullmatch(r"<[^<>]*>|\.{2,}|…", value) or value == sample and re.match(r"M[AÃ]_", sample):
        return False  # The sample itself was left in the answer.
    if (shape.kind == "free" or re.fullmatch(r"<[^<>]*>", sample)) and _other_name(sample.strip("<>"), value):
        return False
    if shape.kind == "free":
        return True
    if start := _start(sample):
        return value.startswith(start) and not re.search(r"\.\.$|…$", value)
    if form := _date_form(sample):
        return bool(form.fullmatch(value))
    if _is_pattern(sample) or not shape.listed:
        return True
    return unicodedata.normalize("NFC", value) == unicodedata.normalize("NFC", sample)


def _shown(shapes: list[Shape]) -> str:
    names = {"object": "an object {...}", "list": "a list [...]", "number": "a number", "bool": "true | false"}
    texts = []
    for shape in shapes:
        text = names.get(shape.kind) or ("null" if shape.kind == "null" else f'"{shape.text}"' if shape.kind == "text" else f"<{shape.text}>")
        if text not in texts:
            texts.append(text)
    return " | ".join(texts)[:200]


class _Comparison:
    def __init__(self, nulls: bool, top: bool) -> None:
        self.nulls = nulls  # The task speaks of null outside the sample too.
        self.top = top  # Report missing fields of the whole answer too.
        self.found: dict[tuple[str, str], list[str]] = {}

    def note(self, place: str, what: str, example: object) -> None:
        examples = self.found.setdefault((re.sub(r"\[[^\]]*\]", "[]", place), what), [])
        text = json.dumps(example, ensure_ascii=False, default=str)
        examples.append(text if len(text) <= 80 else text[:80] + "...")

    def value(self, place: str, shapes: list[Shape], value: object) -> None:
        if not shapes:
            return
        kinds = {shape.kind for shape in shapes}
        if isinstance(value, dict):
            same = [shape for shape in shapes if shape.kind == "object"]
            if same:
                self.object(place, max(same, key=lambda s: sum(n.text in value for n, _ in s.fields)), value)
            elif "free" not in kinds:
                self.note(place, f"shows {_shown(shapes)} there", value)
        elif isinstance(value, list):
            same = [shape for shape in shapes if shape.kind == "list"]
            if same:
                items = [item for shape in same for item in shape.items]
                for number, item in enumerate(value):
                    self.value(f"{place}[{number}]", items, item)
            elif "free" not in kinds:
                self.note(place, f"shows {_shown(shapes)} there", value)
        elif not self._fits(shapes, kinds, value):
            self.note(place, f"shows {_shown(shapes)} there", value)

    def _fits(self, shapes: list[Shape], kinds: set[str], value: object) -> bool:
        free = [shape for shape in shapes if shape.kind == "free"]
        if value is None:
            return self.nulls or "null" in kinds or any("null" in shape.text.lower() for shape in shapes)
        if isinstance(value, bool):
            return "bool" in kinds or bool(free)
        if isinstance(value, (int, float)):
            whole = any("số nguyên" in shape.text for shape in free)
            return bool("number" in kinds or free) and not (whole and value != int(value))
        texts = [shape for shape in shapes if shape.kind == "text"]
        if texts:
            return any(_fits(shape, value) for shape in texts + free)
        if any(not _NUMBER_NOTE.match(shape.text) or _CODE_NOTE.match(shape.text) for shape in free):
            return _fits(free[0], value)
        # A number belongs here. Words can be right, such as "không đọc được" for an unreadable sum.
        return bool(free or "number" in kinds) and not _LIKE_NUMBER.fullmatch(value.strip())

    def object(self, place: str, shape: Shape, value: dict) -> None:
        named = {
            name.text: choices for name, choices in shape.fields
            if name.kind == "text" and not _is_pattern(name.text)
        }
        others = [(name, choices) for name, choices in shape.fields if name.text not in named]
        inside = f"{place}." if place else ""
        for name, choices in named.items():
            if name in value:
                self.value(inside + name, choices, value[name])
            elif place or self.top:
                self.note(place, "has this field there", name)
        for name, item in value.items():
            if name in named:
                continue
            fitting = [choices for sample, choices in others if _fits(sample, name)]
            if fitting:
                self.value(f"{inside}[{name}]" if place else f"[{name}]", fitting[0], item)
            elif others:
                self.note(f"{place or 'the object'} (names of fields)", f"shows {_shown([s for s, _ in others])} there", name)
            elif shape.fields:
                self.note(place or "the object", "does not have this field", name)


def differences(sample: Shape, answer: object, *, nulls: bool = False, top: bool = True) -> list[str]:
    """What the answer has otherwise than the sample, one line for each kind of difference."""
    comparison = _Comparison(nulls, top)
    comparison.value("", [sample], answer)
    lines = []
    for (place, what), examples in list(comparison.found.items())[:MAX_ISSUES]:
        shown = ", ".join(dict.fromkeys(examples[:EXAMPLES]))
        more = f" and {len(examples) - EXAMPLES} more" if len(examples) > EXAMPLES else ""
        where = place.replace("[].", ".").replace(".[]", "[]") or "the answer"
        if what == "has this field there":
            lines.append(f"{where} lacks the field {shown}, but {NOTE} has it.")
        else:
            lines.append(f"{where} has {shown}{more}, but {NOTE} {what}.")
    return lines


def part_about(instruction: str, path: str, others: list[str]) -> str:
    """The part of the task from the mention of a file to the next mention of another output."""
    start = instruction.find(path)
    if start < 0:
        return ""
    ends = [instruction.find(other, start + len(path)) for other in others if other != path]
    return instruction[start:min([end for end in ends if end > 0], default=len(instruction))]


def json_sample(instruction: str, path: str, paths: list[str]) -> Shape | None:
    """The sample of one JSON output: the first loose JSON after its name, else the only one before."""
    text = part_about(instruction, path, paths)
    for block, inline in re.findall(r"```\w*[^\n]*\n(.*?)```|`([{\[][^`]*[}\]])`", text, re.S):
        sample = read_sample(block or inline)
        # A short list inside a sentence is the sample of one field only.
        if sample and (block or sample.fields or any(item.fields for item in sample.items)):
            return sample
    if len(paths) == 1:
        blocks = re.findall(r"```\w*[^\n]*\n(.*?)```", instruction, re.S)
        samples = [sample for block in blocks if (sample := read_sample(block))]
        if len(samples) == 1:
            return samples[0]
    return None


def csv_columns(instruction: str, path: str, paths: list[str]) -> list[str]:
    """The names of the columns of a CSV output, from a line or a table that shows them."""
    text = part_about(instruction, path, paths)
    line = re.search(r"```(?:csv|text|txt)?[ \t]*\n([^\n]*,[^\n]*)\n", text) or _HEADER_NOTE.search(text)
    table = re.search(r"^[ \t]*\|(.+)\|[ \t]*\n[ \t]*\|[ \t:|-]+\|[ \t]*$", text, re.M)
    found = []
    if line and not (table and table.start() < line.start()):
        found = next(csv.reader([line[1]]), [])
    elif table:
        found = table[1].split("|")
    names = [name.strip().strip("`*").strip() for name in found]
    usable = len(names) > 1 and all(names) and len(set(names)) == len(names)
    return names if usable and not any(re.search(r"[<>{}]|\.\.", name) for name in names) else []


def text_names(instruction: str, path: str, paths: list[str]) -> list[str]:
    """The names that must start a line of a text output: `so_cv=`."""
    return list(dict.fromkeys(re.findall(r"`([^\W\d][\w.-]*)=`", part_about(instruction, path, paths))))


def issues(instruction: str, path: str, paths: list[str], content: str) -> list[str]:
    """What a saved output has otherwise than the task shows, as sentences for the agent."""
    kind = path.rpartition(".")[2].lower()
    if kind == "json":
        sample = json_sample(instruction, path, paths)
        if sample is None:
            return []
        try:
            answer = json.loads(content)
        except (ValueError, RecursionError):
            return []
        nulls = "null" in re.sub(r"```.*?```", "", instruction, flags=re.S)
        top = sum(other.lower().endswith(".json") for other in paths) > 1  # Else the check of files does it.
        return [f"{path}: {line}" for line in differences(sample, answer, nulls=nulls, top=top)]
    if kind == "csv":
        wanted = csv_columns(instruction, path, paths)
        first = next(csv.reader(content.lstrip("\ufeff").splitlines()), [])
        if wanted and [name.strip() for name in first] != wanted:
            return [f"{path}: the first line is {', '.join(first)}, but {NOTE} has the columns {', '.join(wanted)}."]
    if kind == "txt":
        names = text_names(instruction, path, paths)
        lines = [line.strip() for line in content.splitlines()]
        missing = [name for name in names if not any(line.startswith(name + "=") for line in lines)]
        if missing:
            return [f"{path}: no line starts with {', '.join(name + '=' for name in missing)}, but {NOTE} has it."]
    return []
