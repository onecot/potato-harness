"""Run from kit/ with python -m unittest discover -s ../tests."""

import asyncio
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

import httpx
from openai import APIConnectionError, APIError, APITimeoutError, BadRequestError, InternalServerError, RateLimitError
from openai.types.chat import ChatCompletionChunk
from potato import model_calls


class FakeGateway:
    def setUp(self):
        self.sent, self.cancelled = [], []
        limits = patch.dict(model_calls.HEDGE_AFTER, {"v-flash": 0.05})
        limits.start()
        self.addCleanup(limits.stop)

    def client(self, *plans):
        """Each plan is (seconds, answer or exception) for one copy of the request."""

        async def create(**request):
            number = len(self.sent)
            self.sent.append(request)
            seconds, answer = plans[number]
            try:
                await asyncio.sleep(seconds)
            except asyncio.CancelledError:
                self.cancelled.append(number)
                raise
            if isinstance(answer, Exception):
                raise answer
            return answer

        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


class HedgeTest(FakeGateway, IsolatedAsyncioTestCase):
    def ask(self, client, timeout=5, **more):
        return model_calls.create(
            client, model="x/v-flash", timeout=timeout, max_tokens=7, **more
        )

    async def test_a_quick_answer_needs_one_request(self):
        self.assertEqual(await self.ask(self.client((0, "a"))), ("a", 1))
        self.assertEqual(self.sent, [{"model": "x/v-flash", "timeout": 5, "max_tokens": 7}])

    async def test_a_hanging_request_is_sent_again_and_dropped(self):
        client = self.client((60, "late"), (0, "b"))
        self.assertEqual(await self.ask(client), ("b", 2))
        self.assertEqual(self.sent[1]["max_tokens"], 7)
        self.assertEqual(self.cancelled, [0])

    async def test_the_first_request_can_still_win(self):
        client = self.client((0.12, "a"), (60, "b"), (60, "c"))
        self.assertEqual((await self.ask(client))[0], "a")
        self.assertIn(1, self.cancelled)

    async def test_an_error_is_raised_at_once_without_copies(self):
        with self.assertRaises(ValueError):
            await self.ask(self.client((0, ValueError("bad"))))
        self.assertEqual(len(self.sent), 1)

    async def test_a_failed_copy_does_not_stop_the_first(self):
        client = self.client((0.2, "a"), (0, ValueError("429")), (60, "c"))
        self.assertEqual((await self.ask(client))[0], "a")

    async def test_all_copies_share_the_time_limit(self):
        with patch.dict(model_calls.HEDGE_AFTER, {"v-flash": 0.01}):
            with self.assertRaises(APITimeoutError):
                await self.ask(self.client(*[(60, "x")] * 3), timeout=0.1)
        self.assertEqual((len(self.sent), len(self.cancelled)), (3, 3))


class PatienceTest(FakeGateway, IsolatedAsyncioTestCase):
    async def ask(self, client, timeout, **more):
        return await model_calls.create_patiently(client, model="x/v-flash", timeout=timeout, **more)

    def busy(self):
        request = httpx.Request("POST", "https://example.invalid")
        response = httpx.Response(429, headers={"retry-after": "1"}, request=request)
        return RateLimitError("busy", response=response, body=None)

    async def test_a_full_minute_is_waited_for_once(self):
        self.assertEqual(await self.ask(self.client((0, self.busy()), (0, "a")), timeout=60), ("a", 1))
        self.assertEqual(len(self.sent), 2)
        self.sent.clear()
        with self.assertRaises(RateLimitError):
            await self.ask(self.client((0, self.busy()), (0, self.busy())), timeout=60)

    async def test_without_time_the_error_comes_at_once(self):
        with self.assertRaises(RateLimitError):
            await self.ask(self.client((0, self.busy()), (0, "a")), timeout=20)
        self.assertEqual(len(self.sent), 1)

    async def test_spare_time_is_for_waiting_only(self):
        client = self.client((0, self.busy()), (0, "a"))
        self.assertEqual(await self.ask(client, timeout=20, spare=30), ("a", 1))
        self.assertEqual([request["timeout"] for request in self.sent], [20, 20])

    async def test_a_gateway_that_is_down_is_asked_twice_more(self):
        response = httpx.Response(503, request=httpx.Request("POST", "https://example.invalid"))
        down = (0, InternalServerError("down", response=response, body=None))
        with patch.object(model_calls, "outage_delay", return_value=0):
            self.assertEqual(await self.ask(self.client(down, down, (0, "a")), timeout=60), ("a", 1))
            self.sent.clear()
            with self.assertRaises(InternalServerError):
                await self.ask(self.client(down, down, down, (0, "a")), timeout=60)

    def test_an_outage_is_waited_for_longer_each_time(self):
        request = httpx.Request("POST", "https://example.invalid")
        lost = APIConnectionError(request=request)
        self.assertEqual([model_calls.outage_delay(lost, n) for n in (1, 2, 5, 9)], [4, 8, 20, 20])
        # The gateway reports an error in the middle of a streamed answer without a status.
        self.assertEqual(model_calls.outage_delay(APIError("upstream", request=request, body=None), 1), 4)
        wrong = BadRequestError("too long", response=httpx.Response(400, request=request), body=None)
        self.assertIsNone(model_calls.outage_delay(wrong, 1))


class GatewayTest(FakeGateway, IsolatedAsyncioTestCase):
    """What all requests of one run share."""

    def setUp(self):
        super().setUp()
        self.open = self.most = 0

    def gateway(self, *seconds, last=0.0):
        """seconds: how long each request takes, in the order of sending; last for all others."""

        async def create(**request):
            number = len(self.sent)
            self.sent.append(request)
            self.open += 1
            self.most = max(self.most, self.open)
            try:
                await asyncio.sleep(seconds[number] if number < len(seconds) else last)
            finally:
                self.open -= 1
            return "a"

        api = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        return model_calls.Gateway(api, "x/v-flash")

    def ask(self, gateway, timeout=5, **more):
        return model_calls.create(gateway, **{"model": "v-swift", "timeout": timeout, **more})

    async def assert_all_places_free(self, gateway):
        for _ in range(model_calls.MAX_OPEN):
            self.assertFalse(gateway.places.locked())
            await gateway.places.acquire()
        self.assertTrue(gateway.places.locked())

    async def test_the_limit_on_open_requests_is_never_passed(self):
        gateway = self.gateway(last=0.02)
        answers = await asyncio.gather(*[self.ask(gateway) for _ in range(9)])
        self.assertEqual(answers, [("a", 1)] * 9)
        self.assertEqual(self.most, model_calls.MAX_OPEN)
        await self.assert_all_places_free(gateway)

    async def test_the_wait_for_a_place_has_its_own_limit(self):
        gateway = self.gateway(*[0.3] * 4)
        first = [asyncio.ensure_future(self.ask(gateway)) for _ in range(4)]
        await asyncio.sleep(0.01)
        with self.assertRaises(APITimeoutError):
            await self.ask(gateway, timeout=0.1)
        self.assertEqual(await self.ask(gateway, timeout=0.1, limit=2), ("a", 1))
        await asyncio.gather(*first)
        self.assertEqual(len(self.sent), 5)
        await self.assert_all_places_free(gateway)

    async def test_a_copy_needs_a_free_place(self):
        gateway = self.gateway(*[0.3] * 4)
        answers = await asyncio.gather(*[self.ask(gateway, model="v-flash") for _ in range(4)])
        self.assertEqual(answers, [("a", 1)] * 4)
        self.sent.clear()
        gateway = self.gateway(60, last=0)
        self.assertEqual(await self.ask(gateway, model="v-flash"), ("a", 2))
        await self.assert_all_places_free(gateway)

    async def test_names_come_from_the_list_of_the_contest(self):
        gateway = self.gateway()
        with patch.dict("os.environ", VNPTAI_MODELS="c/v-flash, c/v-swift"):
            await self.ask(gateway)
            await self.ask(gateway, model="d/v-pro")
        with patch.dict("os.environ", VNPTAI_MODELS=""):
            await self.ask(gateway)
        self.assertEqual([request["model"] for request in self.sent], ["c/v-swift", "d/v-pro", "x/v-swift"])


def piece(finish=None, usage=None, **delta) -> ChatCompletionChunk:
    choices = [] if usage else [{"index": 0, "delta": delta, "finish_reason": finish}]
    return ChatCompletionChunk.model_validate(
        {"id": "r1", "object": "chat.completion.chunk", "created": 5, "model": "m", "choices": choices, "usage": usage}
    )


def call(index, arguments, **more) -> dict:
    return {"index": index, "function": {"arguments": arguments, **({"name": more["name"]} if more else {})}, **(
        {"id": more["id"], "type": "function"} if more else {}
    )}


class Pieces:
    """An open answer of the gateway. Each entry is (seconds before it, piece)."""

    def __init__(self, entries):
        self.entries = entries
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *error):
        self.closed = True

    async def __aiter__(self):
        for seconds, entry in self.entries:
            await asyncio.sleep(seconds)
            yield entry


class StreamFallbackTest(FakeGateway, IsolatedAsyncioTestCase):
    def refused(self, status, message):
        response = httpx.Response(status, request=httpx.Request("POST", "https://example.invalid"))
        kind = BadRequestError if status == 400 else InternalServerError
        return kind(message, response=response, body={"message": message})

    def ask(self, gateway, **overrides):
        params = dict(model="x/v-pro", timeout=4, stream=True, max_tokens=12288, think_tokens=5000,
                      messages=[{"role": "user", "content": "hello"}])
        return model_calls.create(gateway, **{**params, **overrides})

    async def test_only_a_successful_retry_changes_the_mode_for_this_run(self):
        ok = SimpleNamespace(choices=[object()])
        for status, message in [(400, "stream is not supported"), (500, "unsupported stream_options"),
                                (400, "invalid parameter"), (500, "tham số không hợp lệ")]:
            with self.subTest(status=status, message=message):
                self.sent.clear()
                client = self.client((0, self.refused(status, message)), (0, ok), (0, ok),
                                     (0, Pieces([(0, piece(finish="stop"))])))
                gateway = model_calls.Gateway(client, "x/v-pro")
                self.assertEqual(await self.ask(gateway), (ok, 2))
                self.assertEqual(await self.ask(gateway), (ok, 1))
                await self.ask(model_calls.Gateway(client, "x/v-pro"))
                self.assertEqual([r["stream"] for r in self.sent], [True, False, False, True])
                initial = {k: v for k, v in self.sent[0].items() if k != "stream_options"}
                self.assertEqual(self.sent[1], {**initial, "stream": False})
                self.assertEqual(self.sent[1], self.sent[2])

    async def test_unrelated_errors_still_reach_the_caller(self):
        for status, message in [(400, "context too long"), (400, "invalid parameter: image"),
                                (400, "invalid parameter: reasoning_effort"),
                                (500, "upstream stream closed unexpectedly"), (500, "error while streaming"),
                                (500, "unexpected end of stream"), (500, "bad gateway while streaming"),
                                (500, "unexpected EOF while streaming"), (500, "invalid response from stream"),
                                (500, "bad response while streaming"),
                                (500, "upstream connection failed"), (503, "stream unavailable")]:
            with self.subTest(status=status, message=message):
                self.sent.clear()
                error = self.refused(status, message)
                with self.assertRaises(type(error)) as caught:
                    await self.ask(self.client((0, error)))
                self.assertIs(caught.exception, error)
                self.assertEqual(len(self.sent), 1)

    def test_refusal_reads_the_error_fields_without_the_echoed_request(self):
        error = self.refused(400, "Error code: 400")
        for body in ({"detail": "stream is not supported for messages"},
                     {"message": "Error code: 400", "code": "unsupported_parameter", "param": "stream"},
                     {"message": "Error code: 500", "detail": "streaming is disabled"},
                     {"message": "invalid parameter", "code": "400"},
                     {"message": "stream_options include_usage tokens not supported"},
                     {"error": {"message": "Unsupported parameter", "param": "stream"}}):
            error.body = body
            self.assertTrue(model_calls._stream_refused(error))
        error.body = {"param": "temperature", "message": "invalid parameter", "request": {"stream": True}}
        self.assertFalse(model_calls._stream_refused(error))
        error.body = {"message": "invalid parameter: temperature", "code": "invalid_parameter"}
        self.assertFalse(model_calls._stream_refused(error))

    async def test_retry_cannot_exceed_the_total_copy_limit(self):
        error = self.refused(500, "stream unsupported")
        gateway = model_calls.Gateway(self.client(*[(0.14, error)] * model_calls.MAX_COPIES), "x/v-pro")
        with patch.dict(model_calls.SILENCE, {"v-pro": 0.01}):
            with self.assertRaises(InternalServerError):
                await self.ask(gateway)
        self.assertEqual(len(self.sent), model_calls.MAX_COPIES)
        self.assertEqual(gateway.places._value, model_calls.MAX_OPEN)

    async def test_failed_probe_does_not_disable_streaming_or_leak_a_place(self):
        original = self.refused(500, "invalid parameter")
        fail = self.refused(400, "bad picture")
        client = self.client((0, original), (0, fail), (0, Pieces([(0, piece(finish="stop"))])))
        gateway = model_calls.Gateway(client, "x/v-pro")
        with self.assertRaises(BadRequestError) as caught:
            await self.ask(gateway)
        self.assertIs(caught.exception, fail)
        await self.ask(gateway)
        self.assertEqual([r["stream"] for r in self.sent], [True, False, True])
        self.assertEqual(gateway.places._value, model_calls.MAX_OPEN)

    async def test_silent_retry_has_no_extra_copies_or_time(self):
        client = self.client((0, self.refused(400, "stream unsupported")), (1, "late"))
        gateway = model_calls.Gateway(client, "x/v-pro")
        with patch.dict(model_calls.HEDGE_AFTER, {"v-pro": 0.01}):
            with self.assertRaises(APITimeoutError):
                await self.ask(gateway, timeout=0.1)
        self.assertEqual(self.cancelled, [1])
        self.assertFalse(gateway.stream_disabled)
        self.assertEqual(gateway.places._value, model_calls.MAX_OPEN)


class StreamTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.sent = []
        for limits in patch.dict(model_calls.SILENCE, {"v-flash": 0.2}), patch.dict(model_calls.FIRST_PIECE, {"v-flash": 0.1}):
            limits.start()
            self.addCleanup(limits.stop)

    async def ask(self, *answers, **more):
        async def create(**request):
            self.sent.append(request)
            return answers[len(self.sent) - 1]

        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        return await model_calls.create(
            client, **{"model": "x/v-flash", "timeout": 5, "stream": True, "max_tokens": 7, **more}
        )

    async def test_the_pieces_become_one_normal_answer(self):
        usage = {"prompt_tokens": 9, "completion_tokens": 4, "total_tokens": 13}
        answer, copies = await self.ask(Pieces([
            (0, piece(role="assistant", reasoning_content="think ")),
            (0, piece(reasoning_content="more")),
            (0, piece(content="Xin ")),
            (0, piece(content="chào")),
            (0, piece(tool_calls=[call(0, "", id="c1", name="run_python")])),
            (0, piece(tool_calls=[call(0, '{"code": "a')])),
            (0, piece(tool_calls=[call(1, "{}", id="c2", name="look")])),
            (0, piece(tool_calls=[call(0, '\\n"}')])),
            (0, piece(finish="tool_calls")),
            (0, piece(usage=usage)),
        ]))
        self.assertEqual(copies, 1)
        self.assertEqual((answer.id, answer.usage.total_tokens), ("r1", 13))
        message = answer.choices[0].message
        self.assertEqual((message.content, message.reasoning_content), ("Xin chào", "think more"))
        self.assertEqual(
            [(c.id, c.function.name, c.function.arguments) for c in message.tool_calls],
            [("c1", "run_python", '{"code": "a\\n"}'), ("c2", "look", "{}")],
        )
        self.assertEqual(answer.choices[0].finish_reason, "tool_calls")
        self.assertEqual(self.sent[0]["stream_options"], {"include_usage": True})

    async def test_long_thinking_is_stopped_and_given_back(self):
        words = [(0, piece(reasoning_content="row ")) for _ in range(9)]
        endless = Pieces(words)
        answer, _ = await self.ask(endless, think_tokens=2)
        self.assertEqual((answer.choices[0].finish_reason, answer.usage), ("length", None))
        self.assertTrue(endless.closed)
        self.assertNotIn("think_tokens", self.sent[0])
        [message] = model_calls.thoughts(answer)
        self.assertEqual(message["role"], "user")
        self.assertIn("<thinking>\nrow row row\n</thinking>", message["content"])
        self.sent.clear()
        begun = Pieces([(0, piece(content="It is")), *words, (0, piece(finish="stop"))])
        answer, _ = await self.ask(begun, think_tokens=2)
        self.assertEqual(answer.choices[0].finish_reason, "stop")
        answer.choices[0].message.reasoning_content = " "
        self.assertEqual(model_calls.thoughts(answer), [])

    async def test_a_long_answer_that_keeps_coming_is_not_sent_twice(self):
        words = [(0.05, piece(content="a")) for _ in range(12)]
        answer, copies = await self.ask(Pieces([*words, (0, piece(finish="stop"))]))
        self.assertEqual((answer.choices[0].message.content, copies), ("a" * 12, 1))

    async def test_silence_sends_another_copy(self):
        silent = Pieces([(60, piece(content="late"))])
        answer, copies = await self.ask(silent, Pieces([(0, piece(content="b")), (0, piece(finish="stop"))]))
        self.assertEqual((answer.choices[0].message.content, copies), ("b", 2))
        self.assertTrue(silent.closed)
        self.assertEqual(answer.copied, [{"after_sec": 0.1, "begun": False}])

    async def test_an_answer_that_has_begun_gets_more_time(self):
        slow = Pieces([(0, piece(content="a")), (0.15, piece(content="b")), (0, piece(finish="stop"))])
        answer, copies = await self.ask(slow)
        self.assertEqual((answer.choices[0].message.content, copies), ("ab", 1))
        self.sent.clear()
        stuck = Pieces([(0, piece(content="a")), (60, piece(content="late"))])
        answer, copies = await self.ask(stuck, Pieces([(0, piece(content="b")), (0, piece(finish="stop"))]))
        self.assertEqual((answer.choices[0].message.content, copies), ("b", 2))
        self.assertEqual(answer.copied, [{"after_sec": 0.2, "begun": True}])

    async def test_an_answer_that_flows_too_long_is_a_timeout_of_the_request_only(self):
        endless = Pieces([(0.05, piece(content="a")) for _ in range(200)])
        with self.assertRaises(APITimeoutError):  # A plain TimeoutError would end the run.
            await self.ask(endless, timeout=0.1)
        self.assertTrue(endless.closed)

    async def test_an_answer_that_breaks_off_is_an_error(self):
        with self.assertRaises(APITimeoutError):
            await self.ask(Pieces([(0, piece(content="half"))]))

class PatienceForStreamsTest(TestCase):
    def setUp(self):
        self.gateway = model_calls.Gateway(SimpleNamespace(chat=None), "x/v-pro")

    def answer(self, first: float, flow: float, tokens: int = 400) -> None:
        usage = SimpleNamespace(completion_tokens=tokens)
        self.gateway.heard("v-pro", SimpleNamespace(first_piece_sec=first, flow_sec=flow, usage=usage))

    def test_a_slow_day_gets_more_time_before_the_first_piece(self):
        self.assertEqual(self.gateway.patience("v-pro"), (10, 22))
        for first in 1.5, 2.5, 9.0:
            self.answer(first, 4)
        self.assertEqual(self.gateway.patience("v-pro"), (10, 22))  # 4 * 2.5
        for first in 4.0, 4.5, 5.0:
            self.answer(first, 9)
        self.assertEqual(self.gateway.patience("v-pro"), (17, 22))
        for _ in range(9):
            self.answer(8.0, 9)
        self.assertEqual(self.gateway.patience("v-pro"), (22, 22))
        self.assertEqual(self.gateway.patience("v-flash"), (8, 13))
        self.assertEqual(self.gateway.patience("other"), (60, 60))

    def test_a_gateway_that_keeps_answers_until_their_end(self):
        self.answer(21.0, 0.05)
        self.assertEqual(self.gateway.patience("v-pro"), (50, 50))
        self.answer(5.0, 0.02, tokens=30)  # Too short to tell.
        self.assertEqual(self.gateway.patience("v-pro"), (50, 50))
        self.answer(2.0, 3)
        self.assertEqual(self.gateway.patience("v-pro"), (10, 22))
