import pytest

from app import conversion


def test_html_to_markdown():
    r = conversion.convert(b"<h1>Title</h1><p>Hello <b>world</b></p>", "html", "markdown")
    text = r.data.decode("utf-8")
    assert "Title" in text
    assert "#" in text  # heading became markdown
    assert r.target_format == "markdown"


def test_markdown_to_html():
    r = conversion.convert(b"# Title\n\nHello **world**", "markdown", "html")
    html = r.data.decode("utf-8")
    assert "<h1" in html.lower()
    assert "<strong>world</strong>" in html or "<b>world</b>" in html


def test_markdown_to_text_strips_markup():
    r = conversion.convert(b"# Title\n\nHello **world**", "markdown", "text")
    text = r.data.decode("utf-8")
    assert "Title" in text
    assert "**" not in text
    assert "#" not in text


def test_html_to_text():
    r = conversion.convert(b"<h1>Big</h1><p>small</p>", "html", "text")
    text = r.data.decode("utf-8")
    assert "Big" in text and "small" in text
    assert "<" not in text


def test_csv_to_markdown_table():
    r = conversion.convert(b"name,age\nAlice,30\nBob,25\n", "csv", "markdown")
    md = r.data.decode("utf-8")
    assert "| name | age |" in md
    assert "---" in md
    assert "Alice" in md


def test_same_format_passthrough():
    raw = b"# Untouched"
    r = conversion.convert(raw, "markdown", "markdown")
    assert r.data == raw


def test_pdf_extraction_to_markdown():
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Hello PDF World")
    data = doc.tobytes()
    doc.close()

    r = conversion.convert(data, "pdf", "markdown")
    assert "Hello PDF World" in r.data.decode("utf-8")
    assert r.pages == 1


def test_unsupported_target_raises():
    with pytest.raises(conversion.ConversionError):
        conversion.convert(b"x", "markdown", "docx")  # docx is source-only
