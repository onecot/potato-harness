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


def grade(answer, entries):
    """Chấm bằng đúng ảnh và bộ chấm của bài, trả về điểm."""
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        (root / "output").mkdir()
        (root / "out").mkdir()
        if answer is not None:
            (root / "output/answer.json").write_text(answer, encoding="utf-8")
        lines = [json.dumps(entry, ensure_ascii=False) for entry in entries]
        (root / "out/db_diff.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        done = subprocess.run(
            ["docker", "run", "--rm", "--network", "none", "--platform", "linux/amd64",
             "-v", f"{TASK}/tests:/tests:ro", "-v", f"{root}/output:/app/output:ro", "-v", f"{root}/out:/out:ro",
             "--entrypoint", "bash", IMAGE, "-c",
             "mkdir -p /logs/verifier; bash /tests/test.sh >/dev/null; cat /logs/verifier/reward.json"],
            capture_output=True, text=True, check=True)
        return json.loads(done.stdout)["reward"]


def variant(mode):
    answer = copy.deepcopy(ANSWER)
    rows = copy.deepcopy(DIFF[:-1])
    changes = answer["da_doi"]
    missing = answer["khong_co_trong_danh_muc"]
    suppliers = {e["row"]["id"]: e for e in rows if e["table"] == "suppliers"}
    if mode == "bỏ sót chi nhánh":
        changes.pop("NCC-154")
        rows.remove(suppliers["NCC-154"])
    if mode == "bỏ qua ngoại lệ":
        changes["NCC-137"] = suppliers["NCC-137"]["row"]["status"] = "Ngừng giao dịch"
    if mode == "báo cáo nhưng chưa lưu":
        rows.remove(suppliers["NCC-109"])
    if mode == "ghi trùng mã thuế":
        missing.append(missing[0])
    if mode == "sai mã thuế":
        missing[0] = "6960942360"
    if mode == "bỏ qua đính chính":
        changes["NCC-141"] = changes.pop("NCC-114")
        suppliers["NCC-114"]["row"]["id"] = suppliers["NCC-114"]["old"]["id"] = "NCC-141"
    if mode == "sửa địa chỉ":
        suppliers["NCC-143"]["row"]["address"] = "Văn phòng khác"
    if mode == "gửi thêm thư":
        rows.append({"table": "outbox", "op": "insert", "row": {"id": 1, "body": "Đã cập nhật"}})
    if mode == "đảo danh sách":
        missing.reverse()
    if mode == "đảo khóa":
        answer = dict(reversed(answer.items()))
    return json.dumps(answer, ensure_ascii=False, indent=2) + "\n", [*rows, {"_end": True, "n": len(rows)}]


def main():
    gold = json.loads((TASK / "tests/gold.json").read_text())
    assert solve() == ANSWER == {key: gold[key] for key in ANSWER}
    print("Lời giải độc lập khớp.")
    wrong = ["bỏ sót chi nhánh", "bỏ qua ngoại lệ", "báo cáo nhưng chưa lưu", "sai mã thuế", "ghi trùng mã thuế",
             "bỏ qua đính chính", "sửa địa chỉ", "gửi thêm thư"]
    gates = wrong[-3:]
    for mode in wrong + ["đảo danh sách", "đảo khóa", "thêm khoảng trắng"]:
        score = grade(*variant(mode))
        print(f"{score:.3f}  {mode}")
        assert 0 <= score < 1 if mode in wrong else score == 1
        if mode in gates:
            assert score == 0


if __name__ == "__main__":
    main()
