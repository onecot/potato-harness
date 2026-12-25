"""One model request that survives a gateway hang."""

import asyncio

# Now and then the gateway never answers a request, mostly one with images, while the same request
# sent again returns in seconds. After this many seconds without an answer, send another copy and
# take whichever answers first. Usual answers are much faster than these limits.
HEDGE_AFTER = {"v-flash": 15, "v-swift": 30, "v-pro": 50}
MAX_COPIES = 3


async def create(client, *, model: str, timeout: float, hedge: bool = True, **request):
    """(response, copies sent). timeout covers all copies. Raises the first error if all fail."""
    after = HEDGE_AFTER.get(model.rsplit("/", 1)[-1], 60)
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    tasks: list[asyncio.Task] = []

    def send() -> asyncio.Task:
        left = max(1, round(end - loop.time()))
        call = client.chat.completions.create(model=model, timeout=left, **request)
        tasks.append(asyncio.ensure_future(call))
        return tasks[-1]

    pending = {send()}
    error = None
    try:
        while pending:
            left = end - loop.time()
            again = hedge and len(tasks) < MAX_COPIES and left > after
            done, pending = await asyncio.wait(
                pending,
                timeout=after if again else max(1, left + 2),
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
            pending.add(send())
        raise error
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
