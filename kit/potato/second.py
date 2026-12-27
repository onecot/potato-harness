"""A second solution by code, made without seeing the first one. Where both differ, one is wrong."""

import asyncio
import json
import re
import shlex
import unicodedata
from time import monotonic as _monotonic

from .helpers import HELPERS_SETUP
from .model_calls import THINK_TOKENS, create_patiently, thoughts
from .prefetch import UNREAD, document_text
from .shape import part_about

SECOND_MODEL = "v-pro"
SECOND_MAX_TOKENS = 12288
# With more thinking the models work out all values in their head, for minutes, before any code.
THINKING = {"reasoning_effort": "low"}
SECOND_CALLS = 3  # The program, then corrections after an error or after reading its log.
CALL_TIMEOUT = 130  # 25 to 70 seconds are usual.
# For all calls together, 85 seconds are usual. Longer ones once took 260 seconds and the worker's requests had to wait.
SOLVE_SECONDS = 200
MIN_CALL = 30
RUN_SECONDS = 45
COMPARE_SECONDS = 60
RESERVE = 110  # Left for the worker to settle the differences.
INPUT_CHARS = 60_000
LOG_CHARS = 10_000
SHOWN = 25
OUTPUT = "/app/output"
WORK = "/tmp/potato-second"

SECOND_PROMPT = """You solve an office task with one Python program. A colleague solves the same task without seeing your work, and both results are compared at the end. So work only from the task and its documents.

You get the task and the text of its input files as a program read them. Answer with one complete Python 3 program in one ```python block and nothing else. It runs once, without questions.
- The program does all the arithmetic. Do not work out any value, date or total by hand, neither in your thoughts nor in the answer. Think only about how each rule becomes code, then write the program at once.
- Read data files by their paths in code. Only what a program cannot read, such as text of scanned pages and pictures, may be typed into the code.
- Predefined: the usual imports of the standard library, and number(text), which turns "1.250.000 đ" into 1250000 and returns None without digits. openpyxl is installed.
- Write every requested output file under the path, with the names, order and format that the task states. Follow its words on every single field: the form, the source, when it stays empty. A form that a document prescribes for a file name does not hold for other fields. Write values, not formulas. Leave everything else as it is.
- Make every rule its own small function, with one plain if per case. No chained conditional expressions.
- Texts that people typed (notes, remarks, reasons, names): decide each distinct text by its meaning, and write that decision into a dict in the code. No loose patterns.
- At the end print a log of at most 120 short lines: per source record what it counted for, or why it was left out; then the results.
"""
_CHECK = """The program ran. Files written: {files}. Its log:
{log}

Compare the log with the task, rule by rule: records on and next to every limit, months at the turn of the year, double entries, cancelled records, every typed text, empty cells, records left out, sums, and what the task says about each field. If something is wrong, answer with the complete corrected program. If all is right, answer only OK."""
_MORE = "More documents; the full texts are in {path} (JSON path -> text).\n{text}"
_FAILED = """The program did not finish the task: {problem}
{log}

Answer with the complete corrected program."""
_DIFFERENT = (
    "Not finished yet. A second solution, made from the same inputs without seeing yours, has other "
    "values in {count} places. One of the two is wrong there. For each kind of difference print the "
    "source records and the rule, work out the value again in code, and decide who is right. Never "
    "copy the second value without that proof. It saw no picture, only the first transcription, so what "
    "you read yourself in an enlarged picture stands. Correct your output where it was wrong, then call "
    "finish again. This is shown once.\nThe second solution, to find the step where they part: "
    "{folder}/program.py, and its log {folder}/log.txt\n{items}"
)

# Words that ask for an order: sorted, in turn, from high to low, the newest first, the three largest.
_ORDER = re.compile(
    r"(?<!số )thứ tự|trình tự|lần lượt|s[ắa]p x[ếe]p|(?:sắp|xếp|liệt kê) (?:theo|từ|hạng|thứ)|(?:tăng|giảm) dần|"
    r"bảng chữ cái|theo (?:thời gian|vần|alphabet)|(?:đầu|cuối) (?:danh sách|bảng)|(?:dòng|hàng) cuối|(?:trên|dưới) cùng|"
    r"từ trên xuống|từ (?:lớn|nhỏ|cao|thấp|nhiều|ít|mới|cũ|sớm|muộn|a)\b[^.\n]{0,20} (?:đến|tới|xuống|lên|về) |"
    r"nhất [^.,;\n]{0,12}(?:trước|đầu|trên)\b|\btop[ -]?\d|giữ (?:nguyên )?vị trí (?:các )?(?:dòng|hàng)|"
    r"(?<![\w./-])(?:[2-9]|\d\d|hai|ba|bốn|mười) (?!ngày|tuần|tháng|năm)[^.,;:\n]{1,40} nhất\b|"
    r"\bsort|\border(?:ed)? by\b|\bin [\w ]{0,30}order\b|\b(?:a|de)scending|\balphabetical|\bchronological|\branked\b|"
    r"\b(?:keep|preserve|same) (?:the )?(?:original )?order\b|\b(?:highest to lowest|lowest to highest)\b|"
    r"\b(?:(?:new|old|larg|high|low|small|earli|lat)est|most recent) first", re.I,
)
_ONE_EACH = re.compile(
    r"mỗi [^.\n]{1,40}? (?:một|1) (?:dòng|hàng)\b|mỗi (?:dòng|hàng) (?:là |ghi )?(?:một|1) |"
    r"(?:một|1) (?:dòng|hàng) (?:cho )?mỗi |\bone (?:row|line) (?:per|for each) ", re.I,
)
_SHEET = re.compile(
    r"""\b(?:sheet|tab|trang tính)\b[ \t]*(?:(?:có tên|tên|named|called|là)[ \t]*){0,2}[:=]?[ \t]*"""
    r"""(?:[`"'“‘]|\*{1,2})([^`"'“”‘’*\n]{1,31})(?:[`"'”’]|\*{1,2})""", re.I,
)

# Both scripts are executed inside the task container in isolated mode. This one runs the program as
# a user who cannot change the files of the task, with the output folder replaced by its own.
_RUN_SCRIPT = r"""
import glob, json, os, subprocess, sys

spec, program = json.loads(sys.argv[1]), sys.argv[2]
folder, output = spec["folder"], spec["folder"] + "/output"
os.makedirs(output, exist_ok=True)
with open(folder + "/program.py", "w", encoding="utf-8") as target:
    target.write(spec["setup"] + "\n\n" + program.replace(spec["output"], output))
user = {}
if os.getuid() == 0:
    for path in glob.glob("/tmp/potato-docs-*"):  # Full texts of the documents.
        subprocess.run(["chmod", "-R", "a+rX", path])
    for path in (folder, output):
        os.chown(path, 65534, 65534)
    user = {"user": 65534, "group": 65534, "extra_groups": []}
env = {**os.environ, "HOME": folder, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
try:
    done = subprocess.run(
        [sys.executable, folder + "/program.py"], cwd=folder, env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=spec["seconds"], **user)
    code, log = done.returncode, done.stdout
except subprocess.TimeoutExpired as exc:
    code, log = 124, (exc.stdout or b"") + b"\nStopped: it ran too long."
log = log.decode("utf-8", "replace")
with open(folder + "/log.txt", "w", encoding="utf-8") as target:
    target.write(log)
files = sorted(
    os.path.relpath(os.path.join(place, name), output)
    for place, _, names in os.walk(output) for name in names)
half = spec["chars"] // 2
if len(log) > spec["chars"]:
    log = log[:half] + "\n[...]\n" + log[-half:]
print(json.dumps({"code": code, "log": log, "files": files[:200]}))
"""

# Compares the values of two results, not their format. Only reads.
_COMPARE_SCRIPT = r"""
import csv, io, json, math, os, re, subprocess, sys, tempfile, unicodedata
from collections import Counter
from datetime import date, datetime
from itertools import product

spec = json.loads(sys.argv[1])
MISSING = "(missing)"
found, orders, blind, compared = [], [], [], 0

def plain(value):
    # One form for values that mean the same.
    if value is None or isinstance(value, bool):
        return "" if value is None else value
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M").removesuffix(" 00:00")
    if isinstance(value, date):
        return value.isoformat()
    text = re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(value))).strip()
    if re.fullmatch(r"-?(0|[1-9]\d{0,14})(\.\d+)?", text):
        return float(text)
    if day := re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", text):
        return f"{day[3]}-{int(day[2]):02d}-{int(day[1]):02d}"
    return text

def prose(value):
    return isinstance(value, str) and len(value.split()) > 10

def equal(a, b):
    a, b = plain(a), plain(b)
    if type(a) is float and type(b) is float:
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-6)
    return type(a) is type(b) and (a == b or prose(a) and prose(b))

def note(where, a, b):
    found.append([where, a, b])

def values(where, a, b, placed=False):
    global compared
    if isinstance(a, (dict, list)) and not a and a == b:
        # A field with no matches is still a value, even when the JSON spacing differs.
        compared += 1
    elif isinstance(a, dict) and isinstance(b, dict):
        for key in [*a, *(key for key in b if key not in a)]:
            values(f"{where}.{key}" if where else str(key), a.get(key, MISSING), b.get(key, MISSING), placed)
    elif isinstance(a, list) and isinstance(b, list):
        if a and b and all(isinstance(item, dict) for item in a + b):
            records(where, a, b, placed)
        elif (any(isinstance(item, (dict, list)) for item in a + b) and len(a) == len(b)
              and Counter(map(form, a)) != Counter(map(form, b))):
            for number, pair in enumerate(zip(a, b)):
                values(f"{where}[{number}]", *pair, True)
        else:
            whole(where, a, b, placed)
    else:
        compared += 1
        if not equal(a, b):
            note(where, a, b)

def form(item):
    return json.dumps(item, ensure_ascii=False, sort_keys=True, default=str) if isinstance(item, (dict, list, tuple)) else plain(item)

def whole(where, a, b, placed=False):
    # Items that have no key: what is only in one of the two.
    global compared
    compared += max(len(a), len(b))
    # Python counts True and 1 as one key. Keep JSON booleans distinct from amounts.
    left, right = ([(type(x), x) for x in map(form, side)] for side in (a, b))
    counts_a, counts_b = Counter(left), Counter(right)
    only_a, only_b = ([x for _, x in diff.elements()] for diff in (counts_a - counts_b, counts_b - counts_a))
    if only_a or only_b:
        note(f"{where}: only in", only_a, only_b)
    elif left != right:
        # Names and records can be a mere set. Numbers, dates and repeated items have a meaning by their place.
        loose = not placed and len(counts_a) == len(a) and all(
            kind is str and re.search(r"[^\W\d_]", text) for kind, text in left)
        (orders if loose else found).append([f"{where}: same items, other order", a, b])

def records(where, a, b, placed=False):
    for key in a[0]:
        left, right = ({str(plain(row.get(key))): row for row in rows} for rows in (a, b))
        common = left.keys() & right.keys()
        if len(left) < len(a) or len(right) < len(b) or 2 * len(common) < max(len(a), len(b)):
            continue
        for name in [*left, *(name for name in right if name not in left)]:
            place = f"{where}[{key}={name}]"
            if name in common:
                values(place, left[name], right[name], True)
            else:
                note(place, left.get(name, MISSING), right.get(name, MISSING))
        if [n for n in left if n in common] != [n for n in right if n in common]:
            (found if placed else orders).append([f"{where}: same records, other order", list(left), list(right)])
        return
    whole(where, a, b, placed)

def table(where, a, b):
    if (a and b and a[0] == b[0] and len(set(a[0])) == len(a[0]) and len(a) > 1 and len(b) > 1
            and max(map(len, a + b)) == len(a[0])):
        records(where, *([dict(zip(rows[0], row)) for row in rows[1:]] for rows in (a, b)))
    else:
        whole(where, *([[plain(value) for value in row] for row in rows] for rows in (a, b)), placed=True)

def book(path, computed=False):
    import openpyxl
    if computed:
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run(
                ["soffice", "--headless", f"-env:UserInstallation=file://{folder}/profile",
                 "--convert-to", "xlsx", "--outdir", folder, path], capture_output=True, timeout=40)
            return book_values(openpyxl.load_workbook(f"{folder}/{os.path.basename(path)}", data_only=True))
    return book_values(openpyxl.load_workbook(path))

def book_values(workbook):
    sheets = {}
    for sheet in workbook.worksheets:
        rows = [[cell.value for cell in row] for row in sheet.iter_rows()]
        for row in rows:
            while row and plain(row[-1]) == "":
                row.pop()
        while rows and not rows[-1]:
            rows.pop()
        sheets[sheet.title] = rows
    return sheets

def column(number):
    name = ""
    while number:
        number, rest = divmod(number - 1, 26)
        name = chr(65 + rest) + name
    return name

def partners(a, b):
    # Sheets with the same name, then those with the most equal cells, else by their place.
    pairs = {title: title for title in a if title in b}
    left, right = (
        {title: Counter(plain(value) for row in rows for value in row if plain(value) != "")
         for title, rows in side.items() if title not in pairs} for side in (a, b))
    for one, two in sorted(product(left, right), key=lambda pair: -sum((left[pair[0]] & right[pair[1]]).values())):
        if one not in pairs and two not in pairs.values():
            pairs[one] = two
    return pairs

def sheets(where, a, b):
    global compared
    pairs = partners(a, b)
    order = [pairs[title] for title in a if title in pairs]
    if set(order) != set(pairs) and order != [title for title in b if title in order]:
        # Without a common name the place tells which sheet it is.
        note(f"{where}: sheets in another order", list(a), list(b))
    for title in [*a, *(title for title in b if title not in order)]:
        place, other = f"{where} {title}", pairs.get(title)
        if other is None:
            note(f"{place}: sheet", *("there" if title in side else MISSING for side in (a, b)))
            continue
        names = spec["names"].get(path, [])
        if other != title and names and (other in names or title not in names):
            note(f"{where}: name of the sheet", title, other)
        if path in spec["free"]:
            table(place, a[title], b[other])
        elif len(a[title]) != len(b[other]):
            note(f"{place}: number of rows", len(a[title]), len(b[other]))
            whole(place, *([[plain(value) for value in row] for row in rows] for rows in (a[title], b[other])))
        else:
            for number, (row_a, row_b) in enumerate(zip(a[title], b[other]), 1):
                for index in range(max(len(row_a), len(row_b))):
                    pair = [row[index] if index < len(row) else None for row in (row_a, row_b)]
                    if plain(pair[0]) != "" or plain(pair[1]) != "":
                        compared += 1
                        if not equal(*pair):
                            note(f"{place}!{column(index + 1)}{number}", *pair)

def file(where, a, b):
    global compared
    orders.clear()
    start, before = len(found), compared
    with open(a, "rb") as one, open(b, "rb") as two:
        left, right = one.read(), two.read()
    kind = os.path.splitext(a)[1].lower()
    if left == right:
        compared += 1
    elif kind in (".xlsx", ".xlsm"):
        sheets(where, book(a), book(b))
        if '"=' in json.dumps(found[start:], default=str):
            del found[start:], orders[:]
            sheets(where, book(a, True), book(b, True))
    else:
        try:
            left, right = left.decode("utf-8"), right.decode("utf-8")
        except UnicodeDecodeError:
            return note(where, f"{len(left)} bytes", f"{len(right)} bytes")
        if kind == ".json":
            values(where, json.loads(left), json.loads(right))
        elif kind == ".csv":
            table(where, *([row for row in csv.reader(io.StringIO(text.lstrip("\ufeff"))) if row] for text in (left, right)))
        else:
            compared += 1
            a, b = ([plain(line) for line in text.splitlines() if line.strip()] for text in (left, right))
            if a != b:
                whole(f"{where} lines", a, b)
    if len(found) == start and path not in spec["free"]:
        found.extend(orders)
    if len(found) == start and compared == before:
        blind.append(where)

def files(root):
    return {
        os.path.relpath(os.path.join(place, name), root): os.path.join(place, name)
        for place, _, names in os.walk(root) for name in names}

for path in spec["paths"]:
    name = path[len(spec["output"]) + 1:].rstrip("/")
    mine, other = path.rstrip("/"), f"{spec['second']}/{name}"
    try:
        if path.endswith("/"):
            left, right = files(mine), files(other)
            for part in sorted(left.keys() | right.keys()):
                if part in left and part in right:
                    file(f"{name}/{part}", left[part], right[part])
                else:
                    note(f"{name}/{part}", *("there" if part in side else MISSING for side in (left, right)))
        elif os.path.isfile(other):
            file(name, mine, other)
        else:
            blind.append(name)
    except Exception as exc:
        note(name, "could not be compared", type(exc).__name__)

def short(value):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= 300 else text[:300] + "..."

print(json.dumps({"compared": compared, "blind": blind, "count": len(found), "items": [
    [where, short(a), short(b)] for where, a, b in found[:spec["shown"]]]}))
"""


def program_of(answer: str) -> str | None:
    """The program in an answer, or None if it has none."""
    blocks = re.findall(r"```(?:python|py)?[ \t]*\n(.*?)(?:```|\Z)", answer, re.S)
    return max(blocks, key=len).strip() or None if blocks else None


def sheet_names(task: str, path: str, paths: list[str]) -> list[str]:
    """Sheet titles explicitly associated with this output, including a title before its path."""
    if not path.lower().endswith((".xlsx", ".xlsm")):
        return []
    titles = []
    for match in _SHEET.finditer(task):
        before = task[:match.start()]
        after = task[match.end():].split("\n", 1)[0]
        if re.search(r"\b(?:đọc|từ|from|read)\s*$", before, re.I):
            continue
        # A sheet followed by a workbook belongs to that file, even between two output paths.
        book = re.match(r"\s*(?:trong|vào|của|từ|in|of|from)\s+(?:(?:file|tệp)\s+)?[`\"]?([^`\"]+?\.xls[mx])\b", after, re.I)
        if book:
            if book[1] == path:
                titles.append(match[1])
            continue
        previous = max(paths, key=before.rfind)
        if before.rfind(previous) >= 0:
            if previous == path and before.rfind("/app/files/") < before.rfind(path):
                titles.append(match[1])
        elif len(paths) == 1 and "/app/files/" not in before.rsplit("\n", 1)[-1]:
            titles.append(match[1])
    return titles


def any_order(task: str, inputs: str, path: str, paths: list[str]) -> bool:
    """Whether the entries of an output may stand in any order. In doubt they may not."""
    name, others = path.rpartition("/")[2], [other for other in paths if other != path]
    lines = [line for line in task.splitlines() if path in line or not any(other in line for other in others)]
    if not name or any(_ORDER.search(text) for text in (*lines, " ".join(inputs.split()))):
        return False
    if re.search(rf"(?:/|^ *){re.escape(name)}(?!\w)", f"{task}\n{inputs}".replace(path, ""), re.M):
        return False  # A changed copy of an input.
    return name.lower().endswith((".json", ".csv")) or bool(_ONE_EACH.search(part_about(task, path, paths)))


async def _script(environment, script: str, spec: dict, *more: str, timeout: float) -> dict:
    command = shlex.join(["python3", "-I", "-c", script, json.dumps(spec), *more])
    result = await environment.exec(command, timeout_sec=max(1, int(timeout)))
    if result.return_code:
        raise RuntimeError((result.stderr or "The script failed")[-300:])
    return json.loads(result.stdout)


class SecondSolution:
    """Works beside the worker from the start. For tasks whose answer is a file made from files."""

    def __init__(
        self, client, environment, instruction: str, inputs: str, paths: list[str],
        deadline: float, *, clock=_monotonic, more: asyncio.Task | None = None,
    ) -> None:
        self.client = client
        self.environment = environment
        self.paths = paths
        self.deadline = deadline
        self.clock = clock
        self.more = more  # Reads the rest of the documents, see DocumentReader.read_ahead.
        self.folder = ""  # Of the last program that wrote every output.
        self.records: list[dict] = []
        self.messages = [
            {"role": "system", "content": SECOND_PROMPT},
            {"role": "user", "content": f"# TASK\n{instruction}\n\n# INPUTS\n{inputs}"},
        ]
        self.work = asyncio.create_task(self._solve())

    def take_records(self) -> list[dict]:
        records, self.records = self.records, []
        return records

    async def close(self) -> None:
        self.work.cancel()
        await asyncio.gather(self.work, return_exceptions=True)

    async def _add_more(self) -> bool:
        """Put the rest of the documents into the request. False if a part of them is missing."""
        await asyncio.wait([self.more])  # Not a plain await: the worker needs the read if this work ends.
        result = {"error": "Failed"} if self.more.cancelled() or self.more.exception() else self.more.result()
        if "error" in result or any("incomplete:" in item["error"] for item in result["errors"]):
            return False
        request = self.messages[1]
        text = _MORE.format(path=result["result_path"], text=document_text(result))
        request["content"] = f"{UNREAD.sub('', request['content'])}\n\n{text}"
        return len(request["content"]) <= INPUT_CHARS

    async def _solve(self) -> None:
        if self.more is not None and not await self._add_more():
            return
        started = self.clock()
        end = min(self.deadline - RESERVE, started + SOLVE_SECONDS)
        for number in range(1, SECOND_CALLS + 1):
            last, started = self.clock() - started, self.clock()
            left = end - started
            # With a result at hand, only look at it again if a round like the last one still fits.
            if left < MIN_CALL or self.folder and left < last:
                return
            answer = await self._ask(left)
            program = program_of(answer)
            if program is None:
                return
            self.messages += [
                {"role": "assistant", "content": answer},
                {"role": "user", "content": await self._run(program, f"{WORK}/{number}")},
            ]

    async def _ask(self, left: float) -> str:
        """One answer. After too much thinking the model must answer with what it has."""
        end = self.clock() + left
        messages = self.messages
        for thinking in (THINKING, {}):
            left = end - self.clock()
            if left < MIN_CALL:
                break
            timeout = min(CALL_TIMEOUT, left)
            response, _ = await create_patiently(
                self.client,
                model=SECOND_MODEL,
                messages=messages,
                max_tokens=SECOND_MAX_TOKENS,
                stream=True,  # A long answer is normal. Silence shows a request that hangs.
                think_tokens=THINK_TOKENS if thinking else None,
                timeout=timeout,
                spare=left - timeout,
                **thinking,
            )
            choice = response.choices[0] if response.choices else None
            complete = bool(choice and choice.finish_reason == "stop" and choice.message.content)
            self.records.append({
                "response": response, "model": SECOND_MODEL, "error": None if complete else "Incomplete",
            })
            if complete:
                return choice.message.content
            more = thoughts(response)
            if not more:
                break
            messages = [*messages, *more]
        return ""

    async def _run(self, program: str, folder: str) -> str:
        """Run a program. Returns what its author needs to see next."""
        spec = {
            "folder": folder, "output": OUTPUT, "seconds": RUN_SECONDS, "chars": LOG_CHARS,
            "setup": HELPERS_SETUP,
        }
        result = await _script(self.environment, _RUN_SCRIPT, spec, program, timeout=RUN_SECONDS + 10)
        names = [path.removeprefix(OUTPUT + "/") for path in self.paths]
        missing = [
            name for name in names
            if not any(file == name or name[-1] == "/" and file.startswith(name) for file in result["files"])
        ]
        if result["code"]:
            return _FAILED.format(problem=f"exit code {result['code']}.", log=result["log"])
        if missing:
            return _FAILED.format(problem=f"not written: {', '.join(missing)}.", log=result["log"])
        self.folder = folder
        return _CHECK.format(files=", ".join(result["files"][:40]), log=result["log"])

    async def check(self, extra: dict) -> str | None:
        """What the worker must settle before the end, "" if both agree, None without a second result."""
        started = self.clock()
        await asyncio.wait([self.work], timeout=max(0.01, self.deadline - RESERVE - started))
        await self.close()
        if not self.folder:
            return None
        request = unicodedata.normalize("NFC", self.messages[1]["content"])
        task, _, inputs = request.partition("\n\n# INPUTS\n")
        spec = {
            "paths": self.paths, "output": OUTPUT, "second": f"{self.folder}/output", "shown": SHOWN,
            "free": [path for path in self.paths if any_order(task, inputs, path, self.paths)],
            "names": {path: sheet_names(task, path, self.paths) for path in self.paths},
        }
        try:
            result = await _script(
                self.environment, _COMPARE_SCRIPT, spec,
                timeout=min(COMPARE_SECONDS, self.deadline - self.clock()),
            )
        except Exception:  # noqa: BLE001 - the comparison is optional
            return None
        if not result["count"] and (result["blind"] or not result["compared"]):
            return None
        extra["audit"] = {
            "status": "second_differs" if result["count"] else "second_agrees",
            "count": result["count"], "compared": result["compared"], "items": result["items"],
            "model": SECOND_MODEL, "seconds": round(self.clock() - started, 1),
        }
        if not result["count"]:
            return ""
        items = [f"- {where}: yours {mine} | second {other}" for where, mine, other in result["items"]]
        if result["count"] > len(items):
            items.append(f"- and {result['count'] - len(items)} more")
        return _DIFFERENT.format(count=result["count"], folder=self.folder, items="\n".join(items))
