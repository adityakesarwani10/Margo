"""End-to-end API tests with a fake LLM and an in-memory MongoDB (mongomock), so no Groq key,
Atlas cluster or network is needed."""

import io
import json
import re

import mongomock
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app import db, main, ocr  # noqa: E402
from app.store import cache  # noqa: E402


def make_pdf(pages: list[str]) -> bytes:
    """Build a small text PDF without extra dependencies."""
    w = PdfWriter()
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    for text in pages:
        page = w.add_blank_page(612, 792)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): w._add_object(font)})
        })
        safe = text.replace("(", "\\(").replace(")", "\\)")
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 50 700 Td ({safe}) Tj ET".encode())
        page[NameObject("/Contents")] = w._add_object(stream)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


class FakeLLM:
    def __init__(self):
        self.calls = []

    def complete(self, messages, *, json_mode=False, max_tokens=2048, temperature=0.3):
        self.calls.append(messages)
        if json_mode:
            return json.dumps({"questions": [
                {"question": "What do plants make in photosynthesis?",
                 "options": ["Glucose", "Iron", "Salt", "Plastic"], "correct_index": 0,
                 "explanation": "The document says plants make glucose.", "source_id": 1},
                {"question": "What absorbs light?", "options": ["Water", "Chlorophyll", "Soil", "Air"],
                 "correct_index": 1, "explanation": "Chlorophyll absorbs light.", "source_id": 1},
                {"question": "broken", "options": ["a"], "correct_index": 9},
            ]})
        return "## Summary\nPlants make glucose (p. 1)."

    def stream(self, messages, *, max_tokens=2048, temperature=0.3):
        self.calls.append(messages)
        yield from ["Plants make ", "glucose [1]."]


class MemoryFiles:
    def __init__(self):
        self.data = {}

    def put(self, name, data, metadata):
        fid = f"f{len(self.data) + 1}"
        self.data[fid] = data
        return fid

    def get(self, fid):
        return self.data[fid]

    def delete(self, fid):
        self.data.pop(fid, None)


@pytest.fixture
def client():
    db.set_db(mongomock.MongoClient(tz_aware=True)["test"])
    db.set_files(MemoryFiles())
    cache._items.clear()
    fake = FakeLLM()
    main.app.dependency_overrides[main.llm_dep] = lambda: fake
    with TestClient(main.app) as c:
        c.fake = fake
        yield c
    main.app.dependency_overrides.clear()
    db.set_db(None)


def signup(client, email="asha@example.com", password="correct-horse-1", name="Asha"):
    r = client.post("/api/auth/signup", json={"email": email, "password": password, "name": name})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def new_chat(client, h):
    return client.post("/api/chats", headers=h).json()["id"]


def upload(client, h, cid, files):
    return client.post(f"/api/chats/{cid}/documents", headers=h,
                       files=[("files", (name, data, "application/pdf")) for name, data in files])


def events(r):
    return [json.loads(line) for line in r.text.strip().splitlines()]


BIO = ["Photosynthesis lets plants make glucose from sunlight and water.",
       "Chlorophyll is the green pigment that absorbs light energy."]


# ---------------------------------------------------------------- auth

def test_signup_login_me(client):
    h = signup(client)
    assert client.get("/api/auth/me", headers=h).json()["name"] == "Asha"
    # duplicate email (case-insensitive)
    r = client.post("/api/auth/signup", json={"email": "ASHA@example.com", "password": "another-pass"})
    assert r.status_code == 409
    # wrong password, then right one
    assert client.post("/api/auth/login", json={"email": "asha@example.com", "password": "nope"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": "Asha@Example.com", "password": "correct-horse-1"})
    assert r.status_code == 200 and r.json()["user"]["email"] == "asha@example.com"
    # short password, bad email, missing / bad token
    assert client.post("/api/auth/signup", json={"email": "b@example.com", "password": "short"}).status_code == 422
    assert client.post("/api/auth/signup", json={"email": "not-an-email", "password": "longenough"}).status_code == 422
    assert client.get("/api/chats").status_code == 401
    assert client.get("/api/chats", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_passwords_are_hashed(client):
    signup(client)
    user = db.get_db().users.find_one({"email": "asha@example.com"})
    assert "correct-horse-1" not in json.dumps(user, default=str)


def test_users_cannot_see_each_others_chats(client):
    h1 = signup(client)
    h2 = signup(client, email="ravi@example.com")
    cid = new_chat(client, h1)
    upload(client, h1, cid, [("bio.pdf", make_pdf(BIO))])
    assert client.get(f"/api/chats/{cid}", headers=h2).status_code == 404
    assert client.post(f"/api/chats/{cid}/messages", headers=h2, json={"message": "hi"}).status_code == 404
    assert client.get("/api/chats", headers=h2).json()["chats"] == []


# ---------------------------------------------------------------- chats + history

def test_chat_history_is_saved_and_reloaded(client):
    h = signup(client)
    cid = new_chat(client, h)
    r = upload(client, h, cid, [("Biology Notes.pdf", make_pdf(BIO)), ("notes.txt", b"hello")])
    body = r.json()
    assert [d["name"] for d in body["added"]] == ["Biology Notes.pdf"]
    assert body["errors"][0]["name"] == "notes.txt"
    assert body["chat"]["title"] == "Biology Notes"  # auto-titled from the first PDF
    doc_id = body["added"][0]["id"]

    ev = events(client.post(f"/api/chats/{cid}/messages", headers=h, json={"message": "What is chlorophyll pigment?"}))
    assert ev[0]["sources"][0]["page"] == 2 and ev[-1]["type"] == "done"

    # a second question sends the saved history to the model
    client.post(f"/api/chats/{cid}/messages", headers=h, json={"message": "And glucose?"})
    sent = client.fake.calls[-1]
    assert [m["role"] for m in sent[1:-1]] == ["user", "assistant"]

    chat = client.get(f"/api/chats/{cid}", headers=h).json()
    msgs = chat["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]
    assert msgs[1]["content"] == "Plants make glucose [1]." and msgs[1]["sources"][0]["doc_id"] == doc_id
    assert chat["documents"][0]["num_pages"] == 2

    listing = client.get("/api/chats", headers=h).json()["chats"]
    assert listing[0]["id"] == cid and listing[0]["doc_count"] == 1

    # original PDF can be downloaded, pages can be read
    f = client.get(f"/api/chats/{cid}/documents/{doc_id}/file", headers=h)
    assert f.status_code == 200 and f.content.startswith(b"%PDF")
    assert "Chlorophyll" in client.get(f"/api/chats/{cid}/documents/{doc_id}/pages/2", headers=h).json()["text"]

    # rename, clear, delete
    assert client.patch(f"/api/chats/{cid}", headers=h, json={"title": "Bio"}).json()["title"] == "Bio"
    client.delete(f"/api/chats/{cid}/messages", headers=h)
    assert client.get(f"/api/chats/{cid}", headers=h).json()["messages"] == []
    assert client.delete(f"/api/chats/{cid}", headers=h).status_code == 200
    assert client.get(f"/api/chats/{cid}", headers=h).status_code == 404
    assert db.get_db().documents.count_documents({}) == 0
    assert db.files().data == {}


def test_chat_titled_from_first_question_when_no_pdf_title(client):
    h = signup(client)
    cid = client.post("/api/chats", headers=h).json()["id"]
    db.get_db().chats.update_one({"_id": cid}, {"$set": {"title": "New chat"}})
    upload(client, h, cid, [("a.pdf", make_pdf(BIO))])
    db.get_db().chats.update_one({"_id": cid}, {"$set": {"title": "New chat"}})
    client.post(f"/api/chats/{cid}/messages", headers=h, json={"message": "Explain photosynthesis simply"})
    assert client.get(f"/api/chats/{cid}", headers=h).json()["title"] == "Explain photosynthesis simply"


def test_chat_requires_documents(client):
    h = signup(client)
    cid = new_chat(client, h)
    assert client.post(f"/api/chats/{cid}/messages", headers=h, json={"message": "hi"}).status_code == 400


def test_new_pdf_updates_search_index(client):
    h = signup(client)
    cid = new_chat(client, h)
    upload(client, h, cid, [("bio.pdf", make_pdf(BIO))])
    client.post(f"/api/chats/{cid}/messages", headers=h, json={"message": "chlorophyll"})
    upload(client, h, cid, [("rome.pdf", make_pdf(["The Roman Empire fell in 476 AD."]))])
    ev = events(client.post(f"/api/chats/{cid}/messages", headers=h, json={"message": "When did the Roman Empire fall?"}))
    assert ev[0]["sources"][0]["doc_name"] == "rome.pdf"


# ---------------------------------------------------------------- quizzes

def test_quiz_saved_answered_and_scored(client):
    h = signup(client)
    cid = new_chat(client, h)
    upload(client, h, cid, [("bio.pdf", make_pdf(BIO))])

    q = client.post(f"/api/chats/{cid}/quizzes", headers=h, json={"num_questions": 3}).json()
    assert q["num_questions"] == 2 and q["answers"] == [None, None] and q["score"] == 0

    r = client.patch(f"/api/quizzes/{q['id']}", headers=h, json={"answers": [0, None]}).json()
    assert r["score"] == 1 and not r["completed"]
    r = client.patch(f"/api/quizzes/{q['id']}", headers=h, json={"answers": [0, 2]}).json()
    assert r["score"] == 1 and r["completed"]
    assert client.patch(f"/api/quizzes/{q['id']}", headers=h, json={"answers": [0]}).status_code == 400

    listing = client.get(f"/api/chats/{cid}/quizzes", headers=h).json()["quizzes"]
    assert listing[0]["score"] == 1 and listing[0]["completed"] and "questions" not in listing[0]
    full = client.get(f"/api/quizzes/{q['id']}", headers=h).json()
    assert full["answers"] == [0, 2]

    # quiz memory is persisted: the next quiz is told what was asked
    client.post(f"/api/chats/{cid}/quizzes", headers=h, json={})
    assert "already asked" in client.fake.calls[-1][1]["content"]
    assert client.get(f"/api/chats/{cid}", headers=h).json()["quiz_questions_asked"] == 4
    client.post(f"/api/chats/{cid}/quiz-memory/reset", headers=h)
    client.post(f"/api/chats/{cid}/quizzes", headers=h, json={})
    assert "already asked" not in client.fake.calls[-1][1]["content"]

    # other users can't read or answer it
    h2 = signup(client, email="ravi@example.com")
    assert client.get(f"/api/quizzes/{q['id']}", headers=h2).status_code == 404
    assert client.delete(f"/api/quizzes/{q['id']}", headers=h).status_code == 200


def _contexts(fake):
    return [m[1]["content"] for m in fake.calls if "<source" in m[1]["content"] and "Write " in m[1]["content"]]


def test_quiz_changes_between_runs(client):
    h = signup(client)
    cid = new_chat(client, h)
    upload(client, h, cid, [("long.pdf", make_pdf([f"Topic {i}: fact {i} about subject{i}." for i in range(30)]))])
    client.post(f"/api/chats/{cid}/quizzes", headers=h, json={"num_questions": 5})
    client.post(f"/api/chats/{cid}/quizzes", headers=h, json={"num_questions": 5})
    c1, c2 = _contexts(client.fake)[-2:]
    assert not set(re.findall(r'page="(\d+)"', c1)) & set(re.findall(r'page="(\d+)"', c2))


def test_important_focus_prefers_recurring_concepts(client):
    h = signup(client)
    cid = new_chat(client, h)
    filler = [f"The weather on day {i} was pleasant and the market sold apples." for i in range(10)]
    key = ["Osmosis is defined as the movement of water across a membrane.",
           "Osmosis is important in plant cells; osmosis keeps cells firm.",
           "Types of osmosis solutions: hypertonic, hypotonic and isotonic osmosis."]
    upload(client, h, cid, [("bio.pdf", make_pdf(filler[:5] + key + filler[5:]))])
    r = client.post(f"/api/chats/{cid}/quizzes", headers=h, json={"focus": "important", "num_questions": 3}).json()
    assert "osmosis" in r["key_terms"]
    first = re.search(r"<source[^>]*>\n(.*)", _contexts(client.fake)[-1]).group(1)
    assert "smosis" in first


# ---------------------------------------------------------------- summaries

def test_summaries_saved(client):
    h = signup(client)
    cid = new_chat(client, h)
    upload(client, h, cid, [("bio.pdf", make_pdf(BIO))])
    s = client.post(f"/api/chats/{cid}/summaries", headers=h, json={"mode": "key_points"}).json()
    assert "glucose" in s["content"] and s["doc_names"] == ["bio.pdf"]
    listing = client.get(f"/api/chats/{cid}/summaries", headers=h).json()["summaries"]
    assert listing[0]["id"] == s["id"] and "content" not in listing[0] and listing[0]["preview"].startswith("Summary")
    assert client.get(f"/api/summaries/{s['id']}", headers=h).json()["content"] == s["content"]
    client.delete(f"/api/summaries/{s['id']}", headers=h)
    assert client.get(f"/api/chats/{cid}/summaries", headers=h).json()["summaries"] == []


# ---------------------------------------------------------------- config errors

def test_missing_database_gives_clear_503(client, monkeypatch):
    db.set_db(None)
    monkeypatch.setattr(db.get_settings(), "mongodb_uri", "")
    r = client.post("/api/auth/signup", json={"email": "x@example.com", "password": "longenough"})
    assert r.status_code == 503 and "MONGODB_URI" in r.json()["detail"]


def test_missing_groq_key_gives_503(client, monkeypatch):
    import app.llm as llm_mod
    main.app.dependency_overrides.clear()
    monkeypatch.setattr(llm_mod, "_llm", None)
    monkeypatch.setattr(llm_mod.get_settings(), "groq_api_key", "")
    h = signup(client)
    cid = new_chat(client, h)
    r = client.post(f"/api/chats/{cid}/summaries", headers=h, json={})
    assert r.status_code == 503 and "GROQ_API_KEY" in r.json()["detail"]


def make_scanned_pdf(pages: int) -> bytes:
    """Pages that are only a picture, like a scan."""
    from PIL import Image

    imgs = [Image.new("RGB", (200, 260), "white") for _ in range(pages)]
    buf = io.BytesIO()
    imgs[0].save(buf, "PDF", save_all=True, append_images=imgs[1:])
    return buf.getvalue()


def test_scanned_pdf_is_read_in_the_background(client, monkeypatch):
    queued = []
    monkeypatch.setattr(ocr, "enqueue", queued.append)  # run the job by hand
    h = signup(client)
    cid = new_chat(client, h)
    doc = upload(client, h, cid, [("scan.pdf", make_scanned_pdf(2))]).json()["added"][0]
    assert doc["ocr_pending"] == doc["ocr_total"] == 2 and queued == [doc["id"]]
    assert client.post(f"/api/chats/{cid}/messages", headers=h, json={"message": "chlorophyll"}).status_code == 409

    replies = iter(["Chlorophyll absorbs light in plants."])

    def read_once(_jpeg):
        try:
            return next(replies)
        except StopIteration:
            raise ocr.OcrError("Groq rate limit reached. Try again later.") from None

    monkeypatch.setattr(ocr, "read_image", read_once)
    ocr.process(doc["id"])
    got = client.get(f"/api/chats/{cid}", headers=h).json()["documents"][0]
    assert got["ocr_pending"] == 1 and "rate limit" in got["ocr_error"]
    ev = events(client.post(f"/api/chats/{cid}/messages", headers=h, json={"message": "chlorophyll"}))
    assert ev[0]["sources"][0]["page"] == 1  # pages read so far are already searchable

    monkeypatch.setattr(ocr, "read_image", lambda _jpeg: "The Roman Empire fell in 476 AD.")
    assert client.post(f"/api/chats/{cid}/documents/{doc['id']}/ocr", headers=h).status_code == 200
    ocr.process(doc["id"])
    got = client.get(f"/api/chats/{cid}", headers=h).json()["documents"][0]
    assert got["ocr_pending"] == 0 and got["ocr_error"] is None
    ev = events(client.post(f"/api/chats/{cid}/messages", headers=h, json={"message": "Roman Empire"}))
    assert ev[0]["sources"][0]["page"] == 2
