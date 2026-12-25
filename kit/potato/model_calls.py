"""One model request that survives a gateway hang."""

import asyncio
from collections.abc import Callable
from time import time

import httpx
from openai import APITimeoutError, RateLimitError
from openai.types.chat import ChatCompletion

# Now and then the gateway never answers a request, mostly one with images, while the same request
# sent again returns in seconds. After this many seconds without an answer, send another copy and
# take whichever answers first. Usual answers are much faster than these limits.
HEDGE_AFTER = {"v-flash": 15, "v-swift": 30, "v-pro": 50}
# A streamed answer shows when it begins, so a hang is noticed sooner and a long answer is not sent twice.
SILENCE = {"v-flash": 13, "v-swift": 15, "v-pro": 22}
MAX_COPIES = 3
# V Pro thinks longer than this in 1 of 40 calls. It then works through the data by hand, and more
# than half of these calls end at the length limit after 100 seconds, without an answer.
THINK_TOKENS = 5000
WORTH_WAITING = 25  # Seconds that must be left for the answer after waiting for a new minute.


THOUGHTS = """You have thought about this long enough and were stopped. Your thinking so far:
<thinking>
{text}
</thinking>
Do not go through it again. Give the answer that it leads to now, in the form that was asked for. Leave open arithmetic and long lists to code, not to more thinking."""


def estimated_tokens(text: str) -> float:
    """Tokens of V Pro, within 10 percent on 417 recorded answers. Digits cost the most."""
    return sum(
        1.36 if c.isdigit() else 0 if c.isspace() else 0.28 if c.isascii() and c.isalpha() else 0.6
        for c in text
    )


def thoughts(response) -> list[dict]:
    """The thinking of an answer that was cut off, as a message for the next request."""
    choice = response.choices[0] if response.choices else None
    text = getattr(choice.message, "reasoning_content", None) if choice else None
    if not isinstance(text, str) or not text.strip() or choice.finish_reason != "length":
        return []
    return [{"role": "user", "content": THOUGHTS.format(text=text.strip())}]


def rate_limit_delay(exc, now: float) -> int:
    """Seconds to wait after an HTTP 429."""
    retry_after = exc.response.headers.get("retry-after", "")
    if retry_after.isdecimal():
        return max(1, int(retry_after))
    # VNPT API v1.2 §3.8 resets TPM/RPM every minute; wait past the minute boundary.
    return 60 - int(now) % 60 + 2


async def create_patiently(client, *, timeout: float, spare: float = 0, **request):
    """Like create, for a single important request: after an HTTP 429 it waits once for the next minute.

    This wait can take up to spare seconds more than timeout.
    """
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout + spare
    try:
        return await create(client, timeout=timeout, **request)
    except RateLimitError as exc:
        delay = rate_limit_delay(exc, time())
        if end - loop.time() - delay < WORTH_WAITING:
            raise
        await asyncio.sleep(delay)
        return await create(client, timeout=min(timeout, end - loop.time()), **request)


async def create(
    client, *, model: str, timeout: float, hedge: bool = True, stream: bool = False,
    think_tokens: int | None = None, **request
):
    """(response, copies sent). timeout covers all copies. Raises the first error if all fail.

    A streamed answer is stopped, with the finish reason "length", after think_tokens of thinking.
    """
    after = (SILENCE if stream else HEDGE_AFTER).get(model.rsplit("/", 1)[-1], 60)
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    tasks: list[asyncio.Task] = []
    heard = loop.time()  # When a copy was sent or a piece of an answer arrived.

    def alive() -> None:
        nonlocal heard
        heard = loop.time()

    def send() -> asyncio.Task:
        alive()
        left = max(1, round(end - loop.time()))
        if stream:
            call = _streamed(client, alive, think_tokens, model=model, timeout=left, **request)
        else:
            call = client.chat.completions.create(model=model, timeout=left, **request)
        tasks.append(asyncio.ensure_future(call))
        return tasks[-1]

    pending = {send()}
    error = None
    try:
        while pending:
            now = loop.time()
            again = hedge and len(tasks) < MAX_COPIES and end - now > after
            done, pending = await asyncio.wait(
                pending,
                timeout=max(0.01, heard + after - now) if again else max(1, end - now + 2),
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in done:
                if task.exception() is None:
                    return task.result(), len(tasks)
                error = error or task.exception()
            if done:
                continue  # A failed copy. Another one may still answer.
            if not again:
                raise error or TimeoutError("No answer from the model in time")
            if loop.time() - heard >= after - 0.01:
                pending.add(send())
        raise error
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def _streamed(
    client, alive: Callable[[], None], think_tokens: int | None, **request
) -> ChatCompletion:
    """The complete answer of a streamed request, in the same form as without streaming."""
    loop = asyncio.get_running_loop()
    started, first = loop.time(), None
    pieces = await client.chat.completions.create(
        stream=True, stream_options={"include_usage": True}, **request
    )
    answer = {"object": "chat.completion", "usage": None}
    text: dict[str, list[str]] = {"content": [], "reasoning_content": []}
    calls: dict[int, dict] = {}
    finish, thought = None, 0
    async with pieces:
        async for piece in pieces:
            alive()
            first = first or loop.time()
            for key in ("id", "model", "created"):
                answer.setdefault(key, getattr(piece, key, None))
            if piece.usage:
                answer["usage"] = piece.usage.model_dump()
            for choice in piece.choices[:1]:
                finish = choice.finish_reason or finish
                thought += estimated_tokens(getattr(choice.delta, "reasoning_content", None) or "")
                for key, parts in text.items():
                    if part := getattr(choice.delta, key, None):
                        parts.append(part)
                for part in choice.delta.tool_calls or []:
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
    if finish is None:  # The connection ended in the middle of the answer.
        raise APITimeoutError(httpx.Request("POST", "https://gateway/chat/completions"))
    message = {"role": "assistant", "content": "".join(text["content"]) or None}
    if text["reasoning_content"]:
        message["reasoning_content"] = "".join(text["reasoning_content"])
    if calls:
        message["tool_calls"] = [calls[index] for index in sorted(calls)]
    answer["choices"] = [{"index": 0, "finish_reason": finish, "logprobs": None, "message": message}]
    answer["first_piece_sec"] = round(first - started, 1)
    return ChatCompletion.construct(**answer)
