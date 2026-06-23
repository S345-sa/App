"""Conversion engine.

Two-stage pipeline:

    source bytes  --extract-->  Markdown (canonical intermediate)  --render-->  target

Markdown is the hub because it preserves structure (headings, lists, tables,
code) while staying the format most language models read most reliably. Optional
third-party extractors are imported lazily so the app keeps working — degrading
to plain-text extraction — when a given library isn't installed.
"""

from __future__ import annotations

import html as _htmlmod
import io
import re
from dataclasses import dataclass

from . import formats


class ConversionError(Exception):
    pass


@dataclass
class ConversionResult:
    data: bytes
    target_format: str
    media_type: str
    suggested_extension: str
    pages: int | None = None
    notes: list[str] | None = None


_MEDIA_TYPES = {
    "markdown": "text/markdown; charset=utf-8",
    "html": "text/html; charset=utf-8",
    "text": "text/plain; charset=utf-8",
    "pdf": "application/pdf",
}
_PRIMARY_EXT = {
    "markdown": ".md",
    "html": ".html",
    "text": ".txt",
    "pdf": ".pdf",
}


# --------------------------------------------------------------------------- #
# Stage 1: extract any supported source into Markdown
# --------------------------------------------------------------------------- #

def _decode(data: bytes) -> str:
    for enc in ("utf-8", "utf-16", "latin-1"):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", "replace")


def _extract_pdf(data: bytes, notes: list[str]) -> tuple[str, int | None]:
    try:
        import pymupdf  # type: ignore
    except Exception:
        try:
            import fitz as pymupdf  # type: ignore
        except Exception as exc:  # pragma: no cover - depends on env
            raise ConversionError(
                "Reading PDF requires the 'pymupdf' package."
            ) from exc

    # Best structure: pymupdf4llm produces real Markdown if available.
    try:
        import pymupdf4llm  # type: ignore

        doc = pymupdf.open(stream=data, filetype="pdf")
        pages = doc.page_count
        md = pymupdf4llm.to_markdown(doc)
        doc.close()
        notes.append("PDF extracted with pymupdf4llm (structured Markdown).")
        return md, pages
    except Exception:
        pass

    doc = pymupdf.open(stream=data, filetype="pdf")
    pages = doc.page_count
    chunks: list[str] = []
    for i, page in enumerate(doc):
        text = page.get_text("text").strip()
        if text:
            chunks.append(text)
    doc.close()
    notes.append("PDF extracted as plain text (install 'pymupdf4llm' for richer Markdown).")
    return "\n\n".join(chunks), pages


def _extract_docx(data: bytes, notes: list[str]) -> str:
    try:
        import mammoth  # type: ignore
    except Exception as exc:  # pragma: no cover
        raise ConversionError("Reading DOCX requires the 'mammoth' package.") from exc
    result = mammoth.convert_to_markdown(io.BytesIO(data))
    if getattr(result, "messages", None):
        notes.append(f"DOCX: {len(result.messages)} conversion notice(s) from mammoth.")
    return result.value


def _extract_html(data: bytes, notes: list[str]) -> str:
    text = _decode(data)
    try:
        from markdownify import markdownify as md  # type: ignore

        return md(text, heading_style="ATX")
    except Exception:
        notes.append("HTML converted with a basic tag stripper ('markdownify' not available).")
        return _html_to_text_basic(text)


def _extract_epub(data: bytes, notes: list[str]) -> str:
    chapters: list[str] = []
    try:
        from ebooklib import epub, ITEM_DOCUMENT  # type: ignore

        book = epub.read_epub(io.BytesIO(data))
        for item in book.get_items_of_type(ITEM_DOCUMENT):
            chapters.append(item.get_content().decode("utf-8", "replace"))
    except Exception:
        # Manual fallback: pull xhtml entries straight from the zip.
        import zipfile

        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for name in zf.namelist():
                if name.lower().endswith((".xhtml", ".html", ".htm")):
                    chapters.append(zf.read(name).decode("utf-8", "replace"))
        notes.append("EPUB read directly from container ('ebooklib' not available).")

    try:
        from markdownify import markdownify as md  # type: ignore

        return "\n\n---\n\n".join(md(c, heading_style="ATX") for c in chapters)
    except Exception:
        return "\n\n---\n\n".join(_html_to_text_basic(c) for c in chapters)


def _extract_rtf(data: bytes, notes: list[str]) -> str:
    text = _decode(data)
    try:
        from striprtf.striprtf import rtf_to_text  # type: ignore

        return rtf_to_text(text)
    except Exception:
        notes.append("RTF stripped with a basic parser ('striprtf' not available).")
        return _strip_rtf_basic(text)


def _extract_csv(data: bytes, notes: list[str]) -> str:
    import csv as _csv

    text = _decode(data)
    delimiter = "\t" if (text.count("\t") > text.count(",")) else ","
    rows = list(_csv.reader(io.StringIO(text), delimiter=delimiter))
    rows = [r for r in rows if r]
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    out = ["| " + " | ".join(_md_cell(c) for c in rows[0]) + " |",
           "| " + " | ".join(["---"] * width) + " |"]
    for r in rows[1:]:
        out.append("| " + " | ".join(_md_cell(c) for c in r) + " |")
    return "\n".join(out)


def _extract_fenced(data: bytes, lang: str) -> str:
    return f"```{lang}\n{_decode(data).strip()}\n```\n"


def _extract_passthrough(data: bytes) -> str:
    return _decode(data)


_EXTRACTORS = {
    "pdf": lambda d, n: _extract_pdf(d, n),
    "docx": lambda d, n: (_extract_docx(d, n), None),
    "html": lambda d, n: (_extract_html(d, n), None),
    "epub": lambda d, n: (_extract_epub(d, n), None),
    "rtf": lambda d, n: (_extract_rtf(d, n), None),
    "csv": lambda d, n: (_extract_csv(d, n), None),
    "json": lambda d, n: (_extract_fenced(d, "json"), None),
    "xml": lambda d, n: (_extract_fenced(d, "xml"), None),
    "latex": lambda d, n: (_extract_passthrough(d), None),
    "rst": lambda d, n: (_extract_passthrough(d), None),
    "markdown": lambda d, n: (_extract_passthrough(d), None),
    "text": lambda d, n: (_extract_passthrough(d), None),
}


def extract_to_markdown(data: bytes, source_format: str, notes: list[str]) -> tuple[str, int | None]:
    fn = _EXTRACTORS.get(source_format)
    if fn is None:
        raise ConversionError(f"Don't know how to read '{source_format}'.")
    result = fn(data, notes)
    md, pages = result if isinstance(result, tuple) else (result, None)
    return md, pages


# --------------------------------------------------------------------------- #
# Stage 2: render Markdown into the requested target
# --------------------------------------------------------------------------- #

def _md_to_html(md_text: str) -> str:
    try:
        import markdown  # type: ignore

        body = markdown.markdown(
            md_text,
            extensions=["extra", "tables", "fenced_code", "sane_lists", "toc"],
        )
    except Exception:
        body = "<pre>" + _htmlmod.escape(md_text) + "</pre>"
    return (
        "<!DOCTYPE html>\n<html>\n<head>\n<meta charset=\"utf-8\">\n"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
        "</head>\n<body>\n" + body + "\n</body>\n</html>\n"
    )


def _md_to_text(md_text: str) -> str:
    """Flatten Markdown to readable plain text via HTML extraction."""
    html_doc = _md_to_html(md_text)
    try:
        from bs4 import BeautifulSoup  # type: ignore

        soup = BeautifulSoup(html_doc, "html.parser")
        text = soup.get_text("\n")
    except Exception:
        text = _html_to_text_basic(html_doc)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def _md_to_pdf(md_text: str, notes: list[str]) -> bytes:
    html_doc = _md_to_html(md_text)
    # Prefer weasyprint, then xhtml2pdf; both are optional.
    try:
        from weasyprint import HTML  # type: ignore

        return HTML(string=html_doc).write_pdf()
    except Exception:
        pass
    try:
        from xhtml2pdf import pisa  # type: ignore

        buf = io.BytesIO()
        status = pisa.CreatePDF(io.StringIO(html_doc), dest=buf)
        if status.err:
            raise ConversionError("PDF rendering failed.")
        notes.append("PDF generated with xhtml2pdf.")
        return buf.getvalue()
    except ConversionError:
        raise
    except Exception as exc:
        raise ConversionError(
            "Producing PDF requires 'weasyprint' or 'xhtml2pdf' to be installed."
        ) from exc


def render_from_markdown(md_text: str, target_format: str, notes: list[str]) -> bytes:
    if target_format == "markdown":
        return md_text.encode("utf-8")
    if target_format == "html":
        return _md_to_html(md_text).encode("utf-8")
    if target_format == "text":
        return _md_to_text(md_text).encode("utf-8")
    if target_format == "pdf":
        return _md_to_pdf(md_text, notes)
    raise ConversionError(f"'{target_format}' is not a supported output format.")


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #

def convert(data: bytes, source_format: str, target_format: str) -> ConversionResult:
    """Convert ``data`` from ``source_format`` to ``target_format``."""
    if formats.spec(target_format) is None or not formats.spec(target_format).can_target:
        raise ConversionError(f"'{target_format}' cannot be produced by this app.")
    if formats.spec(source_format) is None or not formats.spec(source_format).can_source:
        raise ConversionError(f"'{source_format}' cannot be read by this app.")

    notes: list[str] = []

    # Same format in and out: hand the bytes straight back (no work, no loss).
    if source_format == target_format:
        return ConversionResult(
            data=data,
            target_format=target_format,
            media_type=_MEDIA_TYPES.get(target_format, "application/octet-stream"),
            suggested_extension=_PRIMARY_EXT.get(target_format, ""),
            notes=["Source already matches target; returned unchanged."],
        )

    # PDF -> PDF would be handled above; PDF as a target from non-PDF goes through Markdown.
    md_text, pages = extract_to_markdown(data, source_format, notes)
    out = render_from_markdown(md_text, target_format, notes)

    return ConversionResult(
        data=out,
        target_format=target_format,
        media_type=_MEDIA_TYPES.get(target_format, "application/octet-stream"),
        suggested_extension=_PRIMARY_EXT.get(target_format, ""),
        pages=pages,
        notes=notes or None,
    )


# --------------------------------------------------------------------------- #
# Tiny dependency-free fallbacks
# --------------------------------------------------------------------------- #

def _md_cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ").strip()


def _html_to_text_basic(html_text: str) -> str:
    html_text = re.sub(r"(?is)<(script|style).*?</\1>", "", html_text)
    html_text = re.sub(r"(?i)<br\s*/?>", "\n", html_text)
    html_text = re.sub(r"(?i)</(p|div|h[1-6]|li|tr)>", "\n", html_text)
    text = re.sub(r"(?s)<[^>]+>", "", html_text)
    text = _htmlmod.unescape(text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _strip_rtf_basic(rtf: str) -> str:
    # Drop groups we never want, then control words, then braces.
    rtf = re.sub(r"\\par[d]?", "\n", rtf)
    rtf = re.sub(r"\{\\\*.*?\}", "", rtf, flags=re.DOTALL)
    rtf = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", rtf)
    rtf = rtf.replace("{", "").replace("}", "")
    return re.sub(r"\n{3,}", "\n\n", rtf).strip()
