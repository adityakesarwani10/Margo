"""Turn an uploaded PDF into page texts and overlapping, page-tagged chunks."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass

from pypdf import PdfReader


MIN_PAGE_CHARS = 25  # less than this on a page with an image means it is a scan


class PdfError(ValueError):
    pass


@dataclass
class Page:
    number: int  # 1-based
    text: str
    scanned: bool = False  # an image with no usable text layer; needs OCR


@dataclass
class Chunk:
    id: str
    doc_id: str
    doc_name: str
    page: int
    text: str


def _clean(text: str) -> str:
    text = text.replace("\x00", "")
    text = re.sub(r"-\n(\w)", r"\1", text)          # join hyphenated line breaks
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _has_xobject(page) -> bool:
    """True if the page draws an image (directly or inside a form)."""
    try:
        return bool(page["/Resources"].get_object()["/XObject"].get_object())
    except KeyError:
        return False


def extract_pages(data: bytes) -> list[Page]:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:  # noqa: BLE001
                raise PdfError("This PDF is password-protected.") from exc
        pages = []
        for i, p in enumerate(reader.pages):
            text = _clean(p.extract_text() or "")
            pages.append(Page(i + 1, text, scanned=len(text) < MIN_PAGE_CHARS and _has_xobject(p)))
    except PdfError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise PdfError(f"Could not read PDF: {exc}") from exc

    if not pages:
        raise PdfError("The PDF has no pages.")
    if not any(p.text or p.scanned for p in pages):
        raise PdfError("This PDF has no text or images to read.")
    return pages


def chunk_pages(pages: list[Page], doc_id: str, doc_name: str, size: int, overlap: int) -> list[Chunk]:
    """Split each page into overlapping windows, breaking on whitespace. Chunks never span pages,
    so every chunk maps to exactly one page number for citations."""
    chunks: list[Chunk] = []
    for page in pages:
        text = page.text
        if not text:
            continue
        start = 0
        n = 0
        while start < len(text):
            end = min(start + size, len(text))
            if end < len(text):
                space = text.rfind(" ", start + size // 2, end)
                if space != -1:
                    end = space
            piece = text[start:end].strip()
            if piece:
                chunks.append(Chunk(f"{doc_id}:{page.number}:{n}", doc_id, doc_name, page.number, piece))
                n += 1
            if end >= len(text):
                break
            start = max(end - overlap, start + 1)
    return chunks
