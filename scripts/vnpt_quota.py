#!/usr/bin/env python3
"""
vnpt_quota.py – Track VNPT API token usage across Harbor harness trial runs.

Usage:
  python3 scripts/vnpt_quota.py [--state PATH] [--quota N] [--json]
  python3 scripts/vnpt_quota.py receipt --id ID --input N --output N [--label TEXT]

The script reads per-trial result.json files from kit/jobs/*/*/result.json,
imports any new completed VNPT trials into a local SQLite database, and reports
cumulative usage vs. the configured quota.  Previously imported trials persist
even if job directories are pruned.

Dedup key: the stable Harbor trial UUID (result.json "id" field).

VNPT models recognised (exact competition IDs only):
  vnptai-hackathon-2026/v-flash
  vnptai-hackathon-2026/v-swift
  vnptai-hackathon-2026/v-pro

External usage receipts (--id must be a stable string key, not a file path):
  python3 scripts/vnpt_quota.py receipt --id fixture-run-1 \\
      --input 1000 --output 100 --label "Fixture tokens"
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Root of the workspace (parent of this script's directory)
_HERE = Path(__file__).resolve().parent
WORKSPACE_ROOT = _HERE.parent

DEFAULT_STATE = WORKSPACE_ROOT / "kit" / ".vnpt-quota.sqlite3"
DEFAULT_JOBS_DIR = WORKSPACE_ROOT / "kit" / "jobs"
DEFAULT_QUOTA = 150_000_000

# Exact competition model IDs that count toward VNPT quota.
# Only these are credited; anything else is silently ignored.
VNPT_MODELS: frozenset[str] = frozenset(
    {
        "vnptai-hackathon-2026/v-flash",
        "vnptai-hackathon-2026/v-swift",
        "vnptai-hackathon-2026/v-pro",
    }
)

# Config-level model_name may carry a provider prefix like "openai/…".
# Strip that prefix before checking against VNPT_MODELS.
_PROVIDER_PREFIXES = ("openai/", "anthropic/", "google/")


def _strip_provider(model_name: str | None) -> str:
    if not model_name:
        return ""
    for pfx in _PROVIDER_PREFIXES:
        if model_name.startswith(pfx):
            return model_name[len(pfx):]
    return model_name


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS trial_usage (
    trial_id    TEXT PRIMARY KEY,  -- Harbor trial UUID (result.json "id")
    label       TEXT NOT NULL,     -- human-readable description
    n_input     INTEGER NOT NULL DEFAULT 0,
    n_output    INTEGER NOT NULL DEFAULT 0,
    source      TEXT NOT NULL,     -- "harness" or "receipt"
    imported_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


def open_db(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.execute(SCHEMA_SQL)
    conn.commit()
    return conn


def already_imported(conn: sqlite3.Connection, trial_id: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM trial_usage WHERE trial_id = ?", (trial_id,)
    ).fetchone()
    return row is not None


def insert_trial(
    conn: sqlite3.Connection,
    trial_id: str,
    label: str,
    n_input: int,
    n_output: int,
    source: str,
) -> bool:
    cursor = conn.execute(
        """
        INSERT INTO trial_usage (trial_id, label, n_input, n_output, source)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(trial_id) DO NOTHING
        """,
        (trial_id, label, n_input, n_output, source),
    )
    conn.commit()
    return cursor.rowcount == 1


def upsert_receipt(
    conn: sqlite3.Connection,
    receipt_id: str,
    label: str,
    n_input: int,
    n_output: int,
) -> tuple[bool, bool]:
    """Return (was_new, changed).  Idempotent if tokens match."""
    if insert_trial(conn, receipt_id, label, n_input, n_output, "receipt"):
        return True, False
    source, = conn.execute(
        "SELECT source FROM trial_usage WHERE trial_id = ?", (receipt_id,)
    ).fetchone()
    if source != "receipt":
        raise ValueError("ID này đã được dùng cho một lượt chạy harness.")
    cursor = conn.execute(
        "UPDATE trial_usage SET n_input=?, n_output=?, label=? "
        "WHERE trial_id=? AND (n_input<>? OR n_output<>?)",
        (n_input, n_output, label, receipt_id, n_input, n_output),
    )
    conn.commit()
    return False, cursor.rowcount == 1


def get_totals(conn: sqlite3.Connection) -> dict[str, int]:
    row = conn.execute(
        "SELECT COALESCE(SUM(n_input),0), COALESCE(SUM(n_output),0), COUNT(*) FROM trial_usage"
    ).fetchone()
    total_in, total_out, n_rows = row
    return {"n_input": total_in, "n_output": total_out, "n_rows": n_rows}


def get_totals_by_source(conn: sqlite3.Connection) -> dict[str, dict[str, int]]:
    rows = conn.execute(
        "SELECT source, COALESCE(SUM(n_input),0), COALESCE(SUM(n_output),0), COUNT(*) "
        "FROM trial_usage GROUP BY source"
    ).fetchall()
    result: dict[str, dict[str, int]] = {}
    for source, s_in, s_out, cnt in rows:
        result[source] = {"n_input": s_in, "n_output": s_out, "count": cnt}
    return result


# ---------------------------------------------------------------------------
# Harness scan
# ---------------------------------------------------------------------------

def is_vnpt_trial(result: dict) -> tuple[bool, int, int]:
    """
    Determine whether a trial used VNPT models.

    Returns (is_vnpt, n_input, n_output).

    Strategy (priority order):
    1. model_usage dict – credit only keys in VNPT_MODELS.
    2. agent_info.model_info.name – if it matches, use top-level
       n_input_tokens / n_output_tokens as fallback.
    3. config.agent.model_name – same fallback.
    4. Otherwise: ignore (do not guess).
    """
    agent_result = result.get("agent_result")
    if agent_result is None:
        return False, 0, 0

    # --- Strategy 1: model_usage (most reliable) ---
    model_usage = agent_result.get("model_usage") or {}
    vnpt_entries = {
        k: v for k, v in model_usage.items() if k in VNPT_MODELS
    }
    if vnpt_entries:
        n_in = sum(
            (v.get("n_input_tokens") or 0) for v in vnpt_entries.values()
        )
        n_out = sum(
            (v.get("n_output_tokens") or 0) for v in vnpt_entries.values()
        )
        return True, n_in, n_out

    # Non-VNPT model(s) present in model_usage → explicitly not VNPT, ignore.
    if model_usage:
        return False, 0, 0

    # No model_usage at all – try identifier fallbacks.
    # --- Strategy 2: agent_info ---
    agent_info = result.get("agent_info") or {}
    model_info = agent_info.get("model_info") or {}
    mi_name = _strip_provider(model_info.get("name") or "")
    if mi_name and mi_name not in VNPT_MODELS:
        return False, 0, 0  # known non-VNPT

    # --- Strategy 3: config model_name ---
    config = result.get("config") or {}
    agent_cfg = config.get("agent") or {}
    cfg_model = _strip_provider(agent_cfg.get("model_name") or "")
    if cfg_model and cfg_model not in VNPT_MODELS:
        return False, 0, 0  # known non-VNPT

    if mi_name in VNPT_MODELS or cfg_model in VNPT_MODELS:
        # Fallback: use top-level aggregate tokens
        n_in = agent_result.get("n_input_tokens") or 0
        n_out = agent_result.get("n_output_tokens") or 0
        return True, n_in, n_out

    # No identifier found → ignore rather than misrepresent.
    return False, 0, 0


def scan_jobs(jobs_dir: Path, conn: sqlite3.Connection) -> dict[str, int]:
    """
    Walk jobs_dir for per-trial result.json files, import new VNPT trials.

    Returns {"new": N, "skipped_dup": N, "skipped_non_vnpt": N, "errors": N}.
    """
    counts = {"new": 0, "skipped_dup": 0, "skipped_non_vnpt": 0, "errors": 0}

    if not jobs_dir.is_dir():
        return counts

    for result_path in jobs_dir.glob("*/*/result.json"):
        try:
            raw = result_path.read_text(encoding="utf-8")
            result = json.loads(raw)
        except (OSError, UnicodeError, json.JSONDecodeError):
            counts["errors"] += 1
            continue
        if not isinstance(result, dict):
            counts["errors"] += 1
            continue

        # Must have both "id" and "trial_name" to be a trial-level file.
        trial_id = result.get("id")
        trial_name = result.get("trial_name")
        if not trial_id or not trial_name:
            # Job-level aggregate – skip.
            continue
        if not isinstance(trial_id, str) or not isinstance(trial_name, str):
            counts["errors"] += 1
            continue
        if not result.get("finished_at"):
            continue

        if already_imported(conn, trial_id):
            counts["skipped_dup"] += 1
            continue

        try:
            is_vnpt, n_in, n_out = is_vnpt_trial(result)
        except (AttributeError, TypeError, ValueError):
            counts["errors"] += 1
            continue
        if not is_vnpt:
            counts["skipped_non_vnpt"] += 1
            continue

        if any(type(value) is not int or value < 0 for value in (n_in, n_out)):
            counts["errors"] += 1
            continue
        inserted = insert_trial(conn, trial_id, trial_name, n_in, n_out, "harness")
        counts["new" if inserted else "skipped_dup"] += 1

    return counts


# ---------------------------------------------------------------------------
# CLI – report
# ---------------------------------------------------------------------------

def cmd_report(args: argparse.Namespace) -> None:
    state_path = Path(args.state)
    conn = open_db(state_path)
    try:
        _cmd_report(args, conn)
    finally:
        conn.close()


def _cmd_report(args: argparse.Namespace, conn: sqlite3.Connection) -> None:

    scan_counts = scan_jobs(Path(args.jobs_dir), conn)

    by_source = get_totals_by_source(conn)
    n_input = sum(row["n_input"] for row in by_source.values())
    n_output = sum(row["n_output"] for row in by_source.values())
    n_entries = sum(row["count"] for row in by_source.values())
    quota = args.quota
    total_tokens = n_input + n_output
    remaining = quota - total_tokens

    if args.json:
        output = {
            "quota": quota,
            "recorded": {
                "n_input": n_input,
                "n_output": n_output,
                "total": total_tokens,
                "n_entries": n_entries,
            },
            "by_source": by_source,
            "remaining_estimated": remaining,
            "scan": scan_counts,
            "note": (
                "Estimate from recorded usage. Reconcile with VNPT for the actual balance."
            ),
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return

    # Human-readable output
    sep = "─" * 52
    print(sep)
    print("  VNPT API Quota – Theo dõi sử dụng token")
    print(sep)

    harness = by_source.get("harness", {})
    receipt = by_source.get("receipt", {})

    h_in = harness.get("n_input", 0)
    h_out = harness.get("n_output", 0)
    h_total = h_in + h_out
    h_cnt = harness.get("count", 0)

    r_in = receipt.get("n_input", 0)
    r_out = receipt.get("n_output", 0)
    r_total = r_in + r_out
    r_cnt = receipt.get("count", 0)

    if h_cnt:
        print(f"  Harness trials  : {h_cnt:>4} bản ghi")
        print(f"    Input tokens  : {h_in:>14,}")
        print(f"    Output tokens : {h_out:>14,}")
        print(f"    Tổng harness  : {h_total:>14,}")
    else:
        print("  Harness trials  : (chưa có)")

    if r_cnt:
        print(f"  Receipts ngoài  : {r_cnt:>4} bản ghi")
        print(f"    Tổng receipts : {r_total:>14,}")

    print(sep)
    print(f"  Tổng đã ghi nhận: {total_tokens:>14,}  token")
    print(f"  Quota cấu hình  : {quota:>14,}  token")
    if remaining >= 0:
        print(f"  Ước tính còn lại: {remaining:>14,}  token")
    else:
        print(f"  ⚠ Vượt quota    : {-remaining:>14,}  token")
    print(sep)
    print(
        "  Ước tính từ usage đã ghi nhận. Đối chiếu VNPT để xác nhận số dư."
    )
    print(sep)

    if scan_counts["new"]:
        print(f"  Vừa nhập mới    : {scan_counts['new']} trial(s)")
    if scan_counts["errors"]:
        print(f"  Lỗi đọc file    : {scan_counts['errors']}")


# ---------------------------------------------------------------------------
# CLI – receipt
# ---------------------------------------------------------------------------

def cmd_receipt(args: argparse.Namespace) -> None:
    state_path = Path(args.state)
    conn = open_db(state_path)
    try:
        _cmd_receipt(args, conn)
    finally:
        conn.close()


def _cmd_receipt(args: argparse.Namespace, conn: sqlite3.Connection) -> None:

    receipt_id = args.id.strip()
    if not receipt_id:
        print("Lỗi: --id không được để trống.", file=sys.stderr)
        sys.exit(1)

    if args.input is None and args.output is None:
        sys.exit("Lỗi: cần cung cấp --input hoặc --output.")
    n_input = args.input or 0
    n_output = args.output or 0

    if n_input < 0 or n_output < 0:
        print("Lỗi: giá trị token phải ≥ 0.", file=sys.stderr)
        sys.exit(1)

    label = args.label or receipt_id
    try:
        was_new, changed = upsert_receipt(conn, receipt_id, label, n_input, n_output)
    except ValueError as error:
        sys.exit(str(error))

    total = n_input + n_output
    if was_new:
        print(f"✓ Đã thêm receipt '{receipt_id}': {total:,} tokens ({n_input:,} in + {n_output:,} out)")
    elif changed:
        print(f"✓ Đã cập nhật receipt '{receipt_id}': {total:,} tokens ({n_input:,} in + {n_output:,} out)")
    else:
        print(f"  Receipt '{receipt_id}' đã tồn tại với cùng giá trị – bỏ qua (idempotent).")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vnpt_quota.py",
        description="Theo dõi quota token VNPT API từ harness + receipts ngoài.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ví dụ:
  # Báo cáo mặc định
  python3 scripts/vnpt_quota.py

  # Với state file và quota tùy chỉnh
  python3 scripts/vnpt_quota.py --state /tmp/test.sqlite3 --quota 100000000

  # JSON cho xử lý tự động
  python3 scripts/vnpt_quota.py --json

  # Thêm receipt ngoài (idempotent)
  python3 scripts/vnpt_quota.py receipt --id fixture-run-1 \\
      --input 1000 --output 100 --label "Fixture tokens"
""",
    )
    parser.add_argument(
        "--state",
        default=str(DEFAULT_STATE),
        help=f"SQLite state file (default: {DEFAULT_STATE})",
    )
    parser.add_argument(
        "--quota",
        type=int,
        default=DEFAULT_QUOTA,
        help=f"Quota tổng (default: {DEFAULT_QUOTA:,})",
    )
    parser.add_argument(
        "--jobs-dir",
        default=str(DEFAULT_JOBS_DIR),
        help=f"Thư mục jobs (default: {DEFAULT_JOBS_DIR})",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Xuất JSON thay vì text",
    )

    sub = parser.add_subparsers(dest="command")

    rp = sub.add_parser(
        "receipt",
        help="Ghi nhận usage ngoài harness (fixture, probe, v.v.)",
    )
    rp.add_argument(
        "--id",
        required=True,
        help="Stable ID cho receipt này (chuỗi duy nhất, idempotent key)",
    )
    rp.add_argument(
        "--input",
        type=int,
        help="Số input tokens",
    )
    rp.add_argument(
        "--output",
        type=int,
        help="Số output tokens",
    )
    rp.add_argument(
        "--label",
        default=None,
        help="Nhãn mô tả (tùy chọn)",
    )

    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "receipt":
        cmd_receipt(args)
    else:
        cmd_report(args)


if __name__ == "__main__":
    main()
