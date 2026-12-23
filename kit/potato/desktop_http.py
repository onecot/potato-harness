"""HTTP desktop transport. Never expose the bearer token to the model or host."""

import json
import shlex
from collections.abc import Callable, Mapping

MAX_SCREEN_BYTES = 4 * 1024 * 1024
Encoder = Callable[[dict], dict]
# Verified on the public desktop image with a synthetic form (RESEARCH_V2B.md).
HTTP_KEYS = {
    "Tab": ["Tab"],
    "Enter": ["Enter"],
    "Backspace": ["BackSpace"],
    "Delete": ["Delete"],
    "Escape": ["Escape"],
    "Space": ["space"],
    "Up": ["Up"],
    "Down": ["Down"],
    "Left": ["Left"],
    "Right": ["Right"],
    "Home": ["Home"],
    "End": ["End"],
    "PageUp": ["Page_Up"],
    "PageDown": ["Page_Down"],
    "Ctrl+A": ["ctrl", "a"],
    "Ctrl+S": ["ctrl", "s"],
    "Shift+Tab": ["shift", "Tab"],
    "Alt+Left": ["alt", "Left"],
    "Ctrl+W": ["ctrl", "w"],
}


def scroll_payload(args: dict) -> dict:
    sign = {"up": -1, "down": 1}[args["direction"]]
    return {"type": "scroll", "x": args["x"], "y": args["y"], "dy": sign * args["steps"]}


VERIFIED_ACTIONS: dict[str, Encoder] = {
    "click": lambda a: {"type": "click", "x": a["x"], "y": a["y"]},
    "type_text": lambda a: {"type": "type", "text": a["text"]},
    "press_key": lambda a: {"type": "key", "keys": HTTP_KEYS[a["key"]]},
    "scroll": scroll_payload,
}

# Executed by the container's isolated interpreter. No redirects, proxy or raw response logs.
_REQUEST = """
import base64, http.client, json, pathlib, sys
try:
    token = pathlib.Path('/app/.gui_token').read_text().strip()
    if not token:
        sys.exit(1)
    client = http.client.HTTPConnection('gui.local', 8000, timeout=10)
    headers = {'Authorization': 'Bearer ' + token}
    if len(sys.argv) == 3:
        headers['Content-Type'] = 'application/json'
        client.request('POST', '/v1/action', sys.argv[2].encode('utf-8'), headers)
    else:
        client.request('GET', '/v1/screenshot', headers=headers)
    response = client.getresponse()
    if not 200 <= response.status < 300:
        sys.exit(1)
    if len(sys.argv) == 2:
        data = response.read(int(sys.argv[1]) + 1)
        print(base64.b64encode(data).decode('ascii'))
    elif json.loads(response.read(4096)).get("ok") is not True:
        sys.exit(1)
    client.close()
except Exception:
    sys.exit(1)
"""


class HttpDesktop:
    name = "http"

    def __init__(self, encoders: Mapping[str, Encoder] | None = None):
        self.encoders = dict(VERIFIED_ACTIONS if encoders is None else encoders)
        self.actions = ("screenshot", *self.encoders)

    def command(self, name: str, args: dict) -> str:
        command = ["python3", "-I", "-c", _REQUEST, str(MAX_SCREEN_BYTES)]
        if name != "screenshot":
            payload = self.encoders[name](args)
            command.append(json.dumps(payload, ensure_ascii=False, allow_nan=False))
        return shlex.join(command)
