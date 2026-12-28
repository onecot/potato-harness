"""Requests to the models: their names, how many are open at once, and one that survives a gateway hang."""

import asyncio
import os
import re
from collections.abc import Callable
from statistics import median
from time import time
from uuid import uuid4

import httpx
from openai import (
    APIConnectionError, APIError, APIStatusError, APITimeoutError, AuthenticationError, InternalServerError,
    RateLimitError,
)
from openai.types.chat import ChatCompletion

from .safety import sendable

# Now and then the gateway never answers a request, mostly one with images, while the same request
# sent again returns in seconds. After this many seconds without an answer, send another copy and
# take whichever answers first. Usual answers are much faster than these limits.
HEDGE_AFTER = {"v-flash": 15, "v-swift": 30, "v-pro": 50}
# A streamed answer shows when it begins, so a hang is noticed sooner and a long answer is not sent twice.
SILENCE = {"v-flash": 13, "v-swift": 15, "v-pro": 22}
# Before the first piece. In 1,328 answers of V Pro it came after 1.7 seconds, and always within 10.
# On a slow day the limit is this many times the usual wait.
FIRST_PIECE = {"v-flash": 8, "v-swift": 9, "v-pro": 10}
SLOWER = 4
FASTEST = 1000  # Tokens per second. No model is that fast: the gateway has kept the answer until its end.
MAX_COPIES = 3
# The gateway of round 2 refuses more than 5 open requests of one task. A copy that was dropped may
# still count for a moment, so one place stays free.
MAX_OPEN = 4
MAX_WAITS = 2  # Of one request that helps the worker, after an error that can pass.
# V Pro thinks longer than this in 1 of 40 calls. It then works through the data by hand, and more
# than half of these calls end at the length limit after 100 seconds, without an answer.
THINK_TOKENS = 5000
WORTH_WAITING = 25  # Seconds that must be left for the answer after waiting for a new minute.
# Seconds of failed tries before the stand-in is asked, and how long it stays at work.
PATIENCE = 45
# After HTTP 429. The next minute helps: of 1,100 waits for V Pro only 5 took more than 62 seconds. If it
# does not, the quota of the day is used up.
LIMIT_PATIENCE = 60
# VNPT API v1.2 §3.8 splits the tokens of each minute between the models, and V Pro gets the fewest. So
# the stand-in can still answer while V Pro is refused. With less than this many seconds left after the
# wait, it does the turn: many tasks ended just before their last changes, after minutes of waiting.
LIMIT_LATE = 180
STAND_IN_SECONDS = 120


THOUGHTS = """Your last answer ended before it gave a result. This is what you thought:
<thinking>
{text}
</thinking>
Do not go through it again. Give the answer that it leads to now, in the form that was asked for. Leave open arithmetic and long lists to code, not to more thinking."""


def listed_models() -> list[str]:
    """The full names that the contest passes in VNPTAI_MODELS."""
    return [name.strip() for name in os.environ.get("VNPTAI_MODELS", "").split(",") if name.strip()]


def model_name(name: str, like: str = "") -> str:
    """The full name of a model for its last part, such as v-pro. Without a listed one it follows like."""
    if "/" in name:
        return name
    for full in listed_models():
        if full.rsplit("/", 1)[-1] == name:
            return full
    return f"{like.rsplit('/', 1)[0]}/{name}" if "/" in like else name


class Gateway:
    """The client of one run, with what all its requests share."""

    def __init__(self, client, model: str):
        self.chat = client.chat
        self.model = model  # The full name of the worker's model.
        self.places = asyncio.Semaphore(MAX_OPEN)
        self.waits: dict[str, list[float]] = {}  # Seconds until the answers of a model began.
        self.streams = True  # False if streamed answers come in one piece at their end.
        self.stream_disabled = False  # True once a refused stream was answered without streaming.

    def heard(self, name: str, answer) -> None:
        """Learn from a complete streamed answer."""
        first, flow = getattr(answer, "first_piece_sec", None), getattr(answer, "flow_sec", None)
        if first is None:
            return
        tokens = getattr(getattr(answer, "usage", None), "completion_tokens", 0) or 0
        if tokens >= 100:
            self.streams = flow > tokens / FASTEST
        if self.streams:
            self.waits.setdefault(name, []).append(first)

    def patience(self, name: str) -> tuple[float, float]:
        """Seconds without a piece of an answer before another copy is sent: before the first piece, and later."""
        if not self.streams:
            return (HEDGE_AFTER.get(name, 60),) * 2
        silence = SILENCE.get(name, 60)
        usual = median(self.waits[name][-9:]) if name in self.waits else 0
        return min(silence, max(FIRST_PIECE.get(name, silence), SLOWER * usual)), silence


class StandIn:
    """The model that does the work while the gateway does not serve the worker's own model."""

    def __init__(self, model: str):
        self.model = model
        self.until = 0.0  # It is asked at once before this time. Not 0 after the first outage.
        self.busy_until = 0.0  # The same for the rest of a minute in which the own model has no tokens left.
        self.day_over = False  # True after a new minute did not help the own model, until it answers again.


def estimated_tokens(text: str) -> float:
    """Tokens of V Pro, within 10 percent on 417 recorded answers. Digits cost the most."""
    return sum(
        1.36 if c.isdigit() else 0 if c.isspace() else 0.28 if c.isascii() and c.isalpha() else 0.6
        for c in text
    )


def thoughts(response) -> list[dict]:
    """The thinking of an answer without a usable result, as a message for the next request."""
    choice = response.choices[0] if response.choices else None
    text = getattr(choice.message, "reasoning_content", None) if choice else None
    if not isinstance(text, str) or not text.strip():
        return []
    return [{"role": "user", "content": THOUGHTS.format(text=text.strip())}]


def time_facts(response) -> dict:
    """What create noted about a request, for the trace."""
    return {name: value for name in ("request_sec", "copied") if (value := getattr(response, name, None))}


def rate_limit_delay(exc, now: float) -> int:
    """Seconds to wait after an HTTP 429."""
    retry_after = exc.response.headers.get("retry-after", "")
    if retry_after.isdecimal():
        return max(1, int(retry_after))
    # VNPT API v1.2 §3.8 resets TPM/RPM every minute; wait past the minute boundary.
    return 60 - int(now) % 60 + 2


def outage_delay(exc: Exception, failures: int) -> int | None:
    """Seconds to wait for a gateway that is down, or None if the same request would fail again.

    VNPT API v1.2 §3.7: 503 is temporary, 500 can be an error of the model. An error without a
    status came in the middle of a streamed answer. HTTP 401 passes too: on 2026-12-28 the gateway lost its
    own key for V Flash for a minute, while V Pro still answered with the key of the team.
    """
    passing = isinstance(exc, APIError) and not isinstance(exc, APIStatusError)
    return min(4 * failures, 20) if passing or isinstance(exc, (AuthenticationError, InternalServerError)) else None


async def create_patiently(client, *, timeout: float, spare: float = 0, **request):
    """Like create, for a single important request: it waits for the next minute after an HTTP 429,
    and for a gateway that is down.

    These waits can take up to spare seconds more than timeout.
    """
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout + spare
    waits = 0
    while True:
        left = end - loop.time()
        try:
            return await create(client, timeout=min(timeout, left), limit=left, **request)
        except APITimeoutError:
            raise
        except APIError as exc:
            waits += 1
            limited = isinstance(exc, RateLimitError)
            delay = rate_limit_delay(exc, time()) if limited else outage_delay(exc, waits)
            if delay is None or waits > (1 if limited else MAX_WAITS):
                raise
            if end - loop.time() - delay < WORTH_WAITING:
                raise
            await asyncio.sleep(delay)


def _stream_refused(error: Exception) -> bool:
    """The gateway may report a bad option as either 400 or 500 (API guide §3.7)."""
    if not isinstance(error, APIStatusError) or error.status_code not in (400, 500):
        return False
    # Read only the error fields. Some responses also echo the entire request.
    body = error.body
    if isinstance(body, dict):
        if isinstance(body.get("error"), dict):
            body = body["error"]
        param = body.get("param")
        if param and param not in ("stream", "stream_options", "stream_options.include_usage"):
            return False
        messages = [body[k] for k in ("message", "detail", "error") if isinstance(body.get(k), str) and body[k]]
        if isinstance(body.get("code"), str) and (param or not messages or "stream" in body["code"].lower()):
            messages.append(body["code"])
    else:
        messages = [body if isinstance(body, str) else str(error)]
        param = None
    # A transport error can mention a stream. Look for an option rejection, not just either word.
    option = r"(?:param(?:eter)?|argument|option|field|tham số)"
    bad = r"(?:invalid|unknown|unsupported|unexpected|wrong|bad|unrecognized)"
    unsupported = r"(?:unsupported|not supported|not allowed|disabled|not implemented|không hỗ trợ)"
    for raw in messages:
        message = re.sub(r"[_-]+", " ", raw.lower()).strip(" .!:")
        if re.search(r"\bstream(?:ing)?\b", message) or param:
            if re.search(rf"\b(?:{unsupported}|does not support|{bad} {option}|{option} không hợp lệ)\b", message):
                return True
        # A bare error code alone is not evidence if the message identifies a different field.
        if re.fullmatch(
            rf"{bad} {option}|{option} (?:is )?(?:invalid|{unsupported}|không hợp lệ)|sai tham số", message
        ):
            return True
    return False


async def create(
    client, *, model: str, timeout: float, limit: float = 0, stream: bool = False,
    think_tokens: int | None = None, **request
):
    """(response, copies sent). timeout covers all copies. Raises the first error if all fail.

    The wait for a place comes before that. Both together take at most limit seconds.
    A streamed answer is stopped, with the finish reason "length", after think_tokens of thinking.
    """
    name = model.rsplit("/", 1)[-1]
    gateway = client if isinstance(client, Gateway) else Gateway(client, model)
    first, later = gateway.patience(name) if stream else (HEDGE_AFTER.get(name, 60),) * 2
    if "messages" in request:
        request["messages"] = sendable(request["messages"])
    loop = asyncio.get_running_loop()
    latest = loop.time() + max(timeout, limit)
    places = None
    if isinstance(client, Gateway):
        model, places = model_name(model, client.model), client.places
        try:
            await asyncio.wait_for(places.acquire(), latest - loop.time())
        except TimeoutError:
            raise _no_answer() from None
    started = loop.time()
    end = min(latest, started + timeout)
    fallback = stream and gateway.stream_disabled
    if fallback:
        stream = request["stream"] = False
    tasks: list[asyncio.Task] = []
    copied: list[dict] = []  # When and why each further copy was sent.
    heard, begun = started, False  # When a copy was sent or a piece of an answer arrived, and which of both.

    def alive() -> None:
        nonlocal heard, begun
        heard, begun = loop.time(), True

    def send() -> asyncio.Task:
        nonlocal heard, begun
        heard, begun = loop.time(), False
        left = max(1, round(end - loop.time()))
        if stream:
            call = _streamed(client, alive, think_tokens, model=model, timeout=left, **request)
        else:
            call = client.chat.completions.create(model=model, timeout=left, **request)
        tasks.append(asyncio.ensure_future(call))
        if places:
            tasks[-1].add_done_callback(lambda _: places.release())
        return tasks[-1]

    pending = {send()}
    error = None
    try:
        while pending:
            now, after = loop.time(), later if begun else first
            again = not fallback and len(tasks) < MAX_COPIES and end - now > after
            full = places is not None and places.locked()  # Then look again a little later.
            wait = max(1 if full else 0.01, heard + after - now) if again else max(1, end - now + 2)
            done, pending = await asyncio.wait(
                pending,
                timeout=max(0, end - now) if fallback else wait,
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in done:
                if task.exception() is None:
                    answer = task.result()
                    if stream:
                        gateway.heard(name, answer)
                    if hasattr(answer, "choices"):
                        answer.request_sec = round(loop.time() - started, 1)
                        answer.copied = copied
                    elif fallback:
                        raise _no_answer()
                    if fallback and answer.choices:
                        gateway.stream_disabled = True
                    return answer, len(tasks)
                error = error or task.exception()
            if done and not pending and stream and len(tasks) < MAX_COPIES and _stream_refused(error):
                # One retry within the original deadline. A long non-streamed answer
                # is silent until complete, so do not send extra copies of it.
                if loop.time() >= end:
                    raise _no_answer()
                if places:
                    try:
                        await asyncio.wait_for(places.acquire(), end - loop.time())
                    except TimeoutError:
                        raise _no_answer() from None
                stream = request["stream"] = False
                fallback, error = True, None
                pending.add(send())
            if done:
                continue  # A failed copy. Another one may still answer.
            if not again:
                raise error or _no_answer()
            if loop.time() - heard >= (later if begun else first) - 0.01 and not (places and places.locked()):
                if places:
                    await places.acquire()  # Free, so this does not wait.
                copied.append({"after_sec": round(loop.time() - started, 1), "begun": begun})
                pending.add(send())
        raise error
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


_REQUEST = httpx.Request("POST", "https://gateway/chat/completions")


def _no_answer() -> APITimeoutError:
    """The error of the client library for a request that got no complete answer in time."""
    return APITimeoutError(_REQUEST)


async def _streamed(
    client, alive: Callable[[], None], think_tokens: int | None, **request
) -> ChatCompletion:
    """The complete answer of a streamed request, in the same form as without streaming."""
    loop = asyncio.get_running_loop()
    started, first = loop.time(), None
    pieces = await client.chat.completions.create(
        stream=True, stream_options={"include_usage": True}, **request
    )
    if hasattr(pieces, "choices"):  # The whole answer, although a stream was asked for.
        return pieces
    answer = {"object": "chat.completion", "usage": None}
    text: dict[str, list[str]] = {"content": [], "reasoning_content": []}
    calls: dict[int, dict] = {}
    finish, thought = None, 0
    async with pieces:
        try:
            async for piece in pieces:
                alive()
                first = first or loop.time()
                for key in ("id", "model", "created"):
                    answer[key] = answer.get(key) or getattr(piece, key, None)
                if piece.usage:
                    answer["usage"] = piece.usage.model_dump()
                for choice in (piece.choices or [])[:1]:
                    finish = choice.finish_reason or finish
                    thought += estimated_tokens(getattr(choice.delta, "reasoning_content", None) or "")
                    for key, parts in text.items():
                        if part := getattr(choice.delta, key, None):
                            parts.append(part)
                    for part in getattr(choice.delta, "tool_calls", None) or []:
                        call = calls.setdefault(
                            part.index, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
                        )
                        call["id"] = call["id"] or part.id or ""
                        if part.function:
                            call["function"]["name"] = call["function"]["name"] or part.function.name or ""
                            call["function"]["arguments"] += part.function.arguments or ""
                if think_tokens and thought > think_tokens and not (finish or calls or text["content"]):
                    finish = "length"
                    break
        except ValueError as exc:  # A part of the stream that is not JSON.
            raise APIConnectionError(message="Broken stream", request=_REQUEST) from exc
    if first is None:  # No stream came at all. Maybe the answer comes in one piece, without streaming.
        whole = await client.chat.completions.create(**request)
        if not hasattr(whole, "choices"):
            raise _no_answer()
        return whole
    if finish is None:  # The connection ended in the middle of the answer.
        raise _no_answer()
    message = {"role": "assistant", "content": "".join(text["content"]) or None}
    if text["reasoning_content"]:
        message["reasoning_content"] = "".join(text["reasoning_content"])
    if calls:
        message["tool_calls"] = [calls[index] for index in sorted(calls)]
        for call in message["tool_calls"]:
            call["id"] = call["id"] or f"call-{uuid4().hex[:12]}"
    answer["choices"] = [{"index": 0, "finish_reason": finish, "logprobs": None, "message": message}]
    answer["first_piece_sec"] = round(first - started, 1)
    answer["flow_sec"] = loop.time() - first
    return ChatCompletion.construct(**answer)
