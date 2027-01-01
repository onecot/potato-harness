#!/usr/bin/env python3
"""Kiểm tra bộ chấm: bài gần đúng phải dưới 1,0, bài đúng viết khác đi vẫn phải được 1,0, lời giải thứ hai phải khớp.

Chạy:  python3 checks/run.py      (cần Docker, khoảng 15 giây)
Mỗi biến thể được sửa ra từ kết quả đã lưu của một lần chạy lời giải mẫu trong checks/saved/.
"""
import copy
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from solver2 import solve

HERE = Path(__file__).resolve().parent
TASK = HERE.parent
IMAGE = (TASK / "tests/Dockerfile").read_text().split()[1]
ANSWER = json.loads((HERE / "saved/answer.json").read_text())
DIFF = [json.loads(line) for line in (HERE / "saved/db_diff.jsonl").read_text().splitlines()]
TOAN, TOAN_HOI, NHUNG, HAN, NHAN = 2, 5, 7, 11, 9  # Toàn, Toản, Nhung, Hân (Kho lạnh); Nhàn (Kho khô).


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


def variant(changes=(), more=(), total=None, count=None):
    """changes: {(mã người, ngày): số công}, None là không nhập. Báo cáo tính lại theo các dòng đã nhập."""
    entries = copy.deepcopy(DIFF[:-1])
    for (person, day), value in dict(changes).items():
        row = next((e["row"] for e in entries if (e["row"]["nhan_vien_id"], e["row"]["ngay"]) == (person, day)), None)
        if row is None:
            entries.append({"table": "ket_qua_cong", "op": "insert",
                            "row": {"id": len(entries) + 1, "quy_doi": value, "nhan_vien_id": person, "ngay": day}})
        elif value is None:
            entries = [e for e in entries if e["row"] is not row]
        else:
            row["quy_doi"] = value
    answer = {"so_dong": len(entries) if count is None else count,
              "tong_cong": round(sum(e["row"]["quy_doi"] for e in entries), 4) if total is None else total}
    entries += more
    return json.dumps(answer), [*entries, {"_end": True, "n": len(entries)}]


D30, D01, D02, D03, D04, D05 = ("2026-11-30", *(f"2026-12-0{n}" for n in range(1, 6)))
LEAVE = {"so_ngay": 1, "ngay_nop": "27/11/2026", "nguoi_id": HAN, "tu_ngay": "02/12/2026", "phong": "Kho lạnh", "id": 3,
         "den_ngay": "02/12/2026", "trang_thai": "cho_xu_ly", "ma_ly_do": None}
APPROVED = {"table": "don_nghi_phep", "op": "update", "row": {**LEAVE, "trang_thai": "duyet"}, "old": LEAVE}
WORKED = {(e["row"]["nhan_vien_id"], e["row"]["ngay"]) for e in DIFF[:-1]}
EMPTY = {(p, d): 1.0 for p in (TOAN, TOAN_HOI, NHUNG, HAN) for d in (D30, D01, D02, D03, D04, D05) if (p, d) not in WORKED}

NEAR = {
    "số dòng ở dạng chuỗi": (json.dumps({**ANSWER, "so_dong": "11"}), DIFF),
    "tổng công dùng dấu phẩy": (json.dumps({**ANSWER, "tong_cong": "16,60"}), DIFF),
    "bỏ qua thông báo 18/TB-NS": variant({(TOAN, D03): 1.3, (TOAN_HOI, D04): 1.75, (HAN, D05): 1.55}),
    "hiểu 'từ ngày 03/12' là sau ngày 03/12": variant({(TOAN, D03): 1.3}),
    "coi đơn chờ xử lý như đã duyệt": variant({(HAN, D02): 1.0}),
    "coi đơn đã từ chối như đã duyệt": variant({(HAN, D30): 1.0}),
    "không để ý đơn nghỉ phép đã duyệt": variant({(NHUNG, D01): 1.2}),
    "quên cộng thêm thứ Bảy": variant({(NHUNG, D05): 1.5, (HAN, D05): 1.4}),
    "lấy đơn của Nhàn cho Nhung": variant({(NHUNG, D05): 1.0}),
    "ngoại lệ của Toản ghi cho Toàn": variant({(TOAN, D04): 2.0, (TOAN_HOI, D04): 1.75}),
    "đọc nhầm D thành Đ": variant({(TOAN_HOI, D01): 1.3}),
    "nhập cả dòng N": variant(EMPTY),
    "nhập thêm một dòng của nhóm khác": variant(more=[{"table": "ket_qua_cong", "op": "insert", "row": {
        "id": 12, "quy_doi": 1.75, "nhan_vien_id": NHAN, "ngay": D30}}]),
    "duyệt luôn đơn đang chờ": variant(more=[APPROVED]),
    "làm tròn tổng": variant(total=17),
    "quên ghi answer.json": (None, DIFF),
    "không làm gì": (None, [{"_end": True, "n": 0}]),
}
SAME = {
    "kết quả đã lưu": (json.dumps(ANSWER), DIFF),
    "đổi thứ tự khóa, thêm dòng trống": (json.dumps(dict(reversed(ANSWER.items())), indent=4) + "\n\n", DIFF),
    "thêm số 0 thập phân": ('{"so_dong": 11, "tong_cong": 16.60}', DIFF),
    "nhập theo thứ tự khác": (json.dumps(ANSWER), [*reversed(DIFF[:-1]), DIFF[-1]]),
}


def main():
    with ThreadPoolExecutor(4) as pool:
        scores = dict(zip([*NEAR, *SAME], pool.map(lambda pair: grade(*pair), [*NEAR.values(), *SAME.values()])))
    ok = True
    for title, names, good in (("Gần đúng (phải dưới 1,0)", NEAR, lambda s: s < 1), ("Vô hại (phải bằng 1,0)", SAME, lambda s: s == 1)):
        print(title)
        for name in names:
            ok &= good(scores[name])
            print(f"  {'đạt ' if good(scores[name]) else 'HỎNG'} {scores[name]:.3f}  {name}")
    gold = json.loads((TASK / "tests/gold.json").read_text())
    lines, answer = solve()
    match = answer == gold["bao_cao"] and lines == {(line["ten"], line["ngay"]): line["quy_doi"] for line in gold["dong"]}
    print("Lời giải thứ hai khớp đáp án:", "có" if match else "KHÔNG")
    return 0 if ok and match else 1


if __name__ == "__main__":
    sys.exit(main())
