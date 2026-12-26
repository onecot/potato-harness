"""Run from kit/ with python -m unittest discover -s ../tests."""

import base64
import json
import shlex
import tempfile
from pathlib import Path
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import ANY, AsyncMock, patch

import httpx
import numpy as np
from fake_browser import FakeBrowser, FakePage, Item, still
from harbor.environments.base import ExecResult
from harbor.models.agent.context import AgentContext
from harbor.models.trajectories import Trajectory
from harbor.utils.trajectory_utils import compute_model_usage
from openai import APIConnectionError, APITimeoutError, InternalServerError, NotFoundError, RateLimitError
from openai.types.chat import ChatCompletion
from potato.agent import (
    DELIVERY_PLAN_PROMPT,
    MAX_FAILURES,
    NUMBER_PROMPT,
    SYSTEM_PROMPT,
    WEB_BATCH_PROMPT,
    WEB_POST_PROMPT,
    WEB_PROMPT,
    WEB_PYTHON_PROMPT,
    WEB_PYTHON_PROMPTS,
    WEB_SUBMIT_PROMPT,
    Potato,
)
from potato.tools import PLAN_LIMIT, parse_call, tool_definitions
from potato.vision import VISION_MAX_TOKENS, VISION_MODEL


def reply(*calls, response_id="response-1"):
    return ChatCompletion.model_validate(
        {
            "id": response_id,
            "object": "chat.completion",
            "model": "test-model",
            "created": 1,
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "tool_calls",
                    "message": {"role": "assistant", "content": None, "tool_calls": list(calls)},
                }
            ],
            "usage": {"prompt_tokens": 42, "completion_tokens": 8, "total_tokens": 50},
        }
    )


WEB_DESKTOP = "http://gui.local:8000/ /app/.gui_token /app/output/answer.json"


def vouchers() -> FakeBrowser:
    """A list with one voucher that can be approved."""
    return FakeBrowser(
        {
            "start": FakePage([Item("text", 60, 20, "Vouchers"), Item("link", 60, 100, "PC-4401", "record")]),
            "record": FakePage([Item("text", 60, 20, "Voucher PC-4401"), Item("button", 60, 200, "Approve", "saved")]),
            "saved": FakePage([Item("text", 60, 60, "The voucher was saved"), Item("link", 60, 100, "All", "start")]),
        }
    )


def click(label: str, call_id: str, **more) -> dict:
    return tool(json.dumps({"steps": [{"action": "click", "label": label}], **more}), "act", call_id)


def tool(arguments, name="run_shell", call_id="call-1"):
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": arguments},
    }


def facts_reply(content=None, response_id="vision-1"):
    return ChatCompletion.model_validate(
        {
            "id": response_id,
            "object": "chat.completion",
            "model": VISION_MODEL,
            "created": 1,
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {
                        "role": "assistant",
                        "content": content
                        if content is not None
                        else json.dumps(
                            {
                                "facts": [
                                    {
                                        "fact": "Total is 123,456 VND",
                                        "source": "total row",
                                        "confidence": "high",
                                        "uncertain": False,
                                    }
                                ],
                                "uncertain": ["faint stamp"],
                            }
                        ),
                    },
                }
            ],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 50, "total_tokens": 1050},
        }
    )


class PlanningArgsTest(TestCase):
    def test_planning_does_not_mutate_the_default_schema(self):
        enabled = tool_definitions(True)
        self.assertIn("plan", enabled[0]["function"]["parameters"]["properties"])
        for definition in enabled:
            function = definition["function"]
            self.assertEqual(
                "plan" in function["parameters"].get("required", []), function["name"] != "finish"
            )
        for definition in tool_definitions(False):
            self.assertNotIn("plan", definition["function"]["parameters"]["properties"])
            self.assertNotIn("plan", definition["function"]["parameters"].get("required", []))

    def test_missing_plan_preserves_a_valid_action(self):
        call = parse_call(reply(tool('{"command":"ls"}')), planning=True)
        self.assertEqual(call.arguments, {"command": "ls"})

    def test_accepts_valid_plan_on_nonfinish_call(self):
        args = {"command": "ls", "plan": "list files first"}
        call = parse_call(reply(tool(json.dumps(args))), planning=True)
        self.assertEqual(call.arguments, args)

    def test_rejects_invalid_plan_values(self):
        for plan in ["", "   ", 123, "x" * (PLAN_LIMIT + 1), "ok\x00bad"]:
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                parse_call(reply(tool(json.dumps({"command": "ls", "plan": plan}))), planning=True)

    def test_rejects_plan_on_finish(self):
        with self.assertRaises(ValueError):
            parse_call(reply(tool('{"reason":"done","plan":"done"}', "finish")), planning=True)

    def test_rejects_plan_when_planning_disabled(self):
        with self.assertRaises(ValueError):
            parse_call(reply(tool('{"command":"ls","plan":"list files"}')))

    def test_pdf_render_and_copy_tools_are_independently_gated(self):
        output = ["/app/output/"]
        plain = tool_definitions(False, file_copy=True)
        self.assertNotIn("copy_files", [t["function"]["name"] for t in plain])
        enabled = tool_definitions(False, file_copy=True, output_paths=output)
        names = [t["function"]["name"] for t in enabled]
        self.assertIn("copy_files", names)
        pdf = next(t for t in enabled if t["function"]["name"] == "read_pdf")
        self.assertIn("page", pdf["function"]["parameters"]["properties"])
        disabled = tool_definitions(False, pdf_render=False, file_copy=True, output_paths=output)
        pdf = next(t for t in disabled if t["function"]["name"] == "read_pdf")
        self.assertNotIn("page", pdf["function"]["parameters"]["properties"])
        self.assertIn("copy_files", [t["function"]["name"] for t in disabled])

        call = tool(json.dumps({"files": [{"source": "/app/files/a.csv", "destination": "/app/output/a.csv"}]}), "copy_files")
        self.assertEqual(
            parse_call(reply(call), file_copy=True, output_paths=output).function_name,
            "copy_files",
        )
        with self.assertRaises(ValueError):
            parse_call(reply(call), file_copy=False, output_paths=output)
        page_call = reply(tool('{"path":"/app/files/a.pdf","page":2}', "read_pdf"))
        with self.assertRaises(ValueError):
            parse_call(page_call, pdf_render=False)
        self.assertEqual(parse_call(page_call, pdf_render=True).arguments["page"], 2)

    def test_form_request_under_a_wrong_name_or_with_fields_as_text(self):
        form = {"url": "http://shop.local/x", "fields": '{"a": "1"}'}
        for name in ("run_python", "web_submit"):
            result = parse_call(reply(tool(json.dumps(form), name)), web=True, web_python=True)
            self.assertEqual((result.function_name, result.arguments["fields"]), ("web_submit", {"a": "1"}))
        with self.assertRaises(ValueError):
            parse_call(reply(tool(json.dumps(form), "run_python")))

    def test_web_batch_arguments_require_the_feature_flag(self):
        array = tool(json.dumps({"urls": ["http://a.local/", "http://b.local/"]}), "web_get")
        self.assertEqual(
            parse_call(reply(array), web=True).arguments,
            {"urls": ["http://a.local/", "http://b.local/"]},
        )
        file_call = parse_call(
            reply(tool(json.dumps({"file": "/tmp/urls.json"}), "web_get")), web=True
        )
        self.assertEqual(file_call.arguments, {"file": "/tmp/urls.json"})
        with self.assertRaises(ValueError):
            parse_call(reply(array), web=True, web_batch=False)
        for args in (
            {"urls": []},
            {"urls": ["http://a.local/", 1]},
            {"url": "http://a.local/", "file": " "},
            {"url": "http://a.local/", "extra": True},
            {"file": "/tmp/urls.json", "extra": True},
            {},
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                parse_call(
                    reply(tool(json.dumps(args), "web_get")), web=True
                )


class PotatoTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.agent = Potato(
            logs_dir=Path(tmp.name),
            model_name="openai/test-model",
            base_url="https://example.invalid/v1",
            model_api_key_name="TEST_KEY",
            extra_env={"TEST_KEY": "not-a-real-key"},
        )
        self.env = AsyncMock()
        self.context = AgentContext()
        self.client = self.enterContext(patch("potato.agent.AsyncOpenAI"))
        self.create = self.client.return_value.__aenter__.return_value.chat.completions.create
        await self.agent.setup(self.env)

    def read_trace(self):
        data = (self.agent.logs_dir / "trajectory.json").read_text()
        self.assertNotIn("not-a-real-key", data)
        return Trajectory.model_validate_json(data)

    def use_desktop(self, run_program):
        self.enterContext(patch("potato.desktop.run_program", run_program))

    async def test_desktop_work_is_auditable_from_the_first_look_to_the_report(self):
        browser = vouchers()
        self.use_desktop(browser.run_program)
        self.env.exec.return_value = ExecResult(return_code=0)
        self.create.side_effect = [
            reply(click("PC-4401", "open")),
            reply(click("Approve", "approve")),
            reply(tool('{"report":{"approved":["PC-4401"]}}', "save_report", "report")),
            reply(tool("{}", "finish", "done")),
        ]
        await self.agent.run(WEB_DESKTOP, self.env, self.context)
        self.assertEqual(browser.log, [("open", "record"), ("open", "saved")])
        first = self.create.await_args_list[0].kwargs
        self.assertEqual(
            {t["function"]["name"] for t in first["tools"]}, {"look", "read_records", "act", "calculate", "save_report", "finish"}
        )
        self.assertIn("image_url", [part["type"] for part in first["messages"][1]["content"]])
        trace = self.read_trace()
        self.assertEqual([s.source for s in trace.steps], ["system", "user", "user", "agent", "agent", "agent", "agent"])
        self.assertEqual(trace.steps[2].extra, {"harness_context": True})
        self.assertIn("tool_sec", trace.steps[3].extra)
        self.assertEqual(trace.extra["stop_reason"], "finish")
        self.env.exec.assert_awaited_once()  # Only the report is written outside the screen.

    @patch.dict("os.environ", VNPTAI_MODELS="x/v-flash,x/v-pro")
    async def test_desktop_model_is_used_for_desktop_tasks_only(self):
        self.agent.options = Potato.parse_options({"desktop_model": "x/v-pro", "verify": False})
        self.use_desktop(vouchers().run_program)
        self.create.return_value = reply(tool("{}", "finish"))
        await self.agent.run(WEB_DESKTOP, self.env, self.context)
        self.assertEqual(self.create.await_args.kwargs["model"], "x/v-pro")
        await self.agent.run("Inspect", self.env, self.context)
        self.assertNotEqual(self.create.await_args.kwargs["model"], "x/v-pro")

    async def test_text_typed_with_other_accents_is_held_once(self):
        self.use_desktop(vouchers().run_program)
        self.agent.options = Potato.parse_options({"code_check": True, "verify": False})
        fill = tool('{"steps":[{"action":"fill","mark":77,"value":"Đà Nắng"}]}', "act", "fill")
        self.create.side_effect = [reply(fill), reply(fill), reply(tool("{}", "finish", "done"))]
        await self.agent.run(f"{WEB_DESKTOP}\nBranches: Hà Nội, Đà Nẵng", self.env, self.context)
        held, sent = [s for s in self.read_trace().steps if s.tool_calls and s.tool_calls[0].function_name == "act"]
        content = held.observation.results[0].content
        self.assertTrue(content.startswith("Not sent yet. This call has other accents"), content)
        self.assertIn('"Đà Nắng" (seen: "Đà Nẵng")', content)
        self.assertIn("code_check", held.extra)
        self.assertNotIn("Not sent yet", str(sent.observation.results[0].content))

    async def test_pressed_buttons_are_listed_beside_the_notes(self):
        self.use_desktop(vouchers().run_program)
        self.agent.options = Potato.parse_options({"planning": True, "verify": False})
        self.create.side_effect = [
            reply(click("PC-4401", "open", plan="PC-4401 fits the rules")),
            reply(click("Approve", "approve", plan="PC-4401 approved")),
            reply(tool("{}", "finish", "done")),
        ]
        await self.agent.run(WEB_DESKTOP, self.env, self.context)
        note = self.create.await_args.kwargs["messages"][-1]["content"][-1]["text"]
        self.assertIn('1) PC-4401: click "Approve"', note)
        self.assertIn("All your notes so far:\nPC-4401 fits the rules\nPC-4401 approved\n", note)

    async def test_finish_gate_blocks_missing_outputs_and_caps_retries(self):
        self.agent.options = Potato.parse_options({"post_write_verify": False})
        self.create.side_effect = [
            reply(tool("{}", "finish", "first")),
            reply(tool('{"command":"echo ok"}', "run_shell", "fix")),
            reply(tool("{}", "finish", "second")),
        ]
        self.env.exec.side_effect = [
            ExecResult(return_code=0, stdout=json.dumps(["/app/output/answer.json: file is missing."])),
            ExecResult(return_code=0, stdout="ok"),
            ExecResult(return_code=0, stdout="[]"),
        ]
        await self.agent.run("Write `/app/output/answer.json`.", self.env, self.context)
        trace = self.read_trace()
        self.assertEqual(trace.extra["stop_reason"], "finish")
        self.assertEqual(
            trace.steps[2].extra["verify_blocked"], ["/app/output/answer.json: file is missing."]
        )
        self.assertIn("Finish blocked", trace.steps[2].observation.results[0].content)
        self.assertEqual(self.create.await_count, 3)

        # Repeated failures stop blocking after MAX_VERIFY_BLOCKS=2.
        self.create.reset_mock(side_effect=True)
        self.env.exec.reset_mock(side_effect=True)
        self.create.return_value = reply(tool("{}", "finish", "loop"))
        self.env.exec.return_value = ExecResult(
            return_code=0, stdout=json.dumps(["/app/output/answer.json: file is missing."])
        )
        await self.agent.run("Write `/app/output/answer.json`.", self.env, self.context)
        self.assertEqual(self.create.await_count, 3)
        self.assertEqual(self.read_trace().extra["stop_reason"], "finish")

    async def test_http_finish_without_required_report_is_recorded_as_incomplete(self):
        self.use_desktop(vouchers().run_program)
        self.create.return_value = reply(tool("{}", "finish"))
        await self.agent.run(WEB_DESKTOP, self.env, self.context)
        self.assertEqual(self.read_trace().extra["stop_reason"], "missing_report")
        self.env.exec.assert_not_awaited()

    async def test_repeated_desktop_errors_bring_a_hint_and_never_end_the_trial(self):
        image = np.full((800, 1280, 3), 217, np.uint8)
        image[100:104, 100:900] = 0
        self.use_desktop(still(image))
        self.agent.options = Potato.parse_options({"verify": False, "prefetch": False})
        wrong = '{"steps":[{"action":"click","mark":7}]}'
        self.create.side_effect = [
            *(reply(tool(wrong, "act", f"try-{n}")) for n in range(4)), reply(tool("{}", "finish", "done"))
        ]
        await self.agent.run("Use DISPLAY=:99", self.env, self.context)
        trace = self.read_trace()
        self.assertEqual(trace.extra["stop_reason"], "finish")
        contents = [str(step.observation.results[0].content) for step in trace.steps if step.observation]
        self.assertNotIn("The same error again", contents[0])
        self.assertTrue(all("The same error again" in content for content in contents[1:4]))

    async def test_web_get_is_dispatched_in_the_task_container(self):
        url = "http://shop.local:8080/orders"
        self.create.side_effect = [
            reply(tool(json.dumps({"url": url}), "web_get", "get")),
            reply(tool("{}", "finish", "done")),
        ]
        self.env.exec.return_value = ExecResult(
            return_code=0, stdout='{"kind":"html","data_path":"/tmp/potato-web-test.json"}'
        )
        await self.agent.run(f"Read {url} using /app/.session", self.env, self.context)
        command = shlex.split(self.env.exec.await_args.args[0])
        self.assertEqual(command[:3], ["python3", "-I", "-c"])
        self.assertEqual(command[-2], url)
        self.assertEqual(json.loads(command[-1]), [["http", "shop.local", 8080]])
        last_request = self.create.await_args.kwargs
        self.assertIn("web_get", {t["function"]["name"] for t in last_request["tools"]})
        self.assertEqual(
            json.loads(last_request["messages"][-1]["content"])["data_path"],
            "/tmp/potato-web-test.json",
        )
        self.assertEqual(self.read_trace().extra["stop_reason"], "finish")

    async def test_finish_is_blocked_until_each_confirmation_is_submitted(self):
        site = "http://shop.local:8080"

        def submit(path, fields, call_id):
            arguments = {"url": site + path, "fields": fields}
            return reply(tool(json.dumps(arguments), "web_submit", call_id))

        def page(pending, record="", status=200):
            form = {
                "action": site + "/confirm",
                "method": "POST",
                "fields": [{"name": "id", "type": "hidden", "value": record}],
            }
            payload = {"http_status": status, "needs_confirmation": pending}
            if pending:
                payload.update(forms=[form], confirm_actions=[site + "/confirm"])
            return ExecResult(return_code=0, stdout=json.dumps(payload))

        self.env.exec.side_effect = [
            page(True, "7"),
            page(True, "8"),
            page(False),
            page(False, status=400),
            page(False),
        ]
        self.create.side_effect = [
            submit("/approve", {"id": 7}, "a"),
            submit("/approve", {"id": 8}, "b"),
            submit("/confirm", {"id": "7"}, "c"),
            submit("/confirm", {"id": "8"}, "d"),  # A failed step resolves nothing.
            reply(tool("{}", "finish", "early")),
            submit("/confirm", {"id": "8"}, "e"),
            reply(tool("{}", "finish", "done")),
        ]
        await self.agent.run(f"Approve on {site} using /app/.session", self.env, self.context)
        trace = self.read_trace()
        blocked = [s.extra["verify_blocked"] for s in trace.steps if "verify_blocked" in (s.extra or {})]
        self.assertEqual(len(blocked), 1)
        self.assertEqual(len(blocked[0]), 1)
        self.assertIn("not applied", blocked[0][0])
        self.assertEqual(trace.extra["stop_reason"], "finish")
        self.assertTrue(trace.agent.extra["web_submit"])

    async def test_web_submit_can_be_disabled(self):
        self.agent.options = Potato.parse_options({"web_submit": False})
        self.create.return_value = reply(tool("{}", "finish"))
        await self.agent.run(
            "Read http://shop.local:8080 using /app/.session", self.env, self.context
        )
        names = {t["function"]["name"] for t in self.create.await_args.kwargs["tools"]}
        self.assertIn("web_get", names)
        self.assertNotIn("web_submit", names)
        trace = self.read_trace()
        self.assertNotIn("web_submit", trace.agent.extra)
        self.assertNotIn("web_submit", trace.steps[0].message)

    async def test_bad_web_get_arguments_return_feedback_then_valid_call_runs(self):
        url = "http://shop.local:8080/orders"
        secret_like = "do-not-echo-this-command"
        self.create.side_effect = [
            reply(
                tool(
                    json.dumps({"command": secret_like, "plan": "Read the requested page"}),
                    "web_get",
                    "bad-web",
                )
            ),
            reply(
                tool(
                    json.dumps({"url": url, "plan": "Read the requested page"}),
                    "web_get",
                    "good-web",
                )
            ),
            reply(tool("{}", "finish", "done")),
        ]
        self.env.exec.return_value = ExecResult(
            return_code=0, stdout='{"kind":"html","data_path":"/tmp/page.json"}'
        )

        await self.agent.run(f"Read {url} using /app/.session", self.env, self.context)

        self.assertEqual(self.create.await_count, 3)
        self.assertEqual(self.env.exec.await_count, 1)
        self.assertNotIn(secret_like, self.env.exec.await_args.args[0])
        retry_history = self.create.await_args_list[1].kwargs["messages"]
        self.assertEqual(retry_history[-2]["tool_calls"][0]["id"], "bad-web")
        self.assertEqual(retry_history[-1]["role"], "tool")
        self.assertEqual(retry_history[-1]["tool_call_id"], "bad-web")
        self.assertIn("url", retry_history[-1]["content"])
        self.assertIn("allowed keys: url, plan", retry_history[-1]["content"])
        self.assertNotIn(secret_like, retry_history[-1]["content"])
        trace = self.read_trace()
        failed = trace.steps[2]
        self.assertEqual(failed.extra["argument_error"], {
            "source": "argument_validation", "tool": "web_get",
        })
        self.assertEqual(failed.tool_calls[0].tool_call_id, "bad-web")
        self.assertEqual(failed.observation.results[0].source_call_id, "bad-web")
        self.assertIn("url", failed.observation.results[0].content)
        self.assertNotIn(secret_like, failed.observation.results[0].content)
        self.assertEqual(trace.steps[3].tool_calls[0].tool_call_id, "good-web")
        self.assertEqual(trace.extra["stop_reason"], "finish")

    async def test_bad_run_python_arguments_return_feedback_then_valid_call_runs(self):
        invalid = "must-not-run"
        code = "print('corrected')"
        plan = "Run the corrected code"
        self.create.side_effect = [
            reply(
                tool(
                    json.dumps({"plan": "Run code", "command": invalid}),
                    "run_python",
                    "bad-python",
                )
            ),
            reply(
                tool(
                    json.dumps({"plan": plan, "code": code}),
                    "run_python",
                    "good-python",
                )
            ),
            reply(tool("{}", "finish", "done")),
        ]
        self.env.exec.side_effect = [
            ExecResult(return_code=0, stdout=json.dumps([0, "corrected\\n", "", []])),
            ExecResult(return_code=0),
        ]

        await self.agent.run("Run Python code", self.env, self.context)

        self.assertEqual(self.create.await_count, 3)
        self.assertEqual(self.env.exec.await_count, 2)
        executed = self.env.exec.await_args_list[0].args[0]
        self.assertIn(code, shlex.split(executed))
        self.assertNotIn(invalid, executed)
        retry_history = self.create.await_args_list[1].kwargs["messages"]
        self.assertEqual(retry_history[-2]["tool_calls"][0]["id"], "bad-python")
        self.assertEqual(retry_history[-1]["role"], "tool")
        self.assertEqual(retry_history[-1]["tool_call_id"], "bad-python")
        self.assertIn("allowed keys: code, plan", retry_history[-1]["content"])
        self.assertNotIn(invalid, retry_history[-1]["content"])
        trace = self.read_trace()
        failed = trace.steps[2]
        self.assertEqual(failed.extra["argument_error"], {
            "source": "argument_validation", "tool": "run_python",
        })
        self.assertEqual(failed.tool_calls[0].tool_call_id, "bad-python")
        self.assertEqual(failed.observation.results[0].source_call_id, "bad-python")
        self.assertEqual(trace.steps[3].tool_calls[0].tool_call_id, "good-python")
        self.assertEqual(trace.extra["stop_reason"], "finish")

    async def test_bad_tool_arguments_on_last_turn_keep_turn_cap(self):
        self.agent.options = Potato.parse_options({"max_turns": 1})
        self.create.return_value = reply(
            tool('{"command":"not executable here","plan":"read page"}', "web_get", "bad-web")
        )

        await self.agent.run(
            "Read http://shop.local:8080/orders using /app/.session", self.env, self.context
        )

        self.create.assert_awaited_once()
        self.env.exec.assert_not_awaited()
        trace = self.read_trace()
        self.assertEqual(trace.extra["stop_reason"], "turn_limit")
        self.assertEqual(trace.steps[-1].observation.results[0].source_call_id, "bad-web")

    async def test_web_batch_returns_compact_summary_when_enabled(self):
        self.agent.options = Potato.parse_options({"web_batch": "true"})
        first = "http://shop.local:8080/a"
        second = "http://shop.local:8080/b"
        self.create.side_effect = [
            reply(tool(json.dumps({"urls": [first, second]}), "web_get", "get")),
            reply(tool("{}", "finish", "done")),
        ]
        batch = {
            "batch": True,
            "count": 2,
            "ok": 1,
            "failed": 1,
            "result_path": "/tmp/batch.json",
            "errors": [{"index": 1, "url": second, "error": "HTTP 404."}],
        }
        self.env.exec.return_value = ExecResult(
            return_code=0, stdout=json.dumps(batch)
        )
        await self.agent.run(
            f"Read {first} and {second} using /app/.session",
            self.env,
            self.context,
        )
        request = self.create.await_args.kwargs
        web_tool = next(
            t for t in request["tools"] if t["function"]["name"] == "web_get"
        )
        properties = web_tool["function"]["parameters"]["properties"]
        self.assertIn("file", properties)
        self.assertEqual(properties["url"]["type"], "string")
        self.assertEqual(properties["urls"]["type"], "array")
        trace = self.read_trace()
        self.assertEqual(
            trace.steps[0].message,
            SYSTEM_PROMPT + WEB_PROMPT + WEB_SUBMIT_PROMPT + WEB_BATCH_PROMPT
            + "\nScanned PDFs: read_pdf returns page images; use pages=[...] to view several at once. "
            "With several files, skim each first page to triage before reading deeply. "
            "Note facts in Python variables."
            + DELIVERY_PLAN_PROMPT
        )
        self.assertTrue(trace.agent.extra["web_get"])
        self.assertTrue(trace.agent.extra["web_batch"])
        args = shlex.split(self.env.exec.await_args.args[0])
        self.assertEqual(args[4], "--batch")
        self.assertEqual(json.loads(args[5])["urls"], [first, second])
        observation = json.loads(request["messages"][-1]["content"])
        self.assertEqual(
            (observation["source"], observation["batch"], observation["count"], observation["ok"]),
            ("web_get", True, 2, 1),
        )
        self.assertEqual(observation["result_path"], "/tmp/batch.json")
        self.assertEqual(observation["errors"][0]["error"], "HTTP 404.")
        self.assertNotIn("data_path", observation)
        self.assertNotIn("stdout", observation)

    async def test_web_python_changes_prompt_and_setup_only_when_enabled(self):
        task = "Read http://shop.local:8080 using /app/.session"
        self.env.exec.return_value = ExecResult(
            return_code=0, stdout=json.dumps([0, "", "", []])
        )
        runs = []
        for options in ({"web_batch": True}, {"web_batch": True, "web_python": True}):
            self.agent.options = Potato.parse_options(options)
            self.env.exec.reset_mock()
            self.create.side_effect = [
                reply(tool('{"code":"1","plan":"read"}', "run_python", "py")),
                reply(tool("{}", "finish", "done")),
            ]
            await self.agent.run(task, self.env, self.context)
            trace = self.read_trace()
            command = shlex.split(self.env.exec.await_args_list[0].args[0])
            runs.append((trace, self.create.await_args.kwargs["tools"], command))
        (off, off_tools, off_command), (on, on_tools, on_command) = runs
        others = [[t for t in tools if t["function"]["name"] not in ("web_get", "web_submit")] for tools in (off_tools, on_tools)]
        self.assertEqual(others[0], others[1])
        self.assertNotIn("web_python", off.agent.extra)
        self.assertTrue(on.agent.extra["web_python"])
        (own, provided), = WEB_PYTHON_PROMPTS
        self.assertEqual(off.steps[0].message.count(own), 1)
        self.assertEqual(
            on.steps[0].message,
            off.steps[0].message.replace(
                WEB_PROMPT + WEB_SUBMIT_PROMPT + WEB_BATCH_PROMPT,
                WEB_PYTHON_PROMPT + WEB_POST_PROMPT + NUMBER_PROMPT,
            ).replace(own, provided),
        )
        self.assertIn("web_post", on_command[-1])
        self.assertEqual(len(on_command), len(off_command) + 1)
        self.assertIn("web_pages", on_command[-1])

    async def test_web_post_changes_block_finish_until_confirmed(self):
        site = "http://shop.local:8080"
        self.agent.options = Potato.parse_options({"web_python": True})

        def post(path, pending):
            form = {"action": site + "/confirm",
                    "fields": [{"name": "id", "type": "hidden", "value": "7"}]}
            return {
                "url": site + path,
                "fields": {"id": "7"},
                "result": {
                    "http_status": 200, "needs_confirmation": pending,
                    "confirm_actions": [form["action"]] if pending else [],
                    "forms": [form] if pending else [],
                },
            }

        def ran(value):
            return ExecResult(return_code=0, stdout=json.dumps(value))

        cell = ran([0, "", "", []])
        self.env.exec.side_effect = [
            cell, ran({"offset": 10, "posts": [post("/approve", True)]}),
            cell, ExecResult(return_code=1),  # A failed read does not fail the turn.
            cell, ran({"offset": 20, "posts": [post("/confirm", False)]}),
            ExecResult(return_code=0),
        ]

        def run(code, call_id):
            return reply(tool(json.dumps({"code": code, "plan": "p"}), "run_python", call_id))

        self.create.side_effect = [
            run("web_post(u, f)", "a"),
            reply(tool("{}", "finish", "early")),
            run("pass", "b"),
            run("pass", "c"),
            reply(tool("{}", "finish", "done")),
        ]
        await self.agent.run(f"Approve on {site} using /app/.session", self.env, self.context)
        trace = self.read_trace()
        extras = [step.extra or {} for step in trace.steps]
        blocked = [e["verify_blocked"] for e in extras if "verify_blocked" in e]
        self.assertIn("web_submit or web_post", blocked[0][0])
        self.assertEqual(len(blocked), 1)
        posts = [e["web_posts"] for e in extras if "web_posts" in e]
        self.assertEqual([p[0]["needs_confirmation"] for p in posts], [True, False])
        self.assertEqual(self.env.exec.await_args_list[3].args[0].split()[-1], "10")
        self.assertEqual(trace.extra["stop_reason"], "finish")

    async def test_web_post_needs_web_submit(self):
        self.agent.options = Potato.parse_options({"web_python": True, "web_submit": False})
        self.create.return_value = reply(tool("{}", "finish"))
        await self.agent.run(
            "Read http://shop.local:8080 using /app/.session", self.env, self.context
        )
        self.assertNotIn("web_post", self.read_trace().steps[0].message)

    async def test_web_python_needs_a_web_origin(self):
        self.agent.options = Potato.parse_options({"web_python": True})
        self.create.return_value = reply(tool("{}", "finish"))
        await self.agent.run("Inspect", self.env, self.context)
        trace = self.read_trace()
        self.assertNotIn("web_python", trace.agent.extra)
        self.assertNotIn(WEB_PYTHON_PROMPT, trace.steps[0].message)

    async def test_web_get_preserves_v33_surface_when_delivery_planning_is_disabled(self):
        self.agent.options = Potato.parse_options({"delivery_planning": False})
        self.create.return_value = reply(tool("{}", "finish"))
        url = "http://shop.local:8080/orders"
        await self.agent.run(f"Read {url} using /app/.session", self.env, self.context)
        request = self.create.await_args.kwargs
        web_tool = next(
            t for t in request["tools"] if t["function"]["name"] == "web_get"
        )
        self.assertEqual(
            web_tool["function"]["parameters"],
            {
                "type": "object",
                "properties": {"url": {"type": "string", "maxLength": 4096}},
                "required": ["url"],
                "additionalProperties": False,
            },
        )
        trace = self.read_trace()
        self.assertEqual(
            trace.steps[0].message,
            SYSTEM_PROMPT + WEB_PROMPT + WEB_SUBMIT_PROMPT
            + "\nScanned PDFs: read_pdf returns page images; use pages=[...] to view several at once. "
            "With several files, skim each first page to triage before reading deeply. "
            "Note facts in Python variables.",
        )
        self.assertNotIn("web_batch", trace.agent.extra)
        self.assertTrue(trace.agent.extra["web_get"])

    async def test_default_configuration_uses_harbor_model_without_thinking(self):
        self.create.return_value = reply(tool("{}", "finish"))
        await self.agent.run("Inspect", self.env, self.context)
        request = self.create.await_args.kwargs
        self.assertEqual(request["model"], "test-model")
        self.assertEqual(request["max_tokens"], 8192)
        self.assertNotIn("extra_body", request)
        self.assertNotIn("reasoning_effort", request)
        self.assertEqual(
            self.read_trace().agent.extra,
            {
                "max_turns": 30,
                "thinking": False,
                "max_tokens": 8192,
                "python_state": False,
                "early_output": False,
                "progress_checkpoints": True,
                "post_write_verify": True,
                "pdf_render": True,
                "file_copy": False,
                "planning": True,
                "delivery_planning": True,
                "verify": True,
            },
        )

    async def test_v43_tools_can_be_opted_out_independently(self):
        self.agent.options = Potato.parse_options({
            "pdf_render": False, "file_copy": False, "verify": False,
        })
        self.create.return_value = reply(tool("{}", "finish"))
        await self.agent.run("Write `/app/output/exports/`.", self.env, self.context)
        request = self.create.await_args.kwargs
        names = [item["function"]["name"] for item in request["tools"]]
        self.assertNotIn("copy_files", names)
        read_pdf_tool = next(item for item in request["tools"] if item["function"]["name"] == "read_pdf")
        self.assertNotIn("page", read_pdf_tool["function"]["parameters"]["properties"])
        self.assertNotIn("copy_files", request["messages"][0]["content"])
        self.assertNotIn("page=N", request["messages"][0]["content"])
        extra = self.read_trace().agent.extra
        self.assertFalse(extra["pdf_render"])
        self.assertFalse(extra["file_copy"])

    async def test_delivery_planning_can_be_opted_out(self):
        self.agent.options = Potato.parse_options({"delivery_planning": False, "verify": False})
        self.create.return_value = reply(tool("{}", "finish"))
        await self.agent.run("Inspect", self.env, self.context)
        request = self.create.await_args.kwargs
        self.assertEqual(self.create.await_count, 1)
        self.assertEqual(
            request["messages"][0]["content"],
            SYSTEM_PROMPT
            + "\nScanned PDFs: read_pdf returns page images; use pages=[...] to view several at once. "
            "With several files, skim each first page to triage before reading deeply. "
            "Note facts in Python variables."
            + "\nYou have 30 calls left including this one and finish.",
        )
        self.assertTrue(
            all(
                "plan" not in item["function"]["parameters"]["properties"]
                for item in request["tools"]
            )
        )
        trace = self.read_trace()
        self.assertEqual(trace.agent.version, "4.5")
        self.assertFalse(trace.agent.extra["planning"])
        self.assertFalse(trace.agent.extra["delivery_planning"])

    async def test_delivery_plan_metadata_and_final_budget_focus_use_existing_calls(self):
        calls = []
        for index in range(25):
            args = {"command": "true"}
            if index == 0:
                args["plan"] = (
                    "Deliverable: inspect. Evidence remaining: none. "
                    "Write/readback: no artifact requested."
                )
            calls.append(reply(tool(json.dumps(args), call_id=f"call-{index}")))
        calls.append(reply(tool("{}", "finish", "done")))
        self.create.side_effect = calls
        self.env.exec.return_value = ExecResult(return_code=0)

        await self.agent.run("Inspect", self.env, self.context)

        self.assertEqual(self.create.await_count, 26)
        request_at_six_left = self.create.await_args_list[24].kwargs
        self.assertIn("6 calls left", request_at_six_left["messages"][0]["content"])
        note = json.loads(request_at_six_left["messages"][-1]["content"])["harness_note"]
        self.assertIn("Final-budget focus", note)
        self.assertIn("decision-critical blocker", note)
        self.assertIn(
            "plan", request_at_six_left["tools"][0]["function"]["parameters"]["properties"]
        )
        trace = self.read_trace()
        self.assertEqual(
            trace.steps[2].tool_calls[0].arguments["plan"],
            "Deliverable: inspect. Evidence remaining: none. Write/readback: no artifact requested.",
        )
        self.assertNotIn("plan", trace.steps[3].tool_calls[0].arguments)

    async def test_planning_tracks_work_without_extra_actions(self):
        self.agent.options = Potato.parse_options({"planning": "true"})
        first = {"path": "/rules.pdf", "offset": 5, "plan": "Read rules, check eligibility"}
        second = {"command": "ls", "plan": "Rules read, verify saved output"}
        self.create.side_effect = [
            reply(tool(json.dumps(first), "read_pdf")),
            reply(tool(json.dumps(second), call_id="call-2")),
            reply(tool("{}", "finish", "call-3")),
        ]
        self.env.exec.return_value = ExecResult(return_code=0, stdout="answer.json")
        with patch("potato.tools.read_pdf", return_value={"stdout": "rules"}) as pdf:
            await self.agent.run("Read rules and check output", self.env, self.context)
        pdf.assert_awaited_once_with(
            "/rules.pdf", ANY, ANY, offset=5, page=None, render_enabled=True
        )
        self.env.exec.assert_awaited_once()
        self.assertEqual(self.env.exec.await_args.args, ("ls",))
        self.assertEqual(self.create.await_count, 3)
        trace = self.read_trace()
        self.assertTrue(trace.agent.extra["planning"])
        self.assertEqual(trace.steps[2].tool_calls[0].arguments, first)
        self.assertEqual(trace.steps[3].tool_calls[0].arguments, second)
        for definition in self.create.await_args.kwargs["tools"]:
            function = definition["function"]
            self.assertEqual(
                "plan" in function["parameters"]["properties"], function["name"] != "finish"
            )
        for request, action in zip(self.create.await_args_list[1:], [first, second], strict=True):
            last = request.kwargs["messages"][-1]
            self.assertIn(action["plan"], json.loads(last["content"])["harness_note"])
        self.assertNotIn(first["plan"], json.dumps(self.create.await_args.kwargs["messages"]))

    @patch.dict("os.environ", VNPTAI_MODELS="team/v-swift, team/v-flash, team/v-pro")
    async def test_model_options_reach_request_and_trace(self):
        self.create.return_value = reply(tool("{}", "finish"))
        for model in ("team/v-swift", "team/v-flash", "team/v-pro"):
            with self.subTest(model=model):
                self.agent.options = Potato.parse_options(
                    {"model_id": model, "thinking": "true", "max_turns": "40"}
                )
                await self.agent.run("Inspect", self.env, self.context)
                request = self.create.await_args.kwargs
                self.assertEqual(request["model"], model)
                self.assertEqual(request["max_tokens"], 8192)
                self.assertIn("40 calls left", request["messages"][0]["content"])
                if model == "team/v-pro":
                    self.assertEqual(request["reasoning_effort"], "medium")
                    self.assertNotIn("extra_body", request)
                else:
                    self.assertEqual(
                        request["extra_body"], {"chat_template_kwargs": {"enable_thinking": True}}
                    )
                    self.assertNotIn("reasoning_effort", request)
                trace = self.read_trace()
                self.assertEqual(trace.agent.model_name, model)
                self.assertTrue(trace.agent.extra["thinking"])
                self.assertEqual(trace.steps[2].extra["turns_left"], 40)

    def test_short_model_names_are_looked_up_in_the_list_of_the_contest(self):
        options = Potato.parse_options({"model_id": "v-pro", "desktop_model": "v-swift"})
        for listed, files, screen in (
            ("a/v-flash, a/v-swift, a/v-pro", "a/v-pro", "a/v-swift"),
            ("a/v-flash,a/v-pro", "a/v-pro", "b/v-flash"),  # Not listed: the model of the connection.
            ("", "b/v-pro", "b/v-swift"),  # No list: named like the model of the connection.
        ):
            with self.subTest(listed=listed), patch.dict("os.environ", VNPTAI_MODELS=listed):
                self.assertEqual(options.select_model("b/v-flash"), files)
                self.assertEqual(options.select_model("b/v-flash", desktop=True), screen)

    @patch.dict("os.environ", VNPTAI_MODELS="team/v-swift")
    async def test_disallowed_model_fails_before_gateway_call(self):
        self.agent.options = Potato.parse_options({"model_id": "other/v-swift"})
        with self.assertRaisesRegex(ValueError, "VNPTAI_MODELS"):
            await self.agent.run("Inspect", self.env, self.context)
        self.client.assert_not_called()
        self.env.exec.assert_not_awaited()

    def test_invalid_experiment_settings_are_rejected(self):
        for options in ({"max_turns": 0}, {"max_turns": 81}, {"thinking": "maybe"}, {"turns": 40}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                Potato.parse_options(options)

    async def test_error_then_repair_then_finish(self):
        self.agent.options = Potato.parse_options({"delivery_planning": False})
        first = reply(tool('{"command":"python missing.py"}'))
        first.choices[0].message.content = "Checking the script"
        second = reply(tool('{"command":"pwd && ls"}', call_id="call-2"), response_id="r2")
        done = reply(tool("{}", "finish", "call-3"), response_id="r3")
        self.create.side_effect = [first, second, done]
        self.env.exec.side_effect = [
            ExecResult(return_code=2, stderr="File not found"),
            ExecResult(return_code=0, stdout="/app\nfiles\n"),
        ]
        await self.agent.run("Inspect the workspace", self.env, self.context)

        self.assertEqual(self.create.await_count, 3)
        self.assertEqual(self.client.call_args.kwargs["max_retries"], 0)
        self.assertEqual(
            [c.args[0] for c in self.env.exec.await_args_list], ["python missing.py", "pwd && ls"]
        )
        request = self.create.await_args.kwargs
        self.assertEqual(request["tool_choice"], "required")
        self.assertFalse(request["parallel_tool_calls"])
        history = request["messages"]
        self.assertEqual(
            [m["role"] for m in history],
            ["system", "user", "assistant", "tool", "assistant", "tool"],
        )
        self.assertEqual(history[2], first.choices[0].message.model_dump(exclude_none=True))
        self.assertEqual(
            json.loads(history[3]["content"]),
            {"return_code": 2, "stderr": "File not found", "stdout": ""},
        )
        self.assertEqual(json.loads(history[5]["content"])["stdout"], "/app\nfiles\n")
        trace = self.read_trace()
        self.assertEqual(trace.extra["stop_reason"], "finish")
        self.assertEqual(
            [s.extra["response_id"] for s in trace.steps[2:]], ["response-1", "r2", "r3"]
        )
        for step, message in zip(trace.steps[2:4], [history[3], history[5]], strict=True):
            obs = step.observation.results[0]
            self.assertEqual(obs.source_call_id, message["tool_call_id"])
            self.assertEqual(obs.content, message["content"])
        self.assertEqual(trace.steps[-1].tool_calls[0].function_name, "finish")
        self.assertEqual(self.context.n_input_tokens, 126)
        self.assertEqual(self.context.n_output_tokens, 24)

    async def test_image_is_sent_as_tool_result_and_logged_as_a_file(self):
        self.agent.options = Potato.parse_options({"delivery_planning": False})
        # A 1x1 PNG. The path is deliberately unsafe to interpolate into a shell.
        png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        path = "/app/files/it's $(echo hi).png"
        self.create.side_effect = [
            reply(tool(json.dumps({"path": path}), "view_image", "image-id")),
            reply(tool("{}", "finish", "done"), response_id="r2"),
        ]
        self.env.exec.return_value = ExecResult(return_code=0, stdout=png)
        await self.agent.run("Inspect the image", self.env, self.context)

        command = self.env.exec.await_args.args[0]
        self.assertIn(shlex.quote(path), command)
        request = self.create.await_args.kwargs
        self.assertIn("view_image", [t["function"]["name"] for t in request["tools"]])
        feedback = request["messages"][-1]
        self.assertEqual(feedback["role"], "tool")
        self.assertEqual(feedback["tool_call_id"], "image-id")
        self.assertEqual(
            feedback["content"],
            [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + png}}],
        )
        trace = self.read_trace()
        self.assertTrue(trace.has_multimodal_content())
        self.assertNotIn(png, trace.model_dump_json())
        result = trace.steps[2].observation.results[0]
        self.assertEqual(result.source_call_id, "image-id")
        source = result.content[0].source
        self.assertEqual(source.media_type, "image/png")
        self.assertEqual((self.agent.logs_dir / source.path).read_bytes(), base64.b64decode(png))

    async def test_vision_facts_default_off_keeps_image_and_no_subcall(self):
        png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        self.create.side_effect = [
            reply(tool('{"path":"/app/doc.png"}', "view_image", "image-id")),
            reply(tool("{}", "finish", "done"), response_id="r2"),
        ]
        self.env.exec.return_value = ExecResult(return_code=0, stdout=png)
        await self.agent.run("Inspect the document", self.env, self.context)
        self.assertEqual(self.create.await_count, 2)
        history = self.create.await_args_list[1].kwargs["messages"]
        self.assertEqual(
            history[-1]["content"][0],
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + png}},
        )
        trace = self.read_trace()
        self.assertNotIn("vision_facts", trace.agent.extra)
        self.assertTrue(all(step.model_name is None for step in trace.steps))

    async def test_vision_facts_replaces_image_and_records_separate_model_usage(self):
        png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        self.agent.options = Potato.parse_options(
            {"vision_facts": "true", "delivery_planning": False}
        )
        self.create.side_effect = [
            reply(tool('{"path":"/app/doc.png"}', "view_image", "image-id")),
            facts_reply(),
            reply(tool("{}", "finish", "done"), response_id="r2"),
        ]
        self.env.exec.return_value = ExecResult(return_code=0, stdout=png)
        await self.agent.run("Inspect the document", self.env, self.context)

        calls = self.create.await_args_list
        self.assertEqual(len(calls), 3)
        vision_request = calls[1].kwargs
        self.assertEqual(vision_request["model"], VISION_MODEL)
        self.assertEqual(vision_request["max_tokens"], VISION_MAX_TOKENS)
        self.assertLessEqual(vision_request["timeout"], 45)
        vision_content = vision_request["messages"][-1]["content"]
        self.assertEqual(
            vision_content[1]["image_url"]["url"], "data:image/png;base64," + png
        )
        tool_message = calls[2].kwargs["messages"][-1]
        self.assertIsInstance(tool_message["content"], str)
        facts = json.loads(tool_message["content"])
        self.assertEqual(facts["source"], "vision_facts")
        self.assertEqual(facts["facts"][0]["fact"], "Total is 123,456 VND")
        self.assertEqual(facts["facts"][0]["source"], "total row")
        self.assertEqual(facts["uncertain"], ["faint stamp"])

        trace = self.read_trace()
        self.assertTrue(trace.agent.extra["vision_facts"])
        self.assertEqual(len(trace.steps), 5)
        self.assertEqual(trace.steps[2].metrics.prompt_tokens, 42)
        self.assertEqual(trace.steps[3].model_name, VISION_MODEL)
        self.assertEqual(trace.steps[3].metrics.prompt_tokens, 1000)
        self.assertEqual(trace.steps[3].metrics.completion_tokens, 50)
        self.assertEqual(trace.steps[3].extra["outcome"], "facts")
        self.assertEqual(trace.steps[3].extra["vision_subcall"], True)
        self.assertEqual(self.context.n_input_tokens, 42 + 1000 + 42)
        self.assertEqual(self.context.n_output_tokens, 8 + 50 + 8)
        usage = compute_model_usage(trace)
        self.assertEqual(usage["test-model"].n_input_tokens, 84)
        self.assertEqual(usage[VISION_MODEL].n_input_tokens, 1000)
        self.assertEqual(usage[VISION_MODEL].n_output_tokens, 50)

    async def test_vision_facts_failure_falls_back_to_original_image(self):
        png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        self.agent.options = Potato.parse_options(
            {"vision_facts": "true", "delivery_planning": False}
        )
        self.create.side_effect = [
            reply(tool('{"path":"/app/doc.png"}', "view_image", "image-id")),
            RuntimeError("vision gateway failed"),
            reply(tool("{}", "finish", "done"), response_id="r2"),
        ]
        self.env.exec.return_value = ExecResult(return_code=0, stdout=png)
        await self.agent.run("Inspect the document", self.env, self.context)
        history = self.create.await_args_list[2].kwargs["messages"]
        self.assertEqual(
            history[-1]["content"],
            [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + png}}],
        )
        trace = self.read_trace()
        self.assertTrue(trace.has_multimodal_content())
        self.assertEqual(len(trace.steps), 4)

    async def test_vision_facts_malformed_response_falls_back_and_records_usage(self):
        png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        self.agent.options = Potato.parse_options(
            {"vision_facts": "true", "delivery_planning": False}
        )
        self.create.side_effect = [
            reply(tool('{"path":"/app/doc.png"}', "view_image", "image-id")),
            facts_reply(content="not json"),
            reply(tool("{}", "finish", "done"), response_id="r2"),
        ]
        self.env.exec.return_value = ExecResult(return_code=0, stdout=png)
        await self.agent.run("Inspect the document", self.env, self.context)
        history = self.create.await_args_list[2].kwargs["messages"]
        self.assertIsInstance(history[-1]["content"], list)
        trace = self.read_trace()
        self.assertEqual(trace.steps[3].extra["outcome"], "fallback")
        self.assertEqual(trace.steps[3].metrics.prompt_tokens, 1000)

    async def test_vision_facts_reuses_cached_facts_for_identical_content(self):
        png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        self.agent.options = Potato.parse_options(
            {"vision_facts": "true", "delivery_planning": False}
        )
        self.create.side_effect = [
            reply(tool('{"path":"/app/a.png"}', "view_image", "first")),
            facts_reply(),
            reply(tool('{"path":"/app/b.png"}', "view_image", "second"), response_id="r2"),
            reply(tool("{}", "finish", "done"), response_id="r3"),
        ]
        self.env.exec.return_value = ExecResult(return_code=0, stdout=png)
        await self.agent.run("Inspect both documents", self.env, self.context)
        self.assertEqual(self.create.await_count, 4)
        first_tool = self.create.await_args_list[2].kwargs["messages"][-1]["content"]
        second_tool = self.create.await_args_list[3].kwargs["messages"][-1]["content"]
        self.assertEqual(first_tool, second_tool)
        self.assertEqual(json.loads(second_tool)["source"], "vision_facts")
        trace = self.read_trace()
        vision_steps = [s for s in trace.steps if s.model_name == VISION_MODEL]
        self.assertEqual(len(vision_steps), 1)

    async def test_jpeg_payload_bypasses_shell_text_clipping(self):
        # Mock the JPEG boundary markers and a payload larger than the shell text limit.
        data = b"\xff\xd8\xff" + b"x" * 2500 + b"\xff\xd9"
        encoded = base64.b64encode(data).decode()
        self.create.side_effect = [
            reply(tool('{"path":"/tmp/photo"}', "view_image")),
            reply(tool("{}", "finish", "done")),
        ]
        self.env.exec.return_value = ExecResult(return_code=0, stdout=encoded)
        await self.agent.run("Inspect the photo", self.env, self.context)
        content = self.create.await_args.kwargs["messages"][-1]["content"]
        self.assertEqual(content[0]["image_url"]["url"], "data:image/jpeg;base64," + encoded)

    async def test_binary_shell_output_is_omitted_but_errors_survive(self):
        self.create.side_effect = [
            reply(tool('{"command":"cat data.xlsx"}')),
            reply(tool("{}", "finish", "done")),
        ]
        self.env.exec.return_value = ExecResult(
            return_code=0, stdout="PK\x03\x04\x00\ufffd" * 500, stderr="Cảnh báo"
        )
        await self.agent.run("Inspect the workbook", self.env, self.context)
        output = json.loads(self.create.await_args.kwargs["messages"][-1]["content"])
        self.assertIn("Binary output omitted", output["stdout"])
        self.assertEqual(output["stderr"], "Cảnh báo")
        self.assertNotIn("\ufffd", self.read_trace().model_dump_json())

    async def test_failed_image_returns_feedback_and_allows_another_call(self):
        self.create.side_effect = [
            reply(tool('{"path":"/app/missing.png"}', "view_image")),
            reply(tool('{"command":"ls"}', call_id="retry")),
            reply(tool("{}", "finish", "done")),
        ]
        self.env.exec.side_effect = [
            ExecResult(return_code=1, stderr="No such file"),
            ExecResult(return_code=0, stdout="files"),
        ]
        await self.agent.run("Find the image", self.env, self.context)
        history = self.create.await_args.kwargs["messages"]
        self.assertIn("Cannot read", history[3]["content"])
        self.assertEqual(history[3]["tool_call_id"], "call-1")
        self.assertEqual(history[5]["tool_call_id"], "retry")
        self.assertFalse(self.read_trace().has_multimodal_content())

    @patch("potato.tools.MAX_IMAGE_BYTES", 16)
    async def test_invalid_image_data_is_not_forwarded(self):
        for data in ["invalid!", "YWJj", base64.b64encode(b"a" * 17).decode()]:
            with self.subTest(data=data):
                self.create.side_effect = [
                    reply(tool('{"path":"/tmp/image.png"}', "view_image")),
                    reply(tool("{}", "finish", "done")),
                ]
                self.env.exec.return_value = ExecResult(return_code=0, stdout=data)
                await self.agent.run("Inspect image", self.env, self.context)
                content = self.create.await_args.kwargs["messages"][-1]["content"]
                self.assertIsInstance(content, str)
                self.assertNotIn(data, content)
                self.assertFalse(self.read_trace().has_multimodal_content())

    async def test_finish_accepts_an_optional_summary_without_running_shell(self):
        self.create.return_value = reply(tool('{"reason":"Saved and checked"}', "finish"))
        await self.agent.run("Complete the task", self.env, self.context)
        self.env.exec.assert_not_awaited()
        trace = self.read_trace()
        self.assertEqual(trace.extra["stop_reason"], "finish")
        self.assertEqual(trace.steps[-1].tool_calls[0].arguments, {"reason": "Saved and checked"})

    async def test_cookie_is_masked_in_history_and_on_disk(self):
        self.create.side_effect = [
            reply(tool('{"command":"inspect"}')),
            reply(tool("{}", "finish", "call-2")),
        ]
        self.env.exec.return_value = ExecResult(
            return_code=0,
            stdout="session=private-cookie\n",
            stderr="Session=private-cookie; Path=/",
        )
        await self.agent.run("Inspect the workspace", self.env, self.context)
        history = self.create.await_args.kwargs["messages"]
        self.assertIn("session=[redacted]", history[-1]["content"])
        self.assertNotIn("private-cookie", str(history))
        self.assertNotIn("private-cookie", self.read_trace().model_dump_json())

    async def test_session_dump_is_skipped_but_in_container_use_is_allowed(self):
        request = 'curl -b "$(cat /app/.session)" http://shop.local/admin'
        self.create.side_effect = [
            reply(tool(json.dumps({"command": cmd}), call_id=f"call-{i}"))
            for i, cmd in enumerate(
                [
                    "cat /app/.session | xxd",
                    "od -c /app/.session",
                    "curl -b /app/.session http://shop.local/admin",
                    request,
                ]
            )
        ] + [reply(tool("{}", "finish", "done"))]
        self.env.exec.return_value = ExecResult(return_code=0, stdout="OK")
        await self.agent.run("Read the admin page", self.env, self.context)
        self.env.exec.assert_awaited_once_with(request, timeout_sec=60)
        trace = self.read_trace()
        for step in trace.steps[2:4]:
            result = step.observation.results[0]
            self.assertIn("Do not dump", result.content)
            self.assertEqual(result.source_call_id, step.tool_calls[0].tool_call_id)
        self.assertIn("$(cat /app/.session)", trace.steps[4].observation.results[0].content)

    async def test_turn_limit_and_output_clipping(self):
        self.agent.options = Potato.parse_options({"max_turns": 1})
        self.create.return_value = reply(tool('{"command":"cat big.txt"}'))
        self.env.exec.return_value = ExecResult(return_code=0, stdout="x" * 9000 + "end")
        await self.agent.run("Inspect the workspace", self.env, self.context)
        self.create.assert_awaited_once()
        trace = self.read_trace()
        self.assertEqual(trace.extra["stop_reason"], "turn_limit")
        output = json.loads(trace.steps[-1].observation.results[0].content)["stdout"]
        self.assertIn("[truncated]", output)
        self.assertIn("end\n[harness] Too long: 7003 characters (1 lines) are missing", output)

    @patch("potato.agent.monotonic", side_effect=[0, 560, 571, 571])
    async def test_budget_expires_before_shell(self, clock):
        self.create.return_value = reply(tool('{"command":"pwd"}'))
        with self.assertRaises(TimeoutError):
            await self.agent.run("Inspect the workspace", self.env, self.context)
        self.assertEqual(self.create.await_args.kwargs["timeout"], 10)
        self.env.exec.assert_not_awaited()
        self.assertEqual(self.read_trace().extra["error_type"], "TimeoutError")

    @patch("potato.agent.asyncio.sleep", new_callable=AsyncMock)
    async def test_throttling_retries_only_the_current_request(self, sleep):
        error = RateLimitError(
            "slow down",
            response=httpx.Response(
                429,
                headers={"retry-after": "7"},
                request=httpx.Request("POST", "https://example.invalid"),
            ),
            body=None,
        )
        self.create.side_effect = [
            reply(tool('{"command":"pwd"}')),
            error,
            reply(tool("{}", "finish", "done")),
        ]
        self.env.exec.return_value = ExecResult(return_code=0, stdout="/app")
        await self.agent.run("Inspect", self.env, self.context)
        sleep.assert_awaited_once_with(7)
        self.env.exec.assert_awaited_once()
        calls = self.create.await_args_list
        self.assertIn("30 calls left", calls[0].kwargs["messages"][0]["content"])
        self.assertEqual(calls[1].kwargs["messages"], calls[2].kwargs["messages"])
        step = self.read_trace().steps[-1]
        self.assertEqual(step.extra["retry_wait_sec"], 7)
        self.assertEqual(step.extra["turns_left"], 29)

    @patch("potato.agent.asyncio.sleep", new_callable=AsyncMock)
    async def test_timeout_reuses_the_same_messages(self, sleep):
        self.create.side_effect = [
            APITimeoutError(httpx.Request("POST", "https://example.invalid")),
            reply(tool("{}", "finish")),
        ]
        await self.agent.run("Inspect", self.env, self.context)
        sleep.assert_awaited_once_with(1)
        first, second = self.create.await_args_list
        self.assertEqual(first.kwargs["messages"], second.kwargs["messages"])
        self.assertEqual(self.read_trace().steps[-1].extra["retry_wait_sec"], 1)

    @patch("potato.agent.asyncio.sleep", new_callable=AsyncMock)
    async def test_browser_second_timeout_does_not_resubmit_a_form(self, sleep):
        browser = vouchers()
        self.use_desktop(browser.run_program)
        error = APITimeoutError(httpx.Request("POST", "https://example.invalid"))
        self.create.side_effect = [
            reply(click("PC-4401", "open")),
            reply(click("Approve", "submit")),
            error,
            error,
            reply(tool("{}", "finish", "done")),
        ]
        await self.agent.run("Use http://gui.local:8000/ with /app/.gui_token", self.env, self.context)
        self.assertEqual(browser.log, [("open", "record"), ("open", "saved")])
        self.assertEqual(self.create.await_count, 5)
        self.assertEqual([c.args[0] for c in sleep.await_args_list], [1, 1])
        self.assertEqual(self.read_trace().steps[-1].extra["retry_wait_sec"], 2)

    @patch("potato.agent.asyncio.sleep", new_callable=AsyncMock)
    async def test_length_truncated_response_recovers_once_without_thinking(self, sleep):
        truncated = ChatCompletion.model_validate(
            {
                "id": "response-length",
                "object": "chat.completion",
                "model": "vnptai-hackathon-2026/v-swift",
                "created": 1,
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "length",
                        "message": {
                            "role": "assistant", "content": "", "reasoning_content": "Row 3 is late.",
                        },
                    }
                ],
                "usage": {"prompt_tokens": 100, "completion_tokens": 8192, "total_tokens": 8292},
            }
        )
        with patch.dict("os.environ", {"VNPTAI_MODELS": "vnptai-hackathon-2026/v-swift"}):
            self.agent.options = Potato.parse_options(
                {"model_id": "vnptai-hackathon-2026/v-swift", "thinking": "true"}
            )
            self.create.side_effect = [truncated, reply(tool("{}", "finish", "done"))]
            await self.agent.run("Solve schedule", self.env, self.context)
            self.assertEqual(self.create.await_count, 2)
            first_call, second_call = self.create.await_args_list
            self.assertIn("extra_body", first_call.kwargs)
            self.assertNotIn("extra_body", second_call.kwargs)
            self.assertIn("length limit", second_call.kwargs["messages"][0]["content"])
            self.assertIn("Row 3 is late.", second_call.kwargs["messages"][-1]["content"])
            self.assertEqual(second_call.kwargs["messages"][1:-1], first_call.kwargs["messages"][1:])
            sleep.assert_awaited_once_with(1)
            trace = self.read_trace()
            self.assertEqual(trace.extra["stop_reason"], "finish")
            self.assertTrue(trace.steps[-1].extra["length_recovery"])
            self.assertEqual(trace.steps[-1].extra["unusable_ids"], ["response-length"])
            self.assertEqual(trace.steps[-1].extra["retry_wait_sec"], 1)

            self.create.reset_mock(side_effect=True)
            sleep.reset_mock()
            self.create.side_effect = [truncated] * 4
            with self.assertRaises(ValueError):
                await self.agent.run("Solve schedule", self.env, self.context)
            self.assertEqual(self.create.await_count, 4)

    @patch("potato.agent.asyncio.sleep", new_callable=AsyncMock)
    async def test_answers_without_a_tool_call_are_asked_for_again(self, sleep):
        blank = ChatCompletion.model_validate(
            {
                "id": "response-empty",
                "object": "chat.completion",
                "model": "test-model",
                "created": 1,
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {
                            "role": "assistant", "content": "", "reasoning_content": "Fill in 11.438.000.",
                        },
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 0, "total_tokens": 10},
            }
        )
        self.create.side_effect = [blank, blank, reply(tool("{}", "finish", "done"))]
        await self.agent.run("Inspect", self.env, self.context)
        self.assertEqual(self.create.await_count, 3)
        self.assertEqual([c.args for c in sleep.await_args_list], [(1,), (1,)])
        first, _, last = [c.kwargs["messages"] for c in self.create.await_args_list]
        self.assertEqual(len(last), len(first) + 1)
        self.assertIn("exactly one tool call", last[0]["content"])
        self.assertIn("Fill in 11.438.000.", last[-1]["content"])
        trace = self.read_trace()
        self.assertEqual(trace.extra["stop_reason"], "finish")
        self.assertEqual(trace.steps[-1].extra["asked_again"], 2)
        self.assertNotIn("length_recovery", trace.steps[-1].extra)

        self.create.reset_mock(side_effect=True)
        self.create.side_effect = [blank] * 4
        with self.assertRaises(ValueError):
            await self.agent.run("Inspect", self.env, self.context)
        self.assertEqual(self.create.await_count, 4)

    def waits_until_time_is_up(self) -> list[float]:
        """A clock that only moves while the agent waits."""
        now, waits = [0.0], []

        async def sleep(seconds):
            waits.append(seconds)
            now[0] += seconds

        self.enterContext(patch("potato.agent.monotonic", lambda: now[0]))
        self.enterContext(patch("potato.agent.asyncio.sleep", sleep))
        return waits

    async def test_a_gateway_that_never_answers_is_asked_until_the_time_is_up(self):
        waits = self.waits_until_time_is_up()
        self.use_desktop(vouchers().run_program)
        self.create.side_effect = APITimeoutError(httpx.Request("POST", "https://example.invalid"))
        with self.assertRaises(APITimeoutError):
            await self.agent.run("Use http://gui.local:8000/ with /app/.gui_token", self.env, self.context)
        self.assertEqual(waits, [1] * MAX_FAILURES)  # A real timeout takes a minute or more.
        self.env.exec.assert_not_awaited()

    @patch("potato.agent.time", return_value=1_700_000_010.0)
    async def test_throttling_is_waited_out(self, _now):
        waits = self.waits_until_time_is_up()
        self.create.side_effect = RateLimitError(
            "slow down",
            response=httpx.Response(429, request=httpx.Request("POST", "https://example.invalid")),
            body=None,
        )
        with self.assertRaises(RateLimitError):
            await self.agent.run("Inspect", self.env, self.context)
        # 1_700_000_010 % 60 == 30 -> waits 60 - 30 + 2 = 32s into next minute.
        self.assertEqual(waits, [32] * 17)  # 544 of 570 seconds.
        self.assertEqual(self.create.await_count, 18)
        self.env.exec.assert_not_awaited()

    async def test_vpro_uses_120s_request_timeout(self):
        with patch.dict("os.environ", {"VNPTAI_MODELS": "vnptai-hackathon-2026/v-pro"}):
            self.agent.options = Potato.parse_options({"model_id": "vnptai-hackathon-2026/v-pro"})
            self.create.return_value = reply(tool("{}", "finish", "done"))
            await self.agent.run("Inspect", self.env, self.context)
        self.assertEqual(self.create.await_args.kwargs["timeout"], 120)

    async def test_file_checkpoints_report_status_then_reserve_reconciliation(self):
        self.create.side_effect = [
            reply(tool('{"command":"step1"}', call_id="first")),
            reply(tool('{"command":"step2"}', call_id="second")),
            reply(tool("{}", "finish", "done")),
        ]
        self.agent.options = Potato.parse_options(
            {"max_turns": 4, "verify": False, "post_write_verify": False}
        )
        self.env.exec.side_effect = [
            ExecResult(return_code=0),
            ExecResult(return_code=0, stdout='[{"path":"/app/output/a.csv","status":"file"},{"path":"/app/output/b.json","status":"missing"}]'),
            ExecResult(return_code=0, stdout="[]"),
            ExecResult(return_code=0),
            ExecResult(return_code=0, stdout='[{"path":"/app/output/a.csv","status":"file"},{"path":"/app/output/b.json","status":"file"}]'),
            ExecResult(return_code=0, stdout="[]"),
        ]
        await self.agent.run(
            "Write `/app/output/a.csv` and `/app/output/b.json`.", self.env, self.context
        )
        first, second, third = self.create.await_args_list
        self.assertIn("by call 3 of 4", first.kwargs["messages"][0]["content"])
        note = json.loads(second.kwargs["messages"][-1]["content"])["harness_note"]
        self.assertIn("/app/output/b.json: observed missing", note)
        self.assertIn("Keep the remaining calls for reconciliation", note)
        verified = json.loads(third.kwargs["messages"][-1]["content"])["harness_note"]
        self.assertIn("/app/output/b.json: observed nonempty file", verified)
        self.assertIn("semantic correctness is not established", verified)
        trace = self.read_trace()
        self.assertEqual(
            trace.steps[2].extra["progress_checkpoint"]["outputs"][1]["status"], "missing"
        )
        self.assertEqual(trace.steps[3].extra["progress_checkpoint"]["outputs"][1]["status"], "file")
        self.assertNotIn("harness_note", trace.steps[2].observation.results[0].content)

    async def test_post_write_check_catches_a_final_action_after_the_last_checkpoint(self):
        path = "/app/output/result.json"
        self.agent.options = Potato.parse_options({"max_turns": 1, "verify": False})
        self.create.return_value = reply(tool('{"command":"write result"}', call_id="write"))
        missing = [{"path": path, "status": "missing", "fingerprint": "missing", "complete": True}]
        present = [{
            "path": path, "status": "file", "size": 12, "mtime_ns": 20,
            "fingerprint": "file-v1", "complete": True,
        }]
        self.env.exec.side_effect = [
            ExecResult(return_code=0, stdout=json.dumps(missing)),
            ExecResult(return_code=0, stdout="saved"),
            ExecResult(return_code=0, stdout=json.dumps(present)),
            ExecResult(return_code=0, stdout="[]"),
        ]
        await self.agent.run(f"Write `{path}`.", self.env, self.context)
        trace = self.read_trace()
        self.assertEqual(self.create.await_count, 1)
        self.assertEqual(trace.extra["stop_reason"], "turn_limit")
        self.assertEqual(trace.agent.version, "4.5")
        check = trace.steps[-1].extra["post_write_verify"]
        self.assertEqual(check["status"], "changed")
        self.assertEqual(check["changed_paths"], [path])
        self.assertEqual(check["structural_status"], "checked")
        self.assertEqual(self.env.exec.await_count, 4)

    async def test_copy_files_uses_the_same_final_post_write_check(self):
        path = "/app/output/copied/"
        self.agent.options = Potato.parse_options({"max_turns": 1, "verify": False})
        self.create.return_value = reply(
            tool(json.dumps({"files": [{"source": "/app/files/a.csv", "destination": "/app/output/copied/a.csv"}]}), "copy_files", "copy")
        )
        missing = [{"path": "/app/output/copied", "status": "missing", "fingerprint": "missing", "complete": True}]
        present = [{
            "path": "/app/output/copied", "status": "directory", "size": 1, "mtime_ns": 2,
            "fingerprint": "after-copy", "complete": True, "file_count": 1,
            "directory_count": 0, "symlink_count": 0, "other_count": 0,
            "entry_count": 1,
        }]
        copied = {"results": [{
            "source": "/app/files/a.csv", "destination": "/app/output/copied/a.csv",
            "status": "copied", "bytes": 4,
        }], "copied": 1, "already_present": 0, "failed": 0}
        self.env.exec.side_effect = [
            ExecResult(return_code=0, stdout=json.dumps(missing)),
            ExecResult(return_code=0, stdout=json.dumps(copied)),
            ExecResult(return_code=0, stdout=json.dumps(present)),
            ExecResult(return_code=0, stdout="[]"),
        ]
        await self.agent.run(f"Copy inputs to `{path}`.", self.env, self.context)
        request = self.create.await_args.kwargs
        self.assertIn("copy_files", [t["function"]["name"] for t in request["tools"]])
        trace = self.read_trace()
        self.assertEqual(trace.agent.version, "4.5")
        self.assertEqual(trace.steps[-1].extra["post_write_verify"]["status"], "changed")
        self.assertEqual(
            trace.steps[-1].extra["post_write_verify"]["changed_paths"], ["/app/output/copied"]
        )
        self.assertIn('"status": "copied"', trace.steps[-1].observation.results[0].content)
        self.assertEqual(self.env.exec.await_count, 4)

    async def test_unchanged_write_does_not_repeat_note_or_shape_probe(self):
        path = "/app/output/result.json"
        self.agent.options = Potato.parse_options({"max_turns": 3, "verify": False})
        self.create.side_effect = [
            reply(tool('{"command":"write"}', call_id="one")),
            reply(tool('{"command":"inspect"}', call_id="two")),
            reply(tool("{}", "finish", "done")),
        ]
        missing = [{"path": path, "status": "missing", "fingerprint": "missing", "complete": True}]
        present = [{
            "path": path, "status": "file", "size": 4, "mtime_ns": 2,
            "fingerprint": "same", "complete": True,
        }]
        self.env.exec.side_effect = [
            ExecResult(return_code=0, stdout=json.dumps(missing)),
            ExecResult(return_code=0, stdout="saved"),
            ExecResult(return_code=0, stdout=json.dumps(present)),
            ExecResult(return_code=0, stdout="[]"),
            ExecResult(return_code=0, stdout="checked"),
            ExecResult(return_code=0, stdout=json.dumps(present)),
        ]
        await self.agent.run(f"Write `{path}`.", self.env, self.context)
        changed_note = json.loads(
            self.create.await_args_list[1].kwargs["messages"][-1]["content"]
        )["harness_note"]
        self.assertIn("Post-write check observed changes", changed_note)
        last_request = self.create.await_args_list[-1].kwargs["messages"][-1]["content"]
        self.assertNotIn("Post-write check", last_request)
        self.assertEqual(self.env.exec.await_count, 6)
        trace = self.read_trace()
        self.assertEqual(trace.steps[2].extra["post_write_verify"]["status"], "changed")
        self.assertEqual(trace.steps[3].extra["post_write_verify"]["status"], "unchanged")

    async def test_post_write_probe_failure_preserves_last_observation_as_unknown(self):
        path = "/app/output/result.json"
        self.agent.options = Potato.parse_options({"max_turns": 1, "verify": False})
        self.create.return_value = reply(tool('{"command":"write"}', call_id="write"))
        prior = [{"path": path, "status": "missing", "fingerprint": "missing", "complete": True}]
        self.env.exec.side_effect = [
            ExecResult(return_code=0, stdout=json.dumps(prior)),
            ExecResult(return_code=0, stdout="attempted"),
            TimeoutError("probe unavailable"),
        ]
        await self.agent.run(f"Write `{path}`.", self.env, self.context)
        check = self.read_trace().steps[-1].extra["post_write_verify"]
        self.assertEqual(check["status"], "unknown")
        self.assertEqual(check["outputs"], [{"path": path, "status": "missing"}])
        self.assertEqual(check["structural_status"], "not_run")

    async def test_progress_checkpoints_false_restores_v33_call_semantics(self):
        self.agent.options = Potato.parse_options(
            {"progress_checkpoints": False, "post_write_verify": False, "verify": False}
        )
        self.create.side_effect = [reply(tool('{"command":"pwd"}')), reply(tool("{}", "finish"))]
        self.env.exec.return_value = ExecResult(return_code=0, stdout="/app")
        await self.agent.run("Write `/app/output/a.csv`.", self.env, self.context)
        self.env.exec.assert_awaited_once()
        trace = self.read_trace()
        self.assertNotIn("by call", trace.steps[0].message)
        self.assertNotIn("missing_outputs", trace.steps[2].extra)
        self.assertFalse(trace.agent.extra["early_output"])
        self.assertFalse(trace.agent.extra["progress_checkpoints"])
        self.assertFalse(trace.agent.extra["post_write_verify"])

    async def test_budget_checkpoints_do_not_extend_the_turn_cap(self):
        self.agent.options = Potato.parse_options(
            {"max_turns": 4, "verify": False, "post_write_verify": False}
        )
        self.create.side_effect = [
            reply(tool('{"command":"one"}', call_id="one")),
            reply(tool('{"command":"two"}', call_id="two")),
            reply(tool('{"command":"three"}', call_id="three")),
            reply(tool('{"command":"four"}', call_id="four")),
        ]
        self.env.exec.side_effect = [
            ExecResult(return_code=0),
            ExecResult(return_code=0, stdout='[{"path":"/app/output/result.json","status":"missing"}]'),
            ExecResult(return_code=0, stdout="[]"),
            ExecResult(return_code=0),
            ExecResult(return_code=0, stdout='[{"path":"/app/output/result.json","status":"missing"}]'),
            ExecResult(return_code=0, stdout="[]"),
            ExecResult(return_code=0),
            ExecResult(return_code=0),
        ]
        await self.agent.run("Write `/app/output/result.json`.", self.env, self.context)
        self.assertEqual(self.create.await_count, 4)
        self.assertEqual(self.read_trace().extra["stop_reason"], "turn_limit")
        self.assertEqual(
            [
                step.extra["progress_checkpoint"]["turn"]
                for step in self.read_trace().steps
                if "progress_checkpoint" in (step.extra or {})
            ],
            [1, 2],
        )

    async def test_python_cells_share_a_session_and_log_clean_outputs(self):
        self.agent.options = Potato.parse_options({"delivery_planning": False})
        code = "values = ['a', 'b']\nprint('$(echo no shell)')"
        self.create.side_effect = [
            reply(tool(json.dumps({"code": code}), "run_python", "define")),
            reply(tool('{"code":"print(len(values))"}', "run_python", "use")),
            reply(tool("{}", "finish", "done")),
        ]
        self.env.exec.side_effect = [
            ExecResult(
                return_code=0, stdout=json.dumps([0, "session=hiddenvalue", "", ["values"]])
            ),
            ExecResult(return_code=0, stdout=json.dumps([0, "2\n", "", ["values"]])),
            ExecResult(return_code=0),
        ]
        await self.agent.run("Count the values", self.env, self.context)
        first, second, cleanup = self.env.exec.await_args_list
        args = shlex.split(first.args[0])
        self.assertEqual(args[-2], code)
        self.assertTrue(args[-3])  # Send the worker only when starting a session.
        self.assertEqual(shlex.split(second.args[0])[-3], "")
        self.assertEqual(args[-4], shlex.split(second.args[0])[-4])
        self.assertIn(args[-4], cleanup.args[0])
        request = self.create.await_args.kwargs
        self.assertIn("run_python", [t["function"]["name"] for t in request["tools"]])
        self.assertNotIn("hiddenvalue", str(request["messages"]))
        self.assertNotIn("Already available", str(request["messages"]))
        trace = self.read_trace()
        self.assertNotIn("hiddenvalue", trace.model_dump_json())
        result = trace.steps[3].observation.results[0]
        self.assertEqual(result.source_call_id, "use")
        self.assertEqual(result.content, request["messages"][-1]["content"])
        self.assertEqual(json.loads(result.content)["stdout"], "2\n")

    async def test_python_state_uses_only_the_latest_snapshot(self):
        self.agent.options = Potato.parse_options({"python_state": "true"})
        self.create.side_effect = [
            reply(tool('{"code":"x = 1"}', "run_python", "define")),
            reply(tool('{"code":"del x"}', "run_python", "delete")),
            reply(tool("{}", "finish", "done")),
        ]
        self.env.exec.side_effect = [
            ExecResult(return_code=0, stdout=json.dumps([0, "", "", ["x"]])),
            ExecResult(return_code=0, stdout=json.dumps([0, "", "", []])),
            ExecResult(return_code=0),
        ]
        await self.agent.run("Inspect", self.env, self.context)
        _, second, third = self.create.await_args_list
        note = json.loads(second.kwargs["messages"][-1]["content"])["harness_note"]
        self.assertIn("Already available in run_python: x.", note)
        self.assertNotIn("Already available", str(third.kwargs["messages"]))
        trace = self.read_trace()
        self.assertTrue(trace.agent.extra["python_state"])
        self.assertEqual(trace.steps[2].extra["python_names"], ["x"])
        self.assertEqual(trace.steps[3].extra["python_names"], [])
        self.assertNotIn("harness_note", trace.steps[2].observation.results[0].content)

    @patch("potato.agent.asyncio.sleep", new_callable=AsyncMock)
    async def test_python_cleanup_does_not_hide_gateway_errors(self, sleep):
        self.create.side_effect = [
            reply(tool('{"code":"x = 1"}', "run_python")),
            *[APIConnectionError(request=httpx.Request("POST", "https://example.invalid"))] * (MAX_FAILURES + 1),
        ]
        self.env.exec.side_effect = [
            ExecResult(return_code=0, stdout=json.dumps([0, "", "", ["x"]])),
            RuntimeError("Container stopped"),
        ]
        with self.assertRaises(APIConnectionError):
            await self.agent.run("Inspect", self.env, self.context)
        self.assertEqual(self.env.exec.await_count, 2)
        self.assertEqual(self.read_trace().extra["error_type"], "APIConnectionError")

    async def test_pdf_text_keeps_rules_in_the_middle(self):
        self.create.side_effect = [
            reply(tool('{"command":"pdftotext -layout /tmp/input.pdf -"}')),
            reply(tool("{}", "finish", "done")),
        ]
        text = "a" * 1200 + "keep this rule" + "b" * 1200
        self.env.exec.return_value = ExecResult(return_code=0, stdout=text)
        await self.agent.run("Read the rules", self.env, self.context)
        feedback = json.loads(self.create.await_args.kwargs["messages"][-1]["content"])
        self.assertEqual(feedback["source"], "pdftotext")
        self.assertEqual(feedback["stdout"], text)

    async def test_read_pdf_returns_the_middle_and_a_reusable_path(self):
        self.agent.options = Potato.parse_options({"delivery_planning": False})
        path = "/app/files/it's $(echo hi).pdf"
        self.create.side_effect = [
            reply(tool(json.dumps({"path": path}), "read_pdf", "pdf-id")),
            reply(tool("{}", "finish", "done")),
        ]
        text = "a" * 3000 + "quy tắc ở giữa" + "b" * 3000
        self.env.exec.return_value = ExecResult(
            return_code=0, stdout=json.dumps({
                "text_path": "/tmp/potato-pdf-test", "window": text,
                "text_error": None, "render": {"status": "not_requested"},
            })
        )
        await self.agent.run("Read the table", self.env, self.context)
        command = self.env.exec.await_args.args[0]
        self.assertIn(shlex.quote(path), command)
        self.assertIn('"pdftotext", "-layout", "-enc", "UTF-8"', command)
        request = self.create.await_args.kwargs
        self.assertIn("read_pdf", [t["function"]["name"] for t in request["tools"]])
        message = request["messages"][-1]
        self.assertEqual(message["tool_call_id"], "pdf-id")
        payload = json.loads(message["content"])
        self.assertEqual(payload["source"], "pdftotext")
        self.assertEqual(payload["text_path"], "/tmp/potato-pdf-test")
        self.assertEqual(payload["stdout"], text)
        self.assertNotIn("next_offset", payload)
        self.assertIn("open('/tmp/potato-pdf-test'", payload["usage"])
        result = self.read_trace().steps[2].observation.results[0]
        self.assertEqual(result.source_call_id, "pdf-id")
        self.assertEqual(result.content, message["content"])

    @patch("potato.tools.PDF_CHARS", 4)
    async def test_read_pdf_continues_at_the_first_unread_character(self):
        self.create.side_effect = [
            reply(tool('{"path":"/app/doc.pdf"}', "read_pdf", "start")),
            reply(tool('{"path":"/app/doc.pdf","offset":4}', "read_pdf", "next")),
            reply(tool("{}", "finish", "done")),
        ]
        self.env.exec.side_effect = [
            ExecResult(return_code=0, stdout=json.dumps({
                "text_path": "/tmp/one", "window": "Hà Nộ", "text_error": None,
                "render": {"status": "not_requested"},
            })),
            ExecResult(return_code=0, stdout=json.dumps({
                "text_path": "/tmp/two", "window": "ội\n!", "text_error": None,
                "render": {"status": "not_requested"},
            })),
        ]
        await self.agent.run("Read all", self.env, self.context)
        self.assertIn("/app/doc.pdf 4 4", self.env.exec.await_args.args[0])
        messages = self.create.await_args.kwargs["messages"]
        first, second = [json.loads(messages[i]["content"]) for i in (3, 5)]
        self.assertEqual(first["next_offset"], 4)
        self.assertNotIn("next_offset", second)
        self.assertEqual(first["stdout"] + second["stdout"], "Hà Nội\n!")

    async def test_read_pdf_errors_let_the_agent_recover(self):
        self.create.side_effect = [
            reply(tool(json.dumps({"path": path}), "read_pdf", path))
            for path in ("relative.pdf", "/missing.pdf", "/scan.pdf", "/bad.pdf")
        ] + [reply(tool("{}", "finish", "done"))]
        self.env.exec.side_effect = [
            ExecResult(return_code=1, stderr="file not found"),
            ExecResult(return_code=0, stdout=json.dumps({
                "text_path": "/tmp/scan", "window": " \n\f", "text_error": None,
                "render": {"status": "unavailable", "diagnostic": "pdftoppm is not installed."},
            })),
            ExecResult(return_code=0, stdout="broken"),
        ]
        await self.agent.run("Read inputs", self.env, self.context)
        self.assertEqual(self.env.exec.await_count, 3)
        trace = self.read_trace()
        outputs = [json.loads(s.observation.results[0].content) for s in trace.steps[2:-1]]
        self.assertIn("absolute", outputs[0]["error"])
        self.assertIn("file not found", outputs[1]["stderr"])
        self.assertIn("No extractable text", outputs[2]["error"])
        self.assertEqual(outputs[2]["render_status"], "unavailable")
        self.assertIn("transfer failed", outputs[3]["error"])
        self.assertEqual(trace.extra["stop_reason"], "finish")

    async def test_pdf_and_cookie_feedback(self):
        self.create.side_effect = [
            reply(tool('{"path":"/app/input.pdf"}', "view_image")),
            reply(tool('{"command":"cat /app/.session"}', call_id="cookie")),
            reply(tool("{}", "finish", "done")),
        ]
        await self.agent.run("Inspect", self.env, self.context)
        self.env.exec.assert_not_awaited()
        messages = self.create.await_args.kwargs["messages"]
        self.assertIn("read_pdf", messages[3]["content"])
        self.assertIn("cookie", messages[5]["content"])

    async def test_an_outage_is_waited_out_and_preserves_the_error_type(self):
        waits = self.waits_until_time_is_up()
        self.create.side_effect = APIConnectionError(
            request=httpx.Request("POST", "https://example.invalid")
        )
        with self.assertRaises(APIConnectionError):
            await self.agent.run("Inspect the workspace", self.env, self.context)
        self.assertEqual(waits, [4, 8, 12, 16] + [20] * 25)  # 540 of 570 seconds.
        self.env.exec.assert_not_awaited()
        trace = self.read_trace()
        self.assertEqual(trace.extra["error_type"], "APIConnectionError")
        self.assertRegex(trace.extra["error_place"], r"^APIConnectionError at \w+\.py:\d+$")

    async def test_an_error_that_cannot_pass_is_not_repeated(self):
        request = httpx.Request("POST", "https://example.invalid")
        self.create.side_effect = NotFoundError("no model", response=httpx.Response(404, request=request), body=None)
        with self.assertRaises(NotFoundError):
            await self.agent.run("Inspect", self.env, self.context)
        self.create.assert_awaited_once()

    async def test_a_command_that_hangs_does_not_end_the_run(self):
        self.create.side_effect = [
            reply(tool('{"command":"tail -f /var/log/x"}')),
            reply(tool('{"code":"print(1)"}', "run_python")),
            reply(tool("{}", "finish", "done")),
        ]
        # Harbor raises this after its own time limit.
        self.env.exec.side_effect = RuntimeError("Command timed out after 60 seconds")
        await self.agent.run("Inspect", self.env, self.context)
        trace = self.read_trace()
        shell, python = (json.loads(step.observation.results[0].content) for step in trace.steps[2:4])
        self.assertEqual(shell["return_code"], 124)
        self.assertIn("may still be running", shell["stderr"])
        self.assertIn("Next call starts empty", python["stderr"])
        self.assertEqual(trace.extra["stop_reason"], "finish")

    @patch("potato.agent.asyncio.sleep", new_callable=AsyncMock)
    async def test_a_short_gateway_failure_does_not_end_the_trial(self, sleep):
        request = httpx.Request("POST", "https://example.invalid")
        down = InternalServerError("down", response=httpx.Response(503, request=request), body=None)
        self.create.side_effect = [down, APIConnectionError(request=request), reply(tool("{}", "finish"))]
        await self.agent.run("Inspect", self.env, self.context)
        trace = self.read_trace()
        self.assertEqual(trace.extra["stop_reason"], "finish")
        self.assertEqual(trace.steps[-1].extra["retry_wait_sec"], 12)
        first, *others = [c.kwargs["messages"] for c in self.create.await_args_list]
        self.assertTrue(all(messages == first for messages in others))

    @patch("potato.agent.asyncio.sleep", new_callable=AsyncMock)
    async def test_invalid_calls_are_logged_but_never_executed(self, sleep):
        good = tool('{"command":"pwd"}')
        for response in (
            reply(),
            reply(good, good),
            reply(tool("bad JSON")),
            reply(tool("{}", call_id="")),
        ):
            with self.subTest(response=response):
                self.create.return_value = response
                with self.assertRaises(ValueError):
                    await self.agent.run("Inspect the workspace", self.env, self.context)
                self.env.exec.assert_not_awaited()
                self.assertEqual(self.read_trace().steps[-1].extra["response_id"], "response-1")

        self.agent.options = Potato.parse_options({"max_turns": 1})
        for response in (
            reply(tool('{"command":"pwd"}', name="unknown")),
            reply(tool('{"command":"pwd","other":true}')),
            reply(tool('{"command":42}')),
            reply(tool('{"command":" "}')),
            reply(tool('{"code":" "}', name="run_python")),
            reply(tool('{"code":3}', name="run_python")),
            reply(tool('{"code":"pass","offset":0}', name="run_python")),
            reply(tool('{"command":"pass"}', name="run_python")),
            reply(tool('{"code":"print(1)\\u0000"}', name="run_python")),
            reply(tool('{"command":"pwd"}', name="finish")),
            reply(tool('{"reason":true}', name="finish")),
            reply(tool('{"path":42}', name="view_image")),
            reply(tool('{"path":" "}', name="view_image")),
            reply(tool('{"path":"/tmp/a.png","extra":true}', name="view_image")),
            reply(tool('{"path":"/tmp/a.png","offset":1}', name="view_image")),
            reply(tool('{"path":"/tmp/a.pdf","offset":-1}', name="read_pdf")),
            reply(tool('{"path":"/tmp/a.pdf","offset":true}', name="read_pdf")),
            reply(tool('{"path":"/tmp/a.pdf","offset":"0"}', name="read_pdf")),
            reply(tool('{"offset":0}', name="read_pdf")),
        ):
            with self.subTest(response=response):
                self.create.return_value = response
                await self.agent.run("Inspect the workspace", self.env, self.context)
                self.env.exec.assert_not_awaited()
                trace = self.read_trace()
                self.assertEqual(trace.extra["stop_reason"], "turn_limit")
                self.assertEqual(
                    trace.steps[-1].extra["argument_error"]["source"], "argument_validation"
                )
