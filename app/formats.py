"""Canonical format vocabulary.

The app speaks a fixed set of *format identifiers*. Detection maps a real file
onto one of these ids; model research returns one of these ids as "best"; the
conversion engine converts between them. Models are deliberately NOT enumerated
anywhere — only formats are, because formats are what we can actually read and
write.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class FormatSpec:
    id: str
    label: str
    extensions: tuple[str, ...]
    mime_types: tuple[str, ...]
    can_source: bool  # we can read/extract from it
    can_target: bool  # we can produce it
    aliases: tuple[str, ...] = field(default=())


# The canonical registry. Order matters only for nicer display.
FORMATS: dict[str, FormatSpec] = {
    "markdown": FormatSpec(
        "markdown", "Markdown",
        (".md", ".markdown", ".mdown", ".mkd"),
        ("text/markdown", "text/x-markdown"),
        can_source=True, can_target=True,
        aliases=("md", "commonmark", "gfm", "github-markdown"),
    ),
    "html": FormatSpec(
        "html", "HTML",
        (".html", ".htm", ".xhtml"),
        ("text/html", "application/xhtml+xml"),
        can_source=True, can_target=True,
        aliases=("htm", "xhtml", "webpage"),
    ),
    "text": FormatSpec(
        "text", "Plain text",
        (".txt", ".text", ".log"),
        ("text/plain",),
        can_source=True, can_target=True,
        aliases=("txt", "plain", "plaintext", "plain-text", "raw"),
    ),
    "pdf": FormatSpec(
        "pdf", "PDF",
        (".pdf",),
        ("application/pdf",),
        can_source=True, can_target=True,
        aliases=("pdf-document",),
    ),
    "docx": FormatSpec(
        "docx", "Word (DOCX)",
        (".docx",),
        ("application/vnd.openxmlformats-officedocument.wordprocessingml.document",),
        can_source=True, can_target=False,
        aliases=("word", "msword", "doc"),
    ),
    "rtf": FormatSpec(
        "rtf", "Rich Text (RTF)",
        (".rtf",),
        ("application/rtf", "text/rtf"),
        can_source=True, can_target=False,
        aliases=("rich-text",),
    ),
    "epub": FormatSpec(
        "epub", "EPUB",
        (".epub",),
        ("application/epub+zip",),
        can_source=True, can_target=False,
        aliases=("ebook",),
    ),
    "csv": FormatSpec(
        "csv", "CSV",
        (".csv", ".tsv"),
        ("text/csv", "text/tab-separated-values"),
        can_source=True, can_target=False,
        aliases=("tsv", "spreadsheet-text"),
    ),
    "json": FormatSpec(
        "json", "JSON",
        (".json",),
        ("application/json",),
        can_source=True, can_target=False,
        aliases=(),
    ),
    "xml": FormatSpec(
        "xml", "XML",
        (".xml",),
        ("application/xml", "text/xml"),
        can_source=True, can_target=False,
        aliases=(),
    ),
    "latex": FormatSpec(
        "latex", "LaTeX",
        (".tex", ".latex"),
        ("application/x-tex", "text/x-tex"),
        can_source=True, can_target=False,
        aliases=("tex",),
    ),
    "rst": FormatSpec(
        "rst", "reStructuredText",
        (".rst",),
        ("text/x-rst",),
        can_source=True, can_target=False,
        aliases=("restructuredtext",),
    ),
}

# Build lookup tables once.
_EXT_INDEX: dict[str, str] = {}
_MIME_INDEX: dict[str, str] = {}
_ALIAS_INDEX: dict[str, str] = {}
for _spec in FORMATS.values():
    for _e in _spec.extensions:
        _EXT_INDEX[_e.lower()] = _spec.id
    for _m in _spec.mime_types:
        _MIME_INDEX[_m.lower()] = _spec.id
    _ALIAS_INDEX[_spec.id] = _spec.id
    _ALIAS_INDEX[_spec.label.lower()] = _spec.id
    for _a in _spec.aliases:
        _ALIAS_INDEX[_a.lower()] = _spec.id


def known_ids() -> list[str]:
    return list(FORMATS.keys())


def target_ids() -> list[str]:
    return [f.id for f in FORMATS.values() if f.can_target]


def source_ids() -> list[str]:
    return [f.id for f in FORMATS.values() if f.can_source]


def spec(format_id: str) -> FormatSpec | None:
    return FORMATS.get(format_id)


def label(format_id: str) -> str:
    s = FORMATS.get(format_id)
    return s.label if s else format_id


def from_extension(ext: str) -> str | None:
    if not ext:
        return None
    if not ext.startswith("."):
        ext = "." + ext
    return _EXT_INDEX.get(ext.lower())


def from_mime(mime: str) -> str | None:
    if not mime:
        return None
    return _MIME_INDEX.get(mime.split(";")[0].strip().lower())


def normalize(name: str | None) -> str | None:
    """Map a free-form format name/alias/extension/mime to a canonical id."""
    if not name:
        return None
    raw = name.strip().lower()
    if raw in _ALIAS_INDEX:
        return _ALIAS_INDEX[raw]
    if raw in FORMATS:
        return raw
    by_ext = from_extension(raw)
    if by_ext:
        return by_ext
    by_mime = from_mime(raw)
    if by_mime:
        return by_mime
    # tolerate things like "markdown (.md)" or "md file"
    for token in raw.replace("(", " ").replace(")", " ").replace("/", " ").split():
        if token in _ALIAS_INDEX:
            return _ALIAS_INDEX[token]
        e = from_extension(token)
        if e:
            return e
    return None
