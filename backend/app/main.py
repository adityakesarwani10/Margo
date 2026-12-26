from __future__ import annotations

import json
import re
import uuid
from datetime import timedelta
from typing import Literal

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, EmailStr, Field

from . import auth, db, ocr, services
from .config import get_settings
from .llm import LLM, LLMError, get_llm
from .pdf_processing import PdfError, extract_pages
from .store import cache, load_session

settings = get_settings()
app = FastAPI(title="margo API", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_methods=["*"],
    allow_headers=["*"],
)

MAX_TEXT_CHARS = 12_000_000  # keeps each document row well under MongoDB's 16 MB limit


@app.exception_handler(db.DatabaseNotConfigured)
def _no_db(_: Request, exc: db.DatabaseNotConfigured):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


def llm_dep() -> LLM:
    try:
        return get_llm()
    except LLMError as exc:
        raise HTTPException(503, str(exc)) from exc


User = Depends(auth.current_user)


# ---------------------------------------------------------------- helpers

def own_chat(chat_id: str, user: dict) -> dict:
    chat = db.get_db().chats.find_one({"_id": chat_id, "user_id": user["_id"]})
    if not chat:
        raise HTTPException(404, "Chat not found.")
    return chat


def touch(chat_id: str, **fields) -> None:
    db.get_db().chats.update_one({"_id": chat_id}, {"$set": {"updated_at": db.now(), **fields}})


def public_chat(c: dict) -> dict:
    return {"id": c["_id"], "title": c["title"], "doc_count": c.get("doc_count", 0),
            "created_at": db.iso(c["created_at"]), "updated_at": db.iso(c["updated_at"])}


def public_doc(d: dict) -> dict:
    return {"id": d["_id"], "name": d["name"], "num_pages": d["num_pages"], "num_chars": d["num_chars"],
            "size_bytes": d.get("size_bytes"), "has_file": bool(d.get("file_id")),
            "ocr_pending": len(d.get("ocr_pending", [])), "ocr_total": d.get("ocr_total", 0),
            "ocr_error": d.get("ocr_error"), "created_at": db.iso(d["created_at"])}


def require_text(session, doc_ids: list[str] | None) -> None:
    """Refuse politely while the chosen PDFs are scans with nothing read yet."""
    docs = [d for d in session.documents.values() if not doc_ids or d.id in doc_ids]
    if docs and not any(d.chunks for d in docs):
        raise HTTPException(409, "No text yet. If scanned pages are still being read, try again in a minute.")


def public_message(m: dict) -> dict:
    return {"id": m["_id"], "role": m["role"], "content": m["content"], "sources": m.get("sources"),
            "outside": m.get("outside", False), "error": m.get("error"), "stopped": m.get("stopped", False),
            "created_at": db.iso(m["created_at"])}


def public_quiz(q: dict, full: bool = True) -> dict:
    out = {"id": q["_id"], "chat_id": q["chat_id"], "created_at": db.iso(q["created_at"]),
           "updated_at": db.iso(q["updated_at"]), "num_questions": len(q["questions"]),
           "score": q["score"], "answered": sum(a is not None for a in q["answers"]),
           "completed": q["completed"], **q["settings"]}
    if full:
        out.update(questions=q["questions"], answers=q["answers"], key_terms=q.get("key_terms", []),
                   notice=q.get("notice"))
    return out


def public_summary(s: dict, full: bool = True) -> dict:
    out = {"id": s["_id"], "chat_id": s["chat_id"], "mode": s["mode"], "created_at": db.iso(s["created_at"]),
           "doc_names": s.get("doc_names", []), "coverage": s.get("coverage"),
           "preview": re.sub(r"[#*_>`\-]+", "", s["content"])[:140].strip()}
    if full:
        out["content"] = s["content"]
    return out


def _title_from(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= 60 else text[:57].rstrip() + "…"


# ---------------------------------------------------------------- models

class SignupRequest(BaseModel):
    name: str | None = Field(None, max_length=80)
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class ChatCreate(BaseModel):
    title: str | None = Field(None, max_length=120)


class ChatUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    doc_ids: list[str] | None = None
    allow_outside_knowledge: bool = True


class QuizRequest(BaseModel):
    num_questions: int = Field(5, ge=1, le=20)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    topic: str | None = Field(None, max_length=200)
    doc_ids: list[str] | None = None
    focus: Literal["mixed", "important"] = "mixed"
    avoid_repeats: bool = True


class QuizAnswers(BaseModel):
    answers: list[int | None]


class SummaryRequest(BaseModel):
    mode: Literal["summary", "key_points", "study_notes"] = "summary"
    doc_ids: list[str] | None = None


# ---------------------------------------------------------------- health + auth

@app.get("/api/health")
def health():
    status = {"ok": True, "model": settings.groq_model, "api_key_set": bool(settings.groq_api_key),
              "database": "not configured"}
    try:
        db.get_db().command("ping")
        status["database"] = "connected"
    except db.DatabaseNotConfigured:
        pass
    except Exception as exc:  # noqa: BLE001
        status["database"] = f"error: {exc.__class__.__name__}"
    return status


@app.post("/api/auth/signup")
def signup(req: SignupRequest):
    user = auth.create_user(req.email, req.password, req.name)
    return {"token": auth.create_token(user["_id"]), "user": auth.public_user(user)}


@app.post("/api/auth/login")
def login(req: LoginRequest):
    user = auth.authenticate(req.email, req.password)
    return {"token": auth.create_token(user["_id"]), "user": auth.public_user(user)}


@app.get("/api/auth/me")
def me(user: dict = User):
    return auth.public_user(user)


# ---------------------------------------------------------------- chats

@app.get("/api/chats")
def list_chats(user: dict = User):
    rows = db.get_db().chats.find({"user_id": user["_id"]}).sort("updated_at", -1).limit(500)
    return {"chats": [public_chat(c) for c in rows]}


@app.post("/api/chats")
def create_chat(req: ChatCreate | None = None, user: dict = User):
    chat = {"_id": uuid.uuid4().hex, "user_id": user["_id"], "title": (req.title if req and req.title else "New chat"),
            "doc_count": 0, "created_at": db.now(), "updated_at": db.now(),
            "quiz_seen_questions": [], "quiz_used_chunks": []}
    db.get_db().chats.insert_one(chat)
    return public_chat(chat)


@app.get("/api/chats/{chat_id}")
def get_chat(chat_id: str, user: dict = User):
    chat = own_chat(chat_id, user)
    database = db.get_db()
    docs = database.documents.find({"chat_id": chat_id}, {"pages": 0}).sort("created_at", 1)
    docs = list(docs)
    for d in docs:  # resume OCR that a server restart interrupted
        if d.get("ocr_pending") and not d.get("ocr_error"):
            ocr.enqueue(d["_id"])
    msgs = database.messages.find({"chat_id": chat_id}).sort("created_at", 1)
    return {**public_chat(chat), "documents": [public_doc(d) for d in docs],
            "messages": [public_message(m) for m in msgs],
            "quiz_questions_asked": len(chat.get("quiz_seen_questions", []))}


@app.patch("/api/chats/{chat_id}")
def rename_chat(chat_id: str, req: ChatUpdate, user: dict = User):
    own_chat(chat_id, user)
    touch(chat_id, title=req.title.strip())
    return public_chat(db.get_db().chats.find_one({"_id": chat_id}))


@app.delete("/api/chats/{chat_id}")
def delete_chat(chat_id: str, user: dict = User):
    own_chat(chat_id, user)
    database = db.get_db()
    for d in database.documents.find({"chat_id": chat_id}, {"file_id": 1}):
        _delete_file(d.get("file_id"))
    for coll in ("documents", "messages", "quizzes", "summaries"):
        database[coll].delete_many({"chat_id": chat_id})
    database.chats.delete_one({"_id": chat_id})
    cache.drop(chat_id)
    return {"ok": True}


# ---------------------------------------------------------------- documents

def _delete_file(file_id) -> None:
    if file_id is None:
        return
    try:
        db.files().delete(file_id)
    except Exception:  # noqa: BLE001  (already gone)
        pass


@app.post("/api/chats/{chat_id}/documents")
async def upload_documents(chat_id: str, files: list[UploadFile] = File(...), user: dict = User):
    chat = own_chat(chat_id, user)
    database = db.get_db()
    added, errors = [], []
    max_bytes = settings.max_file_mb * 1024 * 1024
    count = database.documents.count_documents({"chat_id": chat_id})

    for f in files:
        name = f.filename or "document.pdf"
        if count >= settings.max_files_per_session:
            errors.append({"name": name, "error": f"Limit of {settings.max_files_per_session} PDFs per chat reached."})
            continue
        data = await f.read()
        if not name.lower().endswith(".pdf") and not data.startswith(b"%PDF"):
            errors.append({"name": name, "error": "Not a PDF file."})
            continue
        if len(data) > max_bytes:
            errors.append({"name": name, "error": f"File is larger than {settings.max_file_mb} MB."})
            continue
        try:
            pages = extract_pages(data)
        except PdfError as exc:
            errors.append({"name": name, "error": str(exc)})
            continue
        scanned = [p.number for p in pages if p.scanned]
        if len(scanned) > settings.max_ocr_pages:
            errors.append({"name": name, "error": f"Too many scanned pages ({len(scanned)}). "
                                                  f"The limit is {settings.max_ocr_pages}."})
            continue
        num_chars = sum(len(p.text) for p in pages)
        if num_chars > MAX_TEXT_CHARS:
            errors.append({"name": name, "error": "This PDF has too much text to store. Split it into smaller files."})
            continue

        file_id = db.files().put(name, data, {"user_id": user["_id"], "chat_id": chat_id})
        doc = {"_id": uuid.uuid4().hex[:12], "user_id": user["_id"], "chat_id": chat_id, "name": name,
               "num_pages": len(pages), "num_chars": num_chars, "size_bytes": len(data), "file_id": file_id,
               "pages": [p.text for p in pages], "ocr_pending": scanned, "ocr_total": len(scanned),
               "created_at": db.now()}
        database.documents.insert_one(doc)
        if scanned:
            ocr.enqueue(doc["_id"])
        count += 1
        added.append(public_doc(doc))

    if added:
        fields = {"doc_count": count}
        if chat["title"] == "New chat":
            fields["title"] = _title_from(re.sub(r"\.pdf$", "", added[0]["name"], flags=re.I))
        touch(chat_id, **fields)
    if not added and errors:
        raise HTTPException(400, {"message": "No PDFs could be added.", "errors": errors})
    return {"added": added, "errors": errors, "chat": public_chat(database.chats.find_one({"_id": chat_id}))}


@app.post("/api/chats/{chat_id}/documents/{doc_id}/ocr")
def retry_ocr(chat_id: str, doc_id: str, user: dict = User):
    own_chat(chat_id, user)
    database = db.get_db()
    if not database.documents.find_one({"_id": doc_id, "chat_id": chat_id}, {"_id": 1}):
        raise HTTPException(404, "Document not found.")
    database.documents.update_one({"_id": doc_id}, {"$unset": {"ocr_error": ""}})
    ocr.enqueue(doc_id)
    return {"ok": True}


@app.delete("/api/chats/{chat_id}/documents/{doc_id}")
def delete_document(chat_id: str, doc_id: str, user: dict = User):
    own_chat(chat_id, user)
    database = db.get_db()
    doc = database.documents.find_one({"_id": doc_id, "chat_id": chat_id}, {"file_id": 1})
    if not doc:
        raise HTTPException(404, "Document not found.")
    _delete_file(doc.get("file_id"))
    database.documents.delete_one({"_id": doc_id})
    touch(chat_id, doc_count=database.documents.count_documents({"chat_id": chat_id}))
    return {"ok": True}


@app.get("/api/chats/{chat_id}/documents/{doc_id}/pages/{page}")
def get_page(chat_id: str, doc_id: str, page: int, user: dict = User):
    own_chat(chat_id, user)
    doc = db.get_db().documents.find_one({"_id": doc_id, "chat_id": chat_id}, {"name": 1, "num_pages": 1, "pages": 1})
    if not doc or not 1 <= page <= doc["num_pages"]:
        raise HTTPException(404, "Page not found.")
    return {"doc_name": doc["name"], "page": page, "text": doc["pages"][page - 1]}


@app.get("/api/chats/{chat_id}/documents/{doc_id}/file")
def download_document(chat_id: str, doc_id: str, user: dict = User):
    own_chat(chat_id, user)
    doc = db.get_db().documents.find_one({"_id": doc_id, "chat_id": chat_id}, {"name": 1, "file_id": 1})
    if not doc or not doc.get("file_id"):
        raise HTTPException(404, "File not found.")
    data = db.files().get(doc["file_id"])
    safe = re.sub(r'[^\w.\- ]', "_", doc["name"])
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{safe}"'})


# ---------------------------------------------------------------- chat messages

@app.post("/api/chats/{chat_id}/messages")
def send_message(chat_id: str, req: ChatRequest, user: dict = User, llm: LLM = Depends(llm_dep)):
    chat = own_chat(chat_id, user)
    session = load_session(chat)
    if not session.documents:
        raise HTTPException(400, "Add at least one PDF to this chat first.")
    require_text(session, req.doc_ids)
    question = req.message.strip()
    database = db.get_db()

    def persist(answer: str, sources: list, outside: bool, error: str | None, stopped: bool) -> None:
        t = db.now()
        database.messages.insert_one({"_id": uuid.uuid4().hex, "chat_id": chat_id, "user_id": user["_id"],
                                      "role": "user", "content": question, "created_at": t})
        if answer or error:
            database.messages.insert_one({"_id": uuid.uuid4().hex, "chat_id": chat_id, "user_id": user["_id"],
                                          "role": "assistant", "content": answer, "sources": sources,
                                          "outside": outside, "error": error, "stopped": stopped,
                                          # strictly after the question (MongoDB stores milliseconds)
                                          "created_at": t + timedelta(milliseconds=1)})
        touch(chat_id, **({"title": _title_from(question)} if chat["title"] == "New chat" else {}))

    def stream():
        sources, parts, outside, error, done = [], [], False, None, False
        try:
            for line in services.chat_stream(session, llm, question, req.doc_ids, req.allow_outside_knowledge):
                ev = json.loads(line)
                if ev["type"] == "sources":
                    sources = ev["sources"]
                elif ev["type"] == "token":
                    parts.append(ev["text"])
                elif ev["type"] == "done":
                    outside, done = ev["used_outside_knowledge"], True
                elif ev["type"] == "error":
                    error = ev["message"]
                yield line
        finally:
            # Runs on success, on error, and when the user presses Stop, so the log is always complete.
            persist("".join(parts), sources, outside, error, stopped=not done and error is None)

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@app.delete("/api/chats/{chat_id}/messages")
def clear_messages(chat_id: str, user: dict = User):
    own_chat(chat_id, user)
    db.get_db().messages.delete_many({"chat_id": chat_id})
    touch(chat_id)
    return {"ok": True}


# ---------------------------------------------------------------- quizzes

@app.post("/api/chats/{chat_id}/quizzes")
def create_quiz(chat_id: str, req: QuizRequest, user: dict = User, llm: LLM = Depends(llm_dep)):
    chat = own_chat(chat_id, user)
    session = load_session(chat)
    require_text(session, req.doc_ids)
    try:
        result = services.make_quiz(session, llm, req.num_questions, req.difficulty, req.topic, req.doc_ids,
                                    focus=req.focus, avoid_repeats=req.avoid_repeats)
    except LLMError as exc:
        raise HTTPException(502, str(exc)) from exc

    t = db.now()
    quiz = {"_id": uuid.uuid4().hex, "user_id": user["_id"], "chat_id": chat_id, "created_at": t, "updated_at": t,
            "settings": {"difficulty": req.difficulty, "focus": req.focus, "topic": result["topic"]},
            "questions": result["questions"], "answers": [None] * len(result["questions"]),
            "score": 0, "completed": False, "key_terms": result["key_terms"], "notice": result["notice"]}
    database = db.get_db()
    database.quizzes.insert_one(quiz)
    database.chats.update_one({"_id": chat_id}, {"$set": {
        "quiz_seen_questions": session.quiz_seen_questions,
        "quiz_used_chunks": sorted(session.quiz_used_chunks),
        "updated_at": t,
    }})
    return {**public_quiz(quiz), "questions_asked_so_far": len(session.quiz_seen_questions)}


@app.get("/api/chats/{chat_id}/quizzes")
def list_quizzes(chat_id: str, user: dict = User):
    own_chat(chat_id, user)
    rows = db.get_db().quizzes.find({"chat_id": chat_id}).sort("created_at", -1)
    return {"quizzes": [public_quiz(q, full=False) for q in rows]}


@app.post("/api/chats/{chat_id}/quiz-memory/reset")
def reset_quiz_memory(chat_id: str, user: dict = User):
    own_chat(chat_id, user)
    db.get_db().chats.update_one({"_id": chat_id}, {"$set": {"quiz_seen_questions": [], "quiz_used_chunks": []}})
    return {"ok": True}


def own_quiz(quiz_id: str, user: dict) -> dict:
    q = db.get_db().quizzes.find_one({"_id": quiz_id, "user_id": user["_id"]})
    if not q:
        raise HTTPException(404, "Quiz not found.")
    return q


@app.get("/api/quizzes/{quiz_id}")
def get_quiz(quiz_id: str, user: dict = User):
    return public_quiz(own_quiz(quiz_id, user))


@app.patch("/api/quizzes/{quiz_id}")
def save_answers(quiz_id: str, req: QuizAnswers, user: dict = User):
    q = own_quiz(quiz_id, user)
    qs = q["questions"]
    if len(req.answers) != len(qs) or any(a is not None and not 0 <= a < 4 for a in req.answers):
        raise HTTPException(400, "Answers don't match this quiz.")
    score = sum(a == item["correct_index"] for a, item in zip(req.answers, qs))
    completed = all(a is not None for a in req.answers)
    db.get_db().quizzes.update_one({"_id": quiz_id}, {"$set": {
        "answers": req.answers, "score": score, "completed": completed, "updated_at": db.now()}})
    return public_quiz({**q, "answers": req.answers, "score": score, "completed": completed, "updated_at": db.now()})


@app.delete("/api/quizzes/{quiz_id}")
def delete_quiz(quiz_id: str, user: dict = User):
    own_quiz(quiz_id, user)
    db.get_db().quizzes.delete_one({"_id": quiz_id})
    return {"ok": True}


# ---------------------------------------------------------------- summaries

@app.post("/api/chats/{chat_id}/summaries")
def create_summary(chat_id: str, req: SummaryRequest, user: dict = User, llm: LLM = Depends(llm_dep)):
    chat = own_chat(chat_id, user)
    session = load_session(chat)
    require_text(session, req.doc_ids)
    try:
        result = services.make_summary(session, llm, req.mode, req.doc_ids)
    except LLMError as exc:
        raise HTTPException(502, str(exc)) from exc
    selected = [d for d in session.documents.values() if not req.doc_ids or d.id in req.doc_ids]
    row = {"_id": uuid.uuid4().hex, "user_id": user["_id"], "chat_id": chat_id, "mode": req.mode,
           "content": result["content"], "coverage": result["coverage"],
           "doc_names": [d.name for d in selected], "created_at": db.now()}
    db.get_db().summaries.insert_one(row)
    touch(chat_id)
    return public_summary(row)


@app.get("/api/chats/{chat_id}/summaries")
def list_summaries(chat_id: str, user: dict = User):
    own_chat(chat_id, user)
    rows = db.get_db().summaries.find({"chat_id": chat_id}).sort("created_at", -1)
    return {"summaries": [public_summary(s, full=False) for s in rows]}


def own_summary(summary_id: str, user: dict) -> dict:
    s = db.get_db().summaries.find_one({"_id": summary_id, "user_id": user["_id"]})
    if not s:
        raise HTTPException(404, "Summary not found.")
    return s


@app.get("/api/summaries/{summary_id}")
def get_summary(summary_id: str, user: dict = User):
    return public_summary(own_summary(summary_id, user))


@app.delete("/api/summaries/{summary_id}")
def delete_summary(summary_id: str, user: dict = User):
    own_summary(summary_id, user)
    db.get_db().summaries.delete_one({"_id": summary_id})
    return {"ok": True}
