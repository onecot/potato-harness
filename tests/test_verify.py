"""Unit tests for V3.2 objective pre-finish output verification."""

import asyncio
import json
import shlex
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import AsyncMock

from harbor.environments.base import ExecResult
from potato.verify import (
    expected_json_keys,
    finish_blocked,
    inspect_files,
    new_issues,
    verify_browser_report,
    verify_files,
)


async def _run_local(command: str, timeout_sec: int = 10) -> ExecResult:
    argv = shlex.split(command)
    proc = await asyncio.create_subprocess_exec(
        *argv, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout_sec)
    return ExecResult(
        return_code=proc.returncode or 0, stdout=out.decode("utf-8"), stderr=err.decode("utf-8")
    )


class ExpectedJsonKeysTest(unittest.TestCase):
    def test_extracts_literal_keys_and_skips_placeholders(self):
        instruction = (
            "Ghi kết quả vào `/app/output/answer.json`:\n"
            "```json\n"
            '{"da_duyet": ["PC-..."], "tu_choi": {"PC-...": "MA"}, "tong_tien_duyet": 0}\n'
            "```\n"
        )
        self.assertEqual(
            expected_json_keys(instruction, "/app/output/answer.json"),
            ["da_duyet", "tu_choi", "tong_tien_duyet"],
        )

    def test_ignores_placeholder_top_level_keys(self):
        instruction = (
            "Ghi `/app/output/answer.json`:\n"
            "```json\n"
            '{"YC-...": {"status": "DONE" | "REFUSED", "reason_code": <ma>}}\n'
            "```\n"
        )
        self.assertEqual(expected_json_keys(instruction, "/app/output/answer.json"), [])

    def test_ignores_dynamic_example_code_keys(self):
        instruction = (
            "Ghi `/app/output/answer.json` theo mẫu (ví dụ minh họa cho một máy khác):\n"
            "```json\n"
            '{"DO-90": "2026-12-18 13:30"}\n'
            "```\n"
        )
        self.assertEqual(expected_json_keys(instruction, "/app/output/answer.json"), [])
        self.assertEqual(
            verify_browser_report(
                instruction, json.dumps({"DO-81": "2026-12-15 13:30", "DO-18": "2026-12-16 08:00"})
            ),
            [],
        )
        # Format mismatches on dynamic keys/values are still caught by shape checks.
        bad = verify_browser_report(instruction, json.dumps({"DO-81": "15/12/2026 13h30"}))
        self.assertTrue(any("15/12/2026 13h30" in item for item in bad))

    def test_ignores_earlier_input_json_block_and_ambiguous_multi_json_outputs(self):
        with_input = (
            'Input mẫu:\n```json\n{"input_only": 1}\n```\n'
            'Ghi `/app/output/answer.json`:\n```json\n{"ket_qua": 0}\n```\n'
        )
        self.assertEqual(expected_json_keys(with_input, "/app/output/answer.json"), ["ket_qua"])
        multi = (
            "Ghi `/app/output/a.json` và `/app/output/b.json`:\n"
            '```json\n{"only_one": 1}\n```\n'
        )
        self.assertEqual(expected_json_keys(multi, "/app/output/a.json"), [])


class VerifyFilesTest(unittest.IsolatedAsyncioTestCase):
    async def _check_temp_file(self, rel_name: str, setup_fn, extra_inst: str = "") -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / rel_name
            setup_fn(target)
            instruction = f"Save `{target}`.\n{extra_inst}"
            # Patch output_paths to point at temp file instead of /app/output/
            from unittest.mock import patch

            env = AsyncMock()
            env.exec.side_effect = _run_local
            with patch("potato.verify.output_paths", return_value=[str(target)]):
                return await verify_files(instruction, env, 10)

    async def test_missing_and_empty_files_are_reported(self):
        issues = await self._check_temp_file("answer.json", lambda p: None)
        self.assertTrue(any("missing" in i for i in issues))
        issues = await self._check_temp_file("answer.json", lambda p: p.write_text(""))
        self.assertTrue(any("empty" in i for i in issues))

    async def test_json_validation_checks_syntax_constants_and_template_keys(self):
        tpl = '```json\n{"da_duyet": [], "tu_choi": {}}\n```'
        bad = await self._check_temp_file("answer.json", lambda p: p.write_text("{bad"), tpl)
        self.assertTrue(any("invalid JSON" in i for i in bad))

        nan = await self._check_temp_file("answer.json", lambda p: p.write_text('{"x": NaN}'))
        self.assertTrue(any("invalid JSON" in i for i in nan))

        missing_key = await self._check_temp_file(
            "answer.json", lambda p: p.write_text(json.dumps({"da_duyet": []})), tpl
        )
        self.assertTrue(any("tu_choi" in i for i in missing_key))

        valid = await self._check_temp_file(
            "answer.json",
            lambda p: p.write_text(json.dumps({"da_duyet": ["A"], "tu_choi": {}})),
            tpl,
        )
        self.assertEqual(valid, [])

    async def test_values_are_compared_with_the_format_in_the_task(self):
        tpl = '```json\n{"da_ap_dung": ["YC-...", ...], "tu_choi": [{"ma": "YC-...", "ly_do": "A" | "B"}, ...]}\n```'

        async def check(answer) -> list[str]:
            return await self._check_temp_file(
                "answer.json", lambda p: p.write_text(json.dumps(answer), encoding="utf-8"), tpl
            )

        self.assertEqual(await check({"da_ap_dung": ["YC-1"], "tu_choi": [{"ma": "YC-2", "ly_do": "B"}]}), [])
        [issue] = await check({"da_ap_dung": ["YC-1", "DV-101-15"], "tu_choi": []})
        self.assertIn("DV-101-15", issue)
        self.assertIn("the format in the task", issue)
        [issue] = await check({"da_ap_dung": []})  # Said once, not by both checks.
        self.assertIn("missing required JSON keys: tu_choi", issue)
        [issue] = await self._check_temp_file(
            "kq.csv", lambda p: p.write_text("ma,gia\n1,2\n", encoding="utf-8"), "```\nma,ten\n```\n"
        )
        self.assertIn("ma, ten", issue)

    async def test_differences_from_the_format_block_only_once(self):
        soft = "a.json: ds[] has \"X-1\", but the format in the task shows \"Y-...\" there."
        hard = "a.json: file is missing."
        shown: set[str] = set()
        self.assertEqual(new_issues([hard, soft], shown), [hard, soft])
        self.assertEqual(new_issues([hard, soft], shown), [hard])
        self.assertEqual(new_issues([soft], shown), [])
        self.assertIn("keep it and call finish again", finish_blocked([soft]))
        self.assertNotIn("keep it", finish_blocked([hard]))

    async def test_csv_xlsx_and_txt_structural_checks(self):
        bad_csv = await self._check_temp_file(
            "out.csv", lambda p: p.write_text("a,b\n1,2,3\n", encoding="utf-8")
        )
        self.assertTrue(any("inconsistent CSV column count" in i for i in bad_csv))

        good_csv = await self._check_temp_file(
            "out.csv", lambda p: p.write_text("a,b\n1,Tiếng Việt\n", encoding="utf-8")
        )
        self.assertEqual(good_csv, [])

        bad_xlsx = await self._check_temp_file("data.xlsx", lambda p: p.write_bytes(b"not a zip"))
        self.assertTrue(any("invalid XLSX" in i for i in bad_xlsx))

        def write_minimal_xlsx(p: Path):
            with zipfile.ZipFile(p, "w") as zf:
                zf.writestr("xl/workbook.xml", "<workbook/>")

        good_xlsx = await self._check_temp_file("data.xlsx", write_minimal_xlsx)
        self.assertEqual(good_xlsx, [])

        blank_txt = await self._check_temp_file("note.txt", lambda p: p.write_text("   \n"))
        self.assertTrue(any("whitespace" in i for i in blank_txt))

        good_txt = await self._check_temp_file("note.txt", lambda p: p.write_text("OK\n"))
        self.assertEqual(good_txt, [])

    async def test_explicit_directory_is_checked_without_rejecting_empty_directory(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "child"
            directory.mkdir()
            env = AsyncMock()
            env.exec.side_effect = _run_local
            with patch("potato.verify.output_paths", return_value=[f"{directory}/"]):
                self.assertEqual(await verify_files("Write a directory", env, 10), [])
                directory.rmdir()
                issues = await verify_files("Write a directory", env, 10)
            self.assertTrue(any("directory is missing" in issue for issue in issues))

    async def test_probe_errors_fail_open_and_no_output_paths_skip_exec(self):
        env = AsyncMock()
        self.assertEqual(await verify_files("No output files requested.", env, 10), [])
        env.exec.assert_not_awaited()

        env.exec.side_effect = TimeoutError()
        self.assertEqual(await verify_files("Write `/app/output/a.json`.", env, 5), [])
        self.assertIsNone(await inspect_files("Write `/app/output/a.json`.", env, 5))


class VerifyBrowserReportTest(unittest.TestCase):
    def test_browser_report_is_compared_with_the_format(self):
        task = 'Ghi `/app/output/answer.json`:\n```json\n{"da_duyet": ["PC-...."], "tong": 0}\n```'
        self.assertEqual(verify_browser_report(task, '{"da_duyet": ["PC-0001"], "tong": 5}'), [])
        [issue] = verify_browser_report(task, '{"da_duyet": ["PC-0001"], "tong": "5 đ"}')
        self.assertIn("a number", issue)

    def test_browser_report_checks_presence_and_keys(self):
        instruction = (
            "Save `/app/output/answer.json`:\n"
            '```json\n{"da_duyet": ["PC-1"], "tu_choi": {}}\n```'
        )
        self.assertEqual(verify_browser_report(instruction, None), [])
        self.assertTrue(verify_browser_report(instruction, ""))
        missing = verify_browser_report(instruction, json.dumps({"da_duyet": []}))
        self.assertTrue(any("tu_choi" in item for item in missing))
        self.assertEqual(
            verify_browser_report(instruction, json.dumps({"da_duyet": [], "tu_choi": {}})), []
        )
