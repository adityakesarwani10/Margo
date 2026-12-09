"""MongoDB (Atlas) connection, collections and GridFS for original PDF files."""

from __future__ import annotations

import threading
from datetime import datetime, timezone

import gridfs
from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.database import Database

from .config import get_settings


class DatabaseNotConfigured(RuntimeError):
    pass


_db: Database | None = None
_lock = threading.Lock()


def get_db() -> Database:
    global _db
    if _db is None:
        with _lock:
            if _db is None:
                s = get_settings()
                if not s.mongodb_uri:
                    raise DatabaseNotConfigured(
                        "MONGODB_URI is not set. Add your MongoDB Atlas connection string to backend/.env."
                    )
                client = MongoClient(s.mongodb_uri, serverSelectionTimeoutMS=10000, tz_aware=True,
                                     appname="chat-with-pdf")
                db = client[s.mongodb_db]
                ensure_indexes(db)
                _db = db
    return _db


def set_db(db: Database | None) -> None:
    """Swap the database (used by tests with mongomock)."""
    global _db
    _db = db
    if db is not None:
        ensure_indexes(db)


def ensure_indexes(db: Database) -> None:
    db.users.create_index("email", unique=True)
    db.chats.create_index([("user_id", ASCENDING), ("updated_at", DESCENDING)])
    db.documents.create_index([("chat_id", ASCENDING), ("created_at", ASCENDING)])
    db.messages.create_index([("chat_id", ASCENDING), ("created_at", ASCENDING)])
    db.quizzes.create_index([("chat_id", ASCENDING), ("created_at", DESCENDING)])
    db.summaries.create_index([("chat_id", ASCENDING), ("created_at", DESCENDING)])


class GridFSStore:
    """Original PDF files, stored in MongoDB GridFS (bucket "pdfs")."""

    def _bucket(self) -> gridfs.GridFSBucket:
        return gridfs.GridFSBucket(get_db(), bucket_name="pdfs")

    def put(self, name: str, data: bytes, metadata: dict):
        return self._bucket().upload_from_stream(name, data, metadata=metadata)

    def get(self, file_id) -> bytes:
        return self._bucket().open_download_stream(file_id).read()

    def delete(self, file_id) -> None:
        self._bucket().delete(file_id)


_files = GridFSStore()


def files():
    return _files


def set_files(store) -> None:
    """Swap the file store (used by tests)."""
    global _files
    _files = store


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()
