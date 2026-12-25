"""Run from kit/ with python -m unittest discover -s ../tests."""

import asyncio
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from potato import model_calls


class HedgeTest(IsolatedAsyncioTestCase):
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
            with self.assertRaises(TimeoutError):
                await self.ask(self.client(*[(60, "x")] * 3), timeout=0.1)
        self.assertEqual((len(self.sent), len(self.cancelled)), (3, 3))

    async def test_hedge_can_be_switched_off(self):
        client = self.client((0.12, "a"))
        self.assertEqual(await self.ask(client, hedge=False), ("a", 1))
