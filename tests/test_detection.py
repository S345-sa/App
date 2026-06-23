import io
import zipfile

from app import detection


def test_pdf_magic():
    d = detection.detect(b"%PDF-1.7\n...binary...", "mystery.bin")
    assert d.format_id == "pdf"
    assert d.confidence > 0.9


def test_html_by_content_overrides_txt_extension():
    d = detection.detect(b"<!DOCTYPE html><html><body><p>hi</p></body></html>", "note.txt")
    assert d.format_id == "html"


def test_json():
    d = detection.detect(b'{"a": 1, "b": [2, 3]}', "data.json")
    assert d.format_id == "json"


def test_markdown_by_extension():
    d = detection.detect(b"# Title\n\nSome text", "readme.md")
    assert d.format_id == "markdown"


def test_markdown_by_content_without_extension():
    d = detection.detect(b"# Heading\n\n- one\n- two\n", "noext")
    assert d.format_id == "markdown"


def test_plain_text_default():
    d = detection.detect(b"just some ordinary prose with no markup at all.", "x.txt")
    assert d.format_id == "text"


def test_csv():
    d = detection.detect(b"a,b,c\n1,2,3\n4,5,6\n", "table.csv")
    assert d.format_id == "csv"


def test_xml():
    d = detection.detect(b'<?xml version="1.0"?><root><item>x</item></root>', "f.xml")
    assert d.format_id == "xml"


def test_docx_container():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<xml/>")
        zf.writestr("word/document.xml", "<w:document/>")
    d = detection.detect(buf.getvalue(), "doc.docx")
    assert d.format_id == "docx"


def test_rtf_magic():
    d = detection.detect(rb"{\rtf1\ansi hello}", "f.rtf")
    assert d.format_id == "rtf"


def test_empty_file_uses_extension():
    d = detection.detect(b"", "thing.md")
    assert d.format_id == "markdown"
