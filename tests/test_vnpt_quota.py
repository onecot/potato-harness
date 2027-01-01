"""
Tests for scripts/vnpt_quota.py

Run from workspace root:
  python3 -m pytest tests/test_vnpt_quota.py -v
  # or without pytest:
  python3 -m unittest tests.test_vnpt_quota -v
"""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

# Allow importing the script without installing it.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import vnpt_quota as vq


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_trial_result(
    trial_id: str = "aaaaaaaa-0000-0000-0000-000000000001",
    trial_name: str = "task.s0001__XYZ",
    model_name: str = "openai/vnptai-hackathon-2026/v-swift",
    model_usage: dict | None = None,
    n_input: int = 1000,
    n_output: int = 100,
    agent_name: str = "vnptai-hackathon-2026/v-swift",
) -> dict:
    if model_usage is None and model_name is not None:
        inner_model = vq._strip_provider(model_name)
        model_usage = {
            inner_model: {
                "n_input_tokens": n_input,
                "n_cache_tokens": 0,
                "n_output_tokens": n_output,
                "cost_usd": None,
            }
        }
    return {
        "schema_version": 1,
        "id": trial_id,
        "trial_name": trial_name,
        "finished_at": "2026-12-25T00:00:00Z",
        "config": {
            "agent": {
                "model_name": model_name,
            }
        },
        "agent_info": {
            "name": "Potato",
            "model_info": {
                "name": agent_name,
                "provider": "openai",
            },
        },
        "agent_result": {
            "n_input_tokens": n_input,
            "n_output_tokens": n_output,
            "model_usage": model_usage,
        },
    }


def temp_db() -> tuple[sqlite3.Connection, Path]:
    tf = tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False)
    p = Path(tf.name)
    tf.close()
    conn = vq.open_db(p)
    return conn, p


def temp_jobs_dir(trials: list[dict]) -> Path:
    """Write trial result dicts into a temp jobs directory structure."""
    base = Path(tempfile.mkdtemp())
    for t in trials:
        job_name = "test-job"
        trial_name = t.get("trial_name", "trial__ABC")
        trial_dir = base / job_name / trial_name
        trial_dir.mkdir(parents=True, exist_ok=True)
        (trial_dir / "result.json").write_text(
            json.dumps(t), encoding="utf-8"
        )
    return base


# ---------------------------------------------------------------------------
# Unit tests: is_vnpt_trial
# ---------------------------------------------------------------------------


class TestIsVnptTrial(unittest.TestCase):
    def test_vnpt_flash_model_usage(self):
        result = make_trial_result(model_name="openai/vnptai-hackathon-2026/v-flash")
        self.assertEqual(vq.is_vnpt_trial(result), (True, 1000, 100))

    def test_vnpt_swift_model_usage(self):
        result = make_trial_result(
            model_usage={
                "vnptai-hackathon-2026/v-swift": {
                    "n_input_tokens": 5000,
                    "n_cache_tokens": 0,
                    "n_output_tokens": 300,
                    "cost_usd": None,
                }
            },
            n_input=5000,
            n_output=300,
        )
        is_v, n_in, n_out = vq.is_vnpt_trial(result)
        self.assertTrue(is_v)
        self.assertEqual(n_in, 5000)
        self.assertEqual(n_out, 300)

    def test_vnpt_pro_model_usage(self):
        result = make_trial_result(
            model_usage={
                "vnptai-hackathon-2026/v-pro": {
                    "n_input_tokens": 10000,
                    "n_cache_tokens": 0,
                    "n_output_tokens": 500,
                    "cost_usd": None,
                }
            },
        )
        is_v, n_in, n_out = vq.is_vnpt_trial(result)
        self.assertTrue(is_v)
        self.assertEqual(n_in, 10000)
        self.assertEqual(n_out, 500)

    def test_non_vnpt_model_ignored(self):
        result = make_trial_result(
            model_usage={
                "claude-3-5-sonnet": {
                    "n_input_tokens": 9999,
                    "n_cache_tokens": 0,
                    "n_output_tokens": 999,
                    "cost_usd": None,
                }
            }
        )
        is_v, n_in, n_out = vq.is_vnpt_trial(result)
        self.assertFalse(is_v)
        self.assertEqual(n_in, 0)
        self.assertEqual(n_out, 0)

    def test_no_model_usage_vnpt_config_fallback(self):
        """model_usage absent but config model_name is VNPT → use top-level tokens."""
        result = make_trial_result(
            model_usage=None,
            model_name="openai/vnptai-hackathon-2026/v-swift",
            n_input=2000,
            n_output=200,
        )
        # Manually remove model_usage to simulate None
        result["agent_result"]["model_usage"] = None
        is_v, n_in, n_out = vq.is_vnpt_trial(result)
        self.assertTrue(is_v)
        self.assertEqual(n_in, 2000)
        self.assertEqual(n_out, 200)

    def test_no_agent_result(self):
        result = {"id": "x", "trial_name": "y", "agent_result": None}
        is_v, _, _ = vq.is_vnpt_trial(result)
        self.assertFalse(is_v)

    def test_unknown_model_no_model_usage_ignored(self):
        """No model_usage, no recognizable VNPT model name → ignored."""
        result = make_trial_result(
            model_usage=None,
            model_name=None,  # type: ignore[arg-type]
            agent_name="",
        )
        result["agent_result"]["model_usage"] = None
        result["config"]["agent"]["model_name"] = None
        result["agent_info"]["model_info"]["name"] = None
        is_v, _, _ = vq.is_vnpt_trial(result)
        self.assertFalse(is_v)

    def test_zero_token_vnpt_trial(self):
        """VNPT trial that errored before any tokens → included but adds 0."""
        result = make_trial_result(model_usage=None, n_input=0, n_output=0)
        result["agent_result"]["model_usage"] = None
        is_v, n_in, n_out = vq.is_vnpt_trial(result)
        self.assertTrue(is_v)
        self.assertEqual(n_in, 0)
        self.assertEqual(n_out, 0)

    def test_partial_model_usage_only_vnpt_credited(self):
        """If model_usage has both VNPT and non-VNPT, only VNPT tokens count."""
        result = make_trial_result(
            model_usage={
                "vnptai-hackathon-2026/v-swift": {
                    "n_input_tokens": 1000,
                    "n_cache_tokens": 0,
                    "n_output_tokens": 100,
                    "cost_usd": None,
                },
                "some-other-model": {
                    "n_input_tokens": 9000,
                    "n_cache_tokens": 0,
                    "n_output_tokens": 900,
                    "cost_usd": None,
                },
            }
        )
        is_v, n_in, n_out = vq.is_vnpt_trial(result)
        self.assertTrue(is_v)
        self.assertEqual(n_in, 1000)
        self.assertEqual(n_out, 100)


# ---------------------------------------------------------------------------
# Unit tests: DB helpers
# ---------------------------------------------------------------------------


class TestDatabase(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path = temp_db()

    def tearDown(self):
        self.conn.close()
        self.db_path.unlink(missing_ok=True)

    def test_insert_and_query(self):
        vq.insert_trial(self.conn, "id-1", "trial-1", 1000, 100, "harness")
        totals = vq.get_totals(self.conn)
        self.assertEqual(totals["n_input"], 1000)
        self.assertEqual(totals["n_output"], 100)
        self.assertEqual(totals["n_rows"], 1)

    def test_already_imported(self):
        self.assertFalse(vq.already_imported(self.conn, "id-1"))
        vq.insert_trial(self.conn, "id-1", "trial-1", 1000, 100, "harness")
        self.assertTrue(vq.already_imported(self.conn, "id-1"))

    def test_no_double_count(self):
        self.assertTrue(vq.insert_trial(self.conn, "id-1", "trial-1", 1000, 100, "harness"))
        self.assertFalse(vq.insert_trial(self.conn, "id-1", "trial-1-dup", 2000, 200, "harness"))
        self.assertEqual(vq.get_totals(self.conn)["n_input"], 1000)

    def test_receipt_cannot_replace_harness_trial(self):
        vq.insert_trial(self.conn, "id-1", "trial-1", 1000, 100, "harness")
        with self.assertRaises(ValueError):
            vq.upsert_receipt(self.conn, "id-1", "receipt", 10, 1)
        self.assertEqual(vq.get_totals(self.conn)["n_input"], 1000)

    def test_receipt_idempotent(self):
        """Same receipt with same tokens → no change, no error."""
        was_new, changed = vq.upsert_receipt(
            self.conn, "receipt-1", "Test", 274402, 0
        )
        self.assertTrue(was_new)
        self.assertFalse(changed)

        was_new2, changed2 = vq.upsert_receipt(
            self.conn, "receipt-1", "Test", 274402, 0
        )
        self.assertFalse(was_new2)
        self.assertFalse(changed2)

        totals = vq.get_totals(self.conn)
        self.assertEqual(totals["n_input"], 274402)  # only once

    def test_receipt_update_on_change(self):
        vq.upsert_receipt(self.conn, "r-1", "Old", 100, 0)
        _, changed = vq.upsert_receipt(self.conn, "r-1", "New", 200, 0)
        self.assertTrue(changed)
        totals = vq.get_totals(self.conn)
        self.assertEqual(totals["n_input"], 200)

    def test_totals_by_source(self):
        vq.insert_trial(self.conn, "h-1", "trial-h", 1000, 100, "harness")
        vq.upsert_receipt(self.conn, "r-1", "rcpt", 500, 50)
        by_src = vq.get_totals_by_source(self.conn)
        self.assertEqual(by_src["harness"]["n_input"], 1000)
        self.assertEqual(by_src["receipt"]["n_input"], 500)


# ---------------------------------------------------------------------------
# Integration tests: scan_jobs
# ---------------------------------------------------------------------------


class TestScanJobs(unittest.TestCase):
    def setUp(self):
        self.conn, self.db_path = temp_db()

    def tearDown(self):
        self.conn.close()
        self.db_path.unlink(missing_ok=True)

    def test_scan_imports_new_trials(self):
        t1 = make_trial_result("id-1", n_input=1000, n_output=100)
        t2 = make_trial_result("id-2", trial_name="task.s0002__ABC", n_input=2000, n_output=200)
        jobs = temp_jobs_dir([t1, t2])
        counts = vq.scan_jobs(jobs, self.conn)
        self.assertEqual(counts["new"], 2)
        totals = vq.get_totals(self.conn)
        self.assertEqual(totals["n_input"], 3000)
        self.assertEqual(totals["n_output"], 300)

    def test_scan_skips_duplicates(self):
        t1 = make_trial_result("id-1", n_input=1000, n_output=100)
        jobs = temp_jobs_dir([t1])
        vq.scan_jobs(jobs, self.conn)  # first import
        counts = vq.scan_jobs(jobs, self.conn)  # second run
        self.assertEqual(counts["new"], 0)
        self.assertEqual(counts["skipped_dup"], 1)
        # Totals must not double
        totals = vq.get_totals(self.conn)
        self.assertEqual(totals["n_input"], 1000)

    def test_scan_skips_job_level_result(self):
        """Job-level result.json (no trial_name) must not be imported."""
        job_result = {
            "schema_version": 1,
            "id": "job-uuid-1111",
            # No "trial_name" key
            "stats": {"n_input_tokens": 9999, "n_output_tokens": 999},
        }
        base = Path(tempfile.mkdtemp())
        job_dir = base / "some-job"
        job_dir.mkdir()
        (job_dir / "result.json").write_text(json.dumps(job_result))
        counts = vq.scan_jobs(base, self.conn)
        self.assertEqual(counts["new"], 0)
        totals = vq.get_totals(self.conn)
        self.assertEqual(totals["n_rows"], 0)

    def test_scan_skips_non_vnpt(self):
        t = make_trial_result(
            "id-nonvnpt",
            model_usage={
                "claude-3-5-sonnet": {
                    "n_input_tokens": 5000,
                    "n_cache_tokens": 0,
                    "n_output_tokens": 500,
                    "cost_usd": None,
                }
            },
        )
        jobs = temp_jobs_dir([t])
        counts = vq.scan_jobs(jobs, self.conn)
        self.assertEqual(counts["new"], 0)
        self.assertEqual(counts["skipped_non_vnpt"], 1)

    def test_scan_handles_invalid_json(self):
        base = Path(tempfile.mkdtemp())
        bad_dir = base / "bad-job" / "trial__ZZZ"
        bad_dir.mkdir(parents=True)
        (bad_dir / "result.json").write_text("{not valid json", encoding="utf-8")
        counts = vq.scan_jobs(base, self.conn)
        self.assertEqual(counts["errors"], 1)
        self.assertEqual(counts["new"], 0)

    def test_scan_handles_partial_json(self):
        """Truncated JSON should be treated as an error, not crash."""
        base = Path(tempfile.mkdtemp())
        p_dir = base / "partial-job" / "trial__PPP"
        p_dir.mkdir(parents=True)
        (p_dir / "result.json").write_text('{"id": "abc", "trial_name": "t"', encoding="utf-8")
        counts = vq.scan_jobs(base, self.conn)
        self.assertEqual(counts["errors"], 1)

    def test_scan_defers_incomplete_trial_until_finish(self):
        trial = make_trial_result("id-later")
        jobs = temp_jobs_dir([trial])
        result_file = next(jobs.glob("*/*/result.json"))
        result_file.write_text(json.dumps({**trial, "finished_at": None}))
        self.assertEqual(vq.scan_jobs(jobs, self.conn)["new"], 0)
        result_file.write_text(json.dumps(trial))
        self.assertEqual(vq.scan_jobs(jobs, self.conn)["new"], 1)

    def test_scan_after_artifact_delete(self):
        """Trials previously imported remain in DB even after job dir is removed."""
        import shutil
        t1 = make_trial_result("id-persist", n_input=5000, n_output=500)
        jobs = temp_jobs_dir([t1])
        vq.scan_jobs(jobs, self.conn)
        shutil.rmtree(jobs)  # delete the job directory

        # Second scan on empty dir – counts should be zero new but DB still has data
        counts = vq.scan_jobs(jobs, self.conn)
        self.assertEqual(counts["new"], 0)
        totals = vq.get_totals(self.conn)
        self.assertEqual(totals["n_input"], 5000)  # persisted


# ---------------------------------------------------------------------------
# End-to-end CLI tests
# ---------------------------------------------------------------------------


class TestCLI(unittest.TestCase):
    def setUp(self):
        self.tmp_db = Path(tempfile.mktemp(suffix=".sqlite3"))

    def tearDown(self):
        self.tmp_db.unlink(missing_ok=True)

    def _run(self, argv: list[str]) -> tuple[int, str]:
        """Run main() capturing stdout."""
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        try:
            with redirect_stdout(buf):
                vq.main(argv)
            return 0, buf.getvalue()
        except SystemExit as e:
            return int(e.code or 0), buf.getvalue()

    def test_report_no_data(self):
        rc, out = self._run(
            ["--state", str(self.tmp_db), "--jobs-dir", "/nonexistent/path"]
        )
        self.assertEqual(rc, 0)
        self.assertIn("Quota", out)
        self.assertIn("150,000,000", out)

    def test_report_json_flag(self):
        rc, out = self._run(
            ["--state", str(self.tmp_db), "--jobs-dir", "/nonexistent/path", "--json"]
        )
        self.assertEqual(rc, 0)
        data = json.loads(out)
        self.assertIn("quota", data)
        self.assertIn("remaining_estimated", data)
        self.assertEqual(data["quota"], 150_000_000)

    def test_receipt_command_new(self):
        rc, out = self._run(
            [
                "--state", str(self.tmp_db),
                "receipt", "--id", "my-receipt",
                "--input", "274402", "--output", "0",
                "--label", "Test fixture",
            ]
        )
        self.assertEqual(rc, 0)
        self.assertIn("274,402", out)

    def test_receipt_command_idempotent(self):
        args = [
            "--state", str(self.tmp_db),
            "receipt", "--id", "my-receipt",
            "--input", "93", "--output", "4",
        ]
        rc1, out1 = self._run(args)
        rc2, out2 = self._run(args)
        self.assertEqual(rc1, 0)
        self.assertEqual(rc2, 0)
        self.assertIn("97", out1)
        self.assertIn("idempotent", out2)

    def test_receipt_preserves_input_output_split(self):
        rc, out = self._run(
            [
                "--state", str(self.tmp_db),
                "receipt", "--id", "probe-97",
                "--input", "93", "--output", "4",
                "--label", "Quota header probe",
            ]
        )
        self.assertEqual(rc, 0)
        self.assertIn("97", out)

    def test_custom_quota(self):
        rc, out = self._run(
            [
                "--state", str(self.tmp_db),
                "--quota", "100000000",
                "--jobs-dir", "/nonexistent/path",
            ]
        )
        self.assertEqual(rc, 0)
        self.assertIn("100,000,000", out)

    def test_second_run_no_duplicate(self):
        """Running report twice must not double-import."""
        t1 = make_trial_result("id-cli-1", n_input=5000, n_output=500)
        jobs = temp_jobs_dir([t1])
        self._run(["--state", str(self.tmp_db), "--jobs-dir", str(jobs)])
        rc, out = self._run(
            ["--state", str(self.tmp_db), "--jobs-dir", str(jobs), "--json"]
        )
        data = json.loads(out)
        self.assertEqual(data["recorded"]["n_input"], 5000)
        self.assertEqual(data["scan"]["new"], 0)
        self.assertEqual(data["scan"]["skipped_dup"], 1)

    def test_daily_model_breakdown_and_v12_rate_limits(self):
        from datetime import datetime

        now = datetime.now().astimezone()
        today, zone = now.date().isoformat(), now.isoformat()[-6:]
        t_swift = make_trial_result(
            "id-today-swift",
            model_name="openai/vnptai-hackathon-2026/v-swift",
            n_input=3000,
            n_output=200,
        )
        t_swift["finished_at"] = f"{today}T01:00:00{zone}"
        t_pro = make_trial_result(
            "id-today-pro",
            trial_name="task.s0002__PRO",
            model_name="openai/vnptai-hackathon-2026/v-pro",
            agent_name="vnptai-hackathon-2026/v-pro",
            n_input=4000,
            n_output=500,
        )
        t_pro["finished_at"] = f"{today}T02:00:00{zone}"
        jobs = temp_jobs_dir([t_swift, t_pro])
        rc, out = self._run(
            ["--state", str(self.tmp_db), "--jobs-dir", str(jobs), "--json"]
        )
        self.assertEqual(rc, 0)
        data = json.loads(out)
        self.assertEqual(data["rate_limits"]["rpm"], 20)
        self.assertEqual(data["rate_limits"]["tpm"]["total"], 200_000)
        self.assertEqual(
            data["today"]["by_model"]["vnptai-hackathon-2026/v-swift"]["used"], 3200
        )
        self.assertEqual(
            data["today"]["by_model"]["vnptai-hackathon-2026/v-pro"]["used"], 4500
        )
        self.assertEqual(
            data["today"]["by_model"]["vnptai-hackathon-2026/v-flash"]["daily_quota"],
            60_000_000,
        )
        self.assertEqual(data["today"]["total"], 7700)

        # Receipt with --model and --date is attributed cleanly
        rc_r, _ = self._run(
            [
                "--state", str(self.tmp_db),
                "receipt", "--id", "flash-probe",
                "--input", "100", "--output", "50",
                "--model", "v-flash", "--date", today,
            ]
        )
        self.assertEqual(rc_r, 0)
        rc2, out2 = self._run(
            ["--state", str(self.tmp_db), "--jobs-dir", str(jobs), "--json"]
        )
        self.assertEqual(rc2, 0)
        data2 = json.loads(out2)
        self.assertEqual(
            data2["today"]["by_model"]["vnptai-hackathon-2026/v-flash"]["used"], 150
        )
        self.assertEqual(data2["today"]["total"], 7850)


if __name__ == "__main__":
    unittest.main()
