"""What keeps a run alive when a part of the harness breaks. An error that reaches Harbor means 0 points."""

import json
import traceback
from pathlib import Path

MAX_BROKEN_TURNS = 8  # Of one run. A part that breaks every turn would only use up tokens.


def place_of(exc: BaseException) -> str:
    """Type and code line of an error. Its text stays out, it can hold data of the task."""
    frames = traceback.extract_tb(exc.__traceback__)
    own = [frame for frame in frames if Path(frame.filename).parent == Path(__file__).parent]
    if not frames:
        return type(exc).__name__
    frame = (own or frames)[-1]
    return f"{type(exc).__name__} at {Path(frame.filename).name}:{frame.lineno}"


def sendable(value):
    """The same messages without halves of a surrogate pair. JSON gives them for a file name in an old encoding.

    One of them would make the whole request fail, also every later one.
    """
    text = json.dumps(value, ensure_ascii=False)
    try:
        text.encode()
    except UnicodeEncodeError:
        return json.loads(text.encode("utf-16", "surrogatepass").decode("utf-16", "replace"))
    return value


class Shield:
    """Runs the optional help around the worker. An error in it costs the help, never the run."""

    def __init__(self, on: bool):
        self.on = on  # Off in experiments, so that errors show.
        self.places: list[str] = []
        self.broken_turns = 0

    def note(self, exc: Exception) -> bool:
        """Record an error. False if it has to end the run."""
        if self.on:
            self.places.append(place_of(exc))
        return self.on

    def turn_may_go_on(self, exc: Exception) -> bool:
        self.broken_turns += 1
        return self.note(exc) and self.broken_turns <= MAX_BROKEN_TURNS

    def run(self, default, work, *args, **more):
        try:
            return work(*args, **more)
        except Exception as exc:  # noqa: BLE001 - optional help
            if not self.note(exc):
                raise
            return default

    async def wait(self, default, work):
        try:
            return await work
        except Exception as exc:  # noqa: BLE001 - optional help
            if not self.note(exc):
                raise
            return default
