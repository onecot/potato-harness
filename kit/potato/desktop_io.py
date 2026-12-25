"""Runs short programs of screen actions inside the task container.

The program talks to the HTTP desktop (its token never leaves the container) or to X11 through
xdotool. One program can act, wait until the screen is still, and return several screenshots.
"""

import base64
import json
import shlex
import struct
from dataclasses import dataclass, field

from harbor.environments.base import BaseEnvironment

MAX_SCREEN_BYTES = 4 * 1024 * 1024

# Every line of output is one word and a Base64 payload: "ok" after an acknowledged action,
# "png" for a screenshot. No error text leaves the container.
_RUN = r"""
import base64, http.client, json, os, pathlib, subprocess, sys, time

kind, limit, ops = sys.argv[1], int(sys.argv[2]), json.loads(sys.argv[3])


def say(word, data=b""):
    sys.stdout.write(word + " " + base64.b64encode(data).decode() + "\n")
    sys.stdout.flush()


def call(method, path, body=None):
    client = http.client.HTTPConnection("gui.local", 8000, timeout=40)
    headers = {"Authorization": "Bearer " + token}
    if body is not None:
        headers["Content-Type"] = "application/json"
    client.request(method, path, body, headers)
    answer = client.getresponse()
    data = answer.read(limit + 1)
    client.close()
    if not 200 <= answer.status < 300:
        sys.exit(1)
    return data


def act(action):
    if kind == "http":
        body = json.dumps(action, ensure_ascii=False).encode("utf-8")
        if json.loads(call("POST", "/v1/action", body)).get("ok") is not True:
            sys.exit(1)
    else:
        quiet = subprocess.DEVNULL
        subprocess.run(["xdotool", *action], env=env, check=True, stdout=quiet, stderr=quiet, timeout=60)


def shot():
    if kind == "http":
        return call("GET", "/v1/screenshot")
    command = ["import", "-window", "root", "-depth", "8", "png:-"]
    return subprocess.run(command, env=env, check=True, capture_output=True, timeout=20).stdout


def pixels(png):
    # ImageMagick writes the time into its files. Compare the image data only.
    at, found = 8, []
    while at + 8 <= len(png):
        size = int.from_bytes(png[at:at + 4], "big")
        if png[at + 4:at + 8] == b"IDAT":
            found.append(png[at + 8:at + 8 + size])
        at += size + 12
    return b"".join(found)


def settle(least, most):
    # The screen is still when two captures in a row are the same.
    end = time.monotonic() + most
    time.sleep(least)
    last = shot()
    while time.monotonic() < end:
        time.sleep(0.12)
        now = shot()
        if pixels(now) == pixels(last):
            return now
        last = now
    return last


try:
    env = {**os.environ, "DISPLAY": ":99", "LC_ALL": "C.UTF-8"}
    if kind == "http":
        token = pathlib.Path("/app/.gui_token").read_text().strip()
        if not token:
            sys.exit(1)
    for op, *args in ops:
        if op == "act":
            act(args[0])
            say("ok")
        elif op == "sleep":
            time.sleep(args[0])
        elif op == "shot":
            say("png", settle(*args))
        elif op == "repeat":
            # Repeat an action, such as a wheel turn, until the screen stops changing.
            action, times = args
            before = pixels(shot())
            for _ in range(times):
                act(action)
                image = settle(0.05, 0.8)
                if pixels(image) == before:
                    break
                before = pixels(image)
                say("png", image)
except Exception:
    sys.exit(1)
"""


@dataclass
class Result:
    """What came back. After a failure, acknowledged tells which actions were certainly applied."""

    images: list[bytes] = field(default_factory=list)
    acknowledged: int = 0
    ok: bool = False


def decode_screen(data: bytes) -> bytes:
    if (
        not 45 <= len(data) <= MAX_SCREEN_BYTES
        or not data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
        or not data.endswith(b"\x00\x00\x00\x00IEND\xaeB`\x82")
    ):
        raise ValueError("Expected a complete PNG screenshot")
    width, height = struct.unpack_from(">II", data, 16)
    if not (1 <= width <= 8192 and 1 <= height <= 8192 and width * height <= 16_777_216):
        raise ValueError("Invalid screen size")
    return data


async def run_program(
    kind: str, ops: list[list], environment: BaseEnvironment, timeout_sec: int
) -> Result:
    command = shlex.join(
        ["python3", "-I", "-c", _RUN, kind, str(MAX_SCREEN_BYTES), json.dumps(ops, ensure_ascii=False)]
    )
    result = Result()
    try:
        answer = await environment.exec(command, timeout_sec=timeout_sec)
        for line in (answer.stdout or "").splitlines():
            word, _, data = line.partition(" ")
            if word == "ok":
                result.acknowledged += 1
            elif word == "png":
                result.images.append(decode_screen(base64.b64decode(data, validate=True)))
        result.ok = answer.return_code == 0
    except (ValueError, TimeoutError, RuntimeError):
        result.ok = False
    return result
