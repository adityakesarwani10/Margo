"""Builds the in-memory working view of a chat (its PDFs, search index, recent history and quiz memory)
from MongoDB. Chunking and indexing are cached per chat, so they only re-run when its PDFs change."""

from __future__ import annotations

import threading
from collections import OrderedDict
from dataclasses import dataclass, field

from . import db
from .config import get_settings
from .pdf_processing import Chunk, Page, chunk_pages
from .retrieval import ChunkIndex

MAX_HISTORY_MESSAGES = 12
CACHE_SIZE = 32


@dataclass
class Document:
    id: str
    name: str
    pages: list[Page]
    chunks: list[Chunk]


@dataclass
class Session:
    """Working copy of one chat for the duration of a request."""
    id: str
    documents: dict[str, Document] = field(default_factory=dict)
    history: list[dict] = field(default_factory=list)
    index: ChunkIndex = field(default_factory=lambda: ChunkIndex([]))
    quiz_seen_questions: list[str] = field(default_factory=list)
    quiz_used_chunks: set[str] = field(default_factory=set)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def add_history(self, role: str, content: str) -> None:
        self.history.append({"role": role, "content": content})
        del self.history[:-MAX_HISTORY_MESSAGES]


class _Cache:
    def __init__(self) -> None:
        self._items: OrderedDict[str, tuple[tuple, dict[str, Document], ChunkIndex, threading.Lock]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, chat_id: str, key: tuple):
        with self._lock:
            item = self._items.get(chat_id)
            if item and item[0] == key:
                self._items.move_to_end(chat_id)
                return item
            return None

    def lock_for(self, chat_id: str) -> threading.Lock:
        with self._lock:
            item = self._items.get(chat_id)
            return item[3] if item else threading.Lock()

    def put(self, chat_id: str, key: tuple, docs: dict[str, Document], index: ChunkIndex, lock: threading.Lock):
        with self._lock:
            self._items[chat_id] = (key, docs, index, lock)
            self._items.move_to_end(chat_id)
            while len(self._items) > CACHE_SIZE:
                self._items.popitem(last=False)

    def drop(self, chat_id: str) -> None:
        with self._lock:
            self._items.pop(chat_id, None)


cache = _Cache()


def load_session(chat: dict) -> Session:
    database = db.get_db()
    chat_id = chat["_id"]
    meta = list(database.documents.find({"chat_id": chat_id}, {"pages": 0}).sort("created_at", 1))
    # Includes the OCR progress, so the index is rebuilt as scanned pages are read.
    key = tuple((d["_id"], len(d.get("ocr_pending", []))) for d in meta)

    hit = cache.get(chat_id, key)
    if hit:
        _, docs, index, lock = hit
    else:
        s = get_settings()
        docs = {}
        for row in database.documents.find({"chat_id": chat_id}).sort("created_at", 1):
            pages = [Page(i + 1, t) for i, t in enumerate(row.get("pages", []))]
            docs[row["_id"]] = Document(row["_id"], row["name"], pages,
                                        chunk_pages(pages, row["_id"], row["name"], s.chunk_chars, s.chunk_overlap))
        index = ChunkIndex([c for d in docs.values() for c in d.chunks])
        lock = cache.lock_for(chat_id)
        cache.put(chat_id, key, docs, index, lock)

    recent = list(database.messages.find({"chat_id": chat_id, "error": None}, {"role": 1, "content": 1})
                  .sort("created_at", -1).limit(MAX_HISTORY_MESSAGES))
    history = [{"role": m["role"], "content": m["content"]} for m in reversed(recent)]

    return Session(
        id=chat_id, documents=docs, history=history, index=index,
        quiz_seen_questions=list(chat.get("quiz_seen_questions", [])),
        quiz_used_chunks=set(chat.get("quiz_used_chunks", [])),
        lock=lock,
    )
