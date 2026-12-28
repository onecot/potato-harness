"""The pre-change review: case file, gate, model calls, typed-literal hint and web_get schema."""

import json
import shlex
import tempfile
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from harbor.environments.base import ExecResult
from harbor.models.agent.context import AgentContext
from harbor.models.trajectories import Observation, ObservationResult, Step, ToolCall, Trajectory
from potato.agent import PLANNED_ANSWER_PROMPT, Potato
from potato.audit import (
    AUDIT_MODEL,
    FALLBACK_MODEL,
    AuditGate,
    Auditor,
    build_case,
    parse_findings,
)
from potato.tools import parse_call, tool_definitions
from potato.typed_hint import typed_hint, typed_literals
from test_agent import reply, tool

SITE = "http://shop.local:8080"
TASK = f"Approve on {SITE} using /app/.session. Save `/app/output/answer.json`."
WRONG = {"item": "7", "mine": "no", "given": "yes", "verdict": "wrong", "check": "redo " + "x" * 900}


def verdict(*items):
    return json.dumps({"clauses": [], "items": list(items)})


def answer(content, response_id="audit-1"):
    response = reply(response_id=response_id)
    response.choices[0].message.content = content
    response.choices[0].message.tool_calls = None
    response.choices[0].finish_reason = "stop"
    return response


def call(name, **arguments):
    return ToolCall(tool_call_id="c", function_name=name, arguments=arguments)


def step(number, name, result, **arguments):
    return Step(
        step_id=number,
        source="agent",
        message="",
        tool_calls=[call(name, **arguments)],
        observation=Observation(results=[ObservationResult(source_call_id="c", content=result)]),
    )


class CaseTest(TestCase):
    def test_sections_limits_and_skipped_steps(self):
        rule = "/app/files/rules.pdf"
        steps = [
            step(1, "read_pdf", "rule text again", path=rule),
            step(2, "run_python", json.dumps({"stdout": "S" + "o" * 9000 + "E", "usage": "u",
                 "hint": "h", "rule_review": "r"}), code="C" + "x" * 9000 + "D", plan="secret plan"),
        ]
        case = build_case("Do it", {rule: "Late items move."}, steps, None,
                          call("web_submit", url=SITE, fields={"id": 1}))
        names = [line for line in case.splitlines() if line.startswith("# ")]
        self.assertEqual(
            names,
            ["# TASK", "# TASK DOCUMENTS", "# WORK LOG", "# PLANNED ANSWER", "# FIRST CHANGE (held for this review, not sent yet)"],
        )
        self.assertIn("Late items move.", case)
        self.assertIn("[2] run_python\nCx", case)
        self.assertNotIn("[1]", case)
        for text in ("secret plan", '"usage"', '"hint"', "rule_review"):
            self.assertNotIn(text, case)
        self.assertLess(len(case), 7500)
        self.assertIn('xD\n-> {"stdout": "So', case)
        self.assertIn('oE"}', case)

    def test_newest_steps_win_and_final_output_lists_binary_files(self):
        steps = [step(i, "run_shell", "r" * 3000, command=f"cmd{i} " + "y" * 3000)
                 for i in range(1, 31)]
        outputs = [{"path": "/app/output/a.txt", "size": 2, "text": "ok"},
                   {"path": "/app/output/b.xlsx", "size": 99}]
        case = build_case("T", {}, steps, outputs, call("finish"))
        log = case.split("# WORK LOG\n")[1].split("\n\n# FINAL OUTPUT")[0]
        self.assertLessEqual(len(log), 60_000)
        self.assertIn("[30] run_shell", log)
        self.assertNotIn("[1] run_shell", log)
        self.assertLess(log.index("[29] "), log.index("[30] "))
        self.assertIn("[/app/output/b.xlsx] 99 bytes", case)

    def test_parse_findings(self):
        items = [{"item": str(i), "verdict": "unsure"} for i in range(10)]
        self.assertEqual(len(parse_findings("```json\n" + verdict(*items) + "\n```")), 8)
        self.assertEqual(parse_findings(verdict({"verdict": "ok"})), [])
        self.assertEqual(len(parse_findings(verdict(WRONG))[0]["check"]), 400)
        for bad in ("no json", "{}", '{"items": [1]}'):
            with self.assertRaises((ValueError, KeyError, TypeError)):
                parse_findings(bad)
        self.assertEqual(parse_findings('{"problems": []}'), [])
        self.assertEqual(parse_findings("[]"), [])
        self.assertEqual(len(parse_findings(verdict(WRONG) + "]}`")), 1)
        self.assertEqual(
            parse_findings('{"problems": [{"item": "q4", "verdict": "Unsure", "mine": null}]}'),
            [{"item": "q4", "verdict": "Unsure", "mine": "None"}],
        )
        for empty in (None, "", "   "):
            with self.assertRaises(ValueError):
                parse_findings(empty)
        # Handles prose before JSON and stray regex backslash escapes inside JSON strings.
        tricky = (
            'Review result:\n{\n "problems": [\n  {\n'
            '   "item": "YC-503",\n   "verdict": "wrong",\n'
            '   "reason": "Regex `foo:\\s+([^\\n]+)` failed",\n'
            '   "mine": "105 Tran Phu"\n  }\n ]\n}'
        )
        parsed = parse_findings(tricky)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["item"], "YC-503")
        # Already-escaped backslashes (\\d+) alongside stray escapes (\s+, \user) must not break.
        mixed = (
            '{"problems": [{"item": "R-1", "verdict": "wrong", '
            '"reason": "match \\\\d+ and \\s+ in \\user"}]}'
        )
        parsed_mixed = parse_findings(mixed)
        self.assertEqual(len(parsed_mixed), 1)
        self.assertIn(r"\d+", parsed_mixed[0]["reason"])
        self.assertIn(r"\s+", parsed_mixed[0]["reason"])
        self.assertIn(r"\user", parsed_mixed[0]["reason"])


class AuditorTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = AsyncMock()
        self.create = self.client.chat.completions.create

    def auditor(self, left):
        return Auditor(self.client, left, clock=lambda: 0)

    async def test_pro_then_flash_on_bad_json_or_error(self):
        auditor = self.auditor(600)
        self.create.side_effect = [answer("oops", "a"), answer(verdict(WRONG), "b")]
        self.assertEqual(len(await auditor.review("case")), 1)
        pro, flash = [c.kwargs for c in self.create.await_args_list]
        self.assertEqual(
            (pro["model"], pro["reasoning_effort"], pro["max_tokens"], pro["timeout"]),
            (AUDIT_MODEL, "medium", 16384, 150),
        )
        self.assertEqual((flash["model"], flash["timeout"]), (FALLBACK_MODEL, 45))
        self.assertIn("extra_body", flash)
        records = auditor.take_records()
        self.assertEqual([r["response"].id for r in records], ["a", "b"])
        self.assertTrue(records[0]["error"])
        self.create.side_effect = [TimeoutError(), RuntimeError()]
        self.assertIsNone(await auditor.review("case"))
        self.assertEqual(auditor.take_records(), [])

    async def test_work_of_v_pro_is_reviewed_by_flash_only(self):
        for left, timeouts in ((600, [75]), (150, [60]), (129, [])):
            self.create.reset_mock()
            self.create.return_value = answer(verdict(WRONG))
            auditor = Auditor(self.client, left, worker=AUDIT_MODEL, clock=lambda: 0)
            result = await auditor.review("case")
            calls = [c.kwargs for c in self.create.await_args_list]
            self.assertEqual([c["timeout"] for c in calls], timeouts)
            self.assertEqual({c["model"] for c in calls}, {FALLBACK_MODEL} if timeouts else set())
            self.assertEqual(result is None, not timeouts)

    async def test_thinking_that_was_cut_off_is_not_lost(self):
        def cut():
            response = answer(None, "cut")
            response.choices[0].finish_reason = "length"
            response.choices[0].message.reasoning_content = "Order 7 is missing."
            return response

        for left, count in ((600, 2), (100, 1)):
            self.create.reset_mock()
            self.create.side_effect = [cut(), answer(verdict(WRONG), "b")]
            auditor = Auditor(self.client, left, worker=AUDIT_MODEL, clock=lambda: 0)
            auditor._ask_flash = lambda case, timeout: auditor._ask(FALLBACK_MODEL, case, 40, extra_body={})
            result = await auditor._ask_flash("case", 40)
            self.assertEqual((len(self.create.await_args_list), result is None), (count, count == 1))
            self.assertEqual([r["response"].id for r in auditor.take_records()], ["cut", "b"][:count])
        self.create.side_effect = [cut(), cut()]
        auditor = Auditor(self.client, 600, worker=AUDIT_MODEL, clock=lambda: 0)
        self.assertIsNone(await auditor.review("case"))
        first, second = [c.kwargs for c in self.create.await_args_list[-2:]]
        self.assertIn("extra_body", first)
        self.assertNotIn("extra_body", second)
        self.assertEqual((len(second["messages"]), second["timeout"]), (3, 40))
        self.assertIn("Order 7 is missing.", second["messages"][-1]["content"])
        self.assertEqual(auditor.take_records()[0]["error"], "ValueError")

    async def test_time_limits(self):
        for left, models in ((189, [FALLBACK_MODEL]), (190, [AUDIT_MODEL]), (99, [])):
            self.create.reset_mock()
            self.create.return_value = answer(verdict())
            result = await self.auditor(left).review("case")
            self.assertEqual([c.kwargs["model"] for c in self.create.await_args_list], models)
            self.assertEqual(result, [] if models else None)

    async def test_gate_skips_when_time_or_turns_run_out(self):
        for left, turns in ((99, 20), (600, 3)):
            gate = AuditGate("t", AsyncMock(), self.auditor(left), ["/app/output/a.json"])
            extra = {}
            self.assertIsNone(await gate.check(
                call("finish"), steps=[], documents={}, turns_left=turns, extra=extra))
            self.assertEqual(extra["audit"], {"status": "skipped"})
        self.create.assert_not_awaited()


class TypedHintTest(TestCase):
    def test_counts_distinct_hand_typed_literals(self):
        code = (
            "a = ['2026-03-01', '12/03/2026', '08:30-09:30', 'PC-2100', 'SP576752', 250000]\n"
            "b = 'DH-43711 and DH-43711, total 1.500.000'\n"
        )
        self.assertEqual(len(typed_literals(code, "")), 8)
        ignored = (
            "u = 'http://a.local/o/DH-11111'\np = '/app/files/2026-01-01/x.csv'\n"
            "f = f'{base}/orders/DH-22222'\nq = 'files/PC-3333.pdf'\n"
            "n = 1234; s = 'UTF-8 SHA256'; t = 'PC-2100'\n"
        )
        self.assertEqual(typed_literals(ignored, "Check PC-2100."), [])
        self.assertEqual(typed_literals("def (", ""), [])
        self.assertIn("contains 8 dates", typed_hint(code, ""))
        self.assertIn(" /tmp/r.json has the text of every document", typed_hint(code, "", "/tmp/r.json"))
        self.assertEqual(typed_hint("x = ['PC-2100', 'PC-2101']", ""), "")


class WebGetSchemaTest(TestCase):
    def test_urls_only_with_web_python(self):
        def schema(**options):
            tools = tool_definitions(False, web=True, **options)
            return next(t for t in tools if t["function"]["name"] == "web_get")

        for batch in (False, True):
            on = schema(web_batch=batch, web_python=True)["function"]["parameters"]
            self.assertEqual((list(on["properties"]), on["required"]), (["urls"], ["urls"]))
            self.assertEqual(on["properties"]["urls"]["maxItems"], 5)
            self.assertEqual(schema(web_batch=batch), schema(web_batch=batch, web_python=False))
        for args in ({"url": SITE}, {"urls": [SITE]}):
            response = reply(tool(json.dumps(args), "web_get"))
            parse_call(response, web=True, web_batch=False, web_python=True)


class GateRunTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.agent = Potato(
            logs_dir=Path(tmp.name), model_name="openai/test-model",
            base_url="https://example.invalid/v1", model_api_key_name="TEST_KEY",
            extra_env={"TEST_KEY": "not-a-real-key"},
        )
        self.agent.options = Potato.parse_options(
            {"audit": True, "verify": False, "post_write_verify": False,
             "progress_checkpoints": False, "web_python": True}
        )
        self.env = AsyncMock()
        self.env.exec.side_effect = self.exec
        self.written = False
        self.commands = []
        self.context = AgentContext()
        client = self.enterContext(patch("potato.agent.AsyncOpenAI"))
        self.create = client.return_value.__aenter__.return_value.chat.completions.create

    async def exec(self, command, timeout_sec):
        args = shlex.split(command)
        self.commands.append(args)
        if "files, budget" in command:
            files = [{"path": "/app/output/answer.json", "size": 2, "text": "{}"}]
            return ExecResult(return_code=0, stdout=json.dumps(files if self.written else []))
        if "--submit" in args:
            return ExecResult(return_code=0, stdout='{"http_status": 200}')
        if "--posts" in args:
            return ExecResult(return_code=0, stdout='{"offset": 0, "posts": []}')
        self.written = True
        return ExecResult(return_code=0, stdout=json.dumps([0, "", "", []]))

    async def run_agent(self, *responses):
        self.create.side_effect = list(responses)
        await self.agent.run(TASK, self.env, self.context)
        data = (self.agent.logs_dir / "trajectory.json").read_text()
        return Trajectory.model_validate_json(data)

    def submits(self):
        return sum("--submit" in args for args in self.commands)

    def statuses(self, trace):
        return [s.extra["audit"]["status"] for s in trace.steps
                if isinstance((s.extra or {}).get("audit"), dict)]

    async def test_held_before_plan_and_findings_then_sent_once(self):
        def submit(n):
            args = {"url": SITE + "/a", "fields": {"id": 7}}
            return reply(tool(json.dumps({**args, "plan": "p"}), "web_submit", f"s{n}"))

        python = reply(tool('{"code":"save()","plan":"p"}', "run_python", "py"))
        trace = await self.run_agent(
            submit(1), python, submit(2), answer(verdict(WRONG), "audit-9"), submit(3),
            reply(tool("{}", "finish", "end")),
        )
        self.assertEqual(self.submits(), 1)
        self.assertEqual(self.statuses(trace), ["plan_requested", "findings"])
        results = [s.observation.results[0].content for s in trace.steps if s.observation]
        self.assertIn("save the planned answer to /app/output/answer.json", results[0])
        self.assertIn("Not sent yet.", results[2])
        self.assertIn('"item": "7"', results[2])
        record = next(s for s in trace.steps if (s.extra or {}).get("audit") is True)
        self.assertEqual((record.extra["response_id"], record.model_name), ("audit-9", AUDIT_MODEL))
        self.assertEqual(self.context.n_input_tokens,
                         sum(s.metrics.prompt_tokens for s in trace.steps if s.metrics))

    async def test_web_post_cell_held_and_no_findings_runs_in_same_turn(self):
        self.written = True
        cell = reply(tool('{"code":"web_post(u, f)","plan":"p"}', "run_python", "py"))
        trace = await self.run_agent(cell, answer(verdict()), reply(tool("{}", "finish", "end")))
        self.assertEqual(self.statuses(trace), ["ok"])
        self.assertIn(PLANNED_ANSWER_PROMPT, trace.steps[0].message)
        self.assertEqual(sum("web_post(u, f)" in args for args in self.commands), 1)
        self.assertEqual(self.create.await_count, 3)

    async def test_finish_is_reviewed_when_nothing_was_sent(self):
        self.written = True
        trace = await self.run_agent(
            reply(tool("{}", "finish", "a")), answer(verdict(WRONG)),
            reply(tool("{}", "finish", "b")),
        )
        self.assertIn("Not finished yet.", trace.steps[2].observation.results[0].content)
        self.assertEqual(trace.extra["stop_reason"], "finish")
        self.assertIn("# FINAL OUTPUT", self.create.await_args_list[1].kwargs["messages"][1]["content"])

    async def test_clean_finish_records_the_review(self):
        self.written = True
        trace = await self.run_agent(reply(tool("{}", "finish", "a")), answer(verdict(), "ok-1"))
        self.assertEqual(self.statuses(trace), ["ok"])
        self.assertEqual(trace.steps[-1].extra["response_id"], "ok-1")
        self.assertTrue(trace.agent.extra["audit"])

    async def test_typed_hint_twice_and_merged(self):
        self.agent.options = Potato.parse_options({"typed_hint": True, "extended": True, "verify": False})
        code = "from html.parser import HTMLParser\nx=['PC-1001','PC-1002','PC-1003','PC-1004','PC-1005','PC-1006']"
        cells = [reply(tool(json.dumps({"code": code, "plan": "p"}), "run_python", f"p{i}"))
                 for i in range(3)]
        trace = await self.run_agent(*cells, reply(tool("{}", "finish", "end")))
        hints = [json.loads(s.observation.results[0].content).get("hint", "")
                 for s in trace.steps if s.tool_calls and s.observation]
        self.assertEqual(["typed by hand" in h for h in hints], [True, True, False])
        self.assertIn("web_get already parses", hints[0])

    async def test_options_off_add_nothing(self):
        self.agent.options = Potato.parse_options({"verify": False})
        trace = await self.run_agent(reply(tool("{}", "finish")))
        self.assertNotIn("audit", trace.agent.extra)
        self.assertNotIn("typed_hint", trace.agent.extra)
        self.assertNotIn(PLANNED_ANSWER_PROMPT, trace.steps[0].message)
        self.assertEqual(self.create.await_count, 1)


class DesktopAuditTest(IsolatedAsyncioTestCase):
    def test_is_mutating_call_distinguishes_edits_from_navigation_and_search(self):
        from potato.desktop import Desktop
        from potato.screens import Page
        from potato.targets import Target
        import numpy as np

        d = Desktop("http", report=True)
        d.page = Page(np.full((600, 1200, 3), 255, np.uint8))
        d.page.targets = {
            1: Target("field", 60, 100, 180, 26),    # inline search field
            2: Target("button", 250, 100, 80, 26),   # inline search button (same y!)
            3: Target("button", 40, 150, 70, 26),    # Save button
            4: Target("select", 900, 250, 60, 26),   # row status dropdown
            5: Target("date", 200, 300, 160, 26),    # date field
            6: Target("button", 200, 360, 90, 28),   # confirm button
        }
        # Navigation / inspection / search filter -> False
        self.assertFalse(d.is_mutating_call(call("look")))
        self.assertFalse(d.is_mutating_call(call("act", steps=[{"action": "click", "label": "Nhà cung cấp"}])))
        self.assertFalse(d.is_mutating_call(call("act", steps=[{"action": "choose", "mark": 4}])))
        self.assertFalse(d.is_mutating_call(call("act", steps=[{"action": "fill", "mark": 1, "value": "A"}, {"action": "click", "mark": 2}])))
        self.assertFalse(d.is_mutating_call(call("act", steps=[{"action": "fill", "label": "Lọc", "value": "A"}, {"action": "click", "label": "Áp dụng"}])))
        # Repeated batched lookups on the same inline search bar -> still False
        self.assertFalse(d.is_mutating_call(call("act", steps=[
            {"action": "fill", "mark": 1, "value": "A"}, {"action": "click", "mark": 2},
            {"action": "fill", "mark": 1, "value": "B"}, {"action": "click", "mark": 2},
        ])))
        # Actual mutations / save_report / implied actions / stringified steps -> True
        self.assertTrue(d.is_mutating_call(call("save_report", report={"a": 1})))
        self.assertTrue(d.is_mutating_call(call("act", steps=[{"action": "choose", "mark": 4, "option": 2}, {"action": "click", "mark": 3}])))
        self.assertTrue(d.is_mutating_call(call("act", steps='[{"mark": 4, "option": 2}, {"mark": 3}]')))
        self.assertTrue(d.is_mutating_call(call("act", steps=[{"action": "fill", "mark": 5, "value": "2026-12-15"}, {"action": "click", "mark": 6}])))
        # A search bar with a list and two dates, by its place or by the words of its button -> False
        d.page.targets |= {
            7: Target("select", 60, 40, 120, 26), 8: Target("date", 200, 40, 120, 26),
            9: Target("date", 340, 40, 120, 26), 10: Target("button", 480, 40, 70, 26),
        }
        bar = [{"action": "choose", "mark": 7, "option": 2}, {"action": "fill", "mark": 8, "value": "2026-12-01"},
               {"action": "fill", "mark": 9, "value": "2026-12-31"}]
        self.assertFalse(d.is_mutating_call(call("act", steps=[*bar, {"action": "click", "mark": 10}])))
        self.assertFalse(d.is_mutating_call(call("act", steps=[*bar, {"action": "click", "label": "Lọc"}])))
        self.assertTrue(d.is_mutating_call(call("act", steps=[*bar, {"action": "click", "label": "Lưu"}])))
        # A list and a button in every row of a table change that row -> True
        d.page.targets |= {
            11: Target("button", 980, 250, 60, 26), 12: Target("select", 900, 290, 60, 26),
        }
        self.assertTrue(d.is_mutating_call(call("act", steps=[
            {"action": "choose", "mark": 4, "option": 2}, {"action": "click", "mark": 11},
        ])))

    def test_a_program_is_held_at_the_first_decision_about_a_row(self):
        from potato.desktop import Desktop
        from potato.screens import Page
        from potato.targets import Target
        import numpy as np

        x11 = Desktop("x11")
        x11.page = Page(np.full((600, 1200, 3), 255, np.uint8))
        x11.page.targets = {
            1: Target("row", 10, 100, 700, 22),
            7: Target("button", 800, 400, 90, 28),
            8: Target("select", 800, 440, 180, 24),
            9: Target("button", 800, 480, 90, 28),
            10: Target("field", 800, 300, 180, 24),
        }

        def act(*steps):
            return x11.is_mutating_call(call("act", steps=list(steps)))

        row, approve = {"action": "click", "mark": 1}, {"action": "click", "mark": 7}
        reason, refuse = {"action": "choose", "mark": 8, "option": 2}, {"action": "click", "mark": 9}
        self.assertTrue(act(row, approve))
        self.assertTrue(act(row, reason, refuse))
        self.assertTrue(act(reason, refuse))
        # Changing the tab, reading a row and opening a list change nothing.
        self.assertFalse(act(approve))
        self.assertFalse(act(approve, row))
        self.assertFalse(act(row, {"action": "choose", "mark": 8}))
        # A form that is only filled in can be saved again. It is reviewed at the end.
        self.assertFalse(act({"action": "fill", "mark": 10, "value": "1.5"}, approve))
        # A row that an earlier call has chosen, only to read it, is still the one that a button acts on.
        x11.chosen = True
        self.assertTrue(act(approve))
        self.assertFalse(act(row))
        self.assertFalse(act({"action": "choose", "mark": 8}))

    async def test_the_reviewer_of_a_program_reads_the_decisions_in_the_notes(self):
        from potato.desktop import Desktop
        from harbor.models.trajectories import Observation, ObservationResult, Step

        cases = []

        async def review(case):
            cases.append(case)
            return []

        def step(number, tool_call):
            seen = Observation(results=[ObservationResult(source_call_id="c", content="1. the window changed.")])
            return Step(step_id=number, source="agent", message="", tool_calls=[tool_call], observation=seen)

        read = call("read_records", marks=[2, 3], plan="R2: 13.700.000, no receipt -> reject THIEU_CHUNG_TU\nR3: approve")
        press = [{"action": "choose", "mark": 8, "option": 2}, {"action": "click", "mark": 9}]
        first = call("act", steps=press, plan="Options of 8: 2 = THIEU_CHUNG_TU")
        for desktop in (Desktop("x11"), None):
            auditor = Auditor(AsyncMock(), 600, worker=AUDIT_MODEL, clock=lambda: 0)
            auditor.review = review
            gate = AuditGate("Duyệt phiếu chi", AsyncMock(), auditor, [], desktop=desktop)
            with patch("potato.audit.read_outputs", AsyncMock(return_value=[])):
                await gate.check(first, steps=[step(1, read)], documents={}, turns_left=10, extra={})
        for text in ("R2: 13.700.000, no receipt -> reject THIEU_CHUNG_TU", "R3: approve", "2 = THIEU_CHUNG_TU",
                     "# PLANNED ANSWER\n(the decisions in the WORKER'S NOTES)"):
            self.assertIn(text, cases[0])
        self.assertNotIn("WORKER'S NOTES", cases[1])  # Elsewhere the code shows the decisions.

    async def test_desktop_audit_requests_report_then_audits_save_report_with_full_table(self):
        from potato.desktop import Desktop
        from potato.context import DOCUMENT_TEXT_MARKER, PAGE_TEXT_MARKER
        from harbor.models.trajectories import ContentPart, Observation, ObservationResult, Step

        d = Desktop("http", report=True)
        auditor = Auditor(AsyncMock(), 600, worker=AUDIT_MODEL, clock=lambda: 0)
        captured = {}

        async def fake_review(case: str):
            captured["case"] = case
            return [{"item": "NCC-117", "verdict": "wrong", "reason": "6960942360 != 6960924360", "check": "MST", "mine": None}]

        auditor.review = fake_review
        gate = AuditGate("Rà soát NCC", AsyncMock(), auditor, ["/app/output/answer.json"], desktop=d)
        long_table = PAGE_TEXT_MARKER + " Rows:\n" + "\n".join(
            f"NCC-{100+i} | Cty {i} | {6960942360 if i == 17 else 1000000000 + i} | DD" for i in range(1, 51)
        )
        steps = [
            Step(
                step_id=3,
                source="user",
                message=[
                    ContentPart(type="text", text=f"{DOCUMENT_TEXT_MARKER} PDF:\n6960924360"),
                    ContentPart(type="text", text=f"{PAGE_TEXT_MARKER} Home inbox"),
                ],
                extra={"harness_context": True},
            ),
            Step(
                step_id=4,
                source="agent",
                message="",
                tool_calls=[call("act", steps=[{"action": "click", "label": "Nhà cung cấp"}])],
                observation=Observation(results=[ObservationResult(source_call_id="c", content=[ContentPart(type="text", text=long_table)])]),
            ),
        ]
        docs = {"Initial screen document 1": f"{DOCUMENT_TEXT_MARKER} PDF:\n6960924360"}
        # 1. Mutating act before save_report -> plan_requested!
        extra1 = {}
        held1 = await gate.check(
            call("act", steps=[{"action": "choose", "mark": 1, "option": 2}, {"action": "click", "label": "Lưu"}]),
            steps=steps, documents=docs, turns_left=15, extra=extra1,
        )
        self.assertEqual(extra1["audit"]["status"], "plan_requested")
        self.assertIn("call save_report", held1)
        # 1b. Invalid save_report (NaN / >64KiB) does NOT consume gate.done.
        self.assertIsNone(await gate.check(call("save_report", report={"x": float("nan")}), steps=steps, documents=docs, turns_left=14, extra={}))
        self.assertFalse(gate.done)
        # 2. save_report -> audited with full 50-row table & Turn-0 PDF; findings hold save_report!
        extra2 = {}
        held2 = await gate.check(
            call("save_report", report={"da_doi": {"NCC-117": "Ngừng giao dịch"}}),
            steps=steps, documents=docs, turns_left=14, extra=extra2,
        )
        self.assertEqual(extra2["audit"]["status"], "findings")
        self.assertIn("Not saved yet.", held2)
        self.assertIn("NCC-117", held2)
        self.assertIn("6960924360", captured["case"])
        self.assertIn("6960942360", captured["case"])
        self.assertIn("# PLANNED ANSWER", captured["case"])
        # 3. Second save_report proceeds without re-auditing.
        self.assertIsNone(await gate.check(
            call("save_report", report={"da_doi": {}}),
            steps=steps, documents=docs, turns_left=13, extra={},
        ))

    async def test_x11_audit_at_finish_includes_completed_ui_actions(self):
        from potato.desktop import Desktop

        d = Desktop("x11")
        d.log.append('row 7: fill 27 = "1.3", click 26')
        auditor = Auditor(AsyncMock(), 600, worker=AUDIT_MODEL, clock=lambda: 0)
        captured = {}

        async def fake_review(case: str):
            captured["case"] = case
            return []

        auditor.review = fake_review
        gate = AuditGate("Quy đổi ngày công", AsyncMock(), auditor, [], desktop=d)
        extra = {}
        with patch("potato.audit.read_outputs", AsyncMock(return_value=None)):
            res = await gate.check(call("finish"), steps=[], documents={"Initial screen document 1": "TR=1.75"}, turns_left=10, extra=extra)
        self.assertIsNone(res)
        self.assertEqual(extra["audit"]["status"], "ok")
        self.assertIn("completed_ui_actions", captured["case"])
        self.assertIn('fill 27 = "1.3"', captured["case"])
        self.assertIn("TR=1.75", captured["case"])
