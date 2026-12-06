"""Convert decompiled CHM HTML to UTF-8 before publishing the online docs."""

import re
import sys
from pathlib import Path

CHARSET_RE = re.compile(
    r'(<meta\b[^>]*?\bcharset\s*=\s*)("[^"]*"|\'[^\']*\'|[^\s"\'>]+)',
    re.IGNORECASE,
)
HEAD_RE = re.compile(r"<head\b[^>]*>", re.IGNORECASE)
HTML_RE = re.compile(r"<html\b[^>]*>", re.IGNORECASE)


def decode_html(data):
    """Decode HTML emitted by AutoDuck/CHM while accepting existing UTF-8."""
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return data.decode("cp1252")
        except UnicodeDecodeError:
            return data.decode("latin-1")


def prepare_html(data):
    """Return UTF-8 HTML with a charset declaration and unchanged newlines."""
    text = decode_html(data)
    if CHARSET_RE.search(text):
        text = CHARSET_RE.sub(r"\1utf-8", text, count=1)
    else:
        newline = "\r\n" if "\r\n" in text else "\n"
        meta = '<meta charset="utf-8">'
        if HEAD_RE.search(text):
            text = HEAD_RE.sub(
                lambda match: match.group(0) + newline + meta, text, count=1
            )
        elif HTML_RE.search(text):
            text = HTML_RE.sub(
                lambda match: match.group(0) + newline + "<head>" + meta + "</head>",
                text,
                count=1,
            )
        else:
            text = meta + newline + text
    return text.encode("utf-8")


def prepare_directory(root):
    count = 0
    for path in root.rglob("*"):
        if path.is_file() and path.suffix.lower() in {".html", ".htm"}:
            path.write_bytes(prepare_html(path.read_bytes()))
            count += 1
    return count


def main(argv):
    if len(argv) != 2:
        raise SystemExit(f"Usage: {argv[0]} SITE_DIR")
    root = Path(argv[1])
    if not root.is_dir():
        raise SystemExit(f"Not a directory: {root}")
    count = prepare_directory(root)
    print(f"Prepared {count} HTML files for UTF-8 web hosting")


if __name__ == "__main__":
    main(sys.argv)
