"""Turn an uploaded PDF into page texts and overlapping, page-tagged chunks."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass

from pypdf import PdfReader


class PdfError(ValueError):
    pass


@dataclass
class Page:
    number: int  # 1-based
    text: str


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


def extract_pages(data: bytes) -> list[Page]:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:  # noqa: BLE001
                raise PdfError("This PDF is password-protected.") from exc
        pages = [Page(i + 1, _clean(p.extract_text() or "")) for i, p in enumerate(reader.pages)]
    except PdfError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise PdfError(f"Could not read PDF: {exc}") from exc

    if not pages:
        raise PdfError("The PDF has no pages.")
    if not any(p.text for p in pages):
        raise PdfError(
            "No text could be extracted. The PDF is probably scanned images; run OCR on it first."
        )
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
