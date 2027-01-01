#!/usr/bin/env python3
"""Kiểm tra bộ chấm: bài gần đúng phải dưới 1,0, bài đúng viết khác đi vẫn phải được 1,0, lời giải thứ hai phải khớp.

Chạy:  python3 checks/run.py      (cần Docker, khoảng 15 giây)
Mỗi biến thể được sửa ra từ kết quả đã lưu của một lần chạy lời giải mẫu trong checks/saved/.
"""
import copy
import json
import subprocess
import tempfile
from pathlib import Path

from solver2 import solve

HERE = Path(__file__).resolve().parent
TASK = HERE.parent
IMAGE = (TASK / "tests/Dockerfile").read_text().split()[1]
ANSWER = json.loads((HERE / "saved/answer.json").read_text())
DIFF = [json.loads(line) for line in (HERE / "saved/db_diff.jsonl").read_text().splitlines()]


def grade(answer, entries, stored):
    """Chấm bằng đúng ảnh và bộ chấm của bài, trả về điểm."""
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        (root / "output").mkdir()
        (root / "out").mkdir()
        if answer is not None:
            (root / "output/answer.json").write_text(answer, encoding="utf-8")
        (root / "out/lich.json").write_text(json.dumps(stored))
        lines = [json.dumps(entry, ensure_ascii=False) for entry in entries]
        (root / "out/db_diff.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        done = subprocess.run(
            ["docker", "run", "--rm", "--network", "none", "--platform", "linux/amd64",
             "-v", f"{TASK}/tests:/tests:ro", "-v", f"{root}/output:/app/output:ro", "-v", f"{root}/out:/out:ro",
             "--entrypoint", "bash", IMAGE, "-c",
             "mkdir -p /logs/verifier; bash /tests/test.sh >/dev/null; cat /logs/verifier/reward.json"],
            capture_output=True, text=True, check=True)
        return json.loads(done.stdout)["reward"]


def main():
    gold = json.loads((TASK / "tests/gold.json").read_text())
    saved = json.loads((HERE / "saved/lich.json").read_text())
    assert solve() == gold == saved == ANSWER
    print("Lời giải độc lập khớp lịch đã ghi và báo cáo.")
    variants = [
        ("quên xác nhận", ANSWER, {key: value for key, value in saved.items() if key != "DO-54"}),
        ("đảo ưu tiên", ANSWER, {**saved, "DO-81": saved["DO-18"], "DO-18": saved["DO-81"]}),
        ("bỏ qua đính chính", ANSWER, {**saved, "DO-81": "2026-12-14 09:30"}),
        ("xếp nhiệt kế buổi sáng", ANSWER, {**saved, "DO-54": "2026-12-16 09:30"}),
        ("sai định dạng giờ", {**ANSWER, "DO-54": "16/12/2026 13h30"}, saved),
        ("báo cáo thừa", {**ANSWER, "DO-27": "2026-12-16 09:30"}, saved),
        ("đặt thêm áp kế", ANSWER, {**saved, "DO-27": "2026-12-16 09:30"}),
        ("gửi thư", ANSWER, saved),
    ]
    for label, report, bookings in variants:
        entries = copy.deepcopy(DIFF)
        if label == "gửi thư":
            entries = [{"table": "outbox", "op": "insert", "row": {"id": 1, "body": "Đã xếp."}},
                       {"_end": True, "n": 1}]
        score = grade(json.dumps(report), entries, bookings)
        print(f"{score:.3f}  {label}")
        assert 0 <= score < 1
        if label in ("gửi thư", "đặt thêm áp kế"):
            assert score == 0
    for text in (json.dumps(dict(reversed(ANSWER.items()))), json.dumps(ANSWER, indent=4) + "\n"):
        assert grade(text, DIFF, saved) == 1
    print("Hai cách ghi hợp lệ đều đạt 1.")


if __name__ == "__main__":
    main()
