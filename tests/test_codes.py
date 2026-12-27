"""code_check: codes that no document, page or input contains."""

import gzip
import json
import tempfile
import unicodedata
import zipfile
from pathlib import Path
from time import monotonic
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

import test_audit
from harbor.environments.base import ExecResult
from harbor.models.trajectories import Trajectory
from potato.agent import Potato
from potato.codes import KnownCodes, Spelling, closest, correct_codes, find_codes
from test_agent import reply, tool
from test_tools import run_local

RULES = """4. Phân loại.
     TRONG_DINH_MUC: mã thiếu không vượt mức; CHO_XU_LY: còn lại.
5. Lý do: KHONG_THUOC_
     KHO, HANG_GIU_HO."""


def python(code):
    return SimpleNamespace(function_name="run_python", arguments={"code": code})


class MailTest(TestCase):
    def test_an_address_copied_wrongly_is_named_once(self):
        codes = KnownCodes("Trả lời khách.")
        codes.add("M-601\\nadmin@minhthanh.vn | ketoan@saoviet.vn.")

        def fill(mail):
            return SimpleNamespace(function_name="act", arguments={"steps": [{"fill": 6, "text": mail}], "plan": "x@y.vn"})

        wrong = fill("admin@minhanh.vn")
        self.assertIn("admin@minhanh.vn (seen: admin@minhthanh.vn)", codes.hint(wrong))
        self.assertEqual(codes.hint(wrong), "")  # It is held once, not for ever.
        for mail in ("Admin@MinhThanh.vn", "ketoan@saoviet.vn", "hotro@congty.com"):
            self.assertEqual(codes.hint(fill(mail)), "", mail)

    def test_what_the_model_typed_is_no_evidence(self):
        codes = KnownCodes("Gửi tới admin@minhthanh.vn")
        codes.read(python("send('admin@minhanh.vn')"), "Sent to admin@minhanh.vn")
        self.assertIn("(seen: admin@minhthanh.vn)", codes.hint(python("send('admin@minhanh.vn')")))

    def test_a_long_text_is_read_quickly(self):
        started = monotonic()
        KnownCodes("a" * 200_000 + "@", "a.b-" * 50_000 + "@", "a@b-" * 50_000)
        self.assertLess(monotonic() - started, 2)


class SpellingTest(TestCase):
    def test_other_accents_are_named_once(self):
        spelling = Spelling()
        spelling.add('{"stdout": "x\\nĐà  Nẵng 18.354 tỷ, Hà Nội"}', "Chi nhánh Đà Nẵng")
        self.assertEqual(
            spelling.differences(["Đà Nắng", "Hà Nội", "hà nội", "Nẵng", "da nang", "Cần Thơ"]),
            ['"Đà Nắng" (seen: "Đà Nẵng")'],
        )
        self.assertEqual(spelling.differences(["Đà Nắng"]), [])

    def test_a_phrase_that_a_source_has_is_right(self):
        spelling = Spelling()
        spelling.add("Phạm Đinh Mười", "Phạm Đình Mười", "Lê Thi Ngoc Anhs", "Le Thi Ngoc Anh")
        self.assertEqual(spelling.differences(["Phạm Đình Mười", "Lê Thị Ngọc Anh"]), [])

    def test_other_unicode_forms_are_the_same(self):
        spelling = Spelling()
        spelling.add(unicodedata.normalize("NFD", "văn phòng phẩm"))
        self.assertEqual(spelling.differences(["Văn phòng phẩm", "văn phong phẩm"]), ['"văn phong phẩm" (seen: "văn phòng phẩm")'])


class CodesTest(TestCase):
    def test_find_codes(self):
        self.assertEqual(
            find_codes(RULES) - {"KHONG_THUOC_"},
            {"TRONG_DINH_MUC", "CHO_XU_LY", "KHONG_THUOC_KHO", "HANG_GIU_HO"},
        )
        self.assertEqual(find_codes(json.dumps({"stdout": "a\nCHO_XU_LY\tDA_DUYET"})), {"CHO_XU_LY", "DA_DUYET"})
        self.assertEqual(find_codes("KHO-HM SKU so_luong _FilterDatabase Mã_HANG a_CHO_XU"), set())

    def test_closest_names_one_code_only_when_it_is_clear(self):
        known = {"TRONG_DINH_MUC", "CHO_XU_LY", "GIAO_THUA", "GIAO_THIEU"}
        self.assertEqual(closest("IN_DINH_MUC", known), ["TRONG_DINH_MUC"])
        self.assertEqual(len(closest("GIAO_THU", known)), 2)
        self.assertEqual(closest("NOT_FOUND", known), [])

    def test_a_wrong_name_in_the_rules_is_replaced(self):
        text = 'return "IN_DINH_MUC" if ok else "CHO_XU_LY"  # IN_DINH_MUC, NOT_FOUND'
        self.assertEqual(
            correct_codes(text, RULES),
            'return "TRONG_DINH_MUC" if ok else "CHO_XU_LY"  # TRONG_DINH_MUC, NOT_FOUND',
        )
        self.assertEqual(correct_codes("CHO_XU_LY", RULES), "CHO_XU_LY")

    def test_a_name_beside_the_right_one_is_only_reported(self):
        text = correct_codes("TRONG_DINH_MUC, else IN_DINH_MUC", RULES)
        self.assertTrue(text.startswith("TRONG_DINH_MUC, else IN_DINH_MUC\n\nNo document contains"))
        self.assertIn("IN_DINH_MUC (the documents have TRONG_DINH_MUC)", text)

    def test_hint_names_the_source_code_once(self):
        codes = KnownCodes("Task text", RULES)
        call = python('# DINH_MUC_X\nNGUONG_MAX = 3\npl = "IN_DINH_MUC" if x else "CHO_XU_LY"\nprint("NOT_FOUND")')
        hint = codes.hint(call)
        self.assertIn("contains: IN_DINH_MUC (closest: TRONG_DINH_MUC).", hint)
        self.assertEqual(codes.hint(call), "")
        self.assertEqual(codes.hint(python("broken(")), "")
        form = SimpleNamespace(
            function_name="web_submit", arguments={"plan": "HANG_GIU_HOO", "fields": {"LY_DO": "HANG_GIU"}}
        )
        self.assertIn("HANG_GIU (closest: HANG_GIU_HO)", codes.hint(form))

    def test_a_form_field_without_its_first_part_is_named_once(self):
        page = 'fields: m=thu, id=M-401, MOI[TIEU_DE], MOI[NOI_DUNG], DC[KHO-TS/DA-AD50]'

        def submit(**fields):
            return SimpleNamespace(function_name="web_submit", arguments={"url": "http://x/erp", "fields": fields})

        known = KnownCodes(page)
        wrong = submit(**{"m": "thu", "MOI[TIEU_DE]": "Re", "NOI_DUNG": "Kính gửi"})
        self.assertIn("NOI_DUNG (seen: MOI[NOI_DUNG])", known.hint(wrong))
        self.assertEqual(known.hint(wrong), "")  # It is held once, not for ever.
        known = KnownCodes(page)
        self.assertEqual(known.hint(submit(**{"m": "thu", "MOI[NOI_DUNG]": "Kính gửi"})), "")
        self.assertEqual(known.hint(submit(**{"DC[KHO-TS/MOI-01]": "3"})), "")  # Another row of the table.
        self.assertIn("MOI[NOI_DUNG]", known.hint(python('web_post(url, {"m": "thu", "NOI_DUNG": text})')))
        # A page that also has the plain name accepts it.
        self.assertEqual(KnownCodes(page, "POST /tim with NOI_DUNG").hint(wrong), "")

    def test_long_text_without_spaces_is_read_quickly(self):
        started = monotonic()
        KnownCodes("aGVsbG8" * 30_000, "ab_c." * 40_000, "A[b]" * 40_000)
        self.assertLess(monotonic() - started, 5)  # Every place was once tried up to the end of the text.

    def test_own_output_is_no_evidence(self):
        codes = KnownCodes(RULES)
        call = python('print("IN_DINH_MUC", site["x"])')
        codes.read(call, json.dumps({"stdout": "IN_DINH_MUC DA_DONG_DON\n"}))
        self.assertIn("DA_DONG_DON", codes.known)
        self.assertNotIn("IN_DINH_MUC", codes.known)
        self.assertIn("IN_DINH_MUC", codes.hint(call))

    def test_read_ingests_text_parts_from_desktop_list_feedback(self):
        codes = KnownCodes()
        call = SimpleNamespace(function_name="act", arguments={"steps": [{"action": "click", "label": "Next"}]})
        codes.read(
            call,
            [
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAA"}},
                {"type": "text", "text": "Trang thái CHO_THAM_DINH, chi nhánh Đà Nẵng"},
            ],
        )
        self.assertIn("CHO_THAM_DINH", codes.known)
        wrong = SimpleNamespace(function_name="save_report", arguments={"report": {"tt": "CHU_THAM_DINH", "cn": "Đà Nắng"}})
        hint = codes.hint(wrong)
        self.assertIn("CHU_THAM_DINH (closest: CHO_THAM_DINH)", hint)
        self.assertIn('"Đà Nắng" (seen: "Đà Nẵng")', hint)


class OutputCodesTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "output").mkdir()
        (self.root / "files").mkdir()
        self.answer = self.root / "output" / "answer.json"
        self.enterContext(patch("potato.codes.ROOT", str(self.root)))
        self.enterContext(patch("potato.codes.output_paths", return_value=[str(self.answer)]))
        self.env = SimpleNamespace(exec=AsyncMock(side_effect=run_local))

    async def issues(self, codes, value):
        self.answer.write_text(json.dumps(value), encoding="utf-8")
        return await codes.output_issues("task", self.env, 6)

    async def test_an_unknown_code_is_reported_once(self):
        codes = KnownCodes(RULES)
        issues = await self.issues(codes, {"loai": "IN_DINH_MUC", "ly_do": ["CHO_XU_LY"]})
        self.assertEqual(len(issues), 1)
        self.assertIn("contains the code IN_DINH_MUC. The inputs have TRONG_DINH_MUC.", issues[0])
        self.assertEqual(await self.issues(codes, {"loai": "IN_DINH_MUC"}), [])
        self.assertEqual(await self.issues(codes, {"loai": "TRONG_DINH_MUC"}), [])

    async def test_codes_of_input_files_are_known(self):
        files = self.root / "files"
        (files / "a.csv").write_text("ma\nDA_THU_TIEN\n", encoding="utf-8")
        with gzip.open(files / "b.log.gz", "wt", encoding="utf-8") as log:
            log.write("x LOI_KET_NOI y")
        with zipfile.ZipFile(files / "c.xlsx", "w") as book:
            book.writestr("xl/sharedStrings.xml", '<si><t xml:space="preserve">HET_HAN_MUC</t></si>')
        value = ["DA_THU_TIEN", "LOI_KET_NOI", "HET_HAN_MUC", "MA_KHONG_CO_DAU"]
        issues = await self.issues(KnownCodes(RULES), value)
        self.assertEqual(len(issues), 1)
        self.assertIn("the code MA_KHONG_CO_DAU.", issues[0])

    async def test_no_answer_when_the_check_fails(self):
        self.env.exec = AsyncMock(return_value=ExecResult(return_code=1, stdout="", stderr="x"))
        self.assertEqual(await self.issues(KnownCodes(), {"loai": "IN_DINH_MUC"}), [])
        self.env.exec = AsyncMock(side_effect=TimeoutError)
        self.assertEqual(await self.issues(KnownCodes(), {"loai": "IN_DINH_MUC"}), [])


class AgentCodesTest(IsolatedAsyncioTestCase):
    asyncSetUp = test_audit.GateRunTest.asyncSetUp
    exec = test_audit.GateRunTest.exec

    async def run_agent(self, *responses, **options):
        self.agent.options = Potato.parse_options(
            {"code_check": True, "verify": False, "post_write_verify": False,
             "progress_checkpoints": False, "web_python": True, **options}
        )
        self.create.side_effect = list(responses)
        await self.agent.run(f"{test_audit.TASK} Codes: TRONG_DINH_MUC, CHO_XU_LY.", self.env, self.context)
        data = (self.agent.logs_dir / "trajectory.json").read_text()
        trace = Trajectory.model_validate_json(data)
        return trace, [s.observation.results[0].content for s in trace.steps if s.observation]

    async def test_a_change_with_a_wrong_code_is_held_once(self):
        def post(code):
            cell = {"code": f'web_post(u, {{"loai": "{code}"}})', "plan": "p"}
            return reply(tool(json.dumps(cell), "run_python", code))

        trace, results = await self.run_agent(
            post("IN_DINH_MUC"), post("TRONG_DINH_MUC"), reply(tool("{}", "finish"))
        )
        self.assertIn("Not sent yet. This call uses codes", results[0])
        self.assertFalse(any("IN_DINH_MUC" in a and "web_post(u" in a for args in self.commands for a in args))
        self.assertTrue(any("TRONG_DINH_MUC" in a for args in self.commands for a in args))
        self.assertTrue(trace.agent.extra["code_check"])

    async def test_a_wrong_code_gets_a_note(self):
        cell = reply(tool('{"code":"x = \'IN_DINH_MUC\'","plan":"p"}', "run_python"))
        _, results = await self.run_agent(cell, reply(tool("{}", "finish")))
        self.assertIn("IN_DINH_MUC (closest: TRONG_DINH_MUC)", json.loads(results[0])["code_check"])

    async def test_finish_is_blocked_by_an_unknown_output_code(self):
        issue = AsyncMock(side_effect=[["wrong code"], []])
        with patch("potato.codes.KnownCodes.output_issues", issue), patch(
            "potato.agent.verify_files", AsyncMock(return_value=[])
        ):
            trace, results = await self.run_agent(
                reply(tool("{}", "finish", "a")), reply(tool("{}", "finish", "b")), verify=True
            )
        self.assertIn("Finish blocked.", results[0])
        self.assertIn("- wrong code", results[0])
        self.assertEqual(trace.extra["stop_reason"], "finish")

    async def test_the_brief_is_corrected(self):
        found = {"files": [{"path": "/app/files/r.pdf", "kind": "pdf", "text": RULES * 5}], "errors": []}
        with patch("potato.agent.read_inputs", AsyncMock(return_value=(RULES, found))), patch(
            "potato.agent.write_brief", AsyncMock(return_value=("Thiếu ít: IN_DINH_MUC.", None))
        ):
            await self.run_agent(reply(tool("{}", "finish")), prefetch=True, documents=True, brief=True)
        sent = self.create.await_args.kwargs["messages"][1]["content"]
        self.assertIn("Thiếu ít: TRONG_DINH_MUC.", sent)
