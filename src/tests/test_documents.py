import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from deidlib import cli
from deidlib.apply import load_state
from deidlib.documents import DOCUMENT_KEY, docx_text, learn
from deidlib.guard import guard
from deidlib.media import Masked
from deidlib.scrub import scrub
from deidlib.store import Store

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def para(*runs):
    return "<w:p>" + "".join(f"<w:r><w:t>{r}</w:t></w:r>" for r in runs) + "</w:p>"


def write_docx(path, body, **parts):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f"<w:document {W}><w:body>{body}</w:body></w:document>")
        for name, xml in parts.items():
            z.writestr(f"word/{name}.xml", f"<w:hdr {W}>{xml}</w:hdr>")
    return path


class DocumentTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name).resolve()
        self.store = Store(self.root)

    def tearDown(self):
        self.store.close()
        self.dir.cleanup()

    def write(self, name, text):
        p = self.root / name
        p.write_text(text, encoding="utf-8")
        return p

    def test_a_text_file_is_read_itself_and_its_findings_are_masked_everywhere(self):
        p = self.write("note.txt", "환자 정시우는 퇴원했다. 주소: 경기도 성남시 분당구 판교역로 235\n생년월일: 1985년 3월 12일, 환자번호: P-1002")
        self.assertEqual(guard(self.store, self.root, p), {"status": "document", "file": "note.txt", "read_path": str(p)})
        out, _ = scrub(self.store, "정시우의 집은 경기도 성남시 분당구 판교역로 235, 1985년 3월 12일생, P-1002")
        self.assertEqual(out, "NAME_000001의 집은 경기도 성남시 분당구, 1985생, ID_000001")

    def test_a_docx_is_read_through_its_masked_text(self):
        table = f"<w:tbl><w:tr><w:tc>{para('담당자')}</w:tc><w:tc>{para('박지훈')}</w:tc></w:tr></w:tbl>"
        p = write_docx(self.root / "memo.docx", para("성명: 홍", "길동") + table, header1=para("작성자: 한수아"))
        out = Path(guard(self.store, self.root, p)["read_path"])
        self.assertEqual(out, self.root / ".deid" / "out" / "memo.docx.md")
        text = out.read_text(encoding="utf-8")
        for raw in ("홍길동", "박지훈", "한수아"):
            self.assertNotIn(raw, text)
        self.assertEqual(text.count("NAME_"), 3)

    def test_a_docx_copy_masks_values_learned_later(self):
        p = write_docx(self.root / "memo.docx", para("탁재훈, 확인 요망"))
        self.assertIn("탁재훈", Path(guard(self.store, self.root, p)["read_path"]).read_text(encoding="utf-8"))
        learn(self.store, "other", "성명: 탁재훈")
        self.assertNotIn("탁재훈", Path(guard(self.store, self.root, p)["read_path"]).read_text(encoding="utf-8"))

    def test_a_zip_that_is_not_word_is_an_error(self):
        with zipfile.ZipFile(self.root / "x.docx", "w") as z:
            z.writestr("a.txt", "x")
        with self.assertRaises(ValueError):
            docx_text(self.root / "x.docx")

    def test_an_edited_document_is_learned_again_and_old_values_stay_masked(self):
        p = self.write("note.md", "성명: 홍길동")
        guard(self.store, self.root, p)
        self.write("note.md", "성명: 김서연 (정정)")
        guard(self.store, self.root, p)
        self.assertEqual(scrub(self.store, "홍길동 김서연")[0], "NAME_000001 NAME_000002")

    def test_a_document_reuses_the_token_a_table_gave_the_value(self):
        self.store.add_lookups("t", '["t", "성명"]', [("홍길동", "PATIENT_000007")])
        learn(self.store, "d", "성명: 홍길동")
        self.assertEqual(scrub(self.store, "홍길동")[0], "PATIENT_000007")

    def test_allow_unmasks_a_document_word_for_good(self):
        p = self.write("note.md", "작성자: 하모니")
        guard(self.store, self.root, p)
        token = self.store.lookup("하모니")
        self.assertEqual(self.store.allow(self.store.reveal(token), DOCUMENT_KEY), 1)
        learn(self.store, "again", "작성자: 하모니")
        self.assertEqual(scrub(self.store, "하모니"), ("하모니", 0))

    def test_allow_does_not_unmask_a_table_column(self):
        self.store.add_lookups("t", '["t", "성명"]', [("홍길동", "NAME_000009")])
        self.assertEqual(self.store.allow("홍길동", DOCUMENT_KEY), 0)
        self.assertEqual(scrub(self.store, "홍길동")[0], "NAME_000009")

    def test_scan_learns_documents_and_the_text_of_pdfs(self):
        self.write("a.txt", "성명: 홍길동")
        (self.root / "b.pdf").write_bytes(b"%PDF")
        with mock.patch("deidlib.cli.available", return_value=True), \
                mock.patch("deidlib.guard.pdf_text", return_value="성명: 김서연") as text:
            out = cli.scan(self.store, self.root)
            cli.scan(self.store, self.root)
        self.assertEqual((out["documents"], out["files"], out["errors"]), (2, [], []))
        self.assertEqual(text.call_count, 1)
        self.assertEqual(scrub(self.store, "홍길동 김서연")[0], "NAME_000001 NAME_000002")

    def test_learn_reads_a_pdf_a_command_names(self):
        pdf = self.root / "b.pdf"
        pdf.write_bytes(b"%PDF")
        self.store.commit()
        with mock.patch("deidlib.guard.pdf_text", return_value="성명: 김서연"), \
                mock.patch("deidlib.guard.mask_file", return_value=Masked(False, [], 1)) as mask:
            self.assertEqual(cli.run(["learn", str(pdf), "--root", str(self.root)]), {"ok": True})
        self.assertEqual(mask.call_count, 1)
        self.assertEqual(scrub(self.store, "김서연")[0], "NAME_000001")

    def test_status_of_a_document(self):
        p = self.write("a.txt", "x")
        guard(self.store, self.root, p)
        self.store.commit()
        self.assertEqual(cli.run(["status", "--root", str(self.root)]),
                         {"files": [{"file": "a.txt", "status": "document", "outputs": []}]})


if __name__ == "__main__":
    unittest.main()
