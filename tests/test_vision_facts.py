"""Offline tests for the opt-in document vision facts subcall."""

import json
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from potato.vision import VISION_MODEL, DocumentVision, format_facts_response


def fake_client(content=None, *, error=None):
    create = AsyncMock()
    if error is not None:
        create.side_effect = error
    else:
        response = SimpleNamespace(
            id="vision-1",
            choices=[
                SimpleNamespace(
                    finish_reason="stop",
                    message=SimpleNamespace(
                        content=content
                        if content is not None
                        else json.dumps(
                            {
                                "facts": [
                                    {
                                        "fact": "Amount 100",
                                        "source": "table row 1",
                                        "confidence": "high",
                                    }
                                ],
                                "uncertain": [],
                            }
                        )
                    ),
                )
            ],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5),
        )
        create.return_value = response
    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))
    )
    return client, create


class DocumentVisionTest(IsolatedAsyncioTestCase):
    async def test_exhausted_deadline_skips_call(self):
        client, create = fake_client()
        vision = DocumentVision(client, deadline=10, clock=lambda: 10)
        self.assertIsNone(await vision.facts(b"\x89PNG\r\n\x1a\nbody", "/app/a.png"))
        create.assert_not_awaited()
        self.assertEqual(vision.take_records(), [])

    async def test_remaining_time_bounds_request_timeout(self):
        client, create = fake_client()
        vision = DocumentVision(client, deadline=100, clock=lambda: 92)
        facts = await vision.facts(b"\x89PNG\r\n\x1a\nbody", "/app/a.png")
        self.assertEqual(create.await_args.kwargs["model"], VISION_MODEL)
        self.assertEqual(create.await_args.kwargs["timeout"], 8)
        self.assertIn("Amount 100", facts)
        records = vision.take_records()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["facts"], facts)
        self.assertEqual(records[0]["error"], None)

    async def test_failure_is_cached_and_does_not_retry_identical_content(self):
        client, create = fake_client(error=RuntimeError("gateway down"))
        vision = DocumentVision(client, deadline=100, clock=lambda: 0)
        self.assertIsNone(await vision.facts(b"\x89PNG\r\n\x1a\nbody", "/app/a.png"))
        self.assertIsNone(await vision.facts(b"\x89PNG\r\n\x1a\nbody", "/app/b.png"))
        self.assertEqual(create.await_count, 1)
        self.assertEqual(vision.take_records(), [])

    async def test_malformed_response_is_recorded_as_failed_subcall(self):
        client, _ = fake_client(content="not json")
        vision = DocumentVision(client, deadline=100, clock=lambda: 0)
        self.assertIsNone(await vision.facts(b"\x89PNG\r\n\x1a\nbody", "/app/a.png"))
        records = vision.take_records()
        self.assertEqual(len(records), 1)
        self.assertIn(records[0]["error"], ("ValueError", "JSONDecodeError"))

    def test_facts_are_bounded_and_keep_source_and_uncertainty(self):
        raw = json.dumps(
            {
                "facts": [
                    {"fact": "x" * 500, "source": "header", "confidence": "low"}
                    for _ in range(10)
                ],
                "uncertain": ["blurred " + "y" * 300],
            }
        )
        text = format_facts_response(raw)
        self.assertLessEqual(len(text), 1200)
        payload = json.loads(text)
        self.assertEqual(payload["source"], "vision_facts")
        self.assertTrue(payload["facts"])
        self.assertEqual(payload["facts"][0]["source"], "header")
