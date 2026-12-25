"""Early output feedback must reflect actual files, without modifying them."""

import asyncio
import tempfile
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from harbor.environments.base import ExecResult
from potato.outputs import (
    checkpoint_note,
    checkpoint_turns,
    compare_output_snapshots,
    inspect_output_snapshot,
    inspect_outputs,
    missing_outputs,
    output_note,
    output_paths,
    post_write_note,
    write_target,
)


class OutputTest(IsolatedAsyncioTestCase):
    def test_explicit_output_paths_only(self):
        found = output_paths(
            "Read `/app/files/source.csv`, write `/app/output/đầu-ra.csv` and "
            "`/app/output/report.json`. Check `/app/output/report.json`. "
            "Ignore `/app/output/folder/`, `/app/output/<name>.txt`, "
            "`/app/output/../input.txt` and `/app/output/$(touch bad).txt`."
        )
        self.assertEqual(
            found,
            ["/app/output/đầu-ra.csv", "/app/output/report.json", "/app/output/folder/"],
        )
        self.assertEqual(
            output_paths("Write `/app/output/child/final.json` and `/app/output/child/`."),
            ["/app/output/child/final.json", "/app/output/child/"],
        )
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

    async def test_snapshot_detects_nested_additions_and_reports_neutral_counts(self):
        async def run(command, timeout_sec):
            proc = await asyncio.create_subprocess_shell(command, stdout=asyncio.subprocess.PIPE)
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout_sec)
            return ExecResult(return_code=proc.returncode, stdout=stdout.decode())

        env = AsyncMock()
        env.exec.side_effect = run
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            output = root / "out"
            output.mkdir()
            report = root / "report.json"
            report.write_text('{"kept": [], "other": [1]}')
            paths = [f"{output}/", str(report)]
            before = await inspect_output_snapshot(env, paths, 2)
            self.assertEqual(compare_output_snapshots(before, before)["status"], "unchanged")
            nested = output / "nested"
            nested.mkdir()
            (nested / "item.csv").write_text("a\\n1\\n")
            after = await inspect_output_snapshot(env, paths, 2)
            comparison = compare_output_snapshots(before, after)
            self.assertEqual(comparison, {"status": "changed", "changed_paths": [str(output)]})
            self.assertEqual(after[0]["file_count"], 1)
            self.assertEqual(after[1]["array_lengths"], {"kept": 0, "other": 1})
            note = post_write_note({
                **comparison,
                "outputs": [{"path": str(output), "status": "directory"}],
                "directories": [{"path": str(output), "file_count": 1, "complete": True}],
                "reports": [{"path": str(report), "array_lengths": {"kept": 0, "other": 1}}],
                "structural_status": "checked",
            })
            self.assertIn("1 files", note)
            self.assertIn("kept=0", note)
            self.assertIn("not itself an error", note)
            self.assertNotIn("agree", note)

    async def test_incomplete_or_unavailable_snapshots_are_unknown(self):
        env = AsyncMock()
        env.exec.side_effect = [TimeoutError()]
        self.assertIsNone(await inspect_output_snapshot(env, ["/app/output/file"], 1))
        incomplete = [{"path": "x", "status": "directory", "fingerprint": "abc?", "complete": False}]
        complete = [{"path": "x", "status": "directory", "fingerprint": "abc", "complete": True}]
        self.assertEqual(compare_output_snapshots(incomplete, complete)["status"], "unknown")
        before_file = {"path": "y", "status": "file", "fingerprint": "before", "complete": True}
        after_file = {**before_file, "fingerprint": "after"}
        self.assertEqual(
            compare_output_snapshots([*incomplete, before_file], [*complete, after_file]),
            {"status": "changed", "changed_paths": ["y"]},
        )
        self.assertIn("do not claim verification", post_write_note({"status": "unknown"}))

    async def test_directory_probe_reports_empty_as_observed_and_probe_failure_as_unknown(self):
        async def run(command, timeout_sec):
            proc = await asyncio.create_subprocess_shell(command, stdout=asyncio.subprocess.PIPE)
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout_sec)
            return ExecResult(return_code=proc.returncode, stdout=stdout.decode())

        env = AsyncMock()
        env.exec.side_effect = run
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder) / "child"
            directory.mkdir()
            statuses = await inspect_outputs(env, [f"{directory}/"], 2)
            self.assertEqual(statuses, [{"path": str(directory), "status": "empty_directory"}])
            (directory / "item.json").write_text("{}")
            statuses = await inspect_outputs(env, [f"{directory}/"], 2)
            self.assertEqual(statuses, [{"path": str(directory), "status": "directory"}])

        env.exec.side_effect = [TimeoutError()]
        self.assertIsNone(await inspect_outputs(env, ["/app/output/child/"], 1))
        note = checkpoint_note(
            [{"path": "/app/output/child", "status": "unknown"}], None, 8, 22
        )
        self.assertIn("status unknown", note)
        self.assertIn("read them back", note)
        self.assertIn("no semantic correctness is inferred", note)

    def test_checkpoint_turns_are_bounded_and_include_late_budget(self):
        self.assertEqual(checkpoint_turns(30), {8, 15, 23, 26})
        self.assertEqual(checkpoint_turns(4), {1, 2})

    def test_write_target_and_reminders_scale_with_budget(self):
        for total, target in [(1, 1), (7, 5), (20, 12), (40, 24)]:
            self.assertEqual(write_target(total), target)
        files = ["/app/output/results.csv"]
        self.assertEqual(output_note(files, 3, 17), "")
        self.assertIn("by call 12", output_note(files, 5, 15))
        self.assertIn("next call", output_note(files, 10, 10))
        self.assertIn("FINAL ACTION", output_note(files, 19, 1))
        self.assertIn("finish now. Otherwise check them once", output_note([], 13, 7))
