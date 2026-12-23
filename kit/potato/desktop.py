"""One native-pixel desktop session per task. All I/O stays in the task container."""

import base64
import json
import re
import shlex
import struct
import warnings
from dataclasses import dataclass
from time import monotonic
from typing import TYPE_CHECKING

from harbor.environments.base import BaseEnvironment

from .desktop_http import HTTP_KEYS, MAX_SCREEN_BYTES, HttpDesktop

if TYPE_CHECKING:
    from .visual import VisualFeedback

KEYS = {
    "Enter": "Return",
    "Tab": "Tab",
    "Backspace": "BackSpace",
    "Delete": "Delete",
    "Escape": "Escape",
    "Space": "space",
    "Up": "Up",
    "Down": "Down",
    "Left": "Left",
    "Right": "Right",
    "Home": "Home",
    "End": "End",
    "PageUp": "Prior",
    "PageDown": "Next",
    "Ctrl+A": "ctrl+a",
    "Ctrl+S": "ctrl+s",
    "Ctrl+/": "ctrl+slash",
    "Shift+Tab": "shift+Tab",
}
POINT = {
    "frame_id": {"type": "integer", "minimum": 1},
    "x": {"type": "integer", "minimum": 0},
    "y": {"type": "integer", "minimum": 0},
}
# Not part of the Base64 alphabet. Emitted only after the service acknowledges an action.
HTTP_ACK = "action-ok:"
ACTIONS = {
    "screenshot": ("Capture the screen. No input needed. Returns an image and frame_id.", {}),
    "click": (
        "Left click in the latest screenshot. Use integer pixels from its top left.",
        POINT,
    ),
    "type_text": (
        "Type one line of literal text into the focused field. Check accents afterwards.",
        {"text": {"type": "string", "minLength": 1, "maxLength": 1000}},
    ),
    "press_key": (
        "Press one supported key or shortcut.",
        {"key": {"type": "string", "enum": list(KEYS)}},
    ),
    "scroll": (
        "Scroll at a point inside the target panel on the latest screenshot, in wheel steps.",
        {
            **POINT,
            "direction": {"type": "string", "enum": ["up", "down"]},
            "steps": {"type": "integer", "minimum": 1, "maximum": 10},
        },
    ),
}


@dataclass(frozen=True)
class Frame:
    frame_id: int
    width: int
    height: int

    def caption(self) -> str:
        return f"frame_id={self.frame_id}, {self.width}x{self.height} pixels, origin top left."


def decode_screen(encoded: str) -> tuple[bytes, int, int]:
    if len(encoded) > 4 * ((MAX_SCREEN_BYTES + 2) // 3):
        raise ValueError("Oversize screenshot")
    data = base64.b64decode(encoded, validate=True)
    if (
        not 45 <= len(data) <= MAX_SCREEN_BYTES
        or not data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
        or not data.endswith(b"\x00\x00\x00\x00IEND\xaeB`\x82")
    ):
        raise ValueError("Expected a complete PNG screenshot")
    width, height = struct.unpack_from(">II", data, 16)
    if not (1 <= width <= 8192 and 1 <= height <= 8192 and width * height <= 16_777_216):
        raise ValueError("Invalid screen size")
    return data, width, height


class X11:
    name = "x11"
    actions = tuple(ACTIONS)

    def command(self, name: str, args: dict) -> str:
        if name == "screenshot":
            return (
                "DISPLAY=:99 import -window root -depth 8 png:- "
                f"| head -c {MAX_SCREEN_BYTES + 1} | base64 -w 0"
            )
        if name == "click":
            cmd = ["mousemove", str(args["x"]), str(args["y"]), "click", "1"]
        elif name == "type_text":
            cmd = ["type", "--clearmodifiers", "--delay", "20", "--", args["text"]]
        elif name == "press_key":
            cmd = ["key", "--clearmodifiers", KEYS[args["key"]]]
        elif name == "scroll":
            button = "4" if args["direction"] == "up" else "5"
            cmd = [
                "mousemove",
                str(args["x"]),
                str(args["y"]),
                "click",
                "--repeat",
                str(args["steps"]),
                "--delay",
                "100",
                button,
            ]
        else:
            raise ValueError("Unsupported X11 action")
        return "DISPLAY=:99 LC_ALL=C.UTF-8 " + shlex.join(["xdotool", *cmd])


def argument_error(
    name: str, args: dict, frame: Frame | None, fields: dict, *, multiline: bool
) -> str | None:
    """Reject invalid or stale actions before any command reaches a desktop."""
    if args.keys() != fields.keys():
        return f"Expected arguments: {', '.join(fields) or 'none'}."
    for key, field in fields.items():
        value = args[key]
        if field["type"] == "integer":
            if type(value) is not int or not field["minimum"] <= value <= field.get(
                "maximum", 2**31 - 1
            ):
                return f"Invalid integer for {key}."
        elif not isinstance(value, str) or ("enum" in field and value not in field["enum"]):
            return f"Unsupported {key}."
    if name == "type_text":
        text = args["text"]
        if not text or any(not c.isprintable() and not (multiline and c == "\n") for c in text):
            return "Use printable text. Use press_key for special keys."
        if len(text) > fields["text"]["maxLength"]:
            return f"Expected at most {fields['text']['maxLength']} characters."
    if name != "screenshot" and frame is None:
        return "Call screenshot first."
    if name in ("click", "scroll"):
        if args["frame_id"] != frame.frame_id:
            return f"Stale frame. Latest frame_id is {frame.frame_id}."
        if args["x"] >= frame.width or args["y"] >= frame.height:
            return "Coordinates outside the latest screenshot."
    return None


def desktop_for(instruction: str) -> "Desktop | None":
    x11 = bool(re.search(r"\bDISPLAY=:99(?![\d.])", instruction))
    http = (
        bool(re.search(r"http://gui\.local:8000(?=[/\s`),]|$)", instruction))
        and "/app/.gui_token" in instruction
    )
    if http and x11:
        raise ValueError("Ambiguous desktop instructions")
    if http:
        return Desktop(HttpDesktop(), report="/app/output/answer.json" in instruction)
    return Desktop(X11()) if x11 else None


def definition(name: str, description: str, fields: dict) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": fields,
                "required": list(fields),
                "additionalProperties": False,
            },
        },
    }


# HTTP tasks use this fixed destination instead of giving the model shell access to the token.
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


class Desktop:
    def __init__(self, backend: X11 | HttpDesktop, *, report: bool = False):
        self.backend = backend
        self.specs = ACTIONS.copy()
        if backend.name == "http":
            self.specs["press_key"] = (
                (
                    "Alt+Left goes back in the same tab. Only use Ctrl+W to close a new "
                    "document tab if you can see the original app tab. Verify focus after Tab."
                ),
                {"key": {"type": "string", "enum": list(HTTP_KEYS)}},
            )
            self.specs["type_text"] = (
                "Type literal text into the focused field. Newlines allowed for multiline fields.",
                {"text": {"type": "string", "minLength": 1, "maxLength": 2000}},
            )
        self.frame: Frame | None = None
        self.sequence = 0
        self.actions = backend.actions + (("save_report",) if report else ())
        # None means no report requested. An empty string means no verified write yet.
        self.report_status: str | None = "" if report else None
        self.may_have_opened_tab = False
        self.last_error: tuple[str, str] | None = None
        self.error_count = 0
        self.visual: VisualFeedback | None = None

    def enable_feedback(self, *, targets: bool) -> bool:
        try:
            from .visual import VisualFeedback
        except ImportError as exc:
            if exc.name not in ("cv2", "numpy"):
                raise
            warnings.warn(
                "Visual feedback disabled. Install requirements-gui.txt in the agent environment.",
                RuntimeWarning,
                stacklevel=2,
            )
            return False

        self.visual = VisualFeedback(targets)
        if targets and "click" in self.actions:
            self.specs["click_target"] = (
                (
                    "Click the center of a numbered control on the latest image. Prefer this "
                    "over guessing pixel coordinates. IDs change on every screenshot."
                ),
                {"frame_id": POINT["frame_id"], "target_id": {"type": "integer", "minimum": 1}},
            )
            self.actions = (*self.actions, "click_target")
        return True

    def invalidate(self):
        self.frame = None
        if self.visual:
            self.visual.reset()

    def caption(self) -> str:
        caption = self.frame.caption()
        if self.report_status is not None and self.visual and self.visual.unseen_form:
            caption += (
                " Biểu mẫu mới còn phần khuất bên dưới. Hãy cuộn xuống xem đủ "
                "chứng từ trước khi bấm nút."
            )
        return f"{caption} {self.visual.note}".strip() if self.visual else caption

    def observe(self, name: str, feedback: str | list[dict]) -> int:
        """Screen actions return an image on success and plain text on failure."""
        if name not in self.specs or not isinstance(feedback, str):
            self.last_error = None
            self.error_count = 0
        else:
            error = (name, feedback)
            self.error_count = self.error_count + 1 if error == self.last_error else 1
            self.last_error = error
        return self.error_count

    def definitions(self) -> list[dict]:
        tools = [definition(name, *self.specs[name]) for name in self.actions if name in self.specs]
        if "save_report" in self.actions:
            tools.append(
                definition(
                    "save_report",
                    "Write and read back the requested /app/output/answer.json.",
                    {"report": {"type": "object", "description": "The complete JSON report."}},
                )
            )
        return tools

    async def run(
        self, name: str, args: dict, environment: BaseEnvironment, timeout_sec: int
    ) -> str | bytes:
        if name not in self.actions:
            return "Unsupported desktop action. No command sent."
        if name == "save_report":
            if args.keys() != {"report"} or not isinstance(args["report"], dict):
                return "Expected one report object."
            try:
                payload = json.dumps(args["report"], ensure_ascii=False, allow_nan=False)
                if len(payload.encode()) > 65536:
                    return "Report exceeds 64 KiB."
                command = shlex.join(["python3", "-I", "-c", _SAVE_REPORT, payload])
                result = await environment.exec(command, timeout_sec=timeout_sec)
            except (ValueError, TimeoutError, RuntimeError):
                return "Report could not be confirmed."
            if result.return_code:
                return "Report write failed."
            self.report_status = payload
            return "Report saved and read back."

        # V Swift sometimes echoes output fields as inputs. Capture is always
        # full-screen and never passes any model-supplied arguments to the backend.
        if name == "screenshot":
            args = {}
        if error := argument_error(
            name, args, self.frame, self.specs[name][1], multiline=self.backend.name == "http"
        ):
            return error
        if name == "click_target":
            if args["frame_id"] != self.frame.frame_id:
                return f"Stale frame. Latest frame_id is {self.frame.frame_id}."
            if not self.visual or args["target_id"] > len(self.visual.targets):
                return "No such target on the latest screen. Check IDs or use pixel click."
            x, y = self.visual.targets[args["target_id"] - 1].center
            args = {"frame_id": self.frame.frame_id, "x": int(x), "y": int(y)}
            name = "click"
            if error := argument_error(name, args, self.frame, POINT, multiline=False):
                return error
        if name == "click" and self.visual and self.visual.replay_risk(args["x"], args["y"]):
            return (
                "Possible duplicate submission after browser Back. No click sent. "
                "Use the list link to check saved state. Do not submit this form again."
            )
        if self.report_status is not None and self.visual and self.visual.unseen_form:
            hits_button = name == "click" and any(
                t.kind == "button"
                and t.x <= args["x"] < t.x + t.w
                and t.y <= args["y"] < t.y + t.h
                for t in self.visual.targets
            )
            if hits_button or (name == "press_key" and args["key"] == "Enter"):
                return "No input sent. Scroll down to inspect the rest of the form before submitting."
        if name == "press_key" and args["key"] == "Ctrl+W":
            # A click or Enter can open a new tab. Only the model can verify
            # the original tab is visible. Never repeat a close on lost ACK.
            if not self.may_have_opened_tab:
                return "No new tab action since start or last close. Ctrl+W not sent."
            self.may_have_opened_tab = False
        try:
            capture = self.backend.command("screenshot", {})
            if name == "screenshot":
                command = capture
            else:
                # Native pixels are sent unchanged. Frame IDs are local, never wire fields.
                action = self.backend.command(
                    name, {k: v for k, v in args.items() if k != "frame_id"}
                )
                ack = f"printf '{HTTP_ACK}' && " if self.backend.name == "http" else ""
                # A browser click can launch a PDF viewer. Capturing the blank
                # loading pane makes the next scroll skip the document entirely.
                delay = 1.5 if self.backend.name == "http" and name == "click" else 0.3
                command = f"{action} >/dev/null && {ack}sleep {delay} && {capture}"
        except (KeyError, ValueError):
            return "Unsupported conversion. No command sent."

        # A failed response cannot tell us whether the action was already applied.
        self.frame = None
        acknowledged = False
        deadline = monotonic() + timeout_sec
        try:
            result = await environment.exec(command, timeout_sec=timeout_sec)
            output = (result.stdout or "").strip()
            if self.backend.name == "http" and name != "screenshot" and output.startswith(HTTP_ACK):
                acknowledged = True
                output = output.removeprefix(HTTP_ACK)
            if result.return_code:
                raise ValueError("Desktop command failed")
            image, width, height = decode_screen(output)
            if self.visual and self.backend.name == "http" and name == "click":
                # A loading pane is not evidence. Retry a read, never the action.
                for _ in range(2):
                    remaining = int(deadline - monotonic())
                    if remaining < 2 or not self.visual.looks_empty(image):
                        break
                    result = await environment.exec(f"sleep 1 && {capture}", timeout_sec=remaining)
                    if result.return_code:
                        break
                    image, width, height = decode_screen((result.stdout or "").strip())
        except (ValueError, TimeoutError, RuntimeError):
            self.invalidate()
            if name == "screenshot":
                return "Screenshot unavailable. Check the desktop before continuing."
            if acknowledged:
                return (
                    "Desktop accepted the action but capture failed. Do not resend. "
                    "Take a screenshot and verify the application state."
                )
            return "Outcome unknown. Take a new screenshot and check state before retrying."
        self.sequence += 1
        if name == "click" or (name == "press_key" and args["key"] == "Enter"):
            self.may_have_opened_tab = True
        self.frame = Frame(self.sequence, width, height)
        if self.visual:
            return self.visual.update(image, name, args)
        return image
