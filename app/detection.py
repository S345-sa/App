"""Detect the *actual* format of an uploaded document.

Strategy: trust the content, then the extension. We sniff magic bytes and
structural signatures so a mislabelled ``.txt`` that is really HTML, or a
``.bin`` that is really a PDF, is still classified correctly. The filename
extension is used as a tie-breaker and for text-vs-markdown disambiguation.
"""

from __future__ import annotations

import os
import re
import zipfile
from dataclasses import dataclass

from . import formats


@dataclass
class Detection:
    format_id: str
    confidence: float          # 0..1
    method: str                # how we decided ("magic", "extension", "heuristic", ...)
    detail: str = ""


def _looks_like_zip(data: bytes) -> bool:
    return data[:4] in (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")


def _classify_zip(data: bytes) -> str | None:
    """Office/EPUB containers are ZIP files — peek inside to tell them apart."""
    import io

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = set(zf.namelist())
            if "mimetype" in names:
                try:
                    mt = zf.read("mimetype").decode("ascii", "ignore").strip()
                    if "epub" in mt:
                        return "epub"
                except Exception:
                    pass
            if any(n.startswith("word/") for n in names):
                return "docx"
            if any(n.startswith("OEBPS/") or n.endswith(".opf") for n in names):
                return "epub"
    except Exception:
        return None
    return None


def _decode_text(data: bytes) -> str | None:
    for enc in ("utf-8", "utf-16", "latin-1"):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return None


_HTML_RE = re.compile(
    r"<!doctype html|<html[\s>]|<head[\s>]|<body[\s>]|<div[\s>]|<p[\s>]|<span[\s>]|<table[\s>]",
    re.IGNORECASE,
)
_MD_RE = re.compile(
    r"(^|\n)\s{0,3}#{1,6}\s+\S"        # ATX headings
    r"|(^|\n)\s{0,3}[-*+]\s+\S"        # bullet lists
    r"|(^|\n)\s{0,3}\d+\.\s+\S"        # ordered lists
    r"|(^|\n)\s{0,3}>\s+\S"            # blockquotes
    r"|```"                            # fenced code
    r"|\[[^\]]+\]\([^)]+\)"            # links
    r"|(^|\n)\|.+\|.*\n\s*\|?[\s:-]+\|",  # tables
)
_LATEX_RE = re.compile(r"\\documentclass|\\begin\{document\}|\\section\{|\\usepackage")
_RST_RE = re.compile(r"(^|\n)\.\.\s+\w+::|(^|\n)={3,}\s*\n|(^|\n)[-=~]{3,}\s*\n")


def detect(data: bytes, filename: str | None = None) -> Detection:
    """Return the best-guess canonical format id for ``data``."""
    ext_id = None
    if filename:
        ext_id = formats.from_extension(os.path.splitext(filename)[1])

    if not data:
        # Empty file: fall back to extension or plain text.
        return Detection(ext_id or "text", 0.2, "empty", "empty input")

    # --- binary / container signatures (most reliable) ---
    if data[:5] == b"%PDF-":
        return Detection("pdf", 0.99, "magic", "%PDF header")

    if _looks_like_zip(data):
        zid = _classify_zip(data)
        if zid:
            return Detection(zid, 0.97, "container", f"zip container -> {zid}")
        # An unknown zip — respect the extension if it points somewhere sane.
        if ext_id:
            return Detection(ext_id, 0.5, "extension", "unknown zip container")

    if data[:5].lstrip().lower().startswith(b"{\\rtf"):
        return Detection("rtf", 0.97, "magic", "{\\rtf header")

    # --- text-based formats ---
    text = _decode_text(data)
    if text is None:
        # Undecodable bytes that aren't a known binary -> trust extension or guess pdf/binary.
        return Detection(ext_id or "text", 0.3, "extension", "undecodable binary")

    stripped = text.lstrip()
    sample = text[:20000]

    # Structured-data formats first (strong, unambiguous signals).
    if stripped[:1] in "{[":
        import json as _json
        try:
            _json.loads(text)
            return Detection("json", 0.95, "parse", "valid JSON")
        except Exception:
            pass

    if stripped[:5].lower() == "<?xml" or (
        stripped[:1] == "<" and not _HTML_RE.search(sample) and re.match(r"<[\w:.-]+[\s/>]", stripped)
    ):
        # Looks XML-ish but not HTML.
        if not _HTML_RE.search(sample):
            return Detection("xml", 0.8, "heuristic", "XML declaration / tag")

    if _HTML_RE.search(sample):
        return Detection("html", 0.9, "heuristic", "HTML tags present")

    if _LATEX_RE.search(sample):
        return Detection("latex", 0.85, "heuristic", "LaTeX commands")

    # CSV/TSV: extension-led, validated by consistent delimiter columns.
    if ext_id in ("csv",) or (filename and filename.lower().endswith((".csv", ".tsv"))):
        if _looks_tabular(sample):
            return Detection("csv", 0.8, "heuristic", "delimited columns")

    if _RST_RE.search(sample) and (ext_id == "rst"):
        return Detection("rst", 0.7, "extension+heuristic", "rST markers")

    md_hit = bool(_MD_RE.search(sample))
    if ext_id in ("markdown",):
        return Detection("markdown", 0.9 if md_hit else 0.7, "extension", "markdown extension")
    if md_hit:
        return Detection("markdown", 0.65, "heuristic", "markdown syntax detected")

    if ext_id in ("text", "csv", "rst", "latex", "xml", "html", "json"):
        return Detection(ext_id, 0.6, "extension", "extension fallback")

    # Default: plain text.
    return Detection("text", 0.5, "default", "no strong signal; treated as plain text")


def _looks_tabular(sample: str) -> bool:
    lines = [ln for ln in sample.splitlines() if ln.strip()][:10]
    if len(lines) < 2:
        return False
    for delim in (",", "\t", ";"):
        counts = [ln.count(delim) for ln in lines]
        if counts[0] >= 1 and len(set(counts)) == 1:
            return True
    return False
