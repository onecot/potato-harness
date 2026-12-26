"""The comparison of a saved answer with the loose JSON sample in a task."""

import json
import unittest

from potato.shape import csv_columns, differences, issues, json_sample, read_sample, text_names

ANSWER = "/app/output/answer.json"


def found(sample: str, answer: object, **more) -> list[str]:
    shape = read_sample(sample)
    assert shape is not None, sample
    return differences(shape, answer, **more)


class ReadTest(unittest.TestCase):
    def test_samples_of_every_style_are_read(self):
        for sample in (
            '{"a": ["YC-...", ...], "b": [{"ma": "YC-...", "ly_do": "X" | "Y"}, ...]}',
            '{"tong": <số nguyên>, "theo": {"<tên>": <số lỗi>, ...}, "x": [{"a": "<ERR-xxx>"}, ...]}',
            '{"KH-...": {"ket_qua": "CHAP_NHAN" | "TU_CHOI", "ly_do": null | "...", "moi": "..." | null}}',
            '[{"ma": "<mã>", "gia": 0}, ...]',
            '{\n  "a": 1,  // số dòng\n  "b": [<mã hàng, ví dụ SP-01: chỉ mã>],\n}',
            '{"a": string, "b": number | null, "c": true | false}',
            '{"ds": [["<tệp 1>", "<tệp 2>"], …]}',
        ):
            with self.subTest(sample):
                self.assertIsNotNone(read_sample(sample))

    def test_other_text_is_no_sample(self):
        for text in ("xdotool click 1", "Mã,Tên,Giá", '{"a": 1} rồi {"b": 2}', "{% if x %}", "print({'a': 1})", "", "{"):
            with self.subTest(text):
                self.assertIsNone(read_sample(text))


class DifferencesTest(unittest.TestCase):
    def test_codes_of_another_kind(self):
        sample = '{"da_ap_dung": ["YC-...", ...], "tu_choi": [{"ma": "YC-...", "ly_do": "A" | "B"}, ...]}'
        self.assertEqual(found(sample, {"da_ap_dung": ["YC-1", "YC-2"], "tu_choi": []}), [])
        [line] = found(sample, {"da_ap_dung": ["YC-1", "DV-7", "DV-8"], "tu_choi": []})
        self.assertIn('da_ap_dung[] has "DV-7", "DV-8"', line)
        self.assertIn('"YC-..."', line)

    def test_starts_of_codes(self):
        for sample, right, wrong in (
            ("PC-....", "PC-0012", "DN-0012"), ("<ERR-xxx>", "ERR-504", "504"), ("HD-2026-...", "HD-2025-7", "2026-7"),
            ("DN-0123", "DN-7", "123"), ("KHXXXX", "KH0012", "0012"), ("NCC-A...", "NCC-B", "B"),
        ):
            with self.subTest(sample):
                self.assertEqual(found(json.dumps({"ma": sample}), {"ma": right}), [])
                self.assertEqual(len(found(json.dumps({"ma": sample}), {"ma": wrong})), 1)

    def test_codes_and_file_names_are_not_mixed_up(self):
        sample = '{"hop_le": ["<mã>", ...], "trung": [["<tên tệp gốc 1>", "<tên tệp gốc 2>"], ...], "nguon": <mã tệp>}'
        right = {"hop_le": ["GPKD", "HD.01"], "trung": [["a_01.pdf", "a_02.dwg"]], "nguon": "x.pdf"}
        self.assertEqual(found(sample, right), [])
        [line] = found(sample, {**right, "hop_le": ["a_01.pdf", "GPKD", "b.docx"]})
        self.assertIn('hop_le[] has "a_01.pdf", "b.docx", but the format in the task shows "<mã>"', line)
        self.assertEqual(len(found(sample, {**right, "trung": [["GPKD", "a_02.pdf"]]})), 1)

    def test_unclear_samples_pass(self):
        for sample, value in (
            ("0000...", "1234567"), ("...", "gì cũng được"), ("Nguyễn...", "Trần An"), ("Kho A", "Kho B"), ("<mã>", "X"),
            ("NCC", "ABC"), ("MA_LY_DO", "HET_HAN"), ("ngày/tháng/năm", "1/2/2026"), ("v1.2", "bản cuối"),
        ):
            with self.subTest(sample):
                self.assertEqual(found(json.dumps({"x": sample}, ensure_ascii=False), {"x": value}), [])

    def test_choices(self):
        sample = '{"kq": "DONE" | "REFUSED", "ly_do": null | "SAI" | "THIEU", "mo": "A" | "B" | ..., "gop": "X|Y"}'
        right = {"kq": "DONE", "ly_do": None, "mo": "C", "gop": "Y"}
        self.assertEqual(found(sample, right), [])
        for name, value in (("kq", "Done"), ("ly_do", "KHAC"), ("kq", None), ("gop", "Z"), ("gop", "X|Y")):
            with self.subTest(name, value=value):
                self.assertEqual(len(found(sample, {**right, name: value})), 1)

    def test_examples_in_a_list_are_no_choices(self):
        self.assertEqual(found('{"loai": ["CCCD", "SDT", ...]}', {"loai": ["EMAIL"]}), [])
        self.assertEqual(len(found('{"loai": ["CCCD" | "SDT", ...]}', {"loai": ["EMAIL"]})), 1)

    def test_numbers_and_texts(self):
        sample = '{"tong": <số nguyên đồng>, "sl": 0, "so": "<số phiếu>", "ma": <mã lý do, hoặc null>}'
        right = {"tong": 1250000, "sl": 2.5, "so": "0012", "ma": None}
        self.assertEqual(found(sample, right), [])
        self.assertEqual(found(sample, {**right, "ma": "SAI", "tong": "không đọc được"}), [])
        for name, value in (("tong", "1.250.000 đ"), ("tong", 12.5), ("sl", "2"), ("so", 12), ("sl", ""), ("sl", True)):
            with self.subTest(name, value=value):
                self.assertEqual(len(found(sample, {**right, name: value})), 1)

    def test_a_value_of_any_kind_passes(self):
        sample = '{"cu": <giá trị hoặc null>, "tien": <giá trị hàng, số nguyên đồng>, "ma": "A | B | C"}'
        for value in ("30/11/2026", "12", 12, None):
            self.assertEqual(found(sample, {"cu": value, "tien": 5, "ma": "C"}), [])
        self.assertEqual(len(found(sample, {"cu": 1, "tien": "5", "ma": "D"})), 2)

    def test_dates(self):
        sample = '{"ngay": "YYYY-MM-DD" | null, "luc": "2026-04-12 HH:MM:SS", "gio": "2026-04-12 HH:00", "vn": "12/04/2026"}'
        right = {"ngay": "2026-01-31", "luc": "2026-04-12 08:05:09", "gio": "2026-04-12 23:00", "vn": "01/02/2026"}
        self.assertEqual(found(sample, right), [])
        for name, value in (("ngay", "31/01/2026"), ("luc", "2026-04-12T08:05:09"), ("gio", "23:00"), ("vn", "2026-02-01")):
            with self.subTest(name):
                self.assertEqual(len(found(sample, {**right, name: value})), 1)

    def test_fields(self):
        sample = '{"ds": [{"ma": "<mã>", "sl": <số>}, ...], "bo": {"PC-...": "MA_LY_DO"}}'
        self.assertEqual(found(sample, {"ds": [{"ma": "A", "sl": 1}], "bo": {"PC-1": "SAI"}}), [])
        self.assertIn("ds[] lacks the field \"sl\"", found(sample, {"ds": [{"ma": "A"}], "bo": {}})[0])
        self.assertIn("does not have this field", found(sample, {"ds": [{"ma": "A", "sl": 1, "note": ""}], "bo": {}})[0])
        self.assertIn('"DN-1"', found(sample, {"ds": [], "bo": {"DN-1": "SAI"}})[0])
        self.assertIn('"MA_LY_DO"', found(sample, {"ds": [], "bo": {"PC-1": "MA_LY_DO"}})[0])
        self.assertIn("lacks the field \"bo\"", found(sample, {"ds": []})[0])
        self.assertEqual(found(sample, {"ds": []}, top=False), [])

    def test_free_names_of_fields(self):
        sample = '{"theo": {"<tên dịch vụ>": <số lỗi>, ...}, "YC-...": {"st": "DONE" | "NO"}}'
        self.assertEqual(found(sample, {"theo": {"mail": 3}, "YC-1": {"st": "NO"}}), [])
        self.assertEqual(len(found(sample, {"theo": {"mail": "3"}, "YC-1": {"st": "NO"}})), 1)
        self.assertEqual(len(found(sample, {"theo": {"<tên dịch vụ>": 0}})), 1)

    def test_other_kinds_of_values(self):
        sample = '{"a": ["<x>"], "b": {"k": 0}, "c": <ghi chú>}'
        self.assertEqual(found(sample, {"a": [], "b": {"k": 1}, "c": ["any", {"thing": 1}]}), [])
        for name, value in (("a", "x"), ("a", {}), ("b", []), ("b", None), ("a", [["x"]])):
            with self.subTest(name, value=value):
                self.assertEqual(len(found(sample, {"a": [], "b": {"k": 1}, "c": "x", name: value})), 1)

    def test_null_that_the_task_speaks_of_passes(self):
        self.assertEqual(len(found('{"a": "<mã>"}', {"a": None})), 1)
        self.assertEqual(found('{"a": "<mã>"}', {"a": None}, nulls=True), [])

    def test_many_differences_stay_short(self):
        lines = found('{"ds": ["YC-...", ...]}', {"ds": [f"DV-{n}" for n in range(300)]})
        self.assertEqual(len(lines), 1)
        self.assertIn("and 296 more", lines[0])
        self.assertLess(len(lines[0]), 300)


class TaskTest(unittest.TestCase):
    def test_sample_after_the_name_of_the_file(self):
        task = (
            "Dữ liệu vào dạng:\n```json\n{\"vao\": 1}\n```\n"
            f"Ghi `{ANSWER}` (ngày dạng `YYYY-MM-DD`, mã dạng `[\"KH-0001\", ...]`):\n"
            '```json\n{"kq": ["KH-...", ...]}\n```\nKhông có thì ghi `{"kq": []}`.'
        )
        self.assertEqual(issues(task, ANSWER, [ANSWER], '{"kq": ["KH-1"]}'), [])
        self.assertEqual(len(issues(task, ANSWER, [ANSWER], '{"kq": ["1"]}')), 1)
        self.assertEqual(issues(task, ANSWER, [ANSWER], "no json"), [])

    def test_a_list_inside_a_sentence_is_no_sample(self):
        task = f"Ghi `{ANSWER}` với khóa q1 (số) và q3 (danh sách như `[\"KH-0001\", \"KH-0002\"]`)."
        self.assertIsNone(json_sample(task, ANSWER, [ANSWER]))
        self.assertEqual(issues(task, ANSWER, [ANSWER], '{"q1": 1, "q3": []}'), [])

    def test_sample_inside_a_sentence_and_before_the_name(self):
        task = f'Ghi `{ANSWER}` dạng `{{"xep": ["UV-...", ...]}}`.'
        self.assertEqual(len(issues(task, ANSWER, [ANSWER], '{"xep": ["HV-1"]}')), 1)
        task = f'Theo mẫu:\n```\n{{"xep": ["UV-...", ...]}}\n```\nGhi vào `{ANSWER}`.'
        self.assertEqual(len(issues(task, ANSWER, [ANSWER], '{"xep": ["HV-1"]}')), 1)

    def test_each_output_has_its_own_sample(self):
        one, two = "/app/output/a.json", "/app/output/b.json"
        task = f'`{one}`:\n```json\n{{"a": 0}}\n```\n`{two}`:\n```json\n{{"b": 0}}\n```'
        self.assertEqual(issues(task, one, [one, two], '{"a": 1}'), [])
        self.assertIn('lacks the field "b"', " ".join(issues(task, two, [one, two], '{"a": 1}')))

    def test_null_in_the_text_of_the_task(self):
        task = f'Ghi `{ANSWER}`; không có thì ghi null.\n```json\n{{"a": "<mã>"}}\n```'
        self.assertEqual(issues(task, ANSWER, [ANSWER], '{"a": null}'), [])

    def test_columns_of_a_table(self):
        path = "/app/output/kq.csv"
        line = f"Ghi `{path}`:\n\n```\nMã,Quyết định,Số tiền\n```\n"
        table = f"Ghi `{path}` gồm các cột:\n\n| so_phieu | ngay |\n|---|---|\n| số phiếu | dd/mm/yyyy |\n"
        self.assertEqual(csv_columns(line, path, [path]), ["Mã", "Quyết định", "Số tiền"])
        self.assertEqual(csv_columns(table, path, [path]), ["so_phieu", "ngay"])
        self.assertEqual(csv_columns(f"Lập `{path}` (UTF-8), dòng đầu là `tep_goc,ngay_ky`.", path, [path]), ["tep_goc", "ngay_ky"])
        self.assertEqual(csv_columns(f"Lập `{path}`. Mỗi ô ghi các mã dạng `a,b`.", path, [path]), [])
        self.assertEqual(csv_columns(f"Ghi `{path}`.\n```\n<mã>,<tên>\n```", path, [path]), [])
        self.assertEqual(issues(table, path, [path], "\ufeffso_phieu,ngay\n1,2\n"), [])
        self.assertEqual(len(issues(table, path, [path], "ngay,so_phieu\n1,2\n")), 1)

    def test_lines_of_a_text(self):
        path = "/app/output/tra_loi.txt"
        task = f"Ghi `{path}` theo khuôn `tên=giá trị`:\n- `so_cv=` số;\n- `nguoi_ky=` tên;"
        self.assertEqual(text_names(task, path, [path]), ["so_cv", "nguoi_ky"])
        self.assertEqual(issues(task, path, [path], "so_cv=1\nnguoi_ky=A\n"), [])
        self.assertIn("nguoi_ky=", issues(task, path, [path], "so_cv=1\nNgười ký: A\n")[0])


if __name__ == "__main__":
    unittest.main()
