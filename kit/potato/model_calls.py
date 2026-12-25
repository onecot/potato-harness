"""One model request that survives a gateway hang."""

import asyncio
from collections.abc import Callable

import httpx
from openai import APITimeoutError
from openai.types.chat import ChatCompletion

# Now and then the gateway never answers a request, mostly one with images, while the same request
# sent again returns in seconds. After this many seconds without an answer, send another copy and
# take whichever answers first. Usual answers are much faster than these limits.
HEDGE_AFTER = {"v-flash": 15, "v-swift": 30, "v-pro": 50}
# A streamed answer shows when it begins, so a hang is noticed sooner and a long answer is not sent twice.
SILENCE = {"v-flash": 13, "v-swift": 15, "v-pro": 22}
MAX_COPIES = 3


async def create(
    client, *, model: str, timeout: float, hedge: bool = True, stream: bool = False, **request
):
    """(response, copies sent). timeout covers all copies. Raises the first error if all fail."""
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
            call = _streamed(client, alive, model=model, timeout=left, **request)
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


async def _streamed(client, alive: Callable[[], None], **request) -> ChatCompletion:
    """The complete answer of a streamed request, in the same form as without streaming."""
    loop = asyncio.get_running_loop()
    started, first = loop.time(), None
    pieces = await client.chat.completions.create(
        stream=True, stream_options={"include_usage": True}, **request
    )
    answer = {"object": "chat.completion", "usage": None}
    text: dict[str, list[str]] = {"content": [], "reasoning_content": []}
    calls: dict[int, dict] = {}
    finish = None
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
