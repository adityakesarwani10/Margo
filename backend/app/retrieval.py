"""Keyword (BM25) retrieval over chunks. No embedding model needed, since Groq has no embeddings API."""

from __future__ import annotations

import math
import random
import re

from rank_bm25 import BM25Plus

from .pdf_processing import Chunk

_STOP = set(
    "a an and are as at be by for from has have how i in is it its of on or that the this to was "
    "were what when where which who why will with you your me my we our can do does did about".split()
)


def tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOP and len(t) > 1]


class ChunkIndex:
    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks
        toks = [tokenize(c.text) or ["_"] for c in chunks]
        self._terms = [set(t) for t in toks]
        # BM25+ keeps every matching term's score positive. Plain BM25 (Okapi) gives zero weight to a term
        # found in exactly half the passages, which made two-page PDFs miss obvious matches.
        self._bm25 = BM25Plus(toks) if chunks else None

    def search(self, query: str, k: int, doc_ids: set[str] | None = None) -> list[Chunk]:
        if not self._bm25:
            return []
        q = tokenize(query)
        if not q:
            return []
        scores = self._bm25.get_scores(q)
        ranked = sorted(range(len(self.chunks)), key=lambda i: scores[i], reverse=True)
        qset = set(q)
        out: list[Chunk] = []
        for i in ranked:
            if not qset & self._terms[i]:  # must contain at least one query word
                continue
            c = self.chunks[i]
            if doc_ids and c.doc_id not in doc_ids:
                continue
            out.append(c)
            if len(out) >= k:
                break
        return out

    def sample_spread(self, n: int, doc_ids: set[str] | None = None, seed: int | None = None) -> list[Chunk]:
        """Pick n chunks spread evenly across the selected documents (used for quizzes with no topic)."""
        pool = [c for c in self.chunks if not doc_ids or c.doc_id in doc_ids]
        if len(pool) <= n:
            return pool
        rng = random.Random(seed)
        step = len(pool) / n
        return [pool[min(len(pool) - 1, int(i * step + rng.random() * step))] for i in range(n)]


_GENERIC = set(
    "also such these those than then there their they them into more most other some only been being "
    "would could should may might must each between through used use using one two three first second new "
    "not but all any both if so no he she his her page fig figure table chapter section example shown "
    "following given based however therefore thus within without over under well very much many like".split()
)
_CUES = re.compile(
    r"\b(is defined as|defined as|refers to|is called|known as|means|definition|important|key|"
    r"principle|law of|theorem|formula|advantages?|disadvantages?|causes?|effects?|types? of|"
    r"characteristics|features|in conclusion|in summary|to summari[sz]e|note that|remember)\b",
    re.I,
)


def importance_ranking(chunks: list[Chunk], max_terms: int = 15) -> tuple[list[Chunk], list[str]]:
    """Rank chunks by how 'exam-worthy' they look and return the recurring key terms.

    A term counts as recurring when it shows up on several different pages; chunks that pack many
    recurring terms, or contain definition/emphasis cues ("is defined as", "important", "types of"),
    rank highest. Terms found on nearly every page (boilerplate like running headers) are ignored.
    """
    if not chunks:
        return [], []

    # Headers/footers: the same line (ignoring numbers) on many pages. Leave them out of the scoring.
    def norm(line: str) -> str:
        return re.sub(r"\d+", "#", line.strip().lower())

    line_pages: dict[str, set] = {}
    for c in chunks:
        for line in c.text.splitlines():
            if line.strip():
                line_pages.setdefault(norm(line), set()).add((c.doc_id, c.page))
    n_all_pages = len({(c.doc_id, c.page) for c in chunks})
    boiler = {l for l, ps in line_pages.items() if len(ps) >= max(3, n_all_pages * 0.5)}

    page_terms: dict[tuple[str, int], set[str]] = {}
    counts: dict[str, int] = {}
    chunk_terms = []
    for c in chunks:
        text = "\n".join(l for l in c.text.splitlines() if norm(l) not in boiler) if boiler else c.text
        toks = [t for t in tokenize(text) if t not in _GENERIC and len(t) > 2 and not t.isdigit()]
        chunk_terms.append(set(toks))
        page_terms.setdefault((c.doc_id, c.page), set()).update(toks)
        for t in toks:
            counts[t] = counts.get(t, 0) + 1

    n_pages = len(page_terms)
    df: dict[str, int] = {}
    for terms in page_terms.values():
        for t in terms:
            df[t] = df.get(t, 0) + 1

    # Ignore only near-universal terms (running headers, the book title) and only in longer documents.
    ceiling = n_pages * 0.85 if n_pages >= 10 else n_pages + 1
    min_df = 2 if n_pages > 1 else 1
    weight = {t: math.log1p(d) * (1 + math.log1p(counts[t] / d)) for t, d in df.items() if min_df <= d < ceiling}
    if n_pages == 1:  # single page: fall back to raw repetition within the page
        weight = {t: math.log1p(c) for t, c in counts.items() if c >= 2}

    scored = []
    for c, terms in zip(chunks, chunk_terms):
        base = sum(weight.get(t, 0.0) for t in terms) / math.sqrt(len(terms) + 1)
        cues = min(len(_CUES.findall(c.text)), 4)
        scored.append((base * (1 + 0.25 * cues), c))
    ranked = [c for _, c in sorted(scored, key=lambda x: x[0], reverse=True)]
    key_terms = sorted(weight, key=lambda t: (df.get(t, 0), counts[t]), reverse=True)[:max_terms]
    return ranked, key_terms


def spread_pick(items: list, n: int, rng: random.Random) -> list:
    """Pick n items spread across the list (keeps document coverage even), with a little jitter."""
    if len(items) <= n:
        return list(items)
    step = len(items) / n
    return [items[min(len(items) - 1, int(i * step + rng.random() * step))] for i in range(n)]


def fit_to_budget(chunks: list[Chunk], budget_chars: int) -> list[Chunk]:
    out, used = [], 0
    for c in chunks:
        if used + len(c.text) > budget_chars and out:
            break
        out.append(c)
        used += len(c.text)
    return out


def format_context(chunks: list[Chunk]) -> str:
    return "\n\n".join(
        f"<source id=\"{i + 1}\" doc=\"{c.doc_name}\" page=\"{c.page}\">\n{c.text}\n</source>"
        for i, c in enumerate(chunks)
    )
