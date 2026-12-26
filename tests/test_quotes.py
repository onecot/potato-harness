"""Texts that the task wants exactly as their source has them."""

import json
import sys
import tempfile
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

import test_audit
from harbor.environments.base import ExecResult
from harbor.models.trajectories import Trajectory
from potato.agent import Potato
from potato.prefetch import WHEELS
from potato.quotes import _QUOTE_SCRIPT, quote_issues, quoted_fields
from test_agent import reply, tool
from test_tools import run_local

CSV = "/app/output/danh_muc.csv"
JSON = "/app/output/answer.json"


class FieldsTest(TestCase):
    def fields(self, task, path=CSV):
        return quoted_fields(task, path, [path])

    def test_a_note_belongs_to_the_field_before_it(self):
        task = (
            f"Lập `{CSV}`:\n- `ngay` (dạng dd/mm/yyyy), `so_hieu` (đúng như ghi trong văn bản): chỉ điền cho `DA_DOI`.\n"
            "- `ten`: ghi nguyên văn tên như trong bảng; `gia` là số nguyên."
        )
        self.assertEqual(self.fields(task), {
            "so_hieu": "`so_hieu` (đúng như ghi trong văn bản)", "ten": "`ten`: ghi nguyên văn tên như trong bảng",
        })

    def test_the_other_forms_of_a_note(self):
        table = f"`{CSV}` gồm:\n\n| so | ngay |\n|---|---|\n| số phiếu, giữ nguyên các chữ số 0 ở đầu | dd/mm/yyyy |\n"
        self.assertEqual(self.fields(table), {"so": "số phiếu, giữ nguyên các chữ số 0 ở đầu"})
        sample = f'Ghi `{JSON}`:\n```json\n{{"ngay": "<dd/mm/yyyy>", "so_hd": "<số in trên hóa đơn, chép nguyên>"}}\n```'
        self.assertEqual(list(self.fields(sample, JSON)), ["so_hd"])
        self.assertEqual(list(self.fields(f"Ghi `{CSV}`. Giữ nguyên mã và tên như trong danh sách.")), [None])
        self.assertEqual(list(self.fields(f"Write `{CSV}`; `name` exactly as printed on the invoice.")), ["name"])

    def test_words_about_something_else(self):
        for text in (
            "Làm đúng như quy trình yêu cầu.", "Sao chép giữ nguyên tên tệp.", "`ma` là mã hàng giữ nguyên giá bán.",
            "Giữ nguyên tên sheet và công thức.", "Giữ nguyên nội dung (từng byte).",
        ):
            self.assertEqual(self.fields(f"Ghi `{CSV}`. {text}"), {}, text)


class IssuesTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("output", "files"):
            (self.root / name).mkdir()
        (self.root / "files" / "vb.txt").write_text("Số: 97/QĐ-APT\nKính gửi: Công ty Hải Lâm\nSố: 45/CV-SXD", encoding="utf-8")
        self.enterContext(patch("potato.quotes.ROOT", str(self.root)))
        self.env = SimpleNamespace(exec=AsyncMock(side_effect=run_local))

    async def issues(self, name, content, task="`so_hieu` (đúng như ghi trong văn bản)"):
        path = self.root / "output" / name
        if isinstance(content, str):
            path.write_text(content, encoding="utf-8")
        with patch("potato.quotes.output_paths", return_value=[str(path)]):
            return await quote_issues(f"Ghi `{path}`: {task}", self.env, 6)

    async def test_a_changed_text_is_named_with_its_source(self):
        (self.root / "output" / "20250922_QD_97-QD-APT.txt").write_text("97-QD-APT")  # The answer is no source.
        found = await self.issues("a.csv", "tep,so_hieu\n1,97-QD-APT\n2,45/CV-SXD\n")
        self.assertEqual(len(found), 1)
        self.assertIn('"97-QD-APT" where the inputs have "97/QĐ-APT"', found[0])
        self.assertIn("`so_hieu` (đúng như ghi trong văn bản)", found[0])
        self.assertNotIn("SXD", found[0])

    async def test_right_unknown_and_other_values_pass(self):
        for text in ("97/QĐ-APT", "98-QD-APT", "97 / QĐ-APT", "", "12/2026"):
            self.assertEqual(await self.issues("a.csv", f"tep,so_hieu\n97-QD-APT,{text}\n"), [], text)

    async def test_every_kind_of_file(self):
        packages = self.enterContext(tempfile.TemporaryDirectory())
        for wheel in WHEELS.glob("*.whl"):  # As the harness brings them.
            zipfile.ZipFile(wheel).extractall(packages)
        self.enterContext(patch("potato.quotes._QUOTE_SCRIPT", f"import sys; sys.path.insert(0, {packages!r})\n{_QUOTE_SCRIPT}"))
        with patch.object(sys, "path", [packages, *sys.path]):
            import openpyxl
        book = openpyxl.Workbook()
        for row in ("Danh mục", None), ("tep", "so_hieu"), (1, "97-QĐ-APT"):
            book.active.append(row)
        book.save(self.root / "output" / "a.xlsx")
        answer = json.dumps({"don": [{"so_hieu": "45-CV-SXD", "ma": "97-QD-APT"}]})
        for name, content in ("a.xlsx", None), ("a.json", answer), ("a.txt", "ma=97-QD-APT\nso_hieu=97 QĐ APT\n"):
            found = await self.issues(name, content)
            self.assertEqual(len(found), 1, name)
            self.assertEqual(found[0].count("where the inputs have"), 1, name)

    async def test_a_note_for_the_whole_file(self):
        found = await self.issues("a.csv", "1,Công ty Hải Lam\n2,Công ty Hải Lâm\n", "giữ nguyên tên như trong danh sách")
        self.assertEqual(len(found), 1)
        self.assertIn('"Công ty Hải Lam" where the inputs have "Công ty Hải Lâm"', found[0])

    async def test_a_text_in_pieces_and_other_dashes_are_the_same(self):
        with zipfile.ZipFile(self.root / "files" / "c.docx", "w") as document:
            parts = "".join(f"<w:r><w:t>{part}</w:t></w:r>" for part in ("12", "/BB–", "APT"))
            document.writestr("word/document.xml", f"<w:p>{parts}</w:p>")
        self.assertEqual(await self.issues("a.csv", "so_hieu\n12/BB-APT\n"), [])
        self.assertIn('"12/BB-APT"', (await self.issues("a.csv", "so_hieu\n12-BB-APT\n"))[0])

    async def test_no_note_no_check_and_no_answer(self):
        self.assertEqual(await self.issues("a.csv", "so_hieu\n97-QD-APT\n", "`so_hieu` là số văn bản"), [])
        self.env.exec.assert_not_awaited()
        self.env.exec = AsyncMock(return_value=ExecResult(return_code=1, stdout="", stderr="x"))
        self.assertEqual(await self.issues("a.csv", "so_hieu\n97-QD-APT\n"), [])
        self.env.exec = AsyncMock(side_effect=TimeoutError)
        self.assertEqual(await self.issues("a.csv", "so_hieu\n97-QD-APT\n"), [])


class AgentQuotesTest(IsolatedAsyncioTestCase):
    asyncSetUp = test_audit.GateRunTest.asyncSetUp
    exec = test_audit.GateRunTest.exec

    async def test_the_agent_sees_it_once_and_may_keep_its_text(self):
        self.agent.options = Potato.parse_options(
            {"code_check": True, "verify": True, "post_write_verify": False, "progress_checkpoints": False}
        )
        self.create.side_effect = [reply(tool("{}", "finish", "a")), reply(tool("{}", "finish", "b"))]
        issue = "x: the format in the task says so"
        with patch("potato.agent.quote_issues", AsyncMock(return_value=[issue])), patch(
            "potato.agent.verify_files", AsyncMock(return_value=[])
        ), patch("potato.codes.KnownCodes.output_issues", AsyncMock(return_value=[])):
            await self.agent.run(test_audit.TASK, self.env, self.context)
        trace = Trajectory.model_validate_json((self.agent.logs_dir / "trajectory.json").read_text())
        results = [step.observation.results[0].content for step in trace.steps if step.observation]
        self.assertIn(issue, results[0])
        self.assertIn("keep it and call finish again", results[0])
        self.assertEqual((len(results), trace.extra["stop_reason"]), (1, "finish"))
