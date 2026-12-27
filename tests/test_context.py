"""Request history must stay paired even when old tool outputs are compacted."""

import base64
import json
import struct
from copy import deepcopy
from unittest import TestCase

import cv2
import numpy as np
from potato.context import RECENT_PAIRS, joined_notes, picture_tokens, request_messages


def picture(name: str, height: int = 2400) -> dict:
    """An image part. Only the size in its header matters: 1280 x 2400 pixels are 3,001 tokens."""
    head = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">II", 1280, height)
    data = base64.b64encode(head + name.encode()).decode()
    return {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{data}"}}


def text(content: str) -> dict:
    return {"type": "text", "text": content}


REMOVED = text("[older picture removed; use your notes]")


class PictureTokensTest(TestCase):
    def test_the_size_of_a_picture_is_in_its_header(self):
        for kind in ("png", "jpeg"):
            data = cv2.imencode(f".{kind}", np.full((1024, 700, 3), 200, np.uint8))[1].tobytes()
            url = f"data:image/{kind};base64,{base64.b64encode(data).decode()}"
            self.assertEqual(picture_tokens({"image_url": {"url": url}}), 701)
        self.assertEqual(picture_tokens({"image_url": {"url": "data:image/gif;base64,R0lGODlh"}}), 1500)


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
            self.add_call({}, [{"type": "text", "text": "screen"}], "look")
        before = deepcopy(self.history)
        options = {"desktop": True}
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
        self.assertIn("Otherwise check them once", checking[-1]["content"])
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

    def test_desktop_keeps_the_newest_pictures_that_fit(self):
        for n in range(6):
            self.add_call({}, [text(f"page {n}"), picture(str(n))], "act")
        before = deepcopy(self.history)
        messages = request_messages(self.history, 10, desktop=True)
        self.assertEqual(self.history, before)
        sent = [m["content"] for m in messages if isinstance(m.get("content"), list)]
        self.assertEqual(sent[:3], [[text(f"page {n}"), REMOVED] for n in range(3)])
        self.assertEqual(sent[3:], [[text(f"page {n}"), picture(str(n))] for n in range(3, 6)])

    def test_desktop_keeps_documents_that_were_opened_early(self):
        rules = [text("Step 1: Document that this step opened"), picture("rules", 1600)]
        self.add_call({}, rules, "act")
        for n in range(6):
            self.add_call({}, [picture(str(n))], "act")
        messages = request_messages(self.history, 10, desktop=True)
        sent = [m["content"] for m in messages if isinstance(m.get("content"), list)]
        self.assertEqual(sent, [rules, *[[REMOVED]] * 4, [picture("4")], [picture("5")]])

    def test_desktop_keeps_x11_stitched_panel_documents(self):
        panel = [text("The whole document of this panel, hidden parts included"), picture("panel", 1600)]
        self.history[1]["content"] = [text("Task"), text("Current window"), picture("win", 1200), *panel]
        for n in range(6):
            self.add_call({}, [picture(str(n))], "act")
        messages = request_messages(self.history, 10, desktop=True)
        self.assertEqual(messages[1]["content"][2], REMOVED)
        self.assertEqual(messages[1]["content"][4], panel[1])

    def test_seconds_left_and_zero_progress_warning_for_desktop(self):
        self.add_call({}, [text("screen")], "look")
        low = request_messages(self.history, 5, desktop=True, pressed="", seconds_left=150)
        self.assertIn("about 150s remaining", low[0]["content"])
        self.assertIn("no saved action is recorded yet", low[-1]["content"][-1]["text"])
        progressed = request_messages(self.history, 5, desktop=True, pressed='1) row: click "Save"', seconds_left=150)
        self.assertNotIn("no saved action is recorded yet", progressed[-1]["content"][-1]["text"])

    def test_desktop_keeps_all_pictures_of_the_latest_result(self):
        latest = [picture(str(n)) for n in range(5)]
        self.add_call({}, [picture("old")], "act")
        self.add_call({}, latest, "read_records")
        messages = request_messages(self.history, 10, desktop=True)
        self.assertEqual([messages[3]["content"], messages[5]["content"]], [[REMOVED], latest])

    def test_desktop_drops_the_first_look_from_the_task_when_there_is_no_room(self):
        self.history[1]["content"] = [text("Read the files."), picture("first")]
        self.add_call({}, [picture("0")], "act")
        self.assertEqual(request_messages(self.history, 10, desktop=True)[1], self.history[1])
        for n in range(3):
            self.add_call({}, [picture(str(n))], "act")
        messages = request_messages(self.history, 10, desktop=True)
        self.assertEqual(messages[1]["content"], [text("Read the files."), REMOVED])

    def test_desktop_notes_and_log_stand_beside_the_latest_result_only(self):
        self.add_call({"plan": "Rule 1: up to 5.000.000\n- PC-1: 4.000.000 without stamp"}, [text("page")], "act")
        self.add_call({}, [text("saved")], "act")
        self.add_call({"plan": "- PC-1: 4.000.000 without stamp, rejected\n- PC-2: 1.000.000"}, [text("list")], "act")
        messages = request_messages(self.history, 10, planning=True, desktop=True, pressed='1) PC-1: click "Reject"')
        note = messages[-1]["content"][-1]["text"]
        lines = ["Rule 1: up to 5.000.000", "- PC-1: 4.000.000 without stamp, rejected", "- PC-2: 1.000.000"]
        self.assertIn("All your notes so far:\n" + "\n".join(lines) + "\nLog of the harness", note)
        self.assertIn('1) PC-1: click "Reject"', note)
        self.assertEqual([m["content"] for m in messages[3:7:2]], [[text("page")], [text("saved")]])
        self.assertNotIn("without stamp", str(messages[:-1]))

    def test_notes_add_facts_and_replace_only_repeated_lines(self):
        self.assertEqual(
            joined_notes(("KH-1: limit 150, rank silver\nKH-2: limit 200, rank silver", "KH-1: approved")),
            ("KH-1: limit 150, rank silver", "KH-2: limit 200, rank silver", "KH-1: approved"),
        )
        self.assertEqual(joined_notes(("- KH-1: limit 150", "KH-1: limit 150, debt 20")), ("KH-1: limit 150, debt 20",))
        many = joined_notes(tuple(f"Record {n}: {'fact ' * 60}{n}" for n in range(80)))
        self.assertLessEqual(sum(map(len, many)), 12_000)
        self.assertTrue(many[0].startswith("Record 0:") and many[-1].startswith("Record 79:"))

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

    def test_desktop_compacts_old_page_text_but_keeps_document_text(self):
        doc_txt = "The text of this document, read by another model. Rules:\n" + ("Clause 1. " * 120)
        page_txt = "The text of this page, read by another model. Rows:\n" + ("NCC-117 6960942360\n" * 60)
        self.add_call({}, [text("Document that this step opened"), picture("d"), text(doc_txt)], "act")
        self.add_call({}, [text("Current page"), picture("p"), text(page_txt)], "act")
        for n in range(6):
            self.add_call({}, [text("The screen now"), picture(f"s{n}")], "act")
        messages = request_messages(self.history, 10, desktop=True)
        old_doc_parts = [p["text"] for p in messages[3]["content"] if p["type"] == "text"]
        old_page_parts = [p["text"] for p in messages[5]["content"] if p["type"] == "text"]
        self.assertIn(doc_txt, old_doc_parts)
        self.assertTrue(any("older page transcription shortened" in t for t in old_page_parts))
