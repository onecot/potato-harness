"""Kinds of input files that the public tasks do not have. Container steps run locally."""

import gzip
import io
import json
import sqlite3
import struct
import tarfile
import unittest
import zipfile
from email.message import EmailMessage
from pathlib import Path

import cv2
import numpy as np
from potato.pictures import MAX_IMAGE_BYTES, MAX_SIDE, decoded, sendable
from test_documents import PNG, Base, docx, labels_of
from test_prefetch import MAIN, workbook
from test_tools import executable


def picture(kind: str, wide: int = 60, high: int = 40, shade: int = 200, **options) -> bytes:
    pixels = np.full((high, wide, 3), shade, np.uint8)
    pixels[:, : wide // 2] = 20  # The left half is dark.
    return cv2.imencode(f".{kind}", pixels)[1].tobytes()


class PictureTest(unittest.TestCase):
    def test_usual_pictures_are_not_changed(self):
        for data in (picture("png"), picture("jpg"), PNG):
            self.assertIs(sendable(data), data)

    def test_other_kinds_become_jpeg(self):
        broken_end = picture("jpg") + b"trailing data of a phone"
        for data in (picture("webp"), picture("bmp"), picture("tiff"), broken_end):
            sent = sendable(data)
            self.assertTrue(sent.startswith(b"\xff\xd8\xff") and sent.endswith(b"\xff\xd9"))
            self.assertEqual(decoded(sent).shape, (40, 60, 3))
        for data in (b"", b"BM-01: a form", b"\x89PNG\r\n\x1a\n", b"text"):
            self.assertIsNone(sendable(data))

    def test_too_many_pixels_or_bytes_are_reduced(self):
        sent = decoded(sendable(picture("png", 2 * MAX_SIDE, 600)))
        self.assertEqual(sent.shape[:2], (300, MAX_SIDE))
        noise = np.random.default_rng(1).integers(0, 255, (1300, 1300, 3), np.uint8)
        large = cv2.imencode(".png", noise)[1].tobytes()
        self.assertGreater(len(large), MAX_IMAGE_BYTES)
        self.assertLess(len(sendable(large)), MAX_IMAGE_BYTES)

    def test_a_photo_is_turned_as_its_exif_data_says(self):
        photo = picture("jpg")
        tiff = b"MM\0*" + struct.pack(">IHHHIHHI", 8, 1, 0x0112, 3, 1, 6, 0, 0)
        exif = b"Exif\0\0" + tiff
        photo = photo[:2] + b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif + photo[2:]
        sent = decoded(sendable(photo))
        self.assertEqual(sent.shape[:2], (60, 40))
        self.assertLess(sent[5].mean(), 60)  # Turned clockwise: the left half is on top.
        self.assertGreater(sent[-5].mean(), 180)

    def test_what_is_transparent_becomes_white(self):
        layers = np.zeros((40, 60, 4), np.uint8)
        layers[10:20, :, 3] = 255  # A black line, the rest is transparent black.
        sent = decoded(sendable(cv2.imencode(".png", layers)[1].tobytes()))
        self.assertGreater(sent[30].mean(), 250)
        self.assertLess(sent[15].mean(), 10)


class FileKindsTest(Base):
    async def text(self, path) -> tuple[dict, str]:
        result = await self.read([str(path)])
        self.assertEqual(result["errors"], [])
        return result["files"][0], self.full(result)[str(path)]

    async def test_word_marks_comments_notes_and_text_boxes(self):
        names = (
            'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
            'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
        )
        box = "<w:txbxContent><w:p><w:r><w:t>Khung</w:t></w:r></w:p></w:txbxContent>"
        struck = "<w:rPr><w:strike/></w:rPr>"
        body = (
            "<w:p><w:r><w:t>Giá </w:t></w:r><w:del><w:r><w:delText>10%</w:delText></w:r></w:del>"
            "<w:ins><w:r><w:t>12%</w:t></w:r></w:ins><w:r><w:commentReference w:id='0'/></w:r></w:p>"
            f"<w:p><w:r>{struck}<w:t>Dòng </w:t></w:r><w:r>{struck}<w:t>hủy</w:t></w:r>"
            "<w:r><w:rPr><w:strike w:val='0'/></w:rPr><w:t> còn</w:t></w:r>"
            "<w:r><w:footnoteReference w:id='2'/></w:r></w:p>"
            "<w:p><w:r><w:sym w:font='Wingdings' w:char='F0FE'/><w:t> Đồng ý</w:t></w:r></w:p>"
            f"<w:p><w:r><mc:AlternateContent><mc:Choice>{box}</mc:Choice><mc:Fallback>{box}</mc:Fallback>"
            "</mc:AlternateContent></w:r></w:p>"
        )
        path = self.files / "a.docx"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("word/document.xml", f"<w:document {names}><w:body>{body}</w:body></w:document>")
            z.writestr("word/comments.xml", f"<w:comments {names}><w:comment w:id='0' w:author='Lan'>"
                       "<w:p><w:r><w:annotationRef/></w:r><w:r><w:t>Xem lại</w:t></w:r></w:p></w:comment></w:comments>")
            z.writestr("word/footnotes.xml", f"<w:footnotes {names}><w:footnote w:id='-1'><w:p/></w:footnote>"
                       "<w:footnote w:id='2'><w:p><w:r><w:t>Theo phụ lục</w:t></w:r></w:p></w:footnote></w:footnotes>")
        item, text = await self.text(path)
        self.assertEqual(text.split("\n"), [
            "Giá [deleted: 10%][inserted: 12%][comment: Lan: Xem lại]",
            "[struck: Dòng hủy] còn[footnote: Theo phụ lục]", "[tick] Đồng ý", " Khung",
        ])
        self.assertIn("not accepted yet", item["note"])
        docx(self.files / "plain.docx")
        self.assertNotIn("note", (await self.text(self.files / "plain.docx"))[0])

    async def test_workbook_comments_hidden_and_struck_cells(self):
        def row(number, value, style=0, extra=""):
            return f'<row r="{number}"{extra}><c r="A{number}" s="{style}"><v>{value}</v></c></row>'

        rows = row(1, 10) + row(2, 20, 1) + row(3, 30, 0, ' hidden="1"') + row(4, 40, 0, ' hidden="1"') + row(6, 60, 2)
        styles = (
            "<fonts><font/><font><strike/></font><font><strike val='0'/></font></fonts>"
            '<cellXfs><xf numFmtId="0" fontId="0"/><xf numFmtId="0" fontId="1"/><xf numFmtId="0" fontId="2"/></cellXfs>'
        )
        path = self.files / "a.xlsx"
        workbook(path, [("S", "visible", rows, '<cols><col min="3" max="3" hidden="1"/><col min="5" max="16384" hidden="1"/></cols>')],
                 styles=styles)
        with zipfile.ZipFile(path, "a") as z:
            z.writestr("xl/worksheets/_rels/sheet1.xml.rels", "<Relationships><Relationship Id='c' Type='http://x/comments' "
                       "Target='/xl/comments/comment1.xml'/><Relationship Id='d' Type='http://x/drawing' Target='../d.xml'/></Relationships>")
            z.writestr("xl/comments/comment1.xml", f"<comments {MAIN}><commentList><comment ref='A2' authorId='0'>"
                       "<text><r><t>Đã </t></r><r><t>hủy\nđơn</t></r></text></comment></commentList></comments>")
        _, text = await self.text(path)
        self.assertEqual(text.split("\n")[1:], [
            "hidden rows: 3-4", "hidden columns: C, E-CV", "1: A=10", "2: A=[struck: 20]", "3: A=30", "4: A=40",
            "6: A=60", "comment on A2: Đã hủy\\nđơn",
        ])

    async def test_mail_is_decoded_and_its_attachments_are_read(self):
        inner = EmailMessage()
        inner["Subject"], inner["From"] = "Thư cũ", "cu@a.vn"
        inner.set_content("<style>p {}</style><table><tr><th>Mã</th><th>Số</th></tr><tr><td>A1</td><td>5&nbsp;kg</td></tr></table>",
                          subtype="html")
        mail = EmailMessage()
        mail["From"], mail["To"], mail["Subject"] = "Lan <lan@a.vn>", "kho@a.vn", "Đơn hàng tháng 5"
        mail.set_content("Nhờ anh xử lý đơn kèm theo.\n" * 9, cte="base64")
        mail.add_attachment("mã,1\n".encode(), maintype="text", subtype="csv", filename="đơn.csv")
        mail.add_attachment(inner)
        path = self.write("thu.eml", mail.as_bytes())
        result = await self.read([path])
        self.assertEqual([item["kind"] for item in result["files"]], ["mail", "text", "mail"])
        text, table, old = (item["text"] for item in result["files"])
        self.assertTrue(text.startswith("From: Lan <lan@a.vn>\nTo: kho@a.vn\nSubject: Đơn hàng tháng 5\n\nNhờ anh"))
        self.assertIn(f"[attachment đơn.csv, saved as {result['files'][1]['path']}]", text)
        self.assertEqual(table, "mã,1\n")
        self.assertTrue(old.endswith("Subject: Thư cũ\n\nMã | Số\nA1 | 5\xa0kg"))
        self.assertEqual((await self.text(self.write("x.eml", b"no mail")))[0]["kind"], "text")

    async def test_small_archives_are_unpacked_and_read(self):
        path = self.files / "a.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("ho so/a.txt", "Một")
            z.writestr("../../b.txt", "Hai")
            z.writestr("ho so/.hidden", "no")
        result = await self.read([str(path)])
        self.assertEqual([item["text"] for item in result["files"]], ["ho so/a.txt (5 B)\n../../b.txt (3 B)", "Một", "Hai"])
        inside = Path(result["result_path"]).parent / "inside-1"
        self.assertEqual([item["path"] for item in result["files"][1:]], [f"{inside}/ho so/a.txt", f"{inside}/b.txt"])
        self.assertIn(str(inside), result["files"][0]["note"])
        with zipfile.ZipFile(path, "w") as z:
            for n in range(120):
                z.writestr(f"{n}.txt", "x")
        result = await self.read([str(path)])
        self.assertEqual(result["count"], 1)
        self.assertIn("... 120 files in total", result["files"][0]["text"])
        self.assertIn("open them with Python's zipfile", result["files"][0]["note"])

    async def test_tar_archives_show_their_files(self):
        def packed(name: str) -> str:
            path = self.files / name
            with tarfile.open(path, "w:gz") as archive:
                for n in range(2):
                    info = tarfile.TarInfo(f"so/{n}.txt")
                    info.size = 5
                    archive.addfile(info, io.BytesIO(b"row %d" % n))
            return str(path)

        result = await self.read([packed("a.tar.gz")])
        self.assertEqual([item["text"] for item in result["files"]], ["so/0.txt (5 B)\nso/1.txt (5 B)", "row 0", "row 1"])
        self.assertIn("read below, from a copy", result["files"][0]["note"])
        result = await self.read([packed(f"{n}.tgz") for n in range(4)])  # Such as a set of backups.
        self.assertEqual([item["text"] for item in result["files"]], ["so/0.txt (5 B)\nso/1.txt (5 B)"] * 4)
        self.assertIn("open them with Python's tarfile", result["files"][0]["note"])
        whole = (self.files / "a.tar.gz").read_bytes()
        for data in (whole[: len(whole) // 2], whole[:40] + b"\0" * 9 + whole[49:], b"no archive"):
            item = (await self.read([self.write("broken.tar.gz", data)]))["files"][0]
            self.assertIn("The archive is damaged", item["note"])

    async def test_compressed_files_are_read_as_text(self):
        lines = "\n".join(f"dòng {n * n}" for n in range(3000))
        item, text = await self.text(self.write("app.log.gz", gzip.compress(lines.encode())))
        self.assertEqual((item["kind"], text), ("text", lines))
        self.assertIn("gzip.open", item["note"])
        item, text = await self.text(self.write("cut.log.gz", gzip.compress(lines.encode())[:-500]))
        self.assertTrue(len(text) > 1000 and lines.startswith(text.rstrip("\ufffd")))
        self.assertIn("damaged behind this text", item["note"])

    async def test_database_and_slides_show_their_content(self):
        path = self.files / "kho hàng?.db"
        base = sqlite3.connect(path)
        base.execute("create table hang (ma text,\n so int)")
        base.executemany("insert into hang values (?, ?)", [(f"H{n}", n) for n in range(9)])
        base.commit()
        base.close()
        item, text = await self.text(path)
        self.assertIn("create table hang (ma text, so int) -- 9 rows, for example:\n  ('H0', 0)".lower(), text.lower())
        self.assertNotIn("H3", text)
        self.assertIn("sqlite3", item["note"])
        slides = self.files / "a.pptx"
        with zipfile.ZipFile(slides, "w") as z:
            for n in (10, 2):
                z.writestr(f"ppt/slides/slide{n}.xml", '<s xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                           f"<a:p><a:r><a:t>Trang </a:t></a:r><a:r><a:t>số {n}</a:t></a:r></a:p><a:p/></s>")
        self.assertEqual((await self.text(slides))[1], "--- page 1 ---\nTrang số 2\n--- page 2 ---\nTrang số 10")

    async def test_texts_in_older_encodings(self):
        item, text = await self.text(self.write("a.csv", b"Ma\xde,\xd0i\xea\xf2n l\xfd\xf2c\n"))
        self.assertEqual(text, "Mã,Điện lực\n")
        self.assertIn("encoding='cp1258'", item["note"])
        item, text = await self.text(self.write("b.txt", "Điện lực".encode("utf-16")))
        self.assertEqual(text, "Điện lực")
        self.assertIn("encoding='utf-16'", item["note"])
        item, text = await self.text(self.write("c.log", "Điện lực miền Nam \n".encode() * 3 + b"\xff\n"))
        self.assertTrue(text.startswith("Điện lực miền Nam"))
        self.assertIn("errors='replace'", item["note"])
        self.assertNotIn("note", (await self.text(self.write("d.txt", "\ufeffĐiện".encode())))[0])
        result = await self.read([self.write("e.bin", b"\x01\x00\xff"), self.write("f.db", b"SQLite format 3\x00")])
        self.assertTrue(all("run_python" in item["note"] for item in result["files"]))


class MixedPdfTest(Base):
    def setUp(self):
        super().setUp()
        tools = self.root / "bin"
        executable(tools, "pdftotext", "import pathlib, sys\npathlib.Path(sys.argv[-1]).write_text("
                   "'x' * 900 + '\\f' + 'Trang 2' + '\\f' + 'y' * 900 + '\\f' + 'z' * 900 + '\\f')\n")
        executable(tools, "pdfinfo", "print('Pages: 4\\nPage size:      595.276 x 841.89 pts (A4)')\n")
        row = "{:4} {:5} {:<7} {:5} {:5}  rgb     3   8  jpeg   no   {} {:5} {:5} 24.2K 3.4%"
        listed = [
            "page   num  type   width height color comp bpc  enc interp  object ID x-ppi y-ppi size ratio", "-" * 90,
            row.format(1, 0, "image", 60, 60, "    7  0", 72, 72),  # A small logo.
            row.format(1, 1, "image", 300, 200, "    8  0", 150, 150),  # A stamp beside much text.
            row.format(2, 2, "image", 300, 200, "[inline]  ", 150, 150),  # A stamp and hardly any text.
            row.format(3, 3, "smask", 1240, 1754, "    9  0", 150, 150),
            row.format(4, 4, "image", 1240, 1754, "   10  0", 150, 150),  # A scan with a text layer.
        ]
        executable(tools, "pdfimages", f"print({chr(10).join(listed)!r})\n")
        executable(tools, "pdftoppm", "import pathlib, sys\nn = int(sys.argv[2])\nassert sys.argv[1:5] == ['-f', str(n), '-l', str(n)]\n"
                   "pathlib.Path('%s-%d.jpg' % (sys.argv[-1], n)).write_bytes(b'\\xff\\xd8\\xff\\xd9')\n")

    async def test_pages_that_are_pictures_are_read_too(self):
        path = self.write("a.pdf", b"%PDF")
        result = await self.read([path])
        self.assertEqual(labels_of(self.create.await_args.kwargs), ["file 1 page 2", "file 1 page 4"])
        item = result["files"][0]
        self.assertEqual((item["kind"], item["pages"]), ("pdf", 4))
        self.assertIn("Page 1 also has a picture", item["note"])
        self.assertEqual(self.full(result)[path], "\n".join([
            "--- page 1 ---", "x" * 900,
            "--- page 2 ---", "Trang 2", "[the picture of this page shows]", "text of file 1 page 2",
            "--- page 3 ---", "y" * 900,
            "--- page 4 ---", "z" * 900, "[the picture of this page shows]", "text of file 1 page 4",
        ]))
        self.assertEqual(result["errors"], [])
        self.assertNotIn("base64", json.dumps(result))
