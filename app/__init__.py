"""Document → AI-friendly format converter.

Receives large documents (PDF, Markdown, HTML, DOCX, …), figures out which
input format the user's chosen AI model handles best, and only converts when
the file isn't already in that ideal format.
"""

__version__ = "0.1.0"
