import json
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from potato.kept import KeptOutput


class Local:
    """Runs the command on this machine, as the container would."""

    async def exec(self, command, timeout_sec=None):
        done = subprocess.run(["bash", "-c", command], capture_output=True, text=True, timeout=timeout_sec)
        return SimpleNamespace(return_code=done.returncode, stdout=done.stdout, stderr=done.stderr)


class KeptOutputTest(IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name) / "output"
        self.kept = KeptOutput(Local(), str(self.out), str(Path(folder.name) / "kept"))
        self.write({"answer.json": '{"a": 1}', **{f"copies/x/{i}.txt": str(i) for i in range(6)}})

    def write(self, files):
        for name, text in files.items():
            path = self.out / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def read(self):
        return {p.relative_to(self.out).as_posix(): p.read_text() for p in self.out.rglob("*") if p.is_file()}

    async def test_a_rebuild_cut_off_by_the_end_of_time_is_undone(self):
        before = self.read()
        await self.kept.keep(10)
        for path in self.out.rglob("*.txt"):
            path.unlink()
        self.write({"answer.json": '{"a": 2}', "copies/new.txt": "half"})
        self.assertTrue(await self.kept.restore(10))
        self.assertEqual(self.read(), before)

    async def test_a_broken_or_missing_report_is_put_back(self):
        await self.kept.keep(10)
        for text in ('{"a": ', "", None):
            if text is None:
                (self.out / "answer.json").unlink()
            else:
                self.write({"answer.json": text})
            self.assertTrue(await self.kept.restore(10), text)
            self.assertEqual(json.loads(self.read()["answer.json"]), {"a": 1})

    async def test_a_correction_stays(self):
        await self.kept.keep(10)
        self.write({"answer.json": '{"a": 2}', "copies/x/9.txt": "9"})
        for i in range(2):
            (self.out / f"copies/x/{i}.txt").unlink()
        after = self.read()
        self.assertFalse(await self.kept.restore(10))
        self.assertEqual(self.read(), after)

    async def test_the_last_copy_counts_and_an_empty_output_does_not_replace_it(self):
        await self.kept.keep(10)
        self.write({"answer.json": '{"a": 3}'})
        await self.kept.keep(10)
        subprocess.run(["rm", "-r", str(self.out)], check=True)
        await self.kept.keep(10)
        self.assertTrue(await self.kept.restore(10))
        self.assertEqual(json.loads(self.read()["answer.json"]), {"a": 3})
        self.assertEqual(len(self.read()), 7)

    async def test_nothing_is_done_without_a_copy(self):
        env = AsyncMock()
        self.assertFalse(await KeptOutput(env).restore(5))
        env.exec.assert_not_awaited()
        env.exec.side_effect = RuntimeError("gone")
        kept = KeptOutput(env)
        await kept.keep(5)
        self.assertFalse(kept.kept)
