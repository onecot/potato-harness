"""One desktop session per task: read whole pages, act on numbered or named controls.

The model never sees or sends pixel coordinates. It clicks a visible text or a pink number, and one
call can run several steps. All input and capture happens inside the task container.
"""

import asyncio
import json
import re
import shlex
from dataclasses import dataclass, field
from time import monotonic

import numpy as np
from harbor.environments.base import BaseEnvironment

from . import dates, screens, targets
from .calculator import CALCULATE, calculate
from .desktop_io import run_program
from .screens import PAGE_BOTTOM, PAGE_TOP, Page, Scrollbar
from .targets import Target

NOTCH = 120  # Pixels per wheel notch in Chromium.
STEP_NOTCHES = 4
MAX_NOTCHES = 10  # The HTTP desktop rejects larger wheel turns.
MAX_PRESSES = 40  # Of one key in one step.
MAX_PAGE_SCREENS = 9
MAX_STEPS = 20
MAX_PICTURES = 12  # Per call. Later steps wait for the next call.
MAX_FILES = 3  # Files to open for one page.
FILE_TEXTS = ("pdf", ".png", ".jp")  # What the text of a link to a PDF file or a picture contains.
LINK_END = 26  # Columns at the end of a link that show the kind of its file.
PART_ROWS = 1300  # Longer pages are sent in parts of this height.
SEARCH_BAR = (810, 76, 400, 66)  # Where Chromium shows it: x, y, width, height.
ADDRESS = slice(52, 74), slice(100, 800)  # Rows and columns of the text in the address bar.
CALL_SECONDS = 95  # Stop a list of steps before the tool call times out.
CALL_TIMEOUT = 120
PROGRAM_TIMEOUT = 45
PDF_BAR = 56  # Height of the PDF viewer's toolbar.
REST = (1244, 600)  # The mouse pointer rarely hides text here.
ACTIONS = ("click", "double_click", "right_click", "fill", "choose", "key", "scroll", "drag", "back", "tab", "look")
FIELDS = ("action", "mark", "column", "label", "value", "option", "key", "direction", "amount", "to", "tab")
INPUTS = ("field", "date", "select")  # Kinds of controls whose content changes.
EVERY = "true: also number every other text and sign, for a place that has no number."
# What a step without an action means, by the first of these fields that it has.
IMPLIED = {"to": "drag", "value": "fill", "option": "choose", "key": "key", "direction": "scroll", "tab": "tab", "label": "click", "mark": "click"}
NO_MATCH = {"type": "type", "text": "\u00a4\u00a4"}  # Clears the matches of the browser's search.
ARROWS = "\u2190\u2192\u2039\u203a\u00ab\u00bb\u27f5\u25c0\u25c2<> "
RECORD_ID = re.compile(r"(?=\D*\d)[A-Z][\w./-]*")
UNCHANGED = "the screen did not change."
CHANGED = "the page changed in one place."
TICKED = ("ticked now", "not ticked now")
DIALOG = (
    "the browser shows a message and waits for the answer. key Enter = its blue button, "
    "key Escape = Cancel."
)
QUESTION = (
    "the browser asks for a text and waits. fill with only value enters it, then key Enter = OK. "
    "key Escape = Cancel."
)
ANSWERS = {"ok": "Enter", "leave": "Enter", "cancel": "Escape"}  # Buttons of the browser's messages.
NOT_SAVED = (
    "What you entered on the open page is not saved, so the browser would lose it. The page is still open. "
    "Save it with its button first. To throw it away, use back and then key Enter."
)

# Names the model may use -> xdotool key names and HTTP desktop keys.
KEYS = {
    "Enter": ("Return", ["Enter"]),
    "Tab": ("Tab", ["Tab"]),
    "Shift+Tab": ("shift+Tab", ["shift", "Tab"]),
    "Escape": ("Escape", ["Escape"]),
    "Space": ("space", ["space"]),
    "Up": ("Up", ["Up"]),
    "Down": ("Down", ["Down"]),
    "Left": ("Left", ["Left"]),
    "Right": ("Right", ["Right"]),
    "Home": ("Home", ["Home"]),
    "End": ("End", ["End"]),
    "PageUp": ("Prior", ["Page_Up"]),
    "PageDown": ("Next", ["Page_Down"]),
    "Backspace": ("BackSpace", ["BackSpace"]),
    "Delete": ("Delete", ["Delete"]),
    "Ctrl+A": ("ctrl+a", ["ctrl", "a"]),
    "Ctrl+S": ("ctrl+s", ["ctrl", "s"]),
    "Ctrl+Tab": ("ctrl+Tab", ["ctrl", "Tab"]),
    "Ctrl+Shift+Tab": ("ctrl+shift+Tab", ["ctrl", "shift", "Tab"]),
    **{f"Ctrl+{n}": (f"ctrl+{n}", ["ctrl", str(n)]) for n in range(1, 9)},
}

# Common X11/browser key aliases normalized to KEYS before validation.
KEY_ALIASES = {
    **{name.lower(): name for name in KEYS},
    "return": "Enter",
    "esc": "Escape",
    "prior": "PageUp",
    "page_up": "PageUp",
    "pgup": "PageUp",
    "next": "PageDown",
    "page_down": "PageDown",
    "pgdn": "PageDown",
    "del": "Delete",
    "bs": "Backspace",
}
# Buttons that only change what a page shows.
SEARCHES = re.compile(r"\b(?:lọc|tìm|tra cứu|filter|search|find)\b", re.I)
NEW_ROWS = 0.15  # Up to this part of a page can change before another model reads it again.
TAB_KEYS = {"Ctrl+Tab", "Ctrl+Shift+Tab", *(f"Ctrl+{n}" for n in range(1, 9))}

# X11 types these capital letters as small ones, unless they are sent as a key together with Shift.
CAPITALS = {
    letter: name + accent
    for name, letters, accents in (
        ("A", "ÀÁÂÃ", ("grave", "acute", "circumflex", "tilde")), ("E", "ÈÉÊ", ("grave", "acute", "circumflex")),
        ("I", "ÌÍ", ("grave", "acute")), ("O", "ÒÓÔÕ", ("grave", "acute", "circumflex", "tilde")),
        ("U", "ÙÚ", ("grave", "acute")), ("Y", "Ý", ("acute",)),
    )
    for letter, accent in zip(letters, accents)
}

LOOK = (
    "Read the screen again. Returns the whole current page or window with pink numbers beside "
    "its controls. Not needed after the other tools, which return the new pictures themselves."
)
READ_HTTP = (
    "Open several records of the page that is on the screen, one after the other, and return the "
    "whole page or document of each, together with the PDF files and pictures that the page links to. "
    "With links, it also opens these links inside each record, such as the invoices and payments of a "
    "customer. Comes back to this page after each record. Changes nothing. Use it to read all records in "
    "scope in one call."
)
READ_X11 = (
    "Select several rows of the list in the window, one after the other, and return the whole "
    "document or form that the window shows for each. Changes nothing. Use it to read all rows in "
    "one call."
)
ACT_HTTP = (
    f"Do 1-{MAX_STEPS} steps in the browser, in order, then see the result. A new page is returned whole, "
    "from top to bottom. A document (PDF or image) that a step opens is returned whole and closed "
    "again. Steps: click a link, button, checkbox, tab or menu by its exact visible text (label) or by its "
    "pink number (mark); fill an input field, by mark or by the label beside it, with value; "
    "choose from a drop-down list (mark, option = number of the option; leave option out to see "
    "the numbered options); key; scroll; drag to the place in to; back = previous page; "
    "tab = switch browser tab (tab = 1-8 from left to right, or omit for next tab)."
)
ACT_X11 = (
    f"Do 1-{MAX_STEPS} steps in the program, in order, then see the result. Steps: click a button, tab, menu "
    "entry or list row by its pink number (mark); fill an input field (mark, value); choose from a "
    "drop-down list (mark, option = number of the option; leave option out to see the numbered "
    "options); key; scroll a list (mark, direction); drag to the number in to. When a step shows another "
    "document, the whole document is returned, including its hidden parts."
)

LIST_ROWS = 3  # Shorter lists are easy to read in the picture.
LIST_HEADER = 24  # Pixels above the first row, with the names of the columns.

_SAVE_REPORT = """
import json, os, pathlib, sys, tempfile
target = pathlib.Path('/app/output/answer.json')
target.parent.mkdir(parents=True, exist_ok=True)
with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as file:
    file.write(sys.argv[1].encode('utf-8'))
os.replace(file.name, target)
if json.loads(target.read_bytes()) != json.loads(sys.argv[1]):
    sys.exit(1)
"""


@dataclass
class Reply:
    """Text and pictures for the model."""

    note: str
    pictures: list[tuple[str, bytes]] = field(default_factory=list)
    document: bool = False  # Contains a document that should stay visible.


class StepError(Exception):
    """A step that was not carried out. The message tells the model why, pictures help to correct it."""

    def __init__(self, message: str, pictures: list[tuple[str, bytes]] | None = None):
        super().__init__(message)
        self.pictures = pictures or []


class NotFound(StepError):
    """The text of a step is not on this page."""


class Unsure(Exception):
    """The connection failed, so an action may or may not have reached the application."""


def desktop_for(instruction: str) -> "Desktop | None":
    x11 = bool(re.search(r"\bDISPLAY=:99(?![\d.])", instruction))
    http = (
        bool(re.search(r"http://gui\.local:8000(?=[/\s`),]|$)", instruction))
        and "/app/.gui_token" in instruction
    )
    if http:
        return Desktop("http", report="/app/output/answer.json" in instruction)
    return Desktop("x11") if x11 else None


def definition(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
                "additionalProperties": False,
            },
        },
    }


def _drawn_rows(picture: np.ndarray) -> set[int]:
    """The pixel rows of a page that hold more than one color, wherever they stand."""
    drawn = (picture != picture[:, :1]).any(axis=(1, 2))
    return {hash(row.tobytes()) for row in picture[drawn]}


class Desktop:
    def __init__(self, kind: str, *, report: bool = False):
        self.kind = kind
        self.tools = ("look", "read_records", "act")
        if kind == "http":  # No Python next to the token file, see local_files.
            self.tools += ("calculate",)
        if report:
            self.tools += ("save_report",)
        # None means no report requested. An empty string means no verified write yet.
        self.report_status: str | None = "" if report else None
        self.screen: np.ndarray | None = None  # The latest screenshot.
        self.page: Page | None = None  # What is on the screen now.
        self.known: list[Page] = []  # Pages seen since the last possible change of data.
        self.stale: list[Page] = []  # Pages seen before it. Their data may have changed.
        self.numbers: dict[int, tuple[Page, Target]] = {}
        self.others: set[int] = set()  # Those of texts and signs that were numbered only once.
        self.last_number = 0
        self.pointers: list[tuple[int, int]] = []
        self.plus: np.ndarray | None = None  # The "new tab" sign, which tells the number of tabs.
        self.tabs = 1
        self.base_tabs = 1
        self.active_tab = 1
        self.plus_x = 292
        self.sent: list[tuple[np.ndarray, Target]] = []  # Buttons that led to another page.
        self.ways: dict[str, tuple[Target, np.ndarray]] = {}  # Record ID -> the link to a list that has it.
        self.missing: set[str] = set()  # Texts that this call did not find on the pages before.
        self.restored: Page | None = None  # The page that browser Back showed.
        self.dialog: screens.Box | None = None  # A message box of the browser.
        self.panels: dict[tuple, tuple[int, int, int, int]] = {}  # Moving part of Tk documents.
        self.origin: Page | None = None  # Where the last click was made.
        self.choices: dict[int, np.ndarray] = {}  # What each option number showed when it was chosen.
        self.options: list[np.ndarray] = []  # The options that the model has seen in a picture.
        self.known_options = 0  # How many of them it had seen before this call.
        self.unseen: list[tuple[str, bytes]] = []  # The list of an option chosen in this call before it was seen.
        self.opened = ""  # The link or row that led to the current page.
        self.entered: list[str] = []  # Fields filled in since then.
        self.log: list[str] = []  # Buttons pressed so far, each with the fields filled in before.
        self.files: list[bytes] = []  # Files opened for the model, by the picture of their first part.
        self.in_call: set[bytes] = set()  # Those of them that this call has opened.
        self.repeated: list[tuple[Target, np.ndarray]] = []  # Links to a file already opened, with their text.
        self.file_ends: list[np.ndarray] = []  # The last letters of links to files, such as ".png".
        self.without_files = 0  # Records read in a row that link to no file.
        self.pressed = False  # The last step pressed a button.
        self.moved = False  # The last step was a click or a key, which can put the cursor into an input.
        self.chosen = False  # In a program: a row or a reason was chosen, and no button was pressed since then.
        self.read_rows: set[bytes] = set()  # Rows of lists in windows that new_list has given out.
        # Address bar -> height, number of links and pixel rows of the page as another model read it.
        self.transcribed_pages: dict[bytes, tuple[int, int, set[int]]] = {}
        self.error: tuple[str, int] = ("", 0)
        self.filled: tuple[Page | None, Target | None] = None, None  # The last input field and its page.
        self.environment: BaseEnvironment | None = None
        self.deadline = 0.0

    # What the model sees

    def definitions(self) -> list[dict]:
        browser = self.kind == "http"
        step = {
            "action": {
                "type": "string",
                "enum": [
                    action for action in ACTIONS
                    if action != "look" and (browser or action not in ("back", "tab"))
                ],
            },
            "mark": {"type": "integer", "description": "Pink number of the control in the latest pictures."},
            "column": {
                "type": "integer",
                "description": (
                    "click, double_click: for a cell without a number of its own. mark = a number in its row, "
                    "column = a number in its column, such as the heading (look with all shows it)."
                ),
            },
            "label": {
                "type": "string",
                "description": "Exact visible text to click, or the text beside the field to fill.",
            },
            "value": {
                "type": "string",
                "description": "fill: the new content. Without mark it goes to the input that the step before has opened.",
            },
            "option": {"type": "integer", "description": "choose: number of the option in its list."},
            "key": {"type": "string", "enum": list(KEYS)},
            "direction": {"type": "string", "enum": ["up", "down"]},
            "amount": {"type": "integer", "description": "scroll: wheel notches, 1-20. key: how many times."},
            "to": {"type": "string", "description": f"drag: pink number{' or text' if browser else ''} of the place to drop it."},
            "tab": {"type": "integer", "description": "tab: 1-based browser tab number (1-8, left to right). Omit for next tab."},
        }
        if not browser:
            del step["label"]
            del step["tab"]
        steps = {
            "type": "array",
            "items": {"type": "object", "properties": step, "required": ["action"]},
            "description": f"1-{MAX_STEPS} steps.",
        }
        records = {
            "type": "array",
            "items": {"type": "string"} if browser else {"type": "integer"},
            "description": (
                "Exact visible text of the link of each record, such as its ID, or its pink number."
                if browser else "Pink numbers of the rows."
            ),
        }
        links = {
            "type": "array",
            "items": {"type": "string"},
            "description": "Optional. Exact texts of links inside each record that are opened as well.",
        }
        tools = [
            definition("look", LOOK, {"all": {"type": "boolean", "description": EVERY}}, []),
            definition(
                "read_records",
                READ_HTTP if browser else READ_X11,
                {"records": records, **({"links": links} if browser else {})},
                ["records"],
            ),
            definition("act", ACT_HTTP if browser else ACT_X11, {"steps": steps}, ["steps"]),
        ]
        if "calculate" in self.tools:
            code = {"code": {"type": "string", "description": "Python code. Print every result with its name."}}
            tools.append(definition("calculate", CALCULATE, code, ["code"]))
        if "save_report" in self.tools:
            report = {"report": {"type": "object", "description": "The complete JSON report."}}
            tools.append(
                definition("save_report", "Write /app/output/answer.json and read it back.", report, ["report"])
            )
        return tools

    @property
    def local_files(self) -> bool:
        """False if the token file next to the task must stay out of reach of shell and Python."""
        return self.kind == "x11"

    def accepts(self, name: str) -> bool:
        return name in self.tools or name in ACTIONS

    def page_already_transcribed(self) -> bool:
        """Whether another model has read this browser page, apart from a message or a changed line or two."""
        if self.kind != "http" or self.page is None or self.page.address is None:
            return False
        prev = self.transcribed_pages.get(self.page.address.tobytes())
        if prev is None:
            return False
        prev_h, prev_links, prev_rows = prev
        if abs(len(self.page.picture) - prev_h) > 120 or abs(len(self.page.links) - prev_links) > 1:
            return False
        # Another filter or record can have the same address and size. Rows that only moved are not new.
        rows = _drawn_rows(self.page.picture)
        return len(rows - prev_rows) <= NEW_ROWS * len(rows)

    def mark_page_transcribed(self) -> None:
        """Remember the current browser page after a successful transcription."""
        if self.kind != "http" or self.page is None or self.page.address is None:
            return
        self.transcribed_pages[self.page.address.tobytes()] = (
            len(self.page.picture), len(self.page.links), _drawn_rows(self.page.picture)
        )

    def is_mutating_call(self, call) -> bool:
        """Whether a desktop call submits a planned report or mutates application state."""
        name = call.function_name
        if name == "save_report":
            return True
        if name != "act":
            return False
        raw = call.arguments.get("steps")
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                return False
        if isinstance(raw, dict):
            steps = [raw]
        elif isinstance(raw, list):
            steps = [s for s in raw if isinstance(s, dict)]
        else:
            return False
        if not steps:
            return False
        normalized = []
        for s in steps:
            item = dict(s)
            if "action" not in item:
                item["action"] = next((IMPLIED[k] for k in IMPLIED if k in item), None)
            if item.get("action") == "key" and isinstance(item.get("key"), str):
                item["key"] = KEY_ALIASES.get(item["key"].strip().lower(), item["key"])
            for num_key in ("mark", "option"):
                val = item.get(num_key)
                if isinstance(val, str) and val.strip().isascii() and val.strip().isdigit():
                    item[num_key] = int(val.strip())
            normalized.append(item)
        if self.kind == "x11":
            return self._decides_a_row(normalized)
        if any(s.get("action") == "drag" for s in normalized):
            return True
        prior_edits = len(self.entered)
        edits = prior_edits
        has_date = False
        has_choose = False
        has_check = False
        edited_fields: list[Target | None] = []
        changed: list[Target | None] = []  # Every control that gets a value, None if its place is not known.
        edited_keys: set[object] = set()
        submits = False
        submit_targets: list[Target] = []
        submit_labels: list[str] = []
        for step in normalized:
            action = step.get("action")
            mark = step.get("mark")
            target = None
            if isinstance(mark, int):
                page_t = self.page.targets.get(mark) if self.page else None
                target = page_t or (self.numbers[mark][1] if mark in self.numbers else None)
            if action == "fill":
                edits += 1
                changed.append(target)
                edited_keys.add(("mark", mark) if isinstance(mark, int) else ("label", step.get("label")))
                if target is not None and target.kind == "date":
                    has_date = True
                else:
                    edited_fields.append(target if (target is not None and target.kind == "field") else None)
            elif action == "choose" and "option" in step:
                edits += 1
                changed.append(target)
                has_choose = True
            elif action == "click":
                if target is not None and target.kind == "check":
                    edits += 1
                    changed.append(target)
                    has_check = True
                elif target is not None and target.kind == "button":
                    submits = True
                    submit_targets.append(target)
                elif isinstance(step.get("label"), str) and edits > 0:
                    submits = True
                    submit_labels.append(step["label"])
            elif action == "key" and step.get("key") in ("Enter", "Ctrl+S"):
                submits = True
        if not submits or edits == 0:
            return False
        # A search bar can have several fields, lists and dates: its button says so, or stands in their line.
        if not prior_edits:
            if submit_labels and not submit_targets and all(SEARCHES.search(label) for label in submit_labels):
                return False
            if submit_targets and not submit_labels and all(changed) and not any(map(self._in_a_table, changed)):
                line = changed[0].center[1]
                if all(abs(t.center[1] - line) <= 12 for t in (*changed, *submit_targets)):
                    return False
        if has_date or has_choose or has_check:
            return True
        # Allow single-field or repeated search/filter queries (fill, click, fill, click on the same search box).
        if not prior_edits and len(edited_keys) == 1:
            if submit_labels and all(
                re.search(r"\b(lọc|tìm|áp dụng|filter|search|apply|find|tra cứu|reset|xóa lọc)\b", lbl, re.I)
                for lbl in submit_labels
            ):
                return False
            known_fields = [f for f in edited_fields if f is not None]
            if (
                known_fields
                and submit_targets
                and all(abs(known_fields[0].center[1] - btn.center[1]) <= 12 for btn in submit_targets)
            ):
                return False
        return True

    def _in_a_table(self, control: Target) -> bool:
        """Whether the same control stands in other rows, too."""
        return any(
            t.kind == control.kind and abs(t.x - control.x) <= 3 and abs(t.w - control.w) <= 3
            and abs(t.y - control.y) > 12
            for t in (self.page.targets.values() if self.page else ())
        )

    def _decides_a_row(self, steps: list[dict]) -> bool:
        """Whether a program gets a decision about a record: a row or a reason is chosen, then a button pressed.

        Such programs often lock a record at once. The row can be one that an earlier call has chosen, only
        to read it: a button then still acts on this row. Without a row, a button changes the tab or the
        page, and a form that is only filled in can be saved again, so those are reviewed at the end.
        """
        ready = self.chosen
        for step in steps:
            target = self.page.targets.get(step.get("mark")) if self.page else None
            if target is None and step.get("mark") in self.numbers:
                target = self.numbers[step["mark"]][1]
            kind = target.kind if target else ""
            if step.get("action") == "choose":
                ready = ready or "option" in step
            elif step.get("action") == "click":
                if ready and kind == "button":
                    return True
                ready = ready or kind == "row"
        return False

    def tidy(self, name: str, args: dict) -> tuple[str, dict]:
        """The usual form of a call with a single step.

        Models copy the form of their earlier calls. A step without the list around it, or used as if it
        were a tool, would lead to one step per call.
        """
        if name in ACTIONS and name not in self.tools:
            name, args = "act", {"action": name, **args}
        if name == "act" and not args.get("steps"):
            step = {k: v for k, v in args.items() if k in (*FIELDS, "text")}
            if step:
                args = {"steps": [step], **{k: v for k, v in args.items() if k == "plan"}}
        return name, args

    async def run(
        self, name: str, args: dict, environment: BaseEnvironment, timeout_sec: int
    ) -> str | Reply:
        name, args = self.tidy(name, args)
        if name not in self.tools:
            return "Unsupported desktop action. Nothing was done."
        self.environment = environment
        self.deadline = monotonic() + timeout_sec
        if name == "save_report":
            return await self._save_report(args, timeout_sec)
        if name == "calculate":
            return await calculate(args.get("code"), environment, timeout_sec)
        try:
            if name == "look":
                every = str(args.get("all")).lower() == "true"
                reply = await self._every_mark() if every else None
                if reply is None:
                    reply = await self._look()
                    more = await self._every_mark() if every else None
                    if more:
                        reply = Reply(more.note, reply.pictures + more.pictures, reply.document)
            elif name == "read_records":
                steps, links = self._record_steps(args.get("records")), self._link_texts(args.get("links"))
                reply = await self._act(steps, reading=True, links=links)
            else:
                reply = await self._act(args.get("steps"))
        except (Unsure, StepError) as exc:
            note, pictures = self._failed(str(exc)), getattr(exc, "pictures", None)
            return Reply(f"{note}\n{self._controls(self.page)}", pictures) if pictures else note
        self.error = ("", 0)
        return reply

    def _failed(self, message: str) -> str:
        """Repeated errors get a hint, never an end of the trial."""
        last, count = self.error
        self.error = (message, count + 1 if message == last else 1)
        if self.error[1] >= 2:
            message += " The same error again: call look, read the new numbers, then use another way."
        return message

    async def _save_report(self, args: dict, timeout_sec: int) -> str:
        report = args.get("report")
        if not isinstance(report, dict):
            return "Expected one report object."
        try:
            payload = json.dumps(report, ensure_ascii=False, allow_nan=False)
            if len(payload.encode()) > 65536:
                return "Report exceeds 64 KiB."
            command = shlex.join(["python3", "-I", "-c", _SAVE_REPORT, payload])
            result = await self.environment.exec(command, timeout_sec=timeout_sec)
        except (ValueError, TimeoutError, RuntimeError):
            return "Report could not be confirmed."
        if result.return_code:
            return "Report write failed."
        self.report_status = payload
        return "Report saved and read back."

    # Screen programs

    def _left(self) -> int:
        return max(1, min(PROGRAM_TIMEOUT, int(self.deadline - monotonic())))

    async def _send(self, ops: list[list]) -> list[np.ndarray]:
        result = await run_program(self.kind, ops, self.environment, self._left())
        images = [screens.decode(data) for data in result.images]
        if images:
            self.screen = images[-1]
        if not result.ok:
            self.screen = None
            raise Unsure(
                "The screen did not answer, so the last action may or may not have been applied. "
                "Call look and check the state before you repeat anything."
            )
        return images

    def _click_op(self, x: int, y: int, times: int = 1, right: bool = False) -> list:
        self.pointers = [*self.pointers[-1:], (x, y)]
        if self.kind == "http":
            button = {"button": "right"} if right else {}
            return ["act", {"type": "double_click" if times == 2 else "click", "x": x, "y": y, **button}]
        repeat = ["--repeat", str(times), "--delay", "60"] if times > 1 else []
        return ["act", ["mousemove", str(x), str(y), "click", *repeat, "3" if right else "1"]]

    def _drag_ops(self, start: tuple[int, int], end: tuple[int, int]) -> list[list]:
        """Move something with the mouse button held down."""
        self.pointers = [start, end]
        (x, y), (a, b) = start, end
        if self.kind == "http":
            return [["act", {"type": "drag", "x": x, "y": y, "to_x": a, "to_y": b}]]
        way = [(x + (a - x) * part // 8, y + (b - y) * part // 8) for part in range(1, 9)]
        moves = [word for place in way for word in ("mousemove", *map(str, place), "sleep", "0.03")]
        return [["act", ["mousemove", str(x), str(y), "mousedown", "1", "sleep", "0.1", *moves, "mouseup", "1"]]]

    def _key_op(self, name: str) -> list:
        x11, http = KEYS[name]
        if self.kind == "http":
            return ["act", {"type": "key", "keys": http}]
        return ["act", ["key", "--clearmodifiers", x11]]

    def _type_ops(self, text: str) -> list[list]:
        if self.kind == "http":
            return [["act", {"type": "type", "text": text}]]
        return [
            ["act", ["key", "--clearmodifiers", "--delay", "40", f"shift+{CAPITALS[part]}"]] if part in CAPITALS
            else ["act", ["type", "--clearmodifiers", "--delay", "20", "--", part]]
            for part in filter(None, re.split(f"([{''.join(CAPITALS)}])", text))
        ]

    def _wheel_ops(self, notches: int, x: int, y: int) -> list[list]:
        """Positive turns down."""
        self.pointers = [*self.pointers[-1:], (x, y)]
        ops, left = [], abs(notches)
        sign = 1 if notches > 0 else -1
        while left:
            part = min(MAX_NOTCHES, left)
            if self.kind == "http":
                ops.append(["act", {"type": "scroll", "x": x, "y": y, "dy": sign * part}])
            else:
                button = "5" if sign > 0 else "4"
                ops.append(["act", ["mousemove", str(x), str(y), "click", "--repeat", str(part), "--delay", "40", button]])
            left -= part
        return ops

    # Browser pages

    def _top(self) -> int:
        return PAGE_TOP + (PDF_BAR if screens.is_document(self.screen) == "pdf" else 0)

    def _count_tabs(self) -> int:
        info = screens.browser_tabs(self.screen)
        if info is not None:
            count, active, plus_x = info
            self.active_tab, self.plus_x = active, plus_x
            if self.plus is None:
                self.base_tabs = count
                left = max(0, plus_x - 12)
                self.plus = self.screen[6:34, left : left + 25].copy()
            return count
        strip = self.screen[6:34]
        if self.plus is None:
            self.plus = strip[:, 280:305].copy()
            return 1
        wide = np.lib.stride_tricks.sliding_window_view(strip.astype(np.int16), 25, axis=1)
        distance = np.abs(wide - self.plus.transpose(0, 2, 1)[:, None, :, :]).mean(axis=(0, 2, 3))
        best = int(distance[200:].argmin()) + 200
        return self.tabs if distance[best] > 6 else 1 + max(0, round((best - 280) / 238))

    def _tab_picture(self) -> list[tuple[str, bytes]]:
        """Cropped browser tab strip when multiple tabs are open."""
        if self.kind != "http" or self.screen is None or self.tabs <= 1:
            return []
        end = min(self.screen.shape[1], max(340, self.plus_x + 24))
        strip = self.screen[0:42, 34:end]
        label = (
            f"Browser tabs ({self.tabs} open, tab {self.active_tab} active; "
            f"numbered 1-{self.tabs} left to right)"
        )
        return [(label, screens.encode(strip))]

    async def _read_page(self) -> Page:
        """Scroll through the current page and join its screens."""
        top = self._top()
        height = PAGE_BOTTOM - top
        page = None
        for _ in range(3):
            # One notch more also moves the mouse pointer away from the text.
            bar = screens.browser_scrollbar(self.screen)
            up = 1 + (round(bar.offset(height) / NOTCH) + 1 if bar and bar.before else 0)
            across = bar.center - 28 if bar else REST[0]
            await self._send([*self._wheel_ops(-up, across, 600), ["shot", 0.05, 0.8]])
            bar = screens.browser_scrollbar(self.screen)
            shots = [self.screen]
            hidden = bar.content(height) - height if bar and bar.after else 0
            if hidden > 0:
                count = min(MAX_PAGE_SCREENS - 1, -(-hidden // (STEP_NOTCHES * NOTCH)))
                step = [*self._wheel_ops(STEP_NOTCHES, across, 600), ["shot", 0.05, 0.6]]
                shots += await self._send(step * count)
            right = bar.center - 8 if bar and bar.center > 1200 else self.screen.shape[1]
            page = screens.join_down(
                shots, STEP_NOTCHES * NOTCH, top=top, bottom=PAGE_BOTTOM, right=right, pointer=(across, 600)
            )
            last = screens.browser_scrollbar(self.screen)
            grown = last and bar and last.content(height) > bar.content(height) * 1.04 + 40
            joined = page.complete
            page.complete = joined and len(page.picture) >= height + hidden - 60
            if joined and not grown:
                break
            # Lists that load more rows while scrolling also move their columns. Read them again.
        return page

    def _number(self, page: Page, offset: int = 0, rows: int | None = None) -> None:
        """Number the controls of a page. A control keeps its number while it stays in place."""
        rows = rows or len(page.picture)
        view = page.picture[offset : offset + rows].copy()
        for x, y in [*page.pointers, *((x - page.left, y - page.top + offset) for x, y in self.pointers[-1:])]:
            targets.uncover(view, x, y - offset)
        found = [Target(t.kind, t.x, t.y + offset, t.w, t.h) for t in targets.find(view, self.kind)]
        page.links = [t for t in page.links if not offset <= t.center[1] < offset + rows]
        page.links += [t for t in found if t.kind == "link"]
        for target in [t for t in found if t.kind != "link"][: targets.MAX_TARGETS]:
            old = next(
                (
                    n for n, t in page.targets.items()
                    if abs(t.center[1] - target.center[1]) <= 6
                    and (abs(t.center[0] - target.center[0]) <= 6 or abs(t.x - target.x) <= 3 and t.kind == target.kind)
                ),
                None,
            )
            if old is None:
                self.last_number += 1
                old = self.last_number
            elif page.targets[old].kind in INPUTS and target.kind != "date":
                # A long value makes an input look like a button.
                target = Target(page.targets[old].kind, target.x, target.y, target.w, target.h)
            page.targets[old] = target
            self.numbers[old] = page, target

    def _refresh(self, offset: int) -> bool:
        """Take over a small change of the current page. False if the page has to be read again.

        A new row, such as the mail just sent, pushes the controls below it down. They keep their numbers.
        """
        page, height = self.page, PAGE_BOTTOM - self.page.top
        part = slice(offset, offset + height)
        before = page.picture[part].copy()
        visible = {n: t for n, t in page.targets.items() if offset <= t.y and t.y + t.h <= offset + height}
        inputs = [(t.x, t.y - offset, t.w, t.h) for t in visible.values() if t.kind in INPUTS]
        after = page.view(self.screen, height)[: len(before)]
        if offset:  # What does not scroll stands higher in the picture than on the screen.
            first, last = page.columns or (0, before.shape[1])
            before[: page.fixed] = after[: page.fixed]
            before[:, :first], before[:, last:] = after[:, :first], after[:, last:]
        pointers = [
            (x - page.left, y - page.top) for x, y in self._pointer_places()
        ] + [(x, y - offset) for x, y in page.pointers]
        step, text = screens.moved_text(before, after, inputs, pointers)
        if step and len(page.picture) > height or page.fits and self._scrolls():
            return False
        page.paste(self.screen, height, offset)
        after = page.picture[part]
        self._keep_others(page, before, after, offset)

        def stays(t: Target, step: int = 0) -> bool:
            """Whether this control was here and is now so many rows further down."""
            top, across = t.y - offset, slice(t.x, t.x + t.w)
            old_raw = before[top : top + t.h, across]
            new_raw = after[max(0, top + step) : top + step + t.h, across]
            if t.kind in INPUTS:
                if old_raw.shape != new_raw.shape or min(old_raw.shape[:2]) < 8:
                    return False
                same = ~screens.differs(old_raw, new_raw)
                for x, y in self.pointers:
                    px, py = x - page.left - t.x, y - page.top - top
                    for row in {py, py - step}:
                        same[max(0, row - 12) : max(0, row + 26), max(0, px - 9) : max(0, px + 20)] = True
                edge = np.concatenate(
                    [same[:2].ravel(), same[-2:].ravel(), same[2:-2, :2].ravel(), same[2:-2, -2:].ravel()]
                )
                return bool(edge.mean() >= 0.9)
            old, new = old_raw.copy(), new_raw.copy()
            for x, y in self.pointers:  # The arrow hides a part of a button that was just clicked.
                x, y = x - page.left - t.x, y - page.top - top
                for row in {y, y - step}:
                    hidden = slice(max(0, row - 12), max(0, row + 26)), slice(max(0, x - 9), max(0, x + 20))
                    for crop in filter(np.size, (old, new)):
                        crop[hidden] = np.median(crop, axis=(0, 1))
            return screens.similar(old, new) >= 0.5 or t.kind == "button" and screens.same_text(old, new)

        pushed = {}
        for number, t in visible.items():
            top = t.y - offset
            beside = slice(max(0, t.x - 320) // screens.TILE, (t.x + t.w + 320) // screens.TILE + 1)
            if step and (
                np.count_nonzero(text[max(0, top - 30) : top + t.h + 4, beside]) >= 3 or stays(t, step) and not stays(t)
            ):
                pushed[number] = Target(t.kind, t.x, t.y + step, t.w, t.h)
            elif (step or t.kind == "button") and not stays(t):
                del page.targets[number]
                self.numbers.pop(number, None)
        for number, t in list(page.targets.items()):
            if number not in pushed and any(abs(t.x - p.x) <= 6 and abs(t.y - p.y) <= 6 for p in pushed.values()):
                del page.targets[number]  # Another record has moved to this place.
                self.numbers.pop(number, None)
        for number, t in pushed.items():
            page.targets[number] = t
            self.numbers[number] = page, t
        self._number(page, offset, height)
        return True

    def _keep_others(self, page: Page, before: np.ndarray, after: np.ndarray, offset: int = 0) -> None:
        """Texts and signs keep their numbers only while nothing changes at their places."""
        for number in list(self.others):
            place, t = self.numbers.get(number, (None, None))
            if place is not page or not offset <= t.y < offset + len(before):
                continue
            part = slice(t.y - offset, t.y - offset + t.h), slice(t.x, t.x + t.w)
            if before.shape != after.shape or not np.array_equal(before[part], after[part]):
                self.others.discard(number)
                del self.numbers[number]

    def _scrolls(self) -> bool:
        bar = screens.browser_scrollbar(self.screen)
        return bool(bar and (bar.before or bar.after))

    def _pictures(self, page: Page, title: str) -> list[tuple[str, bytes]]:
        """The whole page with its numbers, in parts of a readable size."""
        drawn = targets.draw(page.picture, page.targets)
        parts, start = [], 0
        while start < len(drawn):
            end = start + PART_ROWS
            if len(drawn) - end < PART_ROWS // 5:
                end = len(drawn)
            if end < len(drawn):
                # Cut between two lines of text.
                spread = np.ptp(page.picture[start + PART_ROWS // 2 : end].astype(np.int16), axis=1).max(axis=1)
                blank = np.flatnonzero(spread < 24)
                if len(blank):
                    end = start + PART_ROWS // 2 + int(blank[-1])
            parts.append(drawn[start:end])
            start = end
        return [
            (title if len(parts) == 1 else f"{title}, part {i}/{len(parts)} from top to bottom", screens.encode(p))
            for i, p in enumerate(parts, 1)
        ]

    async def _new_page(self, show: bool = False) -> list[tuple[str, bytes]]:
        """Read the page on the screen. No pictures if the model has already seen it as it is now."""
        for page in self.known:
            offset = page.offset_of(self.screen, PAGE_BOTTOM - page.top)
            if offset is not None and self._unchanged(page, offset):
                self.page = page
                return []
        before = self.page
        self.page = await self._read_page()
        self.page.address = self.screen[ADDRESS].copy()
        self.page.fits = not self._scrolls()
        seen = [*reversed(self.stale + self.known)]
        same = next((old for old in seen if self._same_page(old, self.page)), None)
        if same:
            self.page = same
        else:
            # The same record with other input, such as a form that was left without sending it.
            form = next((old.targets for old in seen if self._same_page(old, self.page, inputs=False)
                         and np.array_equal(old.address, self.page.address)), None)
            if form is not None:
                form = {n: t for n, t in form.items() if t.kind != "link"}
            else:
                form = self._same_form(before, self.page) if before else {}
            self.page.targets.update(form)
            self._number(self.page)
            for number, target in form.items():
                if self.page.targets[number] is target:  # It is no longer there.
                    del self.page.targets[number]
            self.page.parent = before
            if before and before.parent:
                before.parent.parent = None  # Two steps back are enough.
        self.known = [*(page for page in self.known[-15:] if page is not self.page), self.page]
        return self._pictures(self.page, "Current page") if show or not same else []

    @staticmethod
    def _same_form(old: Page, new: Page) -> dict:
        """The controls above the first change, such as the search form of a list. They keep their numbers.

        Rows of a list and the title of a record do change, so no number goes over to another record.
        """
        rows, width = min(len(old.picture), len(new.picture)), min(old.picture.shape[1], new.picture.shape[1])
        mask = screens.changes(old.picture[:rows, :width], new.picture[:rows, :width])
        _without_inputs(mask, old.targets.values())
        mask = screens.without_specks(screens.without_pointer(mask, [*old.pointers, *new.pointers]))
        changed = np.flatnonzero(mask.any(axis=1))
        end = int(changed[0]) if len(changed) else rows
        return {n: t for n, t in old.targets.items() if t.kind != "link" and t.y + t.h + 4 <= end}

    def _forget(self) -> None:
        """Data may change now, so every page has to be read again."""
        self.stale = [*self.stale, *self.known][-16:]
        self.known.clear()

    @staticmethod
    def _same_page(old: Page, new: Page, inputs: bool = True) -> bool:
        """Whether two pictures show the same page. inputs: the content of input fields counts, too."""
        if old.picture.shape != new.picture.shape or old.complete != new.complete:
            return False
        mask = screens.changes(old.picture, new.picture)
        mask = screens.without_pointer(mask, [*old.pointers, *new.pointers])
        for t in (*old.links, *new.links):
            # The line under a link can end before its last letter, as below a bracket.
            area = slice(max(0, t.y - 3), t.y + t.h + 3), slice(max(0, t.x - screens.LETTERS), t.x + t.w + screens.LETTERS)
            if mask[area].any():
                mask[area][:, screens.recolored(old.picture[area], new.picture[area])] = False
        if not inputs:
            _without_inputs(mask, (*old.targets.values(), *new.targets.values()))
        return not screens.without_specks(mask).any()

    def _unchanged(self, page: Page, offset: int) -> bool:
        view = page.view(self.screen, PAGE_BOTTOM - page.top)
        first, last = page.columns or (0, page.picture.shape[1])
        old, new = page.picture[offset : offset + len(view), first:last], view[:, first:last]
        if len(old) != len(new):
            return False
        for t in page.targets.values():
            if t.kind == "check" and 0 <= t.y - offset and t.y - offset + t.h <= len(view):
                state = targets.ticked(view, Target(t.kind, t.x, t.y - offset, t.w, t.h))
                if state is not None and state != targets.ticked(page.picture, t):
                    return False
        # Compare shapes, because a visited link only changes its color.
        places = [(x - first, y - page.top) for x, y in self._pointer_places()]
        places += [(x - first, y - offset) for x, y in page.pointers]
        mask = screens.without_pointer(screens.ink(old) != screens.ink(new), places)
        mask[: page.fixed if offset else 0] = False
        for t in page.clicked:
            top, left = max(0, t.y - offset - 8), max(0, t.x - first - 14)
            mask[top : max(0, t.y - offset + t.h + 8), left : max(0, t.x - first + t.w + 14)] = False
        return int(mask.sum()) < 60

    def _pointer_places(self) -> list[tuple[int, int]]:
        return [(640, 360), *self.pointers]  # The arrow starts in the middle of the screen.

    async def _read_document(self) -> list[tuple[str, bytes]]:
        """A PDF or an image that Chromium shows instead of the application."""
        kind = screens.is_document(self.screen)
        for _ in range(8):  # The viewer draws its frame before the document.
            area = self.screen[self._top() + 20 : PAGE_BOTTOM - 20, 320:1240]
            if screens.busy(area):
                break
            await self._send([["sleep", 0.4], ["shot", 0.1, 0.8]])
        if kind == "image":
            # Chromium shrinks a large image to the window. One click shows its real size.
            await self._send([self._click_op(632, 380), ["shot", 0.2, 1.0]])
        page = await self._read_page()
        picture = screens.trim_document(page.picture)
        note = "" if page.complete else " (only the first part; scroll does not reach further)"
        sheet = Page(picture)
        return self._pictures(sheet, "Document that this step opened" + note)

    async def _leave_document(self, opened_tab: bool) -> None:
        if opened_tab:
            leave = {"type": "key", "keys": ["ctrl", "w"]}
        else:
            leave = {"type": "key", "keys": ["alt", "Left"]}
        await self._send([["act", leave], ["shot", 0.3, 2.0]])
        self.tabs = self._count_tabs()

    async def _see_message(self) -> None:
        """Notice a message box of the browser.

        Chromium fills in a form again when it comes back to it, and then asks "Leave site?" before it leaves.
        If the model has entered nothing since its last change, there is nothing to lose.
        """
        self.dialog = screens.dialog(self.screen)
        if self.dialog and not self.entered and screens.asks_to_leave(self.screen, self.dialog):
            await self._send([self._yes_op(), ["shot", 0.3, 2.5]])
            self.dialog = screens.dialog(self.screen)

    def _yes_op(self) -> list:
        """Press the blue button of the message. Enter would press Cancel when a message comes again."""
        place = screens.blue_button(self.screen, self.dialog)
        return self._click_op(*place) if place else self._key_op("Enter")

    def _message(self) -> tuple[str, list[tuple[str, bytes]], bool]:
        x, y, w, h = self.dialog
        text = QUESTION if screens.asks_for_text(self.screen, self.dialog) else DIALOG
        return text, [("The browser's message", screens.encode(self.screen[y : y + h, x : x + w]))], False

    def _as_answer(self, step: dict) -> dict:
        """A click on OK or Cancel in a message of the browser is the same as its key."""
        key = ANSWERS.get(str(step.get("label")).strip().lower()) if self.dialog and step["action"] == "click" else None
        return {"action": "key", "key": key} if key else step

    async def _fill_here(self, value: str, last: bool) -> tuple[str, list[tuple[str, bytes]], bool]:
        """Enter a text where the cursor is, such as in a cell that a double click has just opened."""
        if not self.moved:
            place = "its pink number (mark)" if self.kind == "x11" else "its pink number (mark) or the text beside it (label)"
            raise StepError(f"Which field? Name {place}.")
        before, everything = self.screen, ["act", ["key", "--clearmodifiers", "ctrl+slash"]]
        await self._send([
            everything if self.kind == "x11" else self._key_op("Ctrl+A"),
            *(self._type_ops(value) if value else [self._key_op("Delete")]), ["shot", 0.2, 0.8],
        ])
        nowhere = self.kind == "http" and self._still_selected(before, None)
        if nowhere:  # Without an input, Ctrl+A has selected the whole page.
            await self._send([self._click_op(*REST), ["shot", 0.2, 0.8]])
        text, pictures, document = await (self._tk_result(before, last) if self.kind == "x11" else self._browser_result())
        if nowhere or text == UNCHANGED:
            raise StepError("Nothing was entered: no input has the cursor. Click the field first, or name its number.")
        return "filled. Check the value in the picture.", pictures, document

    async def _fill_message(self, value: str, last: bool) -> tuple[str, list[tuple[str, bytes]], bool]:
        """Enter a text in the input line of the browser's message, which has the cursor."""
        await self._send([
            self._key_op("Ctrl+A"), *(self._type_ops(value) if value else [self._key_op("Delete")]), ["shot", 0.2, 0.8],
        ])
        self.dialog = screens.dialog(self.screen)
        if not self.dialog:
            return await self._browser_result()
        return "entered in the message. key Enter = OK.", self._message()[1] if last else [], False

    async def _handle_document(self, opened: bool) -> tuple[str, list[tuple[str, bytes]], bool]:
        """Read a PDF/image viewer screen and close it back to the application."""
        pictures = await self._read_document()
        await self._leave_document(opened)
        if screens.is_document(self.screen):
            raise StepError("The document could not be closed. Call look.")
        if self._on_page() is None:
            pictures += await self._new_page()
            return "opened a document, now closed. The application page has changed.", pictures, True
        return "opened a document, now closed. The page before it is on the screen again.", pictures, True

    async def _browser_result(self, follow: bool = False) -> tuple[str, list[tuple[str, bytes]], bool]:
        """Compare the screen with the current page. (text, pictures, whether they show a document)

        follow: a link was clicked to read what it leads to, so a small change is another page, too.
        """
        answered = self.dialog is not None
        await self._see_message()
        if self.dialog:
            return self._message()
        tabs = self._count_tabs()
        opened = tabs > self.tabs
        self.tabs = tabs
        # A newly opened tab or navigating page may briefly be blank before the PDF viewer or page paints.
        def unready(screen: np.ndarray) -> bool:
            if screens.is_document(screen):
                return False
            area = screen[PAGE_TOP:PAGE_BOTTOM]
            if opened and not screens.busy(area):
                return True
            return (opened or self._on_page(screen) is None) and screens.ink(area).mean() < 0.0005

        for _ in range(6):
            if not unready(self.screen):
                break
            await self._send([["sleep", 0.35], ["shot", 0.1, 1.0]])
            tabs = self._count_tabs()
            opened = opened or tabs > self.tabs
            self.tabs = tabs
        if screens.is_document(self.screen):
            return await self._handle_document(opened)
        offset = self._on_page()
        if offset is None and answered and self.page and self.page.fits and not self._scrolls() and np.array_equal(
            self.screen[ADDRESS], self.page.address
        ):
            offset = 0  # The page behind the message. It shows little, and a part of that has changed.
        if offset is not None:
            changed = self._changed_rows(offset)
            if not changed:
                return UNCHANGED, [], False
            if changed < 0.4 * (PAGE_BOTTOM - PAGE_TOP) and not follow and self._refresh(offset):
                return CHANGED, [], False
        before = self.page
        pictures = await self._new_page()
        if screens.is_document(self.screen):
            # The document viewer appeared while _new_page was scrolling; never cache it as a normal page.
            self.known = [p for p in self.known if p is not self.page]
            self.page = before
            return await self._handle_document(opened)
        if follow and self.page is before:
            return UNCHANGED, [], False
        if not pictures:
            return "back on a page you have already seen. Its numbers are valid again.", [], False
        return "a new page.", pictures, False

    def _changed_rows(self, offset: int) -> int:
        """How many rows of the screen differ from the picture of the current page."""
        page = self.page
        view = page.view(self.screen, PAGE_BOTTOM - page.top)
        first, last = page.columns if page.columns and offset else (0, page.picture.shape[1])
        old = page.picture[offset : offset + len(view), first:last]
        mask = screens.differs(old, view[: len(old), first:last])
        mask[: page.fixed if offset else 0] = False
        places = [(x - first - page.left, y - page.top) for x, y in self._pointer_places()]
        # The picture holds the pointer where it was when that part was read.
        places += [(x - first, y - offset) for x, y in page.pointers]
        mask = screens.without_specks(screens.without_pointer(mask, places))
        return int(mask.any(axis=1).sum())

    def _on_page(self, screen: np.ndarray | None = None) -> int | None:
        """Offset of the screen on the current page, None if it shows another page."""
        if self.page is None:
            return None
        return self.page.offset_of(self.screen if screen is None else screen, PAGE_BOTTOM - self.page.top)

    async def _show(self, page: Page, target: Target) -> tuple[int, int]:
        """Scroll until this control is visible. Returns its center on the screen."""
        height = PAGE_BOTTOM - page.top
        for _ in range(3):
            offset = page.offset_of(self.screen, height)
            if offset is None:
                raise StepError("The page has changed. Use the numbers of the latest pictures.")
            x, y = target.center
            row = y - offset
            hidden = page.fixed if offset else 0
            if 4 + hidden <= row - target.h // 2 and row + min(target.h, 60) // 2 <= height - 4:
                part = slice(max(0, target.y), target.y + target.h), slice(max(0, target.x), target.x + target.w)
                view = page.view(self.screen, height)
                seen = view[max(0, target.y - offset) : target.y + target.h - offset, part[1]]
                if screens.similar(page.picture[part], seen) >= 0.35:
                    return x + page.left, row + page.top
            # Go up to one notch further than the middle, so that the first and last rows are reached, too.
            turn = (max(0, y - height // 2) - offset) / NOTCH
            notches = int(np.floor(turn) if turn < 0 else np.ceil(turn))
            if not notches:
                break
            await self._send([*self._wheel_ops(notches, *REST), ["shot", 0.05, 0.8]])
        raise StepError("This control is covered or no longer there. Call look and use the new numbers.")

    async def _find(
        self, text: str, label: bool = False, skip: Page | None = None
    ) -> tuple[Page | None, list[Target]]:
        """Locate visible text with the browser's own search. The match is highlighted exactly.

        Returns the places to try, the best one first. With label, the text belongs to a field, so all
        places are returned. Links that the page skip has at the same place, such as a menu, do not count.
        The search bar stays open, so the next program has to begin with Escape.
        """
        await self._search(text)
        page = self.page
        if (
            page and screens.highlights(self.screen)[0] is None
            and len(page.picture) > 2 * (PAGE_BOTTOM - PAGE_TOP) and not (skip and page.walked)
        ):
            # The rest of a long list may load only when it is scrolled to. For links of a record, once is enough.
            page.walked = True
            await self._close_search()
            await self._read_page()
            await self._search(text)
        if len(text.strip()) <= 2 and page is not None:
            short = await self._short_link(page)
            if short:
                return page, [short]
            await self._send([self._key_op("Enter"), ["shot", 0.3, 0.6]])
        # A symbol before several words is a picture. Before a number it may be a digit.
        page, found = await self._matches(page, label, icon=" " in text and not re.search(r"\d", text))
        if skip and page:
            found = [(score, match) for score, match in found if not self._on_both(page, skip, match)]
        if not found:
            await self._close_search()
            tab_hint = (
                f" Browser has {self.tabs} open tabs (tab {self.active_tab} active). "
                f"If this is in another tab, switch with action tab (tab = 1..{min(8, self.tabs)}) "
                f"or key Ctrl+1..Ctrl+{min(8, self.tabs)} / Ctrl+Tab."
                if self.tabs > 1
                else ""
            )
            raise NotFound(
                f'No text "{text}" on this page. Read it again, letter by letter and digit by digit: some may be '
                "wrong or swapped. Or use a pink number: the links have numbers now, too. For a sign without text, "
                f"use look with all = true.{tab_hint}",
                [*self._with_links(), *self._tab_picture()],
            )
        if label:
            return page, [match for _, match in sorted(found, key=lambda f: -(f[0] % 2))]
        best = max(score for score, _ in found)
        choices = [match for score, match in found if score == best]
        if best == 2 and page and self._same_link(page, choices):
            return page, choices[:1]
        if best == 2 and len(choices) > 1:
            exact_plain = [match for score, match in found if score == 1]
            if len(exact_plain) == 1:
                return page, exact_plain
        if best in (0, 2) and len(choices) > 1:
            await self._close_search()
            raise StepError(
                f'The text "{text}" is only a part of {len(choices)} different texts here. '
                "Use the whole text of the link or button, or its pink number.",
                self._with_links(),
            )
        if best >= 2:
            if any(score < 2 and self._check_beside(page, match) for score, match in found):
                await self._close_search()
                raise StepError(f'"{text}" is a button or link here and also an option. Use the pink number of the one you mean.')
            return page, choices[:1]
        # Plain text: a heading and a menu item can have the same words.
        return page, choices + [match for score, match in found if score < best]

    @staticmethod
    def _on_both(page: Page, other: Page, place: Target) -> bool:
        """Whether this place is on a link that another page has at the same place."""
        def controls(p: Page) -> list[Target]:
            return [*p.links, *(t for t in p.targets.values() if t.kind in ("link", "button"))]

        def crop(p: Page, t: Target, w: int, h: int) -> np.ndarray:
            return p.picture[t.y : t.y + h, t.x : t.x + w]

        link = next((t for t in controls(page) if t.contains(*place.center)), None)
        return link is not None and any(
            abs(t.x - link.x) <= 40 and abs(t.y - link.y) <= 3 and abs(t.w - link.w) <= 3 and abs(t.h - link.h) <= 3
            and screens.similar(
                crop(page, link, min(t.w, link.w), min(t.h, link.h)), crop(other, t, min(t.w, link.w), min(t.h, link.h))
            ) >= 0.8
            for t in controls(other)
        )

    @staticmethod
    def _check_beside(page: Page, place: Target) -> Target | None:
        """The checkbox or round option that this text belongs to. It stands before the text, or right after it."""
        if any(link.contains(*place.center) for link in page.links):
            return None
        near = [
            (after, gap, t.x, t) for t in page.targets.values()
            if t.kind == "check" and abs(t.center[1] - place.center[1]) <= 10
            for after, gap in enumerate((place.x - t.x - t.w, t.x - place.x - place.w)) if -2 <= gap <= 14
        ]
        return min(near)[-1] if near else None

    async def _is_link(self, page: Page, button: Target) -> bool:
        """Whether a control that looks like a button is a link. Chromium shows the address of a link in the
        lower left corner while the pointer is on it."""
        height = PAGE_BOTTOM - page.top
        x, y = await self._show(page, button)
        # Only the wheel moves the pointer without a click. Upwards it moves the page by one notch at most.
        up = min(NOTCH, page.offset_of(self.screen, height) or 0)
        await self._send([*self._wheel_ops(-1, x, min(y + up, PAGE_BOTTOM - 4)), ["shot", 0.6, 1.0]])
        offset = page.offset_of(self.screen, height)
        if offset is None:
            return False
        corner = slice(height - 20, height - 4), slice(4, 120)
        now, usual = page.view(self.screen, height)[corner], page.picture[offset : offset + height][corner]
        return now.shape == usual.shape and bool(screens.differs(usual, now).mean() > 0.5)

    @staticmethod
    def _same_link(page: Page, places: list[Target]) -> bool:
        """Whether all places are on links with the same text, such as one customer in several rows."""
        texts = []
        for place in places:
            link = next((t for t in page.links if t.contains(*place.center)), None)
            if link is None:
                return False
            texts.append(page.picture[link.y : link.y + link.h, link.x : link.x + link.w])
        rows, width = min(len(t) for t in texts), min(t.shape[1] for t in texts)
        if any(len(t) > rows + 2 or t.shape[1] > width + 2 for t in texts):
            return False
        first = texts[0][:rows, :width]
        return all(
            screens.similar(first, t[:rows, :width]) >= 0.8
            and (width < 12 or screens.same_words(first, t[:rows, :width]))
            for t in texts[1:]
        )

    def _right_button(self, page: Page, button: Target) -> Target:
        """The button of the form that was filled in, if several buttons have the same text."""
        def crop(t: Target) -> np.ndarray:
            return page.picture[t.y : t.y + button.h, t.x : t.x + button.w]

        same = [
            t for t in page.targets.values()
            if t.kind == "button" and abs(t.w - button.w) <= 2 and abs(t.h - button.h) <= 2
            and screens.similar(crop(button), crop(t)) >= 0.8 and screens.same_words(crop(button), crop(t))
        ]
        if len(same) < 2:
            return button
        filled, field = self.filled
        below = [t for t in same if t.center[1] >= field.y] if filled is page else []
        if not below:
            raise StepError(f"{len(same)} buttons have this text. Use the pink number of the right one.")
        return min(below, key=lambda t: (max(0, t.y - field.y - field.h), abs(t.x - field.x - field.w)))

    async def _search(self, text: str) -> None:
        open_search = {"type": "key", "keys": ["ctrl", "f"]}
        await self._send([["act", open_search], ["act", {"type": "type", "text": text}], ["shot", 0.2, 1.0]])
        if screens.highlights(self.screen)[0] is None:
            await self._send([["shot", 0.6, 1.0]])
        if screens.highlights(self.screen)[0] is None and screens.searches(self.screen):
            # A part of the page with its own scrollbar moves to the match only after Enter.
            await self._send([self._key_op("Enter"), ["shot", 0.2, 0.6]])

    async def _matches(
        self, page: Page | None, label: bool, icon: bool = False
    ) -> tuple[Page | None, list[tuple[int, Target]]]:
        """Walk through the matches of the open search.

        Points: 2 if the match is on a link or button, 1 if it is the whole text there.
        """
        found: list[tuple[int, Target]] = []
        seen, images = [], [self.screen]
        for _ in range(4):
            for image in images:
                current, others = screens.highlights(image)
                if current is None:
                    return page, found
                offset = self._on_page(self._without_search(image, [current, *others])) if page else None
                if (offset, current) in seen:
                    return page, found
                seen.append((offset, current))
                if offset is None:
                    page, offset = None, 0
                boxes = [t for t in page.targets.values() if t.kind == "check"] if page else []
                if boxes:
                    image = image.copy()  # The box before a text is not a part of the text.
                    for t in boxes:
                        top, left = t.y - offset + page.top, t.x + page.left
                        if page.top < top < PAGE_BOTTOM and left > 0:
                            image[top : top + t.h, left : left + t.w] = image[top - 1, left - 1]
                for box in (current, *others):
                    match = Target("text", box[0], box[1] - PAGE_TOP + offset, box[2], box[3])
                    if any(m.center == match.center for _, m in found):
                        continue
                    x, y = match.center
                    clickable = page and any(
                        t.contains(x, y) for t in (*page.links, *page.targets.values()) if t.kind in ("link", "button")
                    )
                    found.append((2 * bool(clickable) + screens.stands_alone(image, box, icon), match))
                if not label and any(score == 3 for score, _ in found):
                    return page, found
                if label and page and any(self._field_beside(page, match) for _, match in found):
                    return page, found
            lines = 1 + np.count_nonzero(np.diff(sorted(match.center[1] for _, match in found)) > 8)
            if not screens.browser_scrollbar(self.screen) or page and screens.none_outside(self.screen, lines):
                break  # All matches are known.
            images = await self._send([self._key_op("Enter"), ["shot", 0.3, 0.6]] * 4)
        return page, found

    def _without_search(self, screen: np.ndarray, matches: list) -> np.ndarray:
        """A page that fits on the screen, as it was before the search painted on it."""
        page = self.page
        if len(page.picture) > PAGE_BOTTOM - page.top:
            return screen
        clean = screen.copy()
        for x, y, w, h in [*matches, SEARCH_BAR]:
            area = slice(max(page.top, y - 2), y + h + 2), slice(max(page.left, x - 2), x + w + 2)
            old = page.picture[area[0].start - page.top : area[0].stop - page.top, area[1].start - page.left : area[1].stop - page.left]
            clean[area[0].start : area[0].start + old.shape[0], area[1].start : area[1].start + old.shape[1]] = old
        return clean

    def _with_links(self) -> list[tuple[str, bytes]]:
        """The current page with a number at every link, for a text that the search does not find."""
        page = self.page
        if page is None or not page.links:
            return []
        numbered = {t.center for t in page.targets.values()}
        for link in page.links[: targets.MAX_TARGETS]:
            if link.center not in numbered:
                self.last_number += 1
                page.targets[self.last_number] = link
                self.numbers[self.last_number] = page, link
        return self._pictures(page, "Current page with numbered links")

    async def _close_search(self) -> None:
        """Close the search bar without a match. Otherwise Chromium gives the focus to a link with the
        match and shows its address over the lower left corner of the page."""
        await self._send([["act", NO_MATCH], self._key_op("Escape"), ["shot", 0.1, 0.5]])

    def _new_links(self, skip: Page | None) -> list[Target]:
        """Links of the current page without those that lead to a file already shown or stand on the page skip, too."""
        def text(page: Page, t: Target) -> np.ndarray:
            return page.picture[t.y : t.y + t.h, t.x : t.x + t.w]

        known = [*self.repeated, *((t, text(skip, t)) for t in (skip.links if skip else ()))]
        return [
            t for t in self.page.links
            if not any((t.x, t.y, t.w) == (k.x, k.y, k.w) and screens.same_letters(text(self.page, t), old) for k, old in known)
        ]

    def _link_end(self, link: Target) -> np.ndarray:
        return self.page.picture[link.y : link.y + link.h, max(link.x, link.x + link.w - LINK_END) : link.x + link.w]

    async def _file_links(self, links: list[Target]) -> tuple[list[Target], bool]:
        """Those of these links that lead to PDF files or pictures, by their text, and whether the page has more of them."""
        page = self.page
        searches = [
            op for text in FILE_TEXTS for op in (
                ["act", {"type": "key", "keys": ["ctrl", "f"]}], ["act", {"type": "type", "text": text}], ["shot", 0.3, 0.8],
            )
        ]
        images = await self._send([*searches, ["act", NO_MATCH], self._key_op("Escape"), ["shot", 0.1, 0.5]])
        places = []
        for image in images[: len(FILE_TEXTS)]:
            current, others = screens.highlights(image)
            offset = self._on_page(self._without_search(image, [current, *others])) if current else None
            if offset is not None:
                places += [(x + w / 2 - page.left, y + h / 2 - page.top + offset) for x, y, w, h in (current, *others)]
        page.names_files = any(not any(t.contains(*place) for t in page.links) for place in places)
        found = [t for t in page.links if any(t.contains(*place) for place in places)]
        return [t for t in links if t in found], any(t not in links for t in found)

    async def _read_files(
        self, skip: Page | None = None, asked: bool = False
    ) -> tuple[list[tuple[str, bytes]], str, str]:
        """Open the PDF files and pictures that the current page links to, except those that the page skip has, too.

        asked: the model named files, so they are looked for on every record and shown again if an earlier call had them.
        Returns what they show, a note, which is empty if no file was opened, and the files that are left: "some",
        "menu" for only those that the page skip has, too, or "".
        """
        page, pictures, count, done = self.page, [], 0, 0
        links, more = self._new_links(skip), False
        if not links or skip and self.without_files >= 2 and not (asked or skip.names_files):
            self.without_files += bool(skip)  # Each search takes seconds, so two records without a file are enough.
            return [], "", "some"
        # The search is not needed if all of them end like the files of the records before.
        usual = skip and all(any(screens.similar(self._link_end(t), end) >= 0.85 for end in self.file_ends) for t in links)
        if not usual:
            links, more = await self._file_links(links)
        if skip:
            self.without_files = 0 if links else self.without_files + 1
        for link in links[:MAX_FILES]:
            if self._left() < 25:
                break
            done += 1
            x, y = await self._show(page, link)
            page.clicked = [*page.clicked[-3:], link]
            await self._send([self._click_op(x, y), ["shot", 0.25, 3.0]])
            _, new, is_document = await self._settled()
            if self.page is not page and not await self._return_to(page):
                break
            if not is_document:
                continue
            if skip and not usual and link.w > LINK_END:
                self.file_ends.append(self._link_end(link))
            if new[0][1] in self.in_call or new[0][1] in self.files and not asked:
                self.repeated.append((link, page.picture[link.y : link.y + link.h, link.x : link.x + link.w].copy()))
                continue
            self.files.append(new[0][1])
            self.in_call.add(new[0][1])
            count += 1
            name = f"this page links to ({count})"
            pictures += [(label.replace("this step opened", name), image) for label, image in new]
        note = f" {count} files (PDF or picture) that this page links to were opened for you and closed again." if count else ""
        if count and done < len(links):
            note += f" It links to {len(links) - done} more, which were not opened."
        return pictures, note, "some" if done < len(links) else "menu" if more else ""

    async def _short_link(self, page: Page) -> Target | None:
        """The link or button that holds only the searched text, such as a page number.

        A list contains such a short text everywhere. Links of this size stand at one end of the page,
        and there the position of the page is known although the search has colored every row.
        """
        height = PAGE_BOTTOM - page.top
        small = [t for t in (*page.links, *page.targets.values()) if t.kind in ("link", "button") and t.w <= 48]
        ends = ((0, -1),) if len(page.picture) <= height else ((max(0, len(page.picture) - height), 1), (0, -1))
        for offset, turn in ends:
            near = [t for t in small if offset <= t.y and t.y + t.h <= offset + height]
            if not near or not page.complete:
                continue
            notches = turn * (len(page.picture) // NOTCH + 1)
            await self._send([*self._wheel_ops(notches, *REST), ["shot", 0.1, 0.8]])
            current, others = screens.highlights(self.screen)
            for box in filter(None, (current, *others)):
                x, y, w, h = box
                if not screens.stands_alone(self.screen, box):
                    continue
                for target in near:
                    across, down = target.center
                    if abs(x + w / 2 - across - page.left) <= 4 and abs(y + h / 2 - page.top + offset - down) <= 7:
                        return target
        return None

    def _field_beside(self, page: Page, label: Target) -> Target | None:
        """The input to the right of a label, otherwise the one right below it."""
        inputs = [t for t in page.targets.values() if t.kind in INPUTS]
        x, y = label.center
        right = [t for t in inputs if t.y - 4 <= y <= t.y + max(t.h, 24) + 4 and t.x + t.w > x]
        if right:
            return min(right, key=lambda t: abs(t.x - x))
        below = [t for t in inputs if 0 < t.y - y <= 60 and t.x - 20 <= x <= t.x + t.w]
        return min(below, key=lambda t: t.y - y, default=None)

    # Tk windows

    def _window(self) -> tuple[int, int, int, int]:
        """The used part of the screen, with a thin black border that closes the outlines."""
        height, width = self.screen.shape[:2]
        x, y, w, h = screens.bounds(self.screen.max(axis=2) > 12) or (0, 0, width, height)
        left, top = max(0, x - 3), max(0, y - 3)
        return left, top, min(width, x + w + 3) - left, min(height, y + h + 3) - top

    def _tk_panels(self) -> list[tuple[tuple, Scrollbar | None, Scrollbar | None]]:
        """Scrolled areas with hidden parts: (key, vertical bar, horizontal bar)."""
        bars = screens.tk_scrollbars(self.screen)
        across = [b for b in bars if b.axis == "x"]
        panels = []
        for bar in (b for b in bars if b.axis == "y"):
            beside = next((b for b in across if abs(b.end - bar.center) < 30 and abs(bar.end - b.center) < 30), None)
            if beside:
                across.remove(beside)
            panels.append(((bar.center // 6, beside.center // 6 if beside else 0), bar, beside))
        return panels + [((0, bar.center // 6), None, bar) for bar in across]

    async def _read_panel(self, key: tuple, down: Scrollbar | None, across: Scrollbar | None) -> np.ndarray | None:
        """Page through one Tk document by clicking beside the scrollbar's thumb."""

        def pages(bar: Scrollbar | None) -> int:
            share = (bar.thumb[1] - bar.thumb[0]) / (bar.end - bar.start) if bar else 1
            return min(5, int(np.ceil((1 / share - 1) / 0.9 - 0.02))) if bar else 0

        rows, columns = pages(down), pages(across)
        if (rows + 1) * (columns + 1) > 9:
            rows = max(1, 9 // (columns + 1) - 1)
        shot = ["shot", 0.12, 0.4]
        forth = lambda bar: self._click_op(*((bar.center, bar.end - 3) if bar.axis == "y" else (bar.end - 3, bar.center)))
        home = lambda bar, n: self._click_op(
            *((bar.center, bar.start + 3) if bar.axis == "y" else (bar.start + 3, bar.center)), times=n
        )
        ops = [home(bar, 6) for bar in (down, across) if bar and bar.before] + [shot]
        for column in range(columns + 1):
            if column:
                ops += [forth(across), shot]
            for _ in range(rows):
                ops += [forth(down), shot]
            if rows:
                ops.append(home(down, rows + 1))
        if columns:
            ops.append(home(across, columns + 1))
        ops.append(shot)
        shots = await self._send(ops)
        tiles = [shots[c * (rows + 1) : (c + 1) * (rows + 1)] for c in range(columns + 1)]
        joined = screens.join_tiles(tiles, down, across)
        if joined is None:
            return None
        picture, box = joined
        self.panels[key] = box
        return picture

    async def _tk_documents(self, before: np.ndarray | None) -> list[tuple[str, bytes]]:
        """Whole documents in panels that changed and are partly hidden."""
        pictures = []
        for key, down, across in self._tk_panels():
            known = self.panels.get(key)
            if before is not None and known:
                x, y, w, h = known
                if not screens.differs(before[y : y + h, x : x + w], self.screen[y : y + h, x : x + w]).any():
                    continue
            picture = await self._read_panel(key, down, across)
            if picture is not None:
                pictures.append(("The whole document of this panel, hidden parts included", screens.encode(picture)))
        return pictures

    async def _tk_result(self, before: np.ndarray, last: bool) -> tuple[str, list[tuple[str, bytes]], bool]:
        mask = screens.differs(before, self.screen)
        box = screens.bounds(mask)
        if box is None:
            return UNCHANGED, [], False
        documents = await self._tk_documents(before)
        self._see_window()
        x, y, w, h = box
        if not documents and not last and w * h > 0.06 * mask.size:
            crop = self.screen[max(0, y - 6) : y + h + 6, max(0, x - 6) : x + w + 6]
            documents = [("What changed after this step", screens.encode(crop))]
        return "the window changed.", documents, bool(documents)

    def _see_window(self) -> None:
        """Number the controls of the current window and keep earlier numbers."""
        x, y, w, h = self._window()
        area = self.screen[y : y + h, x : x + w].copy()
        before = area
        if self.page is None or self.page.picture.shape != area.shape or (self.page.left, self.page.top) != (x, y):
            self.page = Page(area, top=y, left=x)
        else:
            before, self.page.picture = self.page.picture, area
        page = self.page
        self._keep_others(page, before, area)
        gone = dict(page.targets)
        x11_pointers = [(px - page.left, py - page.top) for px, py in self.pointers]
        if self.pressed and before.shape == area.shape and screens.moved_text(before, area, [], x11_pointers)[0]:
            # A record left the list, so the rows below it stand for other records now.
            for number in [n for n, t in gone.items() if t.kind == "row"]:
                del gone[number]
                self.numbers.pop(number, None)
        page.targets = {}
        fresh = targets.find(area, "x11")
        for target in fresh:
            old = next(
                (n for n, t in gone.items() if t.kind == target.kind and abs(t.x - target.x) <= 6
                 and abs(t.center[1] - target.center[1]) <= 5 and abs(t.w - target.w) <= 40),
                None,
            )
            place = slice(target.y, target.y + target.h), slice(target.x, target.x + target.w)
            if old is not None and target.kind == "row" and not screens.same_row(before[place], area[place]):
                old = None  # A group was opened or the list has moved: another record stands here now.
            if old is None:
                self.last_number += 1
                old = self.last_number
            else:
                del gone[old]
            page.targets[old] = target
            self.numbers[old] = page, target
        for number, t in gone.items():
            # The cursor, a selection or a long text inside can hide a control from the search.
            label = slice(t.y, t.y + t.h), slice(t.x + t.w + 3, t.x + t.w + 90)
            if t.kind in ("field", "select") and (
                screens.same_frame(before, area, t.x, t.y, t.w, t.h) or t.kind == "field" and targets.is_input(area, t)
            ) or t.kind == "check" and screens.similar(before[label], area[label]) >= 0.8:
                page.targets[number] = t
            else:
                self.numbers.pop(number, None)

    def new_list(self) -> bytes | None:
        """The list in a program window with the names of its columns, if enough of its rows are new."""
        targets = self.page.targets.values() if self.kind == "x11" and self.page and not self.dialog else ()
        rows = [target for target in targets if target.kind == "row"]
        picture, shapes = self.page.picture if rows else None, set()
        for t in rows:
            drawn = screens.ink(picture[t.y : t.y + t.h, t.x : t.x + t.w])
            if box := screens.bounds(drawn):
                x, y, w, h = box
                shapes.add(drawn[y : y + h, x : x + w].tobytes())
        unseen = shapes - self.read_rows
        if len(shapes) < LIST_ROWS or (len(unseen) < LIST_ROWS and 2 * len(unseen) <= len(shapes)):
            return None
        self.read_rows |= shapes
        left, top = min(t.x for t in rows), min(t.y for t in rows)
        right, bottom = max(t.x + t.w for t in rows), max(t.y + t.h for t in rows)
        return screens.encode(picture[max(0, top - LIST_HEADER) : bottom + 2, max(0, left - 2) : right + 2])

    # Tools

    async def _every_mark(self) -> Reply | None:
        """The part in view with a number at every text and sign, too. For controls that were not recognized.

        None if the page has to be read first."""
        if self.page is None or self.screen is None:
            return None
        await self._send([["shot", 0.1, 1.0]])
        offset, height = 0, len(self.page.picture)
        if self.kind == "x11":
            self._see_window()
            height = len(self.page.picture)
        else:
            await self._see_message()
            offset, height = self._on_page(), PAGE_BOTTOM - self.page.top
            if self.dialog or offset is None:
                return None
            self._refresh(offset)
        page = self.page
        view = page.picture[offset : offset + height]
        shown = {
            n: Target(t.kind, t.x, t.y - offset, t.w, t.h) for n, t in page.targets.items()
            if offset <= t.y and t.y + t.h <= offset + len(view)
        }
        known = {n: self.numbers.pop(n)[1] for n in self.others if self.numbers.get(n, (None,))[0] is page}
        self.others = {n for n in self.others if n in self.numbers}
        fresh = []
        for t in targets.marks(view, list(shown.values()), self.kind):
            place = Target(t.kind, t.x, t.y + offset, t.w, t.h)
            near = lambda o: max(abs(o.x - place.x), abs(o.y - place.y), abs(o.w - place.w), abs(o.h - place.h)) <= 1
            number = next((n for n, o in known.items() if near(o)), None)
            if number is None:
                self.last_number += 1
                number = self.last_number
            else:
                del known[number]
            fresh.append(number)
            shown[number] = t
            self.numbers[number] = page, place
        self.others |= set(fresh)
        note = self._controls(page)
        if fresh:
            note += f" Other texts and signs, only until they change: {_ranges(fresh)}."
        return Reply(note, [("The part in view, everything numbered", screens.encode(targets.draw(view, shown)))])

    async def _look(self) -> Reply:
        if self.kind == "x11":
            for _ in range(12):  # The program needs a moment to appear on a new display.
                await self._send([["shot", 0.1, 1.0]])
                if self.screen.max() > 12 and screens.busy(self.screen):
                    break
                await asyncio.sleep(0.4)
            documents = await self._tk_documents(None)
            self._see_window()
            return Reply(self._controls(self.page), [*self._pictures(self.page, "Current window"), *documents], bool(documents))
        await self._send([["shot", 0.1, 3.0]])
        for _ in range(10):  # The first page may still be loading.
            if screens.busy(self.screen[PAGE_TOP:PAGE_BOTTOM]):
                break
            await self._send([["sleep", 0.4], ["shot", 0.1, 1.0]])
        await self._see_message()
        if self.dialog:
            note, pictures, _ = self._message()
            return Reply(note[0].upper() + note[1:], pictures)
        self.tabs = self._count_tabs()
        first = self.page is None and not self.stale
        self._forget()
        self.page = None
        if screens.is_document(self.screen):
            pictures = await self._read_document()
            return Reply("The browser shows a document. Use back to return to the application.", pictures, True)
        pictures = await self._new_page(show=True)
        tab_pics = self._tab_picture()
        note = self._controls(self.page)
        if first:  # The rules are often one click away from the first page.
            try:
                files, opened, _ = await self._read_files()
            except StepError:
                files, opened = [], ""
            if opened:
                return Reply(note + opened, [*pictures, *tab_pics, *files], True)
        return Reply(note, [*pictures, *tab_pics])

    def _controls(self, page: Page) -> str:
        """What the pink numbers are, and which boxes are ticked."""
        if self.dialog or page is None:
            return "The numbers of the page work again after the answer."
        kinds: dict[str, list[int]] = {}
        for number, target in page.targets.items():
            kinds.setdefault(target.kind, []).append(number)
        names = {
            "field": "input fields", "date": "date or time fields (fill with YYYY-MM-DD, HH:MM or both)",
            "select": "drop-down lists", "check": "checkboxes and round options", "button": "buttons",
            "link": "links", "row": "list rows", "menu": "menu entries",
        }
        groups = {k: f"{names[k]}: {_ranges(kinds[k])}" for k in names if k in kinds}
        states = {n: targets.ticked(page.picture, page.targets[n]) for n in kinds.get("check", ())}
        if states and None not in states.values():
            on = [n for n in states if states[n]]
            groups["check"] += f" (ticked: {_ranges(on) if on else 'none'})"
        text = "; ".join(groups.values())
        note = f"Pink numbers - {text}." if text else "No numbered controls."
        if self.kind == "http" and "link" not in kinds:
            note += " Click links by their text."
        if self.kind == "x11":
            note += " For a place without a number use look with all = true."
        if not page.complete:
            note += " The page is longer than shown: scroll down for the rest."
        if self.kind == "http" and self.tabs > 1:
            note += (
                f" Browser tabs: {self.tabs} open (tab {self.active_tab} active; "
                f"switch with action tab, tab=1..{min(8, self.tabs)}, or key Ctrl+1..Ctrl+{min(8, self.tabs)} / Ctrl+Tab)."
            )
        return note

    async def _follow_the_way(self, text: str) -> tuple[Page, list[Target]] | None:
        """Click the link that led to this record before, such as a filter of the list that is open now."""
        page, (link, look) = self.page, self.ways.get(text, (None, None))
        if page is None or link is None or self.tabs > self.base_tabs:
            return None
        now = page.picture[link.y : link.y + link.h, link.x : link.x + link.w]
        if now.shape != look.shape or screens.similar(look, now) < 0.8:
            return None
        x, y = await self._show(page, link)
        page.clicked = [*page.clicked[-3:], link]
        await self._send([self._click_op(x, y), ["shot", 0.25, 3.0]])
        await self._settled(follow=True)
        if self.page is page or self.dialog:
            return None
        self.page.way = link, look
        try:
            found, places = await self._find(text)
        except StepError:
            return None
        if found and not self._on_a_button(found, places[0]):
            return found, places
        await self._close_search()
        return None

    @staticmethod
    def _on_a_button(page: Page, place: Target) -> bool:
        return any(t.kind == "button" and t.contains(*place.center) for t in page.targets.values())

    async def _find_on_the_list(self, text: str, problem: NotFound) -> tuple[Page, list[Target]]:
        """Go back to the list from which the open record came, and look for the text there."""
        page, place, steps, gone = self.page, self.page and self.page.parent, 1, 0
        # A walk takes seconds. Several texts that are not there are rather links inside the records.
        if self.tabs > self.base_tabs or text in self.missing or len(self.missing) >= 2:
            raise problem
        while place:
            if len(place.links) == len(page.links) and place.parent:
                place, steps = place.parent, steps + 1  # The same record before the last change.
                continue
            back = await self._return_to(place, steps)
            gone, steps, place = gone + steps, 1, place.parent
            if not back:
                break
            try:
                found, places = await self._find(text)
                if found and not self._on_a_button(found, places[0]):
                    return found, places
                await self._close_search()
            except StepError:
                pass
        for _ in range(gone):
            await self._send([["act", {"type": "key", "keys": ["alt", "Right"]}], ["shot", 0.3, 2.5]])
            await self._see_message()
        if gone:
            self.missing.add(text)
            await self._new_page()
            if self.page is not page:  # Its numbers are not those of the pictures any more.
                problem.pictures = self._with_links() or self._pictures(self.page, "Current page")
        raise problem

    async def _back(self) -> bool:
        """The browser's Back, or the end of a tab that was opened. False if the browser asks something."""
        keys = ["ctrl", "w"] if self.tabs > self.base_tabs else ["alt", "Left"]
        await self._send([["act", {"type": "key", "keys": keys}], ["shot", 0.3, 2.5]])
        await self._see_message()
        return self.dialog is None

    async def _return_to(self, start: Page, steps: int = 1) -> bool:
        """Go back from a record to the list. A long list that loads its rows late need not be read again.

        The list can have changed, for example the status of a record. Then it is read as a new page.
        """
        for _ in range(steps):
            if await self._back():
                continue
            await self._send([self._key_op("Escape"), ["shot", 0.2, 1.0]])
            self.dialog = None
            if self.entered:
                raise StepError(NOT_SAVED)
            await self._new_page()
            return False
        for _ in range(3):
            if start.offset_of(self.screen, PAGE_BOTTOM - start.top) is not None:
                self.page, self.tabs = start, self._count_tabs()
                return True
            if self._on_page() is None and np.array_equal(self.screen[ADDRESS], start.address):
                break  # The list is back, but it has changed or has loaded only its first rows.
            await self._send([["shot", 0.7, 1.5]])
        self.tabs = self._count_tabs()
        await self._new_page()
        if self.page is not start and np.array_equal(self.page.address, start.address):
            self.page.parent = start.parent
            return True
        return self.page is start

    def _record_steps(self, records) -> list[dict]:
        """The clicks that open these records."""
        if isinstance(records, str) and records.lstrip().startswith("["):
            try:
                records = json.loads(records)
            except ValueError:
                pass
        if isinstance(records, str | int):
            records = [records]
        if not isinstance(records, list) or not records or any(isinstance(r, bool) for r in records):
            raise StepError("records must be a list of link texts or pink numbers. Nothing was done.")
        steps = []
        for record in records:
            text = str(record).strip()
            numbered = text.isdigit() and int(text) in self.numbers
            steps.append({"action": "click", **({"mark": int(text)} if numbered else {"label": text})})
        return steps

    @staticmethod
    def _link_texts(links) -> list[str]:
        if isinstance(links, str) and links.lstrip().startswith("["):
            try:
                links = json.loads(links)
            except ValueError:
                pass
        links = [links] if isinstance(links, str) else links or []
        if not isinstance(links, list) or any(not isinstance(text, str) or not text.strip() for text in links):
            raise StepError("links must be a list of link texts. Nothing was done.")
        return list(dict.fromkeys(text.strip() for text in links))

    async def _open_links(
        self, texts: list[str], title: str, room: int, start: Page
    ) -> tuple[str, list[tuple[str, bytes]], bool]:
        """Open links of the current record, one after the other, and come back to it each time.

        start: the list that the record was opened from."""
        record, notes, pictures, document = self.page, [], [], False
        for text in texts:
            if len(pictures) >= room or self._left() < 15:
                notes.append(f'"{text}": not opened, too much for one call')
                continue
            try:
                result, new, is_document = await self._step({"action": "click", "label": text}, False, True, inside=start)
            except StepError as exc:
                notes.append(f'"{text}": NOT opened. {exc}')
                continue
            if is_document and new[0][1] in self.in_call:
                notes.append(f'"{text}": this file is already among the pictures of this call')
            else:
                notes.append(f'"{text}": {result.rstrip(".")}')
                pictures += [(f"{title}, {text}: {label}", image) for label, image in new]
                document = document or is_document
            if self.page is not record and not await self._return_to(record):
                break
        return "; ".join(notes), pictures, document

    async def _act(self, steps, reading: bool = False, links: list[str] | None = None) -> str | Reply:
        """Carry out steps. reading: open records and come back to the list after each one."""
        steps = self._checked(steps)
        # Who works with the numbers of texts needs them again after the steps.
        everything = any(step.get("mark") in self.others or "column" in step for step in steps)
        notes, pictures = [], []
        document = False
        self.in_call.clear()
        if self.screen is None:
            first = await self._look()
            pictures, document = first.pictures, first.document
        elif self.kind == "x11":
            # Code that ran since the last call may have changed the window.
            before = self.screen
            await self._send([["shot", 0.1, 0.5]])
            if screens.differs(before, self.screen).any():
                pictures = await self._tk_documents(before)
                document = bool(pictures)
                self._see_window()
        started = monotonic()
        start, opened = self.page, self.opened
        self.missing.clear()
        self.unseen, self.known_options = [], len(self.options)
        undecided = {}  # Lists that this call has only opened to see their options.
        searched = False  # A record was searched for all links by their text, and with it the menu of all records.
        problem = []
        shown = None  # The page whose full pictures are the last ones.
        for index, step in enumerate(steps, 1):
            step = self._as_answer(step)
            name = self._step_name(step)
            title = f"Step {index}"
            if reading:
                title = f"Record {step['label']}" if "label" in step else f"Record at number {step['mark']}"
            if len(pictures) >= MAX_PICTURES or monotonic() - started > CALL_SECONDS or self._left() < 12:
                notes.append(f"Steps {index}-{len(steps)} were not done: too much for one call. Send them again.")
                break
            self.pressed = False
            if self.unseen and step["action"] in ("click", "key"):
                notes.append(
                    f"{index}. {name}: NOT DONE. An option was chosen by number, but its list was not shown before. "
                    f"Check in the pictures that it is the option you want, then go on from step {index}."
                )
                break
            if undecided and self._may_press(step):
                notes.append(
                    f"{index}. {name}: NOT DONE. The step {', '.join(undecided.values())} only shows the options of the "
                    "list, so nothing is chosen yet. Read their numbers in the picture, choose the right one, then go on "
                    f"from step {index}."
                )
                break
            try:
                text, new, is_document = await self._step(step, index == len(steps), reading)
            except (StepError, Unsure) as exc:
                if index == 1 and not pictures and (len(steps) == 1 or not reading):
                    raise
                rest = f" Steps {index + 1}-{len(steps)} were not done." if index < len(steps) and not reading else ""
                if reading and isinstance(exc, NotFound):
                    rest = " If it is a link inside a record, name the record in records and this text in links."
                notes.append(f"{index}. {name}: NOT DONE. {exc}{rest}")
                if isinstance(exc, Unsure):
                    return Reply("\n".join(notes), pictures, document)
                problem = exc.pictures
                if reading:
                    continue
                break
            notes.append(f"{index}. {name}: {text}")
            self.moved = step["action"] in ("click", "key")
            if step["action"] == "choose":
                control = step.get("mark", step.get("label"))
                undecided.pop(control, None)
                if "option" not in step:
                    undecided[control] = name
            pictures += [(f"{title}: {label}", image) for label, image in new]
            document = document or is_document
            shown = self.page if new and not is_document else None
            self._remember(step, name, text)
            if reading and self.kind == "http":
                start = self.origin or start
                if self.page is not start and not is_document and not self.dialog:
                    names = [text for text in links or () if any(part in text.lower() for part in FILE_TEXTS)]
                    try:
                        files, found, left = await self._read_files(start, bool(names))
                    except StepError as exc:
                        files, found, left = [], "", "some"
                        notes.append(f"A file that this page links to was not opened: {exc}")
                    if found:
                        notes[-1] += found
                        pictures += [(f"{title}: {label}", image) for label, image in files]
                        document, shown = True, None
                    complete = not left or left == "menu" and searched
                    if complete and names and not found:
                        notes[-1] += " It links to no PDF file or picture that you did not see in this call."
                    others = [text for text in links or () if not (complete and text in names)]
                    if others and self.page is not start:
                        inside, new, is_document = await self._open_links(
                            others, title, MAX_PICTURES - len(pictures), start
                        )
                        searched = searched or not complete
                        notes[-1] += f" Links inside it - {inside}."
                        pictures += new
                        document, shown = document or is_document, None
            if reading and self.page is not start and not self.dialog and not await self._return_to(start):
                notes.append("The list did not come back. Go to it before you read more records.")
                break
        if reading:
            self.opened = opened
        more = None
        if everything and not problem and not reading and not self.dialog:
            try:
                more = await self._every_mark()
            except StepError:
                pass  # The usual picture has to do.
        if problem:
            pictures += problem
        elif more:
            if shown is self.page and new and len(self.page.picture) <= PAGE_BOTTOM - self.page.top:
                del pictures[-len(new) :]  # The same page without these numbers.
            pictures += more.pictures
        elif (shown is not self.page or self.kind == "x11") and not self.dialog:
            pictures.append(self._view())
        pictures += self.unseen
        if len(steps) == 1 and not reading and steps[0]["action"] == "fill":
            notes.append(
                f"One call can do {MAX_STEPS} steps: send all other fields and the button together in steps."
            )
        notes.append(more.note if more else self._controls(self.page))
        return Reply("\n".join(notes), pictures, document)

    def _may_press(self, step: dict) -> bool:
        """Whether a step can press a button. A text can belong to a button, too."""
        if step["action"] == "key":
            return step["key"] in ("Enter", "Space", "Ctrl+S")
        _, target = self.numbers.get(step.get("mark"), (None, None))
        return step["action"] == "click" and (target is None or target.kind in ("button", "menu", "text"))

    def _remember(self, step: dict, name: str, result: str) -> None:
        """Keep a log of what was entered and pressed for which record."""
        action = step["action"]
        if action == "fill" or action == "choose" and "option" in step or action == "click" and result.startswith(TICKED):
            self.entered.append(name if action != "click" else f"{name} ({result.rstrip('.')})")
        elif self.dialog:
            if self.pressed:  # It takes effect only after the answer.
                self.entered.append(name)
        elif self.pressed or self.entered and action == "key" and step["key"] in ("Enter", "Ctrl+S"):
            if result != UNCHANGED:
                self.log.append(f"{self.opened or 'first page'}: {', '.join([*self.entered, name])}")
                self.entered = []
        elif action == "drag" and not result.startswith(UNCHANGED):
            self.log.append(f"{self.opened or 'first page'}: {name}")
        elif action in ("click", "back", "tab") and result not in (UNCHANGED, CHANGED):
            self.opened = (
                step.get("label")
                or (f"tab {step['tab']}" if action == "tab" and "tab" in step else "")
                or (f"number {step['mark']}" if "mark" in step else "")
            )
            self.entered = []

    def done(self) -> str:
        """Every button pressed so far, so that the model does not lose track of its changes."""
        return "\n".join(f"{number}) {entry}" for number, entry in list(enumerate(self.log, 1))[-30:])

    def _view(self) -> tuple[str, bytes]:
        """The screen as it is now, with numbers."""
        page = self.page
        if self.kind == "x11":
            return "The window now", screens.encode(targets.draw(page.picture, page.targets))
        height = PAGE_BOTTOM - page.top
        offset = self._on_page()
        if offset is None:
            return "The screen now", screens.encode(self.screen[PAGE_TOP:PAGE_BOTTOM])
        visible = {
            n: Target(t.kind, t.x, t.y - offset, t.w, t.h) for n, t in page.targets.items()
            if offset <= t.y and t.y + min(t.h, 40) <= offset + height
        }
        view = page.view(self.screen, height)
        return "The screen now", screens.encode(targets.draw(view, visible))

    @staticmethod
    def _step_name(step: dict) -> str:
        what = f' "{step["label"]}"' if "label" in step else f" {step['mark']}" if "mark" in step else ""
        if "column" in step:
            what += f" in the column of {step['column']}"
        if step["action"] == "key":
            what = f" {step['key']}" + (f" {step['amount']} times" if step.get("amount", 1) > 1 else "")
        if step["action"] == "scroll":
            what += f" {step['direction']}"
        if step["action"] == "choose" and "option" in step:
            what += f" option {step['option']}"
        if step["action"] == "drag":
            what += f" to {step['to']}"
        if step["action"] == "tab":
            what = f" {step['tab']}" if "tab" in step else " next"
        if step.get("double") or step.get("right"):
            what = f" {'twice' if step.get('double') else 'with the right button'}{what}"
        if step["action"] == "fill":
            value = step["value"]
            what += f' = "{value if len(value) <= 60 else value[:57] + "..."}"'
        return step["action"] + what

    def _checked(self, steps) -> list[dict]:
        """Accept small deviations of the format. Reject anything ambiguous before acting."""
        if isinstance(steps, str):
            try:
                steps = json.loads(steps)
            except ValueError:
                pass
        if isinstance(steps, dict):
            steps = [steps]
        if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
            raise StepError(f"steps must be a list of 1-{MAX_STEPS} steps. Nothing was done.")
        clean = []
        for index, step in enumerate(steps, 1):
            problem = None
            if isinstance(step, dict) and "action" not in step:
                step = {"action": next((IMPLIED[k] for k in IMPLIED if k in step), None), **step}
            if not isinstance(step, dict) or step.get("action") not in ACTIONS:
                raise StepError(f"Step {index} needs an action: {', '.join(ACTIONS)}. Nothing was done.")
            item = {k: v for k, v in step.items() if k in FIELDS and v not in (None, "")}
            for name in ("mark", "column", "option", "tab"):
                if isinstance(item.get(name), str) and item[name].strip().isascii() and item[name].strip().isdigit():
                    item[name] = int(item[name])
            if item["action"] in ("double_click", "right_click"):
                item |= {"action": "click", item["action"].removesuffix("_click"): True}
            action = item["action"]
            if action == "key" and isinstance(item.get("key"), str):
                normalized = KEY_ALIASES.get(item["key"].strip().lower())
                if normalized:
                    item["key"] = normalized
            if action == "tab":
                if self.kind == "x11":
                    problem = "is not available in this program"
                else:
                    raw_tab = item.get("tab")
                    if raw_tab is None:
                        for fallback in ("mark", "amount", "value"):
                            candidate = item.pop(fallback, None)
                            if isinstance(candidate, str) and candidate.strip().isascii() and candidate.strip().isdigit():
                                candidate = int(candidate.strip())
                            if type(candidate) is int:
                                raw_tab = candidate
                                break
                    if raw_tab is not None:
                        if type(raw_tab) is not int or not 1 <= raw_tab <= 8:
                            problem = "needs tab between 1 and 8, or leave it out for the next tab"
                        else:
                            item["tab"] = raw_tab
                    elif "label" in item:
                        problem = "needs tab (1-8, left to right), or leave it out for the next tab"
            if "mark" in item:
                item.pop("label", None)
            if action in ("click", "fill", "choose", "drag"):
                missing = [
                    n for n in (item.get("mark"), item.get("column"))
                    if type(n) is int and not (n in self.numbers or self.page and n in self.page.targets)
                ]
                if type(item.get("mark")) is not int and not isinstance(item.get("label"), str):
                    if action != "fill":  # Its value can go to the input that has the cursor.
                        problem = "needs mark or label"
                elif "label" in item and self.kind == "x11":
                    problem = "needs mark, the pink number: this program has no text search"
                elif index == 1 and missing:
                    problem = f"uses number {missing[0]}, which is not on the latest pictures"
                if "column" in item and (type(item["column"]) is not int or type(item.get("mark")) is not int):
                    problem = "needs two pink numbers for a cell: mark for its row and column for its column"
            if action == "fill":
                value = step.get("value", step.get("text"))
                if not isinstance(value, str | int | float) or isinstance(value, bool):
                    problem = "needs value, the text to enter"
                else:
                    value = str(value)
                    if len(value) > 4000 or any(not c.isprintable() and c != "\n" for c in value):
                        problem = "has a value with special characters or more than 4000 characters"
                    item["value"] = value
            if action == "choose" and type(item.get("option", 1)) is not int:
                problem = "needs option, the number of the option. Leave it out to see the options"
            if action == "key" and item.get("key") not in KEYS:
                problem = f"needs key, one of: {', '.join(KEYS)}"
            if action == "drag" and not str(item.get("to", "")).strip():
                problem = "needs to, the pink number of the place to drop it"
            if action == "scroll" and item.get("direction") not in ("up", "down"):
                problem = "needs direction up or down"
            if action in ("key", "scroll"):
                most, usual = (2 * MAX_NOTCHES, 5) if action == "scroll" else (MAX_PRESSES, 1)
                amount = str(item.get("amount", usual))
                item["amount"] = min(most, max(1, int(amount))) if amount.isdigit() else usual
            if action == "back" and self.kind == "x11":
                problem = "is not available in this program"
            if problem:
                raise StepError(f"Step {index} ({action}) {problem}. Nothing was done.")
            clean.append(item)
        return clean

    async def _step(
        self, step: dict, last: bool, reading: bool = False, inside: Page | None = None
    ) -> tuple[str, list[tuple[str, bytes]], bool]:
        """Carry out one step. inside: the click is on a link of a record that was opened from this list."""
        if step["action"] == "look":
            reply = await self._look()
            return "read again.", reply.pictures, reply.document
        if self.kind == "x11":
            return await self._tk_step(step, last, reading)
        action = step["action"]
        if self.dialog and step.get("key") not in ("Enter", "Escape"):
            asks = screens.asks_for_text(self.screen, self.dialog)
            if asks and action == "fill":
                return await self._fill_message(step["value"], last)
            raise StepError(f"First answer the browser's message: {QUESTION if asks else DIALOG}")
        if action == "fill" and "mark" not in step and "label" not in step:
            return await self._fill_here(step["value"], last)
        if action == "drag":
            return await self._drag(step, last)
        if action == "back":
            await self._back()
            result = await self._browser_result()
            self.restored = self.page
            return result
        if action == "tab":
            keys = ["ctrl", str(step["tab"])] if "tab" in step else ["ctrl", "Tab"]
            await self._send([["act", {"type": "key", "keys": keys}], ["shot", 0.25, 2.5]])
            text, pictures, is_doc = await self._settled()
            if self.tabs > 1:
                pictures = [*pictures, *self._tab_picture()]
            return text, pictures, is_doc
        if action == "key":
            if step["key"] in ("Enter", "Ctrl+S"):
                self._forget()
            presses = [self._key_op(step["key"])] * (1 if self.dialog else step["amount"])
            if self.dialog and step["key"] == "Enter":
                presses = [self._yes_op()]
                if screens.asks_to_leave(self.screen, self.dialog):
                    self.entered = []  # The model throws it away.
            await self._send([*presses, ["shot", 0.25, 2.5]])
            if step["key"] in TAB_KEYS:
                text, pictures, is_doc = await self._settled()
                if self.tabs > 1:
                    pictures = [*pictures, *self._tab_picture()]
                return text, pictures, is_doc
            if step["key"] in ("Enter", "Ctrl+S", "Space") or self.dialog:
                return await self._settled()
            return await self._browser_result()
        if action == "scroll":
            before = self.screen
            notches = step["amount"] if step["direction"] == "down" else -step["amount"]
            x, y = await self._show(*self._target(step["mark"])) if "mark" in step else REST
            await self._send([*self._wheel_ops(notches, x, y), ["shot", 0.05, 0.8]])
            return self._scrolled(before)
        went_back = ""
        if "mark" in step:
            page, target = self._target(step["mark"])
            if "column" in step:
                target = self._cell(target, step["column"])
            others, searching = [], False
        else:
            searching = True
            if action == "click":  # The search does not find an arrow that is drawn beside the words.
                step = {**step, "label": step["label"].lstrip(ARROWS) or step["label"]}
            try:
                page, (target, *others) = await self._find(
                    step["label"], label=action in ("fill", "choose"), skip=inside
                )
            except NotFound as problem:
                if inside:
                    raise StepError("There is no such link on this page.") from None
                if action != "click":
                    raise
                place = await self._follow_the_way(step["label"])
                went_back = "opened the list with this text first, then "
                if place is None:
                    place = await self._find_on_the_list(step["label"], problem)
                    went_back = "went back to the list first, then "
                page, (target, *others) = place
            if page is not None and page.way and not inside and RECORD_ID.fullmatch(step["label"]):
                self.ways[step["label"]] = page.way
        if action in ("fill", "choose") or target.kind == "select":
            if not searching:
                self._check_kind(step, target)
            return await self._fill(page, [target, *others], step, searching, last)
        button, right = None, step.get("right", False)
        if page is not None and not right:
            button = target if target.kind == "button" else next(
                (t for t in page.targets.values() if t.kind == "button" and t.contains(*target.center)), None
            )
        if button and reading:
            if searching:
                await self._close_search()
            if not inside or not await self._is_link(page, button):
                raise StepError("This is a button, not a record. read_records only opens links and rows.")
            button, searching = None, False
        if button and searching:
            try:
                target = button = self._right_button(page, button)
            except StepError:
                await self._close_search()
                raise
            others = []
        check = target if target.kind == "check" and not right else None
        if searching and page is not None and not button and not right:
            beside = [self._check_beside(page, place) for place in (target, *others)]
            named = {box.center: box for box in beside if box}
            if len(named) > 1:
                await self._close_search()
                raise StepError(f"{len(named)} options have this text. Use the pink number of the right one.")
            check = next(iter(named.values()), None)
        if check:
            if searching:
                await self._close_search()
            if reading:
                raise StepError("This is a checkbox or an option, not a record. read_records only opens links and rows.")
            text, *rest = await self._tick(page, check, last)
            return went_back + text, *rest
        if button:
            self.pressed = True
            self._forget()
            if self._already_pressed(page, button):
                if searching:
                    await self._send([self._key_op("Escape"), ["shot", 0.1, 0.5]])
                raise StepError(
                    "You already pressed this button on this same page, so the change may be saved. "
                    "Open the list and check the status first. If it is not saved, send this step again."
                )
        self.origin = page
        old = page.picture.copy() if button else None
        result = UNCHANGED, [], False
        for place in [target, *others[:2]]:
            x, y, ops = await self._reach(page, place, searching)
            if page is not None:
                page.clicked = [*page.clicked[-3:], place]
            await self._send([*ops, self._click_op(x, y, 1 + step.get("double", False), right), ["shot", 0.25, 3.0]])
            result = await self._settled(follow=reading)
            if result[0] != UNCHANGED:
                if page is not None and self.page is not page and not button:
                    look = page.picture[place.y : place.y + place.h, place.x : place.x + place.w]
                    self.page.way = place, look.copy()
                break
            searching = False
        if button and (self.page is not page or button not in page.targets.values()):
            self.sent = [*self.sent[-7:], (old, button)]
        return went_back + result[0], *result[1:]

    async def _place(self, name: int | str) -> tuple[Page, Target]:
        """The control with this pink number, or the first place with this text."""
        if isinstance(name, int) or name.strip().isdigit() and int(name) in self.numbers:
            return self._target(int(name))
        page, (target, *_) = await self._find(name)
        await self._close_search()
        if page is None:
            raise StepError(f'"{name}" is outside the visible part. Scroll to it first.')
        return page, target

    async def _drag(self, step: dict, last: bool) -> tuple[str, list[tuple[str, bytes]], bool]:
        """Drag a card, a row or the knob of a slider to another place of the page."""
        page, source = await self._place(step.get("mark", step.get("label")))
        _, goal = await self._place(str(step["to"]))
        height = PAGE_BOTTOM - page.top
        x, y = await self._show(page, source)

        def on_screen(place: Target) -> tuple[int, int] | None:
            offset = page.offset_of(self.screen, height)
            row = place.center[1] - (offset or 0)
            seen = offset is not None and (page.fixed if offset else 0) + 4 <= row <= height - 4
            return (place.center[0] + page.left, row + page.top) if seen else None

        end = on_screen(goal)
        if end is None:
            wanted = max(0, (source.center[1] + goal.center[1] - height) // 2)
            if turn := round((wanted - (page.offset_of(self.screen, height) or 0)) / NOTCH):
                await self._send([*self._wheel_ops(turn, *REST), ["shot", 0.05, 0.8]])
            start, end = on_screen(source), on_screen(goal)
            if start is None or end is None:
                raise StepError("The two places are too far apart to see both at once. Nothing was moved.")
            x, y = start
        self._forget()
        await self._send([*self._drag_ops((x, y), end), ["shot", 0.25, 2.0]])
        result = await (self._settled() if last else self._browser_result())
        if result[0] == UNCHANGED:
            return f"{UNCHANGED} This page may not react to dragging. Look for a button or a menu that does the same.", [], False
        return result

    async def _tick(self, page: Page, check: Target, last: bool) -> tuple[str, list[tuple[str, bytes]], bool]:
        """Click a checkbox, a round option or a switch, and tell its new state."""
        x, y = await self._show(page, check)
        self._forget()  # It can take effect without another button.
        pointer, scrolled = self.pointers[-1:], self._on_page() or 0
        # The arrow hides the whole box. Only the wheel moves it without a click.
        away = [*self._wheel_ops(-1, *REST), *self._wheel_ops(1, *REST)]
        await self._send([
            self._click_op(x, y), ["shot", 0.2, 1.5], *(away if scrolled >= NOTCH else away[::-1]), ["shot", 0.1, 1.0],
        ])
        self.pointers = [*pointer, REST]
        text, *rest = await (self._settled() if last else self._browser_result())
        if text not in (UNCHANGED, CHANGED) or self.page is not page:
            return text, *rest
        return self._new_state(text, check), *rest

    def _new_state(self, result: str, check: Target) -> str:
        """The result of a click on a checkbox or a round option."""
        state = targets.ticked(self.page.picture, check)
        if state is None:
            return result
        if result == UNCHANGED:
            return result + (" This one is ticked." if state else " This one is not ticked, it may be disabled.")
        return f"{TICKED[not state]}."

    async def _settled(self, follow: bool = False) -> tuple[str, list[tuple[str, bytes]], bool]:
        """The result of a step. Pages that load their data late get a second look."""
        result = await self._browser_result(follow)
        if result[0] in (UNCHANGED, CHANGED):
            await self._send([["shot", 0.7, 1.5]])
            later = await self._browser_result(follow)
            if later[0] != UNCHANGED:
                return later
        return result

    async def _reach(self, page: Page | None, target: Target, searching: bool) -> tuple[int, int, list[list]]:
        """Screen position of a target and the steps that must come before the click."""
        if not searching:
            return *await self._show(page, target), []
        offset = self._on_page() if page is not None else 0
        x, y = target.center
        # Below this, Chromium's note with the address of a link can cover the text.
        lowest = PAGE_BOTTOM - PAGE_TOP - (4 if x > 660 else 40)
        if offset is not None and 4 <= y - offset <= lowest:
            return x, y - offset + PAGE_TOP, [self._key_op("Escape")]
        await self._close_search()
        if page is None:
            raise StepError("This text is outside the visible part. Scroll to it first.")
        return *await self._show(page, target), []

    def _target(self, number: int) -> tuple[Page, Target]:
        if self.page is not None and number in self.page.targets:
            return self.page, self.page.targets[number]
        if number not in self.numbers:
            raise StepError(f"There is no number {number} on the latest pictures.")
        page, target = self.numbers[number]
        if page is not self.page:
            raise StepError(
                f"Number {number} is on an older picture, not on the page that is open now. "
                "Use a number of the latest picture."
            )
        return page, target

    def _cell(self, target: Target, column: int) -> Target:
        """The place in the row of one number and in the column of another one."""
        _, above = self._target(column)
        return Target("text", above.center[0] - 3, target.center[1] - 3, 7, 7)

    @staticmethod
    def _check_kind(step: dict, target: Target) -> None:
        """Filling in a button would press it."""
        if step["action"] in ("fill", "choose") and target.kind == "check":
            raise StepError(
                f"Number {step['mark']} is a checkbox, a round option or a switch. Nothing was entered. "
                "Use click to change its state."
            )
        if step["action"] == "choose" and target.kind == "date":
            raise StepError(f"Number {step['mark']} is a date or time field. Use fill with value {dates.FORMATS}.")
        if step["action"] in ("fill", "choose") and target.kind in ("button", "link", "row", "menu"):
            kind = {"row": "a row of a list", "menu": "an entry of a menu"}.get(target.kind, f"a {target.kind}")
            raise StepError(
                f"Number {step['mark']} is {kind}, not an input. Nothing was entered. Use the number of the "
                "input. If this is the right place, click it first and look at the new picture."
            )

    def _already_pressed(self, page: Page, button: Target) -> bool:
        """Browser Back can restore a form that was already sent. Refuse the first press there."""
        if page is not self.restored:
            return False
        for picture, old in self.sent:
            if (
                picture.shape == page.picture.shape
                and abs(old.x - button.x) + abs(old.y - button.y) <= 6
                and float(np.mean(screens.differs(picture, page.picture).any(axis=1))) < 0.05
            ):
                self.restored = None
                return True
        return False

    def _scrolled(self, before: np.ndarray) -> tuple[str, list[tuple[str, bytes]], bool]:
        if np.array_equal(before[PAGE_TOP:PAGE_BOTTOM], self.screen[PAGE_TOP:PAGE_BOTTOM]):
            return "nothing more to scroll.", [], False
        offset = self._on_page()
        if offset is None:
            # Beyond the part that was joined, or an inner list.
            self.page = Page(self.screen[PAGE_TOP:PAGE_BOTTOM].copy(), top=PAGE_TOP)
            offset = 0
        if not self._refresh(offset):
            self.page.paste(self.screen, PAGE_BOTTOM - self.page.top, offset)
            self._number(self.page, offset, PAGE_BOTTOM - self.page.top)
        return "scrolled.", [], False

    async def _fill(
        self, page: Page | None, places: list[Target], step: dict, searching: bool, last: bool
    ) -> tuple[str, list[tuple[str, bytes]], bool]:
        value = step.get("value", "")
        field = places[0] if not searching else None
        if searching and page is not None:
            beside = {f.center: f for f in filter(None, (self._field_beside(page, place) for place in places))}
            if len(beside) > 1:
                await self._close_search()
                raise StepError("Several fields have this label. Use the pink number of the field.")
            field = next(iter(beside.values()), None)
        if field is not None and (step["action"] != "fill" or field.kind == "select"):
            x, y, ops = await self._reach(page, field, searching)
            box = Target(field.kind, field.x, y - field.h // 2, field.w, field.h)
            shown = await self._choose(box, step.get("option"), ops)
            return shown or await (self._settled() if last else self._browser_result())
        if step["action"] == "choose":
            await self._send([self._key_op("Escape"), ["shot", 0.1, 0.5]])
            raise StepError("There is no drop-down list beside this text. Use the pink number of the list.")
        if field is None:
            # The search leaves the cursor at the label. Tab goes to the next control.
            ops = [self._key_op("Escape"), self._key_op("Tab"), self._key_op("Ctrl+A"), *self._type_ops(value)]
        else:
            self.filled = page, field
            if field.kind == "date":
                try:
                    moment = self._moment(value)
                    if moment and targets.date_sign(page.picture, field) == "time" and not moment.clock:
                        raise StepError("This field takes a time, HH:MM. Nothing was entered.")
                except StepError:
                    if searching:
                        await self._close_search()
                    raise
                x, y, ops = await self._reach(page, field, searching)
                return await self._fill_date(field, moment, x, y, ops)
            x, y, ops = await self._reach(page, field, searching)
            ops += [self._click_op(x, y), self._key_op("Ctrl+A")]
            ops += self._type_ops(value) if value else [self._key_op("Delete")]
        before = self.screen
        await self._send([*ops, ["shot", 0.2, 0.8]])
        if self._still_selected(before, field and Target("field", x - field.w // 2, y - field.h // 2, field.w, field.h)):
            # The place takes no text, so what Ctrl+A has selected is still there.
            await self._send([self._click_op(*((x, y) if field else REST)), ["shot", 0.2, 0.8]])
            await self._browser_result()
            moment, reason = None, ""
            try:
                moment = dates.parse(value)
            except ValueError as exc:
                reason = f" If this is a date field: {exc}."
            if field and self.page is page and (moment or not value.strip()):  # A date field with a look of its own.
                return await self._fill_date(field, moment, x, y, [])
            raise StepError(
                "Nothing was entered: this place takes no text now. It may be disabled, or it opens a list or "
                f"another input when it is clicked.{reason}"
            )
        text, pictures, document = await self._browser_result()
        if text == UNCHANGED:
            return "typed, but nothing changed. Check the value in the picture.", [], False
        if text == CHANGED:
            return "filled. Check the value in the picture.", [], False
        return text, pictures, document

    def _still_selected(self, before: np.ndarray, field: Target | None) -> bool:
        """Whether the text of the field or of the whole page is selected now. field: its place on the screen."""
        chosen = screens.marked(self.screen) & screens.differs(before, self.screen)
        chosen[:PAGE_TOP], chosen[PAGE_BOTTOM:] = False, False
        if field:
            lines = slice(max(0, field.y - 4), field.y + field.h + 4)
            if np.count_nonzero(chosen[lines, max(0, field.x) : field.x + field.w]) >= 40:
                return True
            chosen[lines] = False
        rows = np.count_nonzero(chosen, axis=1) >= 6
        # One line alone can be the first entry of a list that opens below the field.
        return np.count_nonzero(rows) >= 12 and np.count_nonzero(np.diff(rows.astype(np.int8)) == 1) >= 2

    @staticmethod
    def _moment(value: str) -> dates.Moment | None:
        """The date or time of a step. None for an empty value, which clears the field."""
        try:
            moment = dates.parse(value)
        except ValueError as exc:
            raise StepError(f"{exc}. Nothing was entered.") from None
        if moment is None and value.strip():
            raise StepError(f"This is a date or time field. It takes {dates.FORMATS}. Nothing was entered.")
        return moment

    async def _fill_date(
        self, field: Target, moment: dates.Moment | None, x: int, y: int, ops: list[list]
    ) -> tuple[str, list[tuple[str, bytes]], bool]:
        """Chromium's own date and time fields take single keys and no pasted text, one part after the other.

        x, y: the center of the field on the screen.
        """
        box = Target("date", x - field.w // 2, y - field.h // 2, field.w, field.h)
        part = None
        # A click at the lower left corner goes to the first part, and the arrow does not hide the text.
        for across, down in ((5, box.h - 4), (12, box.h // 2)):
            await self._send([*ops, self._click_op(box.x + across, box.y + down), self._key_op("Delete"), ["shot", 0.1, 0.6]])
            part, ops = targets.date_part(self.screen, box, across if down < box.h - 4 else None), []
            if part:
                break
        if part is None:
            await self._browser_result()
            raise StepError("Nothing was entered: this field takes no input now. It may be disabled.")
        first, with_time = part
        if moment is None:
            others = {"month": 2, "day": 2, "time": 2}.get(first, 1) + 3 * with_time
            pressed, shown = ["Right", "Delete"] * others, "empty"
        else:
            try:
                pressed, shown = dates.keys(moment, *part)
            except ValueError as exc:
                await self._browser_result()
                raise StepError(f"Not entered: {exc}. Its first part is empty now, so fill it again.") from None
        keys = [self._key_op(key) if key in KEYS else ["act", {"type": "key", "keys": [key]}] for key in pressed]
        await self._send([*keys, ["shot", 0.2, 0.8]])
        text, pictures, document = await self._browser_result()
        if text not in (UNCHANGED, CHANGED):
            return text, pictures, document
        order = {"month": " (month/day/year)", "day": " (day/month/year)"}.get(first, "") if moment else ""
        missing = " Its time is still empty: fill it again with the date and the time." if (
            with_time and moment and not moment.clock) else ""
        return f"filled. The field has to read {shown}{order} now. Check it in the picture.{missing}", pictures, document

    async def _choose(self, box: Target, option: int | None, ops: list[list]) -> tuple | None:
        """Open a drop-down list and click an option. Without one, show the options and close it.

        box is the control on the screen. Returns a result only for the second case.
        """
        rows = [] if ops else targets.options(self.screen, box, self.kind)  # It may already be open.
        if not rows:
            await self._send([*ops, self._click_op(box.x + box.w - 9, box.center[1]), ["shot", 0.2, 1.0]])
            rows = targets.options(self.screen, box, self.kind)
        moved, opened = 0, self.screen
        if option is not None and 1 <= option <= len(rows):
            texts = [self.screen[r.y : r.y + r.h, r.x : r.x + r.w].copy() for r in rows]
            moved = self._moved_option(option, texts)
            if not moved:
                self.choices[option] = texts[option - 1]
                seen = self.options[: self.known_options]
                if not any(self._alike(known, texts[option - 1]) > 0.75 for known in seen):
                    self.unseen = self._options_view(rows, self.screen)
                await self._send([self._click_op(*rows[option - 1].center), ["shot", 0.25, 2.0]])
                area = slice(rows[0].y, rows[-1].y + rows[-1].h), slice(rows[0].x, rows[0].x + rows[0].w)
                if targets.options(self.screen, box, self.kind) and screens.similar(opened[area], self.screen[area]) > 0.6:
                    self.choices.pop(option)
                    self.unseen = []
                    picture = self._options_view(rows, self.screen)
                    await self._send([self._key_op("Escape"), ["shot", 0.2, 0.8]])
                    raise StepError(
                        f"Option {option} cannot be chosen: it is the heading of a group, or it is disabled. "
                        "Nothing was chosen.", picture
                    )
                return None
        await self._send([self._key_op("Escape"), ["shot", 0.2, 0.8]])
        if not rows:
            raise StepError("This control did not open a list. Use fill for an input field.")
        picture = self._options_view(rows, opened)
        if moved:
            raise StepError(
                f"Option {option} is another text here than the last time: that text is option {moved} in this list. "
                "The options can depend on the state of the record. Nothing was chosen.", picture
            )
        if option is not None:
            raise StepError(f"There is no option {option}. The list has {len(rows)} options. Nothing was chosen.", picture)
        return (
            f"the list has {len(rows)} options, numbered in the picture. Nothing is chosen yet. Use choose "
            "with the number of the option.", picture, False,
        )

    def _options_view(self, rows: list[Target], opened: np.ndarray) -> list[tuple[str, bytes]]:
        """A picture of the open list with the number of each option. From now on, the model knows them."""
        left, top = min(r.x for r in rows), rows[0].y
        self.options += [opened[r.y : r.y + r.h, r.x : r.x + r.w].copy() for r in rows]
        area = opened[top : rows[-1].y + rows[-1].h, left : max(r.x + r.w for r in rows)]
        area = np.pad(area, ((2, 2), (2, 34), (0, 0)), constant_values=255)
        numbered = {i: Target("row", 2, r.y - top + 2, area.shape[1] - 2, r.h) for i, r in enumerate(rows, 1)}
        return [("Options of this list", screens.encode(targets.draw(area, numbered)))]

    @staticmethod
    def _alike(known: np.ndarray, text: np.ndarray) -> float:
        """How alike two options look, from 0 to 1. A row can start a pixel or two higher than the last time."""
        h, w = min(known.shape[0], text.shape[0]), min(known.shape[1], text.shape[1])
        middle = known[2 : h - 2, 2 : w - 2]
        return max(screens.similar(middle, text[y : y + h - 4, x : x + w - 4]) for y in range(5) for x in range(5))

    def _moved_option(self, option: int, texts: list[np.ndarray]) -> int:
        """The number that the text of an earlier choice has now, 0 if it kept its number or is not here."""
        known = self.choices.pop(option, None)
        if known is None:
            return 0
        scores = [self._alike(known, text) for text in texts]
        best = int(np.argmax(scores))
        return best + 1 if best != option - 1 and scores[best] > max(0.75, scores[option - 1] + 0.15) else 0

    async def _tk_step(
        self, step: dict, last: bool, reading: bool = False
    ) -> tuple[str, list[tuple[str, bytes]], bool]:
        action, before = step["action"], self.screen
        shot = ["shot", 0.2, 1.0]
        if action == "key":
            await self._send([*[self._key_op(step["key"])] * step["amount"], shot])
            result = await self._tk_result(before, last)
            if result[0] == UNCHANGED and step["key"] in ("Left", "Right", "Up", "Down"):
                return f"{UNCHANGED} Keys go to the control with the focus. Tab moves it to the next control.", [], False
            return result
        if "mark" in step:
            page, target = self._target(step["mark"])
            now = self.screen[
                page.top + target.y : page.top + target.y + target.h,
                page.left + target.x : page.left + target.x + target.w,
            ]
            old = page.picture[target.y : target.y + target.h, target.x : target.x + target.w]
            if screens.similar(old, now) < 0.35:
                raise StepError(f"Number {step['mark']} is covered or no longer there. Use the latest picture.")
            if "column" in step:
                target = self._cell(target, step["column"])
            x, y = target.center[0] + page.left, target.center[1] + page.top
        elif action == "fill":
            return await self._fill_here(step["value"], last)
        else:
            _, _, w, h = self._window()
            x, y, target = w // 2, h // 2, None
        if action == "scroll":
            notches = step["amount"] if step["direction"] == "down" else -step["amount"]
            await self._send([*self._wheel_ops(notches, x, y), shot])
            return await self._tk_result(before, last)
        if reading and target.kind not in ("row", "text"):
            raise StepError("This is not a row of a list. read_records only selects rows.")
        if action == "drag":
            if not str(step["to"]).strip().isdigit():
                raise StepError("to has to be a pink number. Nothing was moved.")
            place, goal = self._target(int(step["to"]))
            end = goal.center[0] + place.left, goal.center[1] + place.top
            await self._send([*self._drag_ops((x, y), end), shot])
            return await self._tk_result(before, last)
        if step.get("right"):
            await self._send([self._click_op(x, y, right=True), shot])
            return await self._tk_result(before, last)
        self._check_kind(step, target)
        self.pressed = target.kind in ("button", "menu")
        if self.pressed:
            self.chosen = False
        elif reading or target.kind == "row" or "option" in step:
            self.chosen = True
        if action == "choose" or target.kind == "select":
            box = Target(target.kind, target.x + page.left, target.y + page.top, target.w, target.h)
            try:
                shown = await self._choose(box, step.get("option"), [])
            finally:
                self._see_window()  # The control has the focus now and can look different.
            return shown or await self._tk_result(before, last)
        ops = [self._click_op(x, y, 1 + step.get("double", False))]
        if action == "fill" and target.kind in ("field", "text"):
            if "\n" in step["value"] and target.kind == "field" and target.h <= 48:
                raise StepError("This field takes one line of text.")
            # Ctrl+/ selects the whole text of a Tk input.
            ops.append(["act", ["key", "--clearmodifiers", "ctrl+slash"]])
            ops += self._type_ops(step["value"]) if step["value"] else [self._key_op("Delete")]
        await self._send([*ops, shot])
        text, pictures, document = await self._tk_result(before, last or target.kind == "check")
        if target.kind == "check":
            return self._new_state(text, target), pictures, document
        if action == "fill":
            return "filled. Check the value in the picture.", pictures, document
        if "did not change" in text:
            await self._send([["sleep", 0.5], shot])
            return await self._tk_result(before, last)
        return text, pictures, document


def _without_inputs(mask: np.ndarray, controls) -> None:
    """Ignore the content of input fields, the state of checkboxes and the frame of the active one."""
    for t in controls:
        if t.kind in (*INPUTS, "check"):
            mask[max(0, t.y - 4) : t.y + t.h + 4, max(0, t.x - 4) : t.x + t.w + 4] = False


def _ranges(numbers: list[int]) -> str:
    """Numbers in short: 1-9, 12, 14 ... 30. The last form stands for every second one, or every third."""
    parts, numbers, at = [], sorted(numbers), 0
    while at < len(numbers):
        step = numbers[at + 1] - numbers[at] if at + 1 < len(numbers) else 1
        end = at
        while end + 1 < len(numbers) and numbers[end + 1] - numbers[end] == step:
            end += 1
        if step > 1 and end - at < 4:
            end = at
        first, last = numbers[at], numbers[end]
        parts.append(f"{first}-{last}" if step == 1 and last > first else f"{first}, {first + step} ... {last}" if end > at else str(first))
        at = end + 1
    return ", ".join(parts)
