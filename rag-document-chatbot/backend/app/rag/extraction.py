"""PDF validation and page-level text extraction with PyMuPDF."""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass

import pymupdf

from app.core.exceptions import ExtractionError, UnsupportedFile
from app.models.domain import PageText

logger = logging.getLogger(__name__)

PDF_MAGIC = b"%PDF-"

_HYPHEN_BREAK = re.compile(r"(\w)-\n(\w)")
_SPACES = re.compile(r"[ \t  -​]+")
_MANY_NEWLINES = re.compile(r"\n{3,}")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


@dataclass(slots=True, frozen=True)
class PdfInfo:
    page_count: int


def validate_pdf(data: bytes, max_pages: int) -> PdfInfo:
    """Verify bytes are a readable, unencrypted PDF within the page limit.

    Checks the magic header first (cheap) and then actually parses the file, so a
    renamed .exe or a truncated/corrupt PDF is rejected before it reaches storage.
    """
    if not data.lstrip()[:5].startswith(PDF_MAGIC):
        raise UnsupportedFile("File content is not a PDF (missing %PDF header)")
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass:
                raise UnsupportedFile("Password-protected PDFs are not supported")
            if doc.page_count == 0:
                raise UnsupportedFile("PDF has no pages")
            if doc.page_count > max_pages:
                raise UnsupportedFile(f"PDF has {doc.page_count} pages; the limit is {max_pages}")
            return PdfInfo(page_count=doc.page_count)
    except UnsupportedFile:
        raise
    except Exception as exc:
        raise UnsupportedFile(f"PDF could not be parsed: {exc.__class__.__name__}") from exc


def clean_text(raw: str) -> str:
    """Normalise extracted text while keeping paragraph boundaries."""
    text = unicodedata.normalize("NFKC", raw)
    text = _CONTROL.sub("", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _HYPHEN_BREAK.sub(r"\1\2", text)          # re-join words hyphenated across lines
    lines = [_SPACES.sub(" ", ln).strip() for ln in text.split("\n")]
    # Re-flow: a blank line separates paragraphs; single newlines inside a paragraph become spaces,
    # except where the line looks like a list item / heading (keeps structure readable).
    paragraphs: list[str] = []
    current: list[str] = []
    for ln in lines:
        if not ln:
            if current:
                paragraphs.append(" ".join(current))
                current = []
            continue
        if current and re.match(r"^([-*•●]|\d+[.)]|[A-Z][A-Z0-9 ]{3,}$)", ln):
            paragraphs.append(" ".join(current))
            current = []
        current.append(ln)
    if current:
        paragraphs.append(" ".join(current))
    text = "\n\n".join(p for p in paragraphs if p)
    return _MANY_NEWLINES.sub("\n\n", text).strip()


def extract_pages(data: bytes, max_pages: int = 500) -> tuple[list[PageText], int]:
    """Return (non-empty pages, total page count). Page numbers are 1-based.

    Empty pages (blank or image-only) are skipped but still counted. A failure on
    an individual page is logged and that page is treated as empty, so one bad page
    doesn't sink the whole document. Raises ExtractionError if nothing is extractable.
    """
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise ExtractionError(f"Could not open PDF: {exc.__class__.__name__}") from exc

    with doc:
        if doc.needs_pass:
            raise ExtractionError("PDF is password-protected")
        total = doc.page_count
        if total > max_pages:
            raise ExtractionError(f"PDF has {total} pages; the limit is {max_pages}")
        pages: list[PageText] = []
        for index in range(total):
            try:
                raw = doc.load_page(index).get_text("text", sort=True)
            except Exception as exc:
                logger.warning("Page %d extraction failed: %s", index + 1, exc)
                continue
            text = clean_text(raw)
            if len(text) >= 3:
                pages.append(PageText(page_number=index + 1, text=text))

    if not pages:
        raise ExtractionError(
            "No extractable text found. The PDF may contain only scanned images (OCR is not supported)."
        )
    return pages, total
