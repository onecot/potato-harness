"""The second solution by code and the comparison of both results."""

import asyncio
import json
import tempfile
from importlib.util import find_spec
from pathlib import Path
from time import monotonic
from unittest import IsolatedAsyncioTestCase, TestCase, skipUnless
from unittest.mock import AsyncMock, patch

from harbor.environments.base import ExecResult
from harbor.models.agent.context import AgentContext
from harbor.models.trajectories import Trajectory
from potato import second
from potato.agent import Potato
from potato.model_calls import create_patiently
from potato.second import SecondSolution, program_of
from test_agent import reply, tool
from test_audit import answer
from test_tools import run_local

WRITE = """from pathlib import Path
Path("/app/output/answer.json").write_text(json.dumps({"total": TOTAL}))
print("row 1 counts", number("1.250.000 đ"))"""


def program(total, extra=""):
    return f"Here it is:\n```python\n{WRITE.replace('TOTAL', str(total))}\n{extra}\n```"


class ProgramTest(TestCase):
    def test_longest_block_or_none(self):
        self.assertEqual(program_of("a\n```python\nx = 1\n```\nb\n```py\nx = 10\ny = 2\n```"), "x = 10\ny = 2")
        self.assertEqual(program_of("```python\nx = 1"), "x = 1")
        for text in ("OK", "", "```python\n```"):
            self.assertIsNone(program_of(text))


class Folders(IsolatedAsyncioTestCase):
    """Both results in a temporary folder in place of /app/output."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.root.chmod(0o755)  # Run by root, the second program works as another user and must get in.
        self.mine, self.other = self.root / "output", self.root / "work/1/output"
        self.mine.mkdir()
        self.other.mkdir(parents=True)
        for name, value in (("OUTPUT", self.mine), ("WORK", self.root / "work")):
            patcher = patch.object(second, name, str(value))
            patcher.start()
            self.addCleanup(patcher.stop)

    async def compare(self, *names, task="", inputs=""):
        paths = [f"{self.mine}/{name}" for name in names]
        spec = {
            "paths": paths, "output": str(self.mine),
            "second": str(self.other), "shown": 25,
            "free": [path for path in paths if task and second.any_order(task, inputs, path, paths)],
            "names": {path: second.sheet_names(task, path, paths) for path in paths},
        }
        result = await second._script(self.environment(), second._COMPARE_SCRIPT, spec, timeout=60)
        return result["compared"], [tuple(item) for item in result["items"]]

    def environment(self):
        environment = AsyncMock()
        environment.exec = AsyncMock(side_effect=run_local)
        return environment

    def write(self, name, mine, other):
        for folder, text in ((self.mine, mine), (self.other, other)):
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text if isinstance(text, str) else json.dumps(text), encoding="utf-8")


class CompareTest(Folders):
    def test_sheet_titles_belong_to_their_workbook(self):
        paths = [f"{self.mine}/{name}.xlsx" for name in ("bao_cao", "khac")]
        a, b = paths
        task = f'Tạo sheet "A" trong {a} và sheet "B" trong {b}.'
        self.assertEqual(second.sheet_names(task, a, paths), ["A"])
        self.assertEqual(second.sheet_names(task, b, paths), ["B"])
        for text in (f'Đọc sheet "Dữ liệu" từ nguồn.xlsx rồi ghi vào {a}.',
                     f'Ghi {a} tổng hợp từ sheet "Nguồn" của /app/files/in.xlsx.'):
            self.assertEqual(second.sheet_names(text, a, [a]), [])

    async def test_values_not_format(self):
        reason = "Not approved because the amount is far above the limit of the clause"
        self.write(
            "answer.json",
            {"a": 5, "day": "05/12/2026", "name": "Vũ  Nga ", "why": reason, "none": None, "list": ["x", "y"]},
            {"day": "2026-12-05", "a": 5.0, "name": "Vũ Nga", "why": reason + " 3", "none": "", "list": ["x", "y"]},
        )
        self.assertEqual(await self.compare("answer.json"), (7, []))

    async def test_records_are_matched_by_their_key(self):
        rows = [{"id": "A", "n": 1}, {"id": "B", "n": 2}, {"id": "C", "n": 3}]
        self.write("answer.json", {"rows": rows}, {"rows": [rows[2], {"id": "B", "n": 7}, rows[0]]})
        _, items = await self.compare("answer.json")
        self.assertEqual(items[0], ("answer.json.rows[id=B].n", "2", "7"))
        self.assertEqual(len(items), 1)  # A value differs. The order would only distract.
        self.write("answer.json", rows, rows[:2])
        self.assertEqual((await self.compare("answer.json"))[1][0][0], "answer.json[id=C]")

    async def test_lists_missing_keys_and_codes(self):
        self.write("answer.json", {"ids": ["01", "2"], "x": 1}, {"ids": ["2", "1"], "y": True})
        _, items = await self.compare("answer.json")
        self.assertEqual(items[0], ("answer.json.ids: only in", '["01"]', "[1.0]"))
        self.assertEqual([item[0] for item in items[1:]], ["answer.json.x", "answer.json.y"])

    async def test_empty_lists_are_comparable_even_with_different_spacing(self):
        self.write("answer.json", {"rows": [], "flags": []}, '{"flags":[],"rows":[]}')
        self.assertEqual(await self.compare("answer.json"), (2, []))
        self.write("answer.json", {"rows": []}, {"rows": ["X"]})
        self.assertEqual(len((await self.compare("answer.json"))[1]), 1)

    async def test_unordered_codes_keep_duplicates_and_real_differences(self):
        task = f"Ghi danh sách mã vào {self.mine}/answer.json."
        self.write("answer.json", ["AA", "BB"], ["BB", "AA"])
        self.assertEqual(await self.compare("answer.json", task=task), (2, []))
        for rule in ("Liệt kê theo tên.", "Sort by name.", "Giữ thứ tự trong sổ.", "Keep the original order.",
                     "Giữ nguyên vị trí các dòng.", "Top-3.", "Earliest first.", "Highest to lowest."):
            self.assertTrue((await self.compare("answer.json", task=task, inputs=rule))[1])
        for right in (["BB", "CC"], ["AA", "AA", "BB"]):
            self.write("answer.json", ["AA", "BB"], right)
            self.assertTrue((await self.compare("answer.json", task=task))[1])
        self.write("answer.json", [2, 1], [1, 2])
        self.assertTrue((await self.compare("answer.json", task=task))[1])

    async def test_only_the_outer_list_is_unordered(self):
        task = f"Ghi danh sách vào {self.mine}/answer.json."
        rows = [{"id": "A"}, {"id": "B"}]
        for left, right in (([rows], [rows[::-1]]),
                            ([{"id": "A", "tags": ["X", "Y"]}], [{"id": "A", "tags": ["Y", "X"]}]),
                            ([True, "A"], [1, "A"]), ({"ok": False}, {"ok": 0})):
            self.write("answer.json", left, right)
            self.assertTrue((await self.compare("answer.json", task=task))[1])

    async def test_a_header_cannot_move_with_the_rows(self):
        task = f"Ghi mỗi khách một dòng vào {self.mine}/table.csv."
        self.write("table.csv", "key,n\na,3\nb,8", "a,3\nkey,n\nb,8")
        self.assertTrue((await self.compare("table.csv", task=task))[1])

    async def test_csv_records_can_move_but_cell_changes_are_reported(self):
        task = f"Ghi mỗi khách một dòng vào {self.mine}/table.csv."
        self.write("table.csv", "key,n\na,3\nb,8", "key,n\nb,8\na,3")
        self.assertFalse((await self.compare("table.csv", task=task))[1])
        self.assertTrue((await self.compare("table.csv", task=task + " Xếp theo mã."))[1])
        self.write("table.csv", "key,n\na,3\nb,8", "key,n\nb,8\na,4")
        self.assertEqual((await self.compare("table.csv", task=task))[1], [("table.csv[key=a].n", "3", "4")])

    async def test_csv_text_and_folders(self):
        self.write("a.csv", "\ufeffso,tien\n1,1000\n2,50\n", "so,tien\n1,1000.0\n2,60\n")
        self.write("b.txt", "Số: 12/QĐ \n", "Số: 13/QĐ\n")
        self.write("c/x/1.txt", "same", "same")
        self.write("c/2.bin", "a", "b")
        (self.mine / "c/3.txt").write_text("mine only")
        (self.mine / "c/2.bin").write_bytes(b"\xff\xfe\x00")
        compared, items = await self.compare("a.csv", "b.txt", "c/")
        self.assertEqual(items[0], ("a.csv[so=2.0].tien", "50", "60"))
        self.assertEqual(items[1], ("b.txt lines: only in", '["Số: 12/QĐ"]', '["Số: 13/QĐ"]'))
        self.assertEqual(items[2], ("c/2.bin", "3 bytes", "1 bytes"))
        self.assertEqual(items[3], ("c/3.txt", "there", "(missing)"))
        self.assertEqual(len(items), 4)
        self.assertGreater(compared, 4)

    async def test_a_file_that_cannot_be_read_is_named(self):
        self.write("answer.json", "{", "{}")
        self.assertEqual(await self.compare("answer.json"), (0, [("answer.json", "could not be compared", "JSONDecodeError")]))

    @skipUnless(find_spec("openpyxl"), "openpyxl is not installed")
    async def test_renamed_sheet_still_compares_cells(self):
        from openpyxl import Workbook

        for folder, title in ((self.mine, "Actual"), (self.other, "Forecast")):
            book = Workbook()
            book.active.title = title
            book.active.append(["Amount", 10])
            book.save(folder / "data.xlsx")
        self.assertEqual(await self.compare("data.xlsx"), (2, []))
        self.assertEqual(await self.compare("data.xlsx", task="Dùng sheet `Actual`."), (2, []))
        self.assertTrue((await self.compare("data.xlsx", task="Dùng sheet `Forecast`."))[1])
        path = f"{self.mine}/data.xlsx"
        self.assertTrue((await self.compare("data.xlsx", task=f"Tạo sheet 'Tổng hợp' trong {path}."))[1])
        self.assertTrue((await self.compare("data.xlsx", task=f'Ghi {path}, sheet "X", cột "Actual".'))[1])
        self.assertFalse((await self.compare("data.xlsx", task=f'Ghi "Forecast" vào {path}.',
                                             inputs='File vào có sheet "Forecast".'))[1])
        book.active["B1"] = 12
        book.save(self.other / "data.xlsx")
        self.assertEqual(await self.compare("data.xlsx"), (2, [("data.xlsx Actual!B1", "10", "12")]))

    @skipUnless(find_spec("openpyxl"), "openpyxl is not installed")
    async def test_spreadsheets_cell_by_cell(self):
        from openpyxl import Workbook

        for folder, value in ((self.mine, 2174000), (self.other, 10242000)):
            book = Workbook()
            book.active.title = "Sổ chi"
            for row in (["Kỳ", "Tiền"], ["12/2026", value], ["01/2027", "5"]):
                book.active.append(row)
            book.save(folder / "data.xlsx")
        self.assertEqual(await self.compare("data.xlsx"), (6, [("data.xlsx Sổ chi!B2", "2174000", "10242000")]))
        book.active.append(["02/2027", 1])
        book.save(self.other / "data.xlsx")
        _, items = await self.compare("data.xlsx")
        self.assertEqual(items[0], ("data.xlsx Sổ chi: number of rows", "3", "4"))
        self.assertIn("02/2027", items[1][2])


class SolutionTest(Folders):
    def setUp(self):
        super().setUp()
        patcher = patch.object(second, "create_patiently", self.whole_answers)
        patcher.start()
        self.addCleanup(patcher.stop)

    async def whole_answers(self, client, *, stream, think_tokens, **request):
        self.assertTrue(stream)
        self.assertEqual(think_tokens is None, "reasoning_effort" not in request)
        return await create_patiently(client, **request)

    def solution(self, *responses, seconds=500, inputs="Files: data.csv", more=None):
        self.client = AsyncMock()
        self.create = self.client.chat.completions.create
        self.create.side_effect = responses
        return SecondSolution(
            self.client, self.environment(), "Sum it up.", inputs,
            [f"{self.mine}/answer.json"], monotonic() + seconds, more=more,
        )

    def path(self, text):
        return text.replace("/app/output", str(self.mine))

    async def test_program_is_corrected_until_it_agrees_with_itself(self):
        (self.mine / "answer.json").write_text('{"total": 7}')
        solution = self.solution(
            answer(self.path(program(5, "raise ValueError('bad row')")), "s1"),
            answer(self.path(program(7)), "s2"), answer("OK", "s3"),
        )
        extra = {}
        self.assertEqual(await solution.check(extra), "")
        self.assertEqual((extra["audit"]["status"], extra["audit"]["count"]), ("second_agrees", 0))
        self.assertEqual([r["response"].id for r in solution.take_records()], ["s1", "s2", "s3"])
        self.assertEqual(solution.take_records(), [])
        seen = [message["content"] for message in self.create.await_args.kwargs["messages"]]
        self.assertIn("bad row", seen[3])
        self.assertIn("exit code 1", seen[3])
        self.assertIn("Files written: answer.json", seen[5])
        self.assertIn("row 1 counts 1250000", seen[5])
        self.assertEqual((self.mine / "answer.json").read_text(), '{"total": 7}')

    async def test_a_difference_is_shown_with_the_program(self):
        (self.mine / "answer.json").write_text('{"total": 7}')
        solution = self.solution(answer(self.path(program(8))), answer("OK"))
        text = await solution.check(extra := {})
        self.assertIn("- answer.json.total: yours 7 | second 8", text)
        self.assertIn(f"{self.root}/work/1/program.py", text)
        self.assertEqual(extra["audit"]["status"], "second_differs")

    async def test_the_last_complete_result_is_kept(self):
        (self.mine / "answer.json").write_text('{"total": 8}')
        solution = self.solution(
            answer(self.path(program(8))), answer(self.path(program(9, "raise SystemExit(3)"))),
            answer("```python\nprint('nothing written')\n```"),
        )
        self.assertEqual(await solution.check({}), "")
        self.assertEqual(solution.folder, f"{self.root}/work/1")

    async def test_too_much_thinking_ends_with_the_program(self):
        (self.mine / "answer.json").write_text('{"total": 7}')
        cut = answer(None, "cut")
        cut.choices[0].finish_reason = "length"
        cut.choices[0].message.reasoning_content = "Row 3 is late."
        solution = self.solution(cut, answer(self.path(program(7)), "s2"), answer("OK", "s3"))
        self.assertEqual(await solution.check({}), "")
        self.assertEqual(
            [(r["response"].id, r["error"]) for r in solution.take_records()],
            [("cut", "Incomplete"), ("s2", None), ("s3", None)],
        )
        first, second_call, third = [c.kwargs for c in self.create.await_args_list]
        self.assertIn("reasoning_effort", first)
        self.assertNotIn("reasoning_effort", second_call)
        self.assertIn("Row 3 is late.", second_call["messages"][2]["content"])
        self.assertNotIn("Row 3 is late.", str(third["messages"]))

    async def test_it_waits_for_the_documents_that_are_read_in_the_background(self):
        (self.mine / "answer.json").write_text('{"total": 7}')
        inputs = "Files: x\n\nNot read yet: /app/x. Use read_documents for them.\n\nDocuments:\nRule 1"
        lost = {"path": "/app/x/a.pdf", "error": "Pages 3 incomplete: rate limited."}

        async def read(result):
            await asyncio.sleep(0.05)
            return result or {}["failed"]

        def found(*errors, text="Row 1: 7"):
            document = {"path": "/app/x/a.pdf", "kind": "scan", "pages": 1, "text": text}
            return {"result_path": "/tmp/r.json", "files": [document], "errors": [*errors]}

        for result, calls in (
            (found(), 2), (found({"path": "/app/x/b", "error": "File not found."}), 2), (found(lost), 0),
            ({"error": "Not enough time"}, 0), (None, 0), (found(text="x" * second.INPUT_CHARS), 0),
        ):
            more = asyncio.create_task(read(result))
            solution = self.solution(answer(self.path(program(7))), answer("OK"), inputs=inputs, more=more)
            self.assertEqual(await solution.check({}), "" if calls else None)
            self.assertEqual(self.create.await_count, calls)
            if calls:
                request = solution.messages[1]["content"]
                self.assertNotIn("Not read yet", request)
                self.assertIn("Documents:\nRule 1\n\nMore documents; the full texts are in /tmp/r.json", request)
                self.assertIn("[/app/x/a.pdf | scan | pages: 1]\nRow 1: 7", request)

    async def test_a_long_solution_is_not_corrected_again(self):
        (self.mine / "answer.json").write_text('{"total": 7}')
        for seconds, works, calls in ((60, True, 3), (90, True, 2), (120, True, 1), (120, False, 2), (180, False, 1)):
            now = [1000.0]

            async def slow(**_):
                now[0] += seconds
                return answer(self.path(program(7) if works else program(7, "raise ValueError('bad row')")))

            client = AsyncMock()
            client.chat.completions.create.side_effect = slow
            solution = SecondSolution(
                client, self.environment(), "Sum it up.", "Files: data.csv", [f"{self.mine}/answer.json"],
                now[0] + 1000, clock=lambda: now[0],
            )
            self.assertEqual(await solution.check({}), "" if works else None)
            self.assertEqual(client.chat.completions.create.await_count, calls, (seconds, works))

    async def test_no_result(self):
        cut = answer(program(1))
        cut.choices[0].finish_reason = "length"
        for responses in ([RuntimeError()], [answer("OK")], [cut], []):
            solution = self.solution(*responses, seconds=500 if responses else 100)
            self.assertIsNone(await solution.check({}))
        self.create.assert_not_awaited()

    async def test_an_unfinished_solution_is_dropped_in_time(self):
        async def hang(**_):
            await asyncio.sleep(60)

        solution = self.solution(seconds=second.RESERVE + second.MIN_CALL + 1)
        self.create.side_effect = hang
        solution.deadline = monotonic() + second.RESERVE + 0.2
        self.assertIsNone(await asyncio.wait_for(solution.check({}), 5))
        self.assertTrue(solution.work.done())


class AgentSecondTest(IsolatedAsyncioTestCase):
    async def run_agent(self, feedback, *responses, read=None, execute=None, **options):
        with tempfile.TemporaryDirectory() as tmp:
            agent = Potato(
                logs_dir=Path(tmp), model_name="openai/test-model",
                base_url="https://example.invalid/v1", model_api_key_name="TEST_KEY",
                extra_env={"TEST_KEY": "not-a-real-key"},
            )
            agent.options = Potato.parse_options(
                {"documents": True, "verify": False, "progress_checkpoints": False, "post_write_verify": False,
                 "prefetch": True, "audit": True, "second_solution": True, **options}
            )
            env = AsyncMock()
            env.exec.return_value = ExecResult(return_code=0, stdout=json.dumps([]))
            env.exec.side_effect = execute
            solutions = []

            class Fake(SecondSolution):
                async def _solve(self):
                    solutions.append(self)
                    self.records.append({"response": answer("OK", "second-1"), "model": second.SECOND_MODEL, "error": None})

                async def check(self, extra):
                    if feedback is not None:
                        extra["audit"] = {"status": "second", "seconds": 1}
                    return feedback

            read = read or AsyncMock(return_value=("Files: data.csv", None))
            with (
                patch("potato.agent.AsyncOpenAI") as client, patch("potato.agent.read_inputs", read),
                patch("potato.agent.SecondSolution", Fake),
            ):
                create = client.return_value.__aenter__.return_value.chat.completions.create
                create.side_effect = responses
                await agent.run("Sum up `/app/files/data.csv` into `/app/output/answer.json`.", env, AgentContext())
            trace = Trajectory.model_validate_json((Path(tmp) / "trajectory.json").read_text())
            return trace, create.await_args_list, solutions

    async def test_differences_hold_finish_once_and_replace_the_review(self):
        end = reply(tool("{}", "finish"))
        trace, calls, solutions = await self.run_agent("Not finished yet. They differ.", end, end)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1].kwargs["messages"][-1]["content"].split("\n")[0], "Not finished yet. They differ.")
        self.assertEqual(trace.extra["stop_reason"], "finish")
        self.assertIn("Files: data.csv", solutions[0].messages[1]["content"])
        step = next(s for s in trace.steps if (s.extra or {}).get("second"))
        self.assertEqual((step.extra["response_id"], step.model_name), ("second-1", second.SECOND_MODEL))
        self.assertTrue(trace.agent.extra["second_solution"])

    async def test_agreement_ends_the_task_without_a_review(self):
        trace, calls, _ = await self.run_agent("", reply(tool("{}", "finish")))
        self.assertEqual((len(calls), trace.extra["stop_reason"]), (1, "finish"))

    async def test_without_a_second_result_the_review_is_asked(self):
        trace, calls, _ = await self.run_agent(None, reply(tool("{}", "finish")), answer('{"problems": []}'))
        self.assertEqual((len(calls), trace.extra["stop_reason"]), (2, "finish"))

    async def test_folders_left_for_the_worker_must_be_read_in_the_background(self):
        async def read(instruction, environment, reader, *_, **__):
            if ahead:
                reader.ahead = asyncio.create_task(asyncio.sleep(30))
            return "Files: x\n\nNot read yet: /app/x. Use read_documents for them.\n", None

        for ahead in (False, True):
            _, _, solutions = await self.run_agent(
                "", reply(tool("{}", "finish")), answer('{"problems": []}'), read=read
            )
            self.assertEqual(len(solutions), int(ahead))
        self.assertTrue(solutions[0].more.cancelled())

    async def test_off_by_default(self):
        _, _, solutions = await self.run_agent(
            "", reply(tool("{}", "finish")), answer('{"problems": []}'), second_solution=False
        )
        self.assertEqual(solutions, [])

    async def test_the_output_of_a_held_finish_returns_when_the_run_ends_early(self):
        seen = []

        async def execute(command, **_):
            mode = next((mode for mode in ("keep", "restore") if f" {mode} /app/output " in command), None)
            seen.extend([mode] if mode else [])
            return ExecResult(return_code=0, stdout={"keep": "kept", "restore": "restored"}.get(mode, "[]"))

        end = reply(tool("{}", "finish"))
        trace, *_ = await self.run_agent("Not finished yet.", end, ValueError("cut off"), execute=execute, keep_work=True)
        self.assertEqual((seen, trace.extra["output_restored"]), (["keep", "restore"], True))
        seen.clear()
        trace, *_ = await self.run_agent("Not finished yet.", end, end, execute=execute, keep_work=True)
        self.assertEqual((seen, trace.extra), (["keep"], {"stop_reason": "finish"}))

    async def test_the_stand_in_does_not_overrule_a_finished_result(self):
        end, seen = reply(tool("{}", "finish")), []

        async def ask(client, model, messages, *_, stand_in=None, **__):
            seen.append(stand_in and stand_in.model)
            return end, {}

        with patch("potato.agent.ask_model", ask):
            trace, *_ = await self.run_agent("Not finished yet.", stand_in="v-flash")
        self.assertEqual((seen, trace.extra["stop_reason"]), (["v-flash", None], "finish"))
