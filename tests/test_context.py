"""Request history must stay paired even when old tool outputs are compacted."""

import json
from copy import deepcopy
from unittest import TestCase

from potato.context import RECENT_PAIRS, request_messages


class ContextTest(TestCase):
    def setUp(self):
        self.history = [
            {"role": "system", "content": "Work in the container."},
            {"role": "user", "content": "Read the files."},
        ]

    def add_pair(self, content):
        call_id = str(len(self.history))
        self.history.extend(
            [
                {"role": "assistant", "tool_calls": [{"id": call_id}]},
                {"role": "tool", "tool_call_id": call_id, "content": content},
            ]
        )

    def test_report_reminder_is_scoped_to_http_and_does_not_accumulate(self):
        for _ in range(8):
            self.add_call({}, [{"type": "text", "text": "screen"}], "screenshot")
        before = deepcopy(self.history)
        options = {"desktop": True, "browser": True}
        pending = request_messages(self.history, 12, report_status="", **options)
        self.assertIn("save_report", pending[-1]["content"][-1]["text"])
        saved = request_messages(self.history, 3, report_status='{"items":[7]}', **options)
        self.assertIn('{"items":[7]}', saved[-1]["content"][-1]["text"])
        self.assertEqual(request_messages(self.history, 12, **options)[-1], before[-1])
        self.assertEqual(self.history, before)

    def test_preserves_originals_and_shortens_only_old_results(self):
        for index in range(RECENT_PAIRS + 1):
            self.add_pair(
                json.dumps(
                    {
                        "return_code": 1,
                        "stdout": f"start{index}" + "x" * 1200 + "end",
                        "stderr": "File not found",
                    }
                )
            )
        before = deepcopy(self.history)
        messages = request_messages(self.history, 14)
        self.assertEqual(self.history, before)
        self.assertIn("14 calls left", messages[0]["content"])
        self.assertEqual(messages[1:3], before[1:3])
        short = json.loads(messages[3]["content"])
        self.assertEqual(short["return_code"], 1)
        self.assertEqual(short["stderr"], "File not found")
        self.assertTrue(short["stdout"].startswith("start"))
        self.assertTrue(short["stdout"].endswith("end"))
        self.assertLess(len(short["stdout"]), 500)
        self.assertEqual(messages[4:], before[4:])
        for i in range(2, len(messages), 2):
            self.assertEqual(messages[i]["tool_calls"][0]["id"], messages[i + 1]["tool_call_id"])

    def test_old_web_results_drop_inline_pages(self):
        for result in (
            {"source": "web_get", "count": 1, "result_path": "/tmp/b.json",
             "pages": [{"text": "x" * 3000}], "usage": "load it"},
            {"source": "web_get", "data_path": "/tmp/p.json", "text": "x" * 3000},
        ):
            self.add_pair(json.dumps(result))
        for _ in range(RECENT_PAIRS):
            self.add_pair("OK")
        messages = request_messages(self.history, 10)
        self.assertEqual(
            json.loads(messages[3]["content"]),
            {"source": "web_get", "count": 1, "result_path": "/tmp/b.json"},
        )
        self.assertNotIn("text", json.loads(messages[5]["content"]))

    def test_latest_image_is_retained_even_when_old(self):
        for url in ["first", "second"]:
            self.add_pair([{"type": "image_url", "image_url": {"url": url}}])
        for _ in range(RECENT_PAIRS):
            self.add_pair("OK")
        messages = request_messages(self.history, 10)
        self.assertIsInstance(messages[3]["content"], str)
        self.assertEqual(messages[5], self.history[5])
        self.assertEqual(self.history[3]["content"][0]["image_url"]["url"], "first")

    def test_multi_image_history_is_capped_and_names_what_was_seen(self):
        def images(name, count):
            return [
                part
                for page in range(1, count + 1)
                for part in (
                    {"type": "text", "text": f"[image: /app/{name}.pdf page {page}]"},
                    {"type": "image_url", "image_url": {"url": f"{name}{page}"}},
                )
            ]

        for name, count in (("a", 4), ("b", 4), ("c", 6)):
            self.add_pair(images(name, count))
        before = deepcopy(self.history)
        messages = request_messages(self.history, 10)
        self.assertEqual(messages[7]["content"][:-1], self.history[7]["content"])  # Note appended.
        self.assertEqual(messages[5], self.history[5])  # 6 + 4 images fit under the cap of 12.
        self.assertIn("/app/a.pdf pages 1, 2, 3, 4", messages[3]["content"])
        self.assertEqual(self.history, before)

    def test_two_recent_pdf_extractions_survive_later_tool_calls(self):
        for index in range(3):
            text = "a" * 1100 + f"rule {index}" + "b" * 1100
            self.add_pair(json.dumps({"source": "pdftotext", "stdout": text, "return_code": 0}))
        for _ in range(RECENT_PAIRS):
            self.add_pair("OK")
        messages = request_messages(self.history, 12)
        self.assertNotIn("rule 0", messages[3]["content"])
        self.assertIn("rule 1", messages[5]["content"])
        self.assertIn("rule 2", messages[7]["content"])
        self.assertIn("rule 0", self.history[3]["content"])

    def test_old_vision_facts_stay_visible_and_bounded(self):
        facts = {
            "source": "vision_facts",
            "facts": [
                {
                    "fact": "Invoice total 123,456 VND",
                    "source": "total row",
                    "confidence": "high",
                    "uncertain": False,
                },
                *[
                    {"fact": "detail " + str(i) + " " + "x" * 200, "source": "row"}
                    for i in range(6)
                ],
            ],
            "uncertain": ["faint stamp"],
        }
        self.add_pair(json.dumps(facts))
        for _ in range(RECENT_PAIRS):
            self.add_pair("OK")
        before = deepcopy(self.history)
        messages = request_messages(self.history, 12)
        old = json.loads(messages[3]["content"])
        self.assertEqual(old["source"], "vision_facts")
        self.assertTrue(
            any("Invoice total 123,456 VND" in str(item.get("fact", "")) for item in old["facts"])
        )
        self.assertLessEqual(len(messages[3]["content"]), 500)
        self.assertEqual(self.history, before)
        self.assertEqual(messages[-1]["content"], "OK")

    def test_file_status_replaces_stale_reminders(self):
        for _ in range(10):
            self.add_pair('{"return_code": 0, "stdout": "ok"}')
        before = deepcopy(self.history)
        path = "/app/output/result.csv"
        writing = request_messages(self.history, 10, ["rows"], missing=[path])
        note = json.loads(writing[-1]["content"])["harness_note"]
        self.assertIn(path, note)
        self.assertIn("rows", note)
        self.assertNotIn("Batch", note)
        self.assertEqual(before, self.history)
        self.add_pair('{"return_code": 0, "stdout": "saved"}')
        checking = request_messages(self.history, 9, missing=[])
        self.assertNotIn(path, str(checking))
        self.assertIn("Check their saved contents", checking[-1]["content"])
        self.assertNotIn("harness_note", checking[-3]["content"])

    def test_checkpoint_note_is_one_request_and_distinguishes_observation_from_unknown(self):
        self.add_pair('{"return_code":0,"stdout":"saved"}')
        statuses = [
            {"path": "/app/output/child", "status": "empty_directory"},
            {"path": "/app/output/answer.json", "status": "unknown"},
        ]
        messages = request_messages(
            self.history,
            9,
            checkpoint=True,
            output_statuses=statuses,
            structural_issues=None,
        )
        note = json.loads(messages[-1]["content"])["harness_note"]
        self.assertIn("factual observation, not an invalid verdict", note)
        self.assertIn("status unknown", note)
        self.assertIn("read them back", note)
        self.assertNotIn("harness_note", self.history[-1]["content"])
        next_call = request_messages(self.history, 8)
        self.assertNotIn("Progress checkpoint", str(next_call))

    def test_progress_notes_are_not_replayed(self):
        for _ in range(3):
            self.add_pair('{"return_code": 0, "stdout": "ok"}')
        messages = request_messages(self.history, 17)
        self.assertIn("Batch", json.loads(messages[-1]["content"])["harness_note"])
        self.add_pair('{"return_code": 0, "stdout": "ok"}')
        final = request_messages(self.history, 1)
        self.assertEqual(final[-3], self.history[-3])
        self.assertIn("FINAL ACTION", json.loads(final[-1]["content"])["harness_note"])
        self.assertNotIn("harness_note", self.history[-1]["content"])

    def test_delivery_planning_hints_on_repeated_failure_but_not_successful_reads(self):
        self.add_call({"command": "bad command"}, '{"return_code":1,"stderr":"not found"}')
        self.add_call({"command": "bad command"}, '{"return_code":1,"stderr":"not found"}')
        failed = request_messages(self.history, 10, planning=True, delivery_planning=True)
        failed_note = json.loads(failed[-1]["content"])["harness_note"]
        self.assertIn("same failed action or structured error recurred", failed_note)
        self.assertIn("read current state", failed_note)

        self.setUp()
        success = '{"return_code":0,"stdout":"' + "x" * 240 + '"}'
        for _ in range(3):
            self.add_call({"command": "read report"}, success)
        successful = request_messages(self.history, 10, planning=True, delivery_planning=True)
        success_note = json.loads(successful[-1]["content"])["harness_note"]
        self.assertNotIn("failed action", success_note)
        self.assertNotIn("last three results are identical", success_note)

    def test_different_calls_with_identical_results_trigger_a_warning(self):
        repeated = json.dumps({"stdout": "Missing page " * 20, "return_code": 0})
        for _ in range(4):
            self.add_pair(repeated)
        messages = request_messages(self.history, 16)
        result = json.loads(messages[-1]["content"])
        self.assertIn("identical", result["harness_note"])
        self.assertEqual(result["stdout"], json.loads(repeated)["stdout"])
        self.add_pair("OK")
        self.assertEqual(request_messages(self.history, 15)[-1]["content"], "OK")

    def test_python_names_survive_a_shell_call_without_displacing_final_action(self):
        self.add_pair('{"return_code": 0, "stdout": "ready"}')
        self.add_pair('{"return_code": 0, "stdout": "installed"}')
        before = deepcopy(self.history)
        messages = request_messages(self.history, 1, ["convert", "lookup"])
        note = json.loads(messages[-1]["content"])["harness_note"]
        self.assertIn("convert, lookup", note)
        self.assertIn("FINAL ACTION", note)
        self.assertEqual(messages[:-1], request_messages(self.history, 1)[:-1])
        self.assertEqual(self.history, before)
        self.assertNotIn("lookup", str(request_messages(self.history, 1, [])))

    def test_image_reminder_keeps_image_and_call_id(self):
        self.add_pair([{"type": "image_url", "image_url": {"url": "photo"}}])
        last = request_messages(self.history, 2)[-1]
        self.assertEqual(last["tool_call_id"], self.history[-1]["tool_call_id"])
        self.assertEqual(last["content"][0], self.history[-1]["content"][0])
        self.assertIn("2 actions left", last["content"][1]["text"])
        self.assertEqual(len(self.history[-1]["content"]), 1)

    def add_call(self, arguments, content='{"return_code": 0, "stdout": "ok"}', name="run_shell"):
        call_id = f"call-{len(self.history)}"
        self.history.extend(
            [
                {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {"name": name, "arguments": json.dumps(arguments)},
                        }
                    ],
                },
                {"role": "tool", "tool_call_id": call_id, "content": content},
            ]
        )

    def test_browser_keeps_only_last_two_form_results_alongside_latest_views(self):
        for n in range(7):
            self.add_call({}, [{"type": "image_url", "image_url": {"url": str(n)}}], "click")
        before = deepcopy(self.history)
        messages = request_messages(
            self.history, 6, desktop=True, browser=True, report_status="", form_views=(3, 5, 9)
        )
        self.assertEqual(self.history, before)
        self.assertEqual(
            [i for i, msg in enumerate(messages) if isinstance(msg.get("content"), list)],
            [5, 9, 13, 15],
        )

    def test_browser_keeps_latest_pair_and_last_closed_document(self):
        def image(name):
            return [{"type": "image_url", "image_url": {"url": name}}]

        self.add_call({}, image("old"), "screenshot")
        self.add_call({"key": "Ctrl+W"}, image("list"), "press_key")
        self.add_call({}, image("rules"), "screenshot")
        self.add_call({"key": "Ctrl+W"}, image("back"), "press_key")
        for n in range(8):
            self.add_call({}, image(str(n)), "screenshot")
        before = deepcopy(self.history)
        messages = request_messages(self.history, 10, desktop=True, browser=True)
        self.assertEqual(self.history, before)
        self.assertEqual(
            [m["content"] for m in messages if isinstance(m.get("content"), list)],
            [image("rules"), image("6"), image("7")],
        )

    def test_failed_close_does_not_replace_reference_or_drop_latest_image(self):
        def image(name):
            return [{"type": "image_url", "image_url": {"url": name}}]

        self.add_call({}, image("rules"), "screenshot")
        self.add_call({"key": "Ctrl+W"}, image("list"), "press_key")
        self.add_call({"key": "Ctrl+W"}, "Outcome unknown", "press_key")
        self.add_call({}, image("record"), "screenshot")
        self.add_call({}, image("attachment"), "screenshot")
        self.add_call({}, "stale", "click_target")
        messages = request_messages(self.history, 10, desktop=True, browser=True)
        self.assertEqual(
            [m["content"] for m in messages if isinstance(m.get("content"), list)],
            [image("rules"), image("record"), image("attachment")],
        )

    def test_browser_retains_both_ends_of_a_scrolled_reference(self):
        def image(name):
            return [{"type": "image_url", "image_url": {"url": name}}]

        self.add_call({}, image("before"), "screenshot")
        self.add_call({}, image("top"), "click_target")
        self.add_call({}, image("middle"), "scroll")
        self.add_call({}, image("bottom"), "scroll")
        self.add_call({"key": "Ctrl+W"}, image("list"), "press_key")
        self.add_call({}, image("record"), "click_target")
        self.add_call({}, image("details"), "scroll")
        messages = request_messages(self.history, 10, desktop=True, browser=True)
        self.assertEqual(
            [m["content"] for m in messages if isinstance(m.get("content"), list)],
            [image("top"), image("bottom"), image("record"), image("details")],
        )

    def test_planning_replays_only_latest_plan_and_keeps_original_history(self):
        self.add_call({"command": "ls", "plan": "first plan"})
        self.add_call({"command": "pwd", "plan": "second plan"})
        before = deepcopy(self.history)
        messages = request_messages(self.history, 10, planning=True)
        note = json.loads(messages[-1]["content"])["harness_note"]
        self.assertIn("second plan", note)
        self.assertNotIn("first plan", note)
        self.assertEqual(
            json.loads(messages[2]["tool_calls"][0]["function"]["arguments"]), {"command": "ls"}
        )
        self.assertEqual(
            json.loads(messages[4]["tool_calls"][0]["function"]["arguments"]), {"command": "pwd"}
        )
        self.assertEqual(messages[4]["tool_calls"][0]["id"], before[4]["tool_calls"][0]["id"])
        self.assertEqual(messages[5]["tool_call_id"], before[5]["tool_call_id"])
        self.assertEqual(self.history, before)
        self.assertIn("first plan", self.history[2]["tool_calls"][0]["function"]["arguments"])

    def test_planning_falls_back_to_prior_plan_when_latest_omits_it(self):
        self.add_call({"command": "ls", "plan": "carry over"})
        self.add_call({"command": "pwd"})
        messages = request_messages(self.history, 10, planning=True)
        note = json.loads(messages[-1]["content"])["harness_note"]
        self.assertIn("carry over", note)

    def test_planning_works_with_image_feedback_and_existing_notes(self):
        image = [{"type": "image_url", "image_url": {"url": "photo"}}]
        self.add_call({"path": "/app/photo.png", "plan": "inspect screenshot"}, image, "view_image")
        messages = request_messages(self.history, 2, missing=["/app/out.csv"], planning=True)
        content = messages[-1]["content"]
        self.assertEqual(content[0], image[0])
        note = content[1]["text"]
        self.assertIn("inspect screenshot", note)
        self.assertIn("/app/out.csv", note)
        self.assertEqual(self.history[-1]["content"], image)
