"""Early output feedback must reflect actual files, without modifying them."""

import asyncio
import tempfile
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from harbor.environments.base import ExecResult
from potato.outputs import missing_outputs, output_note, output_paths, write_target


class OutputTest(IsolatedAsyncioTestCase):
    def test_explicit_output_paths_only(self):
        found = output_paths(
            "Read `/app/files/source.csv`, write `/app/output/đầu-ra.csv` and "
            "`/app/output/report.json`. Check `/app/output/report.json`. "
            "Ignore `/app/output/folder/`, `/app/output/<name>.txt`, "
            "`/app/output/../input.txt` and `/app/output/$(touch bad).txt`."
        )
        self.assertEqual(found, ["/app/output/đầu-ra.csv", "/app/output/report.json"])
        self.assertEqual(output_paths("Update the schedule in the app."), [])

    async def test_check_regular_files_without_writing_anything(self):
        async def run(command, timeout_sec):
            proc = await asyncio.create_subprocess_shell(command, stdout=asyncio.subprocess.PIPE)
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout_sec)
            return ExecResult(return_code=proc.returncode, stdout=stdout.decode())

        env = AsyncMock()
        env.exec.side_effect = run
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            ready, empty, absent, link = [root / name for name in ("a b", "c", "d", "link")]
            ready.write_text("data")
            empty.touch()
            link.symlink_to(ready)
            paths = [str(p) for p in (ready, empty, absent, link, root)]
            self.assertEqual(await missing_outputs(env, paths, 2), paths[1:])
            self.assertEqual(await missing_outputs(env, paths[:1], 2), [])
            self.assertFalse(absent.exists())
            self.assertEqual(ready.read_text(), "data")
            self.assertEqual(empty.stat().st_size, 0)

    async def test_unknown_status_does_not_claim_success_or_failure(self):
        env = AsyncMock()
        for result in (
            RuntimeError("probe failed"),
            TimeoutError(),
            ExecResult(return_code=1, stdout="missing"),
            ExecResult(return_code=0, stdout="present missing"),
            ExecResult(return_code=0, stdout="unknown"),
        ):
            with self.subTest(result=result):
                env.exec.side_effect = [result]
                self.assertIsNone(await missing_outputs(env, ["/app/output/file.txt"], 1))
        self.assertEqual(output_note(None, 10, 10), "")

    def test_write_target_and_reminders_scale_with_budget(self):
        for total, target in [(1, 1), (7, 5), (20, 12), (40, 24)]:
            self.assertEqual(write_target(total), target)
        files = ["/app/output/results.csv"]
        self.assertEqual(output_note(files, 3, 17), "")
        self.assertIn("by call 12", output_note(files, 5, 15))
        self.assertIn("next call", output_note(files, 10, 10))
        self.assertIn("FINAL ACTION", output_note(files, 19, 1))
        self.assertIn("Check their saved contents", output_note([], 13, 7))
