import tempfile
import unittest
from pathlib import Path

from prepare_web_docs import prepare_directory, prepare_html


class PrepareWebDocsTest(unittest.TestCase):
    def test_converts_cp1252_and_adds_charset_to_existing_head(self):
        source = (
            b"<HTML>\r\n<HEAD>\r\n<TITLE>Gui</TITLE>\r\n</HEAD>\r\n"
            b"<body>\xe7</body>"
        )

        result = prepare_html(source).decode("utf-8")

        self.assertEqual(result.count('<meta charset="utf-8">'), 1)
        self.assertIn("\r\n", result)
        self.assertIn("ç", result)

    def test_adds_head_when_document_has_no_head(self):
        result = prepare_html(b"<HTML><BODY>content</BODY></HTML>").decode("utf-8")

        self.assertTrue(
            result.startswith('<HTML>\n<head><meta charset="utf-8"></head>')
        )

    def test_updates_existing_content_type_charset(self):
        source = (
            b'<html><head><meta http-equiv="Content-Type" '
            b'content="text/html; charset=windows-1252"></head></html>'
        )

        result = prepare_html(source).decode("utf-8")

        self.assertIn('content="text/html; charset=utf-8"', result)
        self.assertNotIn("windows-1252", result)

    def test_prepare_directory_recursively_handles_html_and_htm(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "doc").mkdir()
            (root / "index.html").write_bytes(b"<html><head></head></html>")
            (root / "doc" / "old.htm").write_bytes(b"<html><body>\x85</body></html>")
            (root / "ignore.txt").write_bytes(b"\x85")

            count = prepare_directory(root)

            self.assertEqual(count, 2)
            self.assertIn(
                'charset="utf-8"',
                (root / "index.html").read_text(encoding="utf-8"),
            )
            self.assertIn("…", (root / "doc" / "old.htm").read_text(encoding="utf-8"))
            self.assertEqual((root / "ignore.txt").read_bytes(), b"\x85")


if __name__ == "__main__":
    unittest.main()
