import base64
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deidlib import media
from deidlib.documents import learn
from deidlib.guard import guard
from deidlib.store import Store


PNG = b"\x89PNG\r\n\x1a\n"
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def page(*lines, faces=()):
    """A 1000x1000 page; each line is (text, x, y), 10 pixels a character and 20 high."""
    words = []
    for i, (text, x, y) in enumerate(lines):
        at = 0
        for part in text.split(" "):
            words.append({"line": i, "start": at, "text": part, "box": [x + 10 * at, y, 10 * len(part), 20]})
            at += len(part) + 1
    return {"image": "page-1.png", "width": 1000, "height": 1000, "words": words, "faces": [list(f) for f in faces]}


class MediaCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name).resolve()
        self.store = Store(self.root)
        self.pages, self.calls, self.job = [], [], None
        patch = mock.patch("deidlib.media._helper", side_effect=self.helper)
        patch.start()
        self.addCleanup(patch.stop)
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("DEID_GUARD_IMAGES", None)

    def tearDown(self):
        self.store.close()
        self.dir.cleanup()

    def helper(self, command, path, *rest):
        self.calls.append(command)
        if command == "read":
            return {"pages": self.pages}
        self.job = json.loads(Path(path).read_text(encoding="utf-8"))
        for p in self.job["pages"]:
            Path(p["out"]).write_bytes(PNG + b"masked")
        return {"ok": True}

    def image(self, name="scan.png", data=PNG):
        p = self.root / name
        p.write_bytes(data)
        return p

    def masked_words(self):
        """The words whose centre a painted box covers."""
        out = []
        for p, painted in zip(self.pages, self.job["pages"]):
            for w in p["words"]:
                cx, cy = w["box"][0] + w["box"][2] / 2, w["box"][1] + w["box"][3] / 2
                if any(x <= cx <= x + bw and y <= cy <= y + bh for x, y, bw, bh in painted["boxes"]):
                    out.append(w["text"])
        return out

    def block(self, data=PNG, media_type="image/png"):
        return {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": base64.b64encode(data).decode()}}


class MaskFileTest(MediaCase):
    def test_only_the_words_with_personal_data_are_painted(self):
        self.pages = [page(("성명: 홍길동 연락처: 010-1234-5678", 10, 900), ("진단 고혈압", 10, 800))]
        out = guard(self.store, self.root, self.image())
        self.assertEqual(out, {"status": "media", "file": "scan.png", "read_path": str(self.root / ".deid/out/scan.png")})
        self.assertEqual(self.masked_words(), ["홍길동", "010-1234-5678"])
        self.assertEqual(self.store.lookup("홍길동"), "NAME_000001")

    def test_a_clean_image_is_read_as_it_is(self):
        self.pages = [page(("Build passed", 10, 900))]
        p = self.image()
        self.assertEqual(guard(self.store, self.root, p)["read_path"], str(p))
        self.assertEqual(self.calls, ["read"])

    def test_cells_under_and_beside_labels(self):
        self.pages = [page(("성명", 10, 900), ("진단", 200, 900), ("담당의", 400, 900),
                           ("차은우", 10, 850), ("정상", 200, 850), ("탁재훈", 400, 850),
                           ("환자번호", 10, 500), ("A1023", 200, 500), ("주소", 10, 400), ("역삼동 우리집 앞", 200, 400))]
        guard(self.store, self.root, self.image())
        self.assertEqual(self.masked_words(), ["차은우", "탁재훈", "A1023", "역삼동", "우리집", "앞"])

    def test_known_values_are_masked_without_a_label(self):
        learn(self.store, "f", "성명: 탁재훈")
        self.pages = [page(("탁재훈", 10, 900))]
        guard(self.store, self.root, self.image())
        self.assertEqual(self.masked_words(), ["탁재훈"])

    def test_a_name_with_a_cue_on_a_later_page_is_masked_on_the_first(self):
        self.pages = [page(("탁재훈", 10, 900)), page(("성명: 탁재훈", 10, 900))]
        guard(self.store, self.root, self.image("a.pdf", b"%PDF-1.4"))
        self.assertEqual(self.masked_words(), ["탁재훈", "탁재훈"])

    def test_a_pdf_is_always_read_through_its_redrawn_copy(self):
        self.pages = [page(("Build passed", 10, 900))]
        out = guard(self.store, self.root, self.image("a.pdf", b"%PDF-1.4"))
        self.assertEqual(out["read_path"], str(self.root / ".deid/out/a.pdf"))
        self.assertEqual(self.calls, ["read", "mask"])

    def test_a_format_that_can_hold_more_than_the_page_seen_is_redrawn(self):
        self.pages = [page(("Build passed", 10, 900))]
        for name, data, redrawn in (("a.gif", b"GIF89a", True), ("a.tiff", b"II*\0", True), ("a.webp", b"RIFF0000WEBP", True),
                                    ("a.png", PNG, False), ("a.jpg", b"\xff\xd8\xff\xe0", False)):
            with self.subTest(name):
                p = self.image(name, data)
                self.assertEqual(guard(self.store, self.root, p)["read_path"] != str(p), redrawn)

    def test_a_pdf_by_name_or_by_content_is_redrawn(self):
        self.pages = [page(("Build passed", 10, 900))]
        for name, data in (("scan.png", b"%PDF-1.4"), ("late.pdf", b" " * 2000 + b"%PDF-1.4")):
            with self.subTest(name):
                p = self.image(name, data)
                self.assertNotEqual(guard(self.store, self.root, p)["read_path"], str(p))

    def test_masks_that_change_during_a_check_make_it_stale(self):
        self.pages = [page(("탁재훈", 10, 900))]
        p, real = self.image(), Store.mark_clean

        def another_session(store, digest):
            learn(store, "f", "성명: 탁재훈")
            real(store, digest)

        with mock.patch.object(Store, "mark_clean", another_session):
            guard(self.store, self.root, p)
        self.assertFalse(media.check_block(self.store, self.root, self.block())["keep"])
        self.assertNotEqual(guard(self.store, self.root, p)["read_path"], str(p))

    def test_faces_are_painted_with_a_margin_inside_the_page(self):
        self.pages = [page(faces=[(0, 100, 100, 100)])]
        guard(self.store, self.root, self.image("a.jpg"))
        self.assertEqual(self.job["pages"][0]["boxes"], [[0, 75, 125, 150]])
        self.assertTrue(self.job["pages"][0]["out"].endswith("a.jpg.png"))

    def test_an_unchanged_image_is_checked_again_only_after_new_values_are_known(self):
        self.pages = [page(("탁재훈", 10, 900))]
        p = self.image()
        self.assertEqual(guard(self.store, self.root, p)["read_path"], str(p))
        guard(self.store, self.root, p)
        self.assertEqual(self.calls, ["read"])
        learn(self.store, "f", "성명: 탁재훈")
        self.assertNotEqual(guard(self.store, self.root, p)["read_path"], str(p))

    def test_an_allowed_word_is_not_painted(self):
        self.store.allow("홍길동", "#document")
        self.pages = [page(("성명: 홍길동", 10, 900))]
        p = self.image()
        self.assertEqual(guard(self.store, self.root, p)["read_path"], str(p))

    def test_no_rendered_page_is_left_behind(self):
        self.pages = [page(("성명: 홍길동", 10, 900))]
        guard(self.store, self.root, self.image())
        self.assertEqual([p.name for p in (self.root / ".deid/state").glob("media-*")], [])

    def test_the_user_can_choose_to_send_images_unchecked(self):
        os.environ["DEID_GUARD_IMAGES"] = "allow"
        p = self.image()
        self.assertEqual(guard(self.store, self.root, p)["read_path"], str(p))
        self.assertEqual(media.check_block(self.store, self.root, self.block()), {"keep": True})
        self.assertEqual(self.calls, [])


class CheckBlockTest(MediaCase):
    def copy(self, out):
        """The bytes of the copy a note names."""
        return (self.root / out["note"].split("Read ")[1].split(" for ")[0]).read_bytes()

    def check(self, block):
        return media.check_block(self.store, self.root, block)

    def test_a_block_with_personal_data_gives_way_to_a_note_naming_the_copy(self):
        self.pages = [page(("성명: 홍길동", 10, 900))]
        out = self.check(self.block())
        self.assertFalse(out["keep"])
        self.assertNotIn("홍길동", out["note"])
        self.assertIn("NAME_000001", out["note"])
        self.assertEqual(self.copy(out), PNG + b"masked")

    def test_a_masked_copy_passes_without_a_second_check(self):
        self.pages = [page(("성명: 홍길동", 10, 900))]
        copy = self.copy(self.check(self.block()))
        self.calls.clear()
        self.assertEqual(self.check(self.block(copy)), {"keep": True})
        self.assertEqual(self.calls, [])

    def test_a_clean_block_is_kept(self):
        self.pages = [page(("Build passed", 10, 900))]
        self.assertEqual(self.check(self.block()), {"keep": True})

    def test_a_check_goes_stale_when_new_values_are_known(self):
        self.pages = [page(("탁재훈", 10, 900))]
        self.assertTrue(self.check(self.block())["keep"])
        learn(self.store, "f", "성명: 탁재훈")
        self.assertFalse(self.check(self.block())["keep"])

    def test_a_clean_pdf_block_is_withheld_for_its_redrawn_copy(self):
        self.pages = [page(("Build passed", 10, 900))]
        out = self.check(self.block(b"%PDF-1.4", "application/pdf"))
        self.assertFalse(out["keep"])
        self.assertIn(".pdf for the copy", out["note"])
        self.assertTrue(self.check(self.block(self.copy(out), "application/pdf"))["keep"])

    def test_a_check_goes_stale_when_a_value_replaces_another(self):
        self.pages = [page(("탁재훈", 10, 900))]
        learn(self.store, "f", "성명: 홍길동")
        self.assertTrue(self.check(self.block())["keep"])
        self.store.forget_file("f")
        learn(self.store, "f", "성명: 탁재훈")
        self.assertFalse(self.check(self.block())["keep"])

    def test_what_cannot_be_checked_is_withheld(self):
        self.assertFalse(self.check({"type": "image", "source": {"type": "url", "url": "https://x"}})["keep"])
        self.assertFalse(self.check({"type": "image"})["keep"])
        self.assertFalse(self.check(self.block(media_type="image/unknown"))["keep"])
        with mock.patch("deidlib.media._helper", side_effect=media.MediaError("no local text recognition")):
            out = self.check(self.block())
        self.assertFalse(out["keep"])
        self.assertIn("no local text recognition", out["note"])

    def test_a_text_document_is_scrubbed(self):
        block = {"type": "document", "source": {"type": "text", "media_type": "text/plain", "data": "전화 010-1234-5678"}}
        self.assertEqual(self.check(block), {"keep": False, "note": "전화 PHONE_000001"})


class CommandTest(unittest.TestCase):
    def test_each_system_runs_its_own_helper(self):
        for system, name in (("darwin", "vision.js"), ("win32", "vision.ps1"), ("linux", "vision.py")):
            with self.subTest(system), mock.patch("sys.platform", system):
                self.assertEqual(Path(media._command()[-1]).name, name)

    def test_without_a_helper_the_error_names_the_way_out(self):
        with mock.patch("deidlib.media._command", return_value=["no-such-program"]), self.assertRaises(media.MediaError) as e:
            media._helper("read", "x")
        self.assertIn("DEID_GUARD_IMAGES=allow", str(e.exception))


def _recognition_works():
    """Skip where the helper's programs are not installed, but never in the CI jobs that install them."""
    if os.environ.get("DEID_GUARD_REQUIRE_OCR"):
        return True
    with tempfile.TemporaryDirectory() as d:
        try:
            media._helper("read", str(FIXTURES / "clean.png"), d)
        except media.MediaError:
            return False
    return True


@unittest.skipUnless(_recognition_works(), "needs this system's text recognition")
class RealRecognitionTest(unittest.TestCase):
    """The system's own helper on drawn files; the same on every system."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.root = Path(self.dir.name).resolve()
        self.store = Store(self.root)
        self.addCleanup(self.store.close)

    def words(self, path):
        work = Path(tempfile.mkdtemp(dir=str(self.root)))
        return [w for p in media._helper("read", str(path), str(work))["pages"] for w in p["words"]]

    def masked(self, name):
        source = self.root / name
        source.write_bytes((FIXTURES / name).read_bytes())
        return source, Path(guard(self.store, self.root, source)["read_path"])

    def test_a_form_is_masked_as_an_image_and_as_a_pdf(self):
        for name in ("form.png", "form.pdf"):
            with self.subTest(name):
                source, out = self.masked(name)
                seen = self.words(source)
                self.assertNotEqual(out, source, seen)
                text = " ".join(w["text"] for w in self.words(out))
                for secret in ("길동", "1234", "5678"):
                    self.assertNotIn(secret, text)
                self.assertIn("Phone", text, seen)
        self.assertIn("1024", text)  # the second page of the PDF

    def test_a_clean_image_is_read_as_it_is(self):
        source, out = self.masked("clean.png")
        self.assertEqual(out, source)

    def test_an_empty_page_is_not_an_error_where_recognition_works(self):
        self.assertEqual(self.words(FIXTURES / "blank.png"), [])


@unittest.skipUnless(sys.platform == "darwin", "changes the macOS helper")
class SelfCheckTest(unittest.TestCase):
    def test_recognition_that_reads_nothing_is_an_error_not_a_clean_page(self):
        with tempfile.TemporaryDirectory() as d:
            source = (media.NATIVE / "vision.js").read_text(encoding="utf-8")
            self.assertEqual(source.count("const lines = text.results"), 1)
            broken = Path(d) / "vision.js"
            broken.write_text(source.replace("const lines = text.results", "const lines = $.NSArray.array"), encoding="utf-8")
            with mock.patch("deidlib.media._command", return_value=["osascript", "-l", "JavaScript", str(broken)]), \
                    self.assertRaises(media.MediaError) as e:
                media._helper("read", str(FIXTURES / "blank.png"), d)
            self.assertIn("does not work", str(e.exception))


if __name__ == "__main__":
    unittest.main()
