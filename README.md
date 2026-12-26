<div align="center">

# Margo

**Talk to your PDFs. Quiz yourself on what matters. Keep every answer, score and note.**

An AI study partner that answers from *your* documents with page citations, writes exam-style quizzes that never repeat, and turns long PDFs into summaries and study notes.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![MongoDB Atlas](https://img.shields.io/badge/MongoDB-Atlas-47A248?logo=mongodb&logoColor=white)
![Groq](https://img.shields.io/badge/LLM-Groq-F55036)

<img src="docs/screenshots/chat-light.png" alt="Chatting with a PDF: an answer with a highlighted citation and a labelled outside-knowledge box" width="900" />

</div>

---

## Contents

- [Features](#features)
- [Screenshots](#screenshots)
- [How it works](#how-it-works)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [Project structure](#project-structure)
- [API reference](#api-reference)
- [Data model](#data-model)
- [Testing](#testing)
- [Troubleshooting](#troubleshooting)
- [Deploying](#deploying)
- [Roadmap](#roadmap)

---

## Features

### 💬 Chat with your documents
- **Answers come from your PDFs.** Every claim is followed by a citation chip like `[1]`. Click it to read the exact page it came from.
- **Outside knowledge only when it's really needed.** If your PDFs can't answer a related question, the AI may add general knowledge, always in a separate, clearly labelled *Outside knowledge* box, never mixed in with cited text. One switch turns it off completely.
- **Several PDFs per chat.** Ask across all of them, or click a PDF to focus on it.
- **Streaming replies** with a Stop button. Follow-up questions like "why?" or "explain more" keep the context.

### 📝 Quizzes that teach
- **Most important** mode asks exam-likely questions about the concepts, definitions and ideas the document repeats and emphasises, and shows you those key concepts.
- **Mixed** mode spreads questions across the whole document.
- **Never the same quiz twice.** The app remembers what it has asked in each chat, moves on to material you haven't been tested on, and never repeats a question.
- Easy, medium or hard; 1–20 questions; optional topic. Each answer is explained and linked to its source page.

### 📚 Summaries and study notes
- A **summary**, **key points** or structured **study notes** with key terms in bold.
- Long documents are handled section by section. Copy the result or download it as Markdown.

### 🔐 Accounts and saved history
- Email and password login. Passwords are hashed with bcrypt, and sessions use signed JWTs.
- **Everything is saved:** each chat with its PDFs and full message history, every quiz with your answers and score, and every summary.
- Rename, search and delete chats. Download your original PDFs again any time.

### 🎨 Designed for studying
- A highlighter theme: anything that comes from your PDF looks marked with a highlighter.
- **Light and dark mode.** It follows your system setting until you choose, then remembers your choice.
- Readable fonts (Atkinson Hyperlegible for body text), bundled so it works offline. Responsive down to mobile, keyboard accessible, and it respects reduced-motion settings.

---

## Screenshots

| Log in | Dark mode |
|---|---|
| <img src="docs/screenshots/login.png" alt="Login screen" width="440" /> | <img src="docs/screenshots/chat-dark.png" alt="Chat in dark mode" width="440" /> |

| Quizzes with saved scores |
|---|
| <img src="docs/screenshots/quiz.png" alt="Quiz with explanations and a list of past quizzes with scores" width="880" /> |

---

## How it works

```mermaid
flowchart LR
    U[Browser<br/>React + Vite] -- JWT --> API[FastAPI]
    API --> P[pypdf<br/>page text]
    P --> C[Page-aware chunks]
    C --> R[BM25+ search<br/>+ importance ranking]
    R --> L[Groq LLM]
    L -- streamed answer<br/>with citations --> U
    API <--> M[(MongoDB Atlas<br/>users, chats, messages,<br/>quizzes, summaries)]
    API <--> G[(GridFS<br/>original PDFs)]
```

1. **Upload.** `pypdf` extracts text page by page. Pages that are only images (scans) are rendered and read in the background by a Groq vision model (`GROQ_VISION_MODEL`), so the page images are sent to Groq. The original file is stored in GridFS and the page text in MongoDB. Each page is split into overlapping chunks of about 1,200 characters that never cross a page boundary, so every chunk maps to exactly one page for citations.
2. **Retrieve.** Questions are matched against chunks with **BM25+** keyword search. Groq has no embeddings API, and BM25 needs no model download. Short follow-ups borrow words from your previous question. Search indexes are cached per chat and rebuilt only when its PDFs change.
3. **Answer.** The best chunks go to Groq as numbered sources, together with recent conversation history. The prompt requires a citation for every claim and allows outside knowledge only as a labelled last resort. The answer streams back and is saved when it finishes, or when you press Stop.
4. **Quiz.** *Most important* ranks passages by **recurring concepts**, meaning terms that appear on many pages, with repeated headers and footers ignored, plus **emphasis cues** such as "is defined as", "important" and "types of". It always includes the best passages not used yet, and earlier questions are sent with an instruction not to repeat them. Groq's JSON mode returns the quiz, and every question is validated before you see it.
5. **Summarise.** Pages are grouped into sections. Each section is condensed, then the notes are combined into the final output. Very long documents are sampled evenly to stay within rate limits, and the app tells you when it does this.

---

## Quick start

### Prerequisites

| Tool | Version | Get it |
|---|---|---|
| Python | 3.10 or newer | <https://www.python.org> (Ubuntu/Debian: `sudo apt install python3 python3-venv`) |
| Node.js | 18 or newer | <https://nodejs.org> or `nvm` |
| Groq API key | free | <https://console.groq.com/keys> |
| MongoDB Atlas | free M0 cluster | <https://cloud.mongodb.com> |

### 1. Create the database (MongoDB Atlas)

1. Create a free **M0** cluster.
2. **Database Access** → *Add New Database User*. Choose a username and password, with *Read and write to any database*.
3. **Network Access** → *Add Current IP Address*.
4. **Connect** → **Drivers and Client Libraries** → Driver **Python**, then copy the connection string. Replace `<db_password>` with your user's password. If the password contains `@ : / ? # %`, URL-encode it (for example `@` becomes `%40`).

The app creates its database, collections and indexes automatically on first run.

### 2. Run the backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                 # Windows: copy .env.example .env
```

Edit `backend/.env`:

```env
GROQ_API_KEY=gsk_...
MONGODB_URI=mongodb+srv://user:password@cluster0.xxxxx.mongodb.net/?retryWrites=true&w=majority
JWT_SECRET=<a long random string>
```

Generate a secret with `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`.

```bash
uvicorn app.main:app --reload --port 8000
```

✅ <http://localhost:8000/api/health> should show `"api_key_set": true` and `"database": "connected"`.
📖 Interactive API docs: <http://localhost:8000/docs>

### 3. Run the frontend (second terminal)

```bash
cd frontend
npm install
npm run dev
```

Open **<http://localhost:5173>**, create an account and add a PDF. 🎉

### Day-to-day

```bash
# terminal 1
cd backend && source .venv/bin/activate && uvicorn app.main:app --reload --port 8000
# terminal 2
cd frontend && npm run dev
```

---

## Configuration

All backend settings live in `backend/.env`.

| Variable | Default | Description |
|---|---|---|
| `GROQ_API_KEY` | — | **Required.** Your Groq API key. |
| `GROQ_MODEL` | `llama-3.3-70b-versatile` | Any chat model from [Groq's model list](https://console.groq.com/docs/models). |
| `MONGODB_URI` | — | **Required.** Atlas connection string. |
| `MONGODB_DB` | `chat_with_pdf` | Database name. |
| `JWT_SECRET` | — | **Set this.** Signs login tokens. If it's missing, a temporary secret is used and everyone is logged out on restart. |
| `JWT_EXPIRE_DAYS` | `7` | How long a login lasts. |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated origins allowed to call the API. |
| `MAX_FILE_MB` | `25` | Maximum size of one PDF. |
| `MAX_FILES_PER_SESSION` | `10` | Maximum PDFs per chat. |
| `CHUNK_CHARS` / `CHUNK_OVERLAP` | `1200` / `200` | Chunk size and overlap, in characters. |
| `TOP_K` | `6` | Passages sent to the model per question. |

The frontend needs no configuration in development: Vite forwards `/api` to `localhost:8000`. For production builds, set `VITE_API_URL` in `frontend/.env`.

---

## Project structure

```
chat-with-pdf/
├── backend/
│   ├── app/
│   │   ├── main.py            # API routes and ownership checks
│   │   ├── auth.py            # sign-up, login, bcrypt hashing, JWT
│   │   ├── db.py              # MongoDB connection, indexes, GridFS file store
│   │   ├── store.py           # loads a chat from the DB; caches its search index
│   │   ├── services.py        # chat streaming, quiz and summary logic
│   │   ├── retrieval.py       # BM25+ search, importance ranking, key concepts
│   │   ├── pdf_processing.py  # text extraction and page-aware chunking
│   │   ├── prompts.py         # every prompt, in one place
│   │   ├── llm.py             # Groq client wrapper with friendly errors
│   │   └── config.py          # settings from .env
│   ├── tests/test_api.py      # end-to-end tests (fake LLM + in-memory MongoDB)
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── App.tsx            # login gate, chat list, open chat
│   │   ├── api.ts             # typed API client, token handling, NDJSON streaming
│   │   ├── types.ts
│   │   ├── styles.css         # light and dark themes from one set of tokens
│   │   └── components/
│   │       ├── AuthScreen.tsx     # log in / sign up
│   │       ├── Sidebar.tsx        # chat history, account, theme
│   │       ├── DocBar.tsx         # PDFs in the open chat
│   │       ├── ChatPanel.tsx      # conversation and composer
│   │       ├── QuizPanel.tsx      # quiz builder, quiz, past scores
│   │       ├── SummaryPanel.tsx   # summaries and saved notes
│   │       ├── PageViewer.tsx     # cited-page reader
│   │       ├── Markdown.tsx       # citations and outside-knowledge rendering
│   │       └── ThemeToggle.tsx
│   ├── index.html
│   └── package.json
└── docs/screenshots/
```

---

## API reference

Every endpoint except health, sign-up and login needs an `Authorization: Bearer <token>` header. Users can only reach their own data; anything else returns `404`.

<details>
<summary><strong>Show all endpoints</strong></summary>

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/health` | Status of the model key and the database connection |
| `POST` | `/api/auth/signup` | Create an account → `{ token, user }` |
| `POST` | `/api/auth/login` | Log in → `{ token, user }` |
| `GET` | `/api/auth/me` | Current user |
| `GET` | `/api/chats` | List your chats (newest first) |
| `POST` | `/api/chats` | Create a chat |
| `GET` | `/api/chats/{id}` | Chat with its documents and messages |
| `PATCH` | `/api/chats/{id}` | Rename |
| `DELETE` | `/api/chats/{id}` | Delete the chat and everything in it |
| `POST` | `/api/chats/{id}/documents` | Upload PDFs (multipart, field `files`) |
| `DELETE` | `/api/chats/{id}/documents/{doc}` | Remove a PDF |
| `GET` | `/api/chats/{id}/documents/{doc}/pages/{n}` | Text of page *n* |
| `GET` | `/api/chats/{id}/documents/{doc}/file` | Download the original PDF |
| `POST` | `/api/chats/{id}/messages` | Ask a question. Streams NDJSON events: `sources`, `token`…, `done` or `error` |
| `DELETE` | `/api/chats/{id}/messages` | Clear the conversation |
| `POST` | `/api/chats/{id}/quizzes` | Generate and save a quiz |
| `GET` | `/api/chats/{id}/quizzes` | Past quizzes with scores |
| `POST` | `/api/chats/{id}/quiz-memory/reset` | Allow previously asked questions again |
| `GET` / `PATCH` / `DELETE` | `/api/quizzes/{id}` | Open, save answers (server scores them) or delete a quiz |
| `POST` | `/api/chats/{id}/summaries` | Generate and save a summary or notes |
| `GET` | `/api/chats/{id}/summaries` | Saved summaries |
| `GET` / `DELETE` | `/api/summaries/{id}` | Open or delete a summary |

</details>

---

## Data model

| Collection | What it holds |
|---|---|
| `users` | email (unique), name, **bcrypt hash** (never the password), created date |
| `chats` | title, owner, PDF count, timestamps, quiz memory (questions asked, passages used) |
| `documents` | file name, page count, extracted text of every page |
| `pdfs.files` / `pdfs.chunks` | original PDF files (GridFS) |
| `messages` | every question and answer with sources, outside-knowledge flag, error or stopped state |
| `quizzes` | questions, your answers, score, completion, settings, key concepts |
| `summaries` | generated summaries and notes, with the PDFs they cover |

Deleting a chat removes its PDFs, messages, quizzes and summaries. The free Atlas tier (512 MB) holds a few hundred typical PDFs.

---

## Testing

```bash
cd backend
pytest -q
```

The suite runs end to end against the real FastAPI app, with a **fake LLM** and an **in-memory MongoDB** (`mongomock`), so it needs no API key, cluster or internet. It covers sign-up and login rules, password hashing, data isolation between users, saved and reloaded chat history, citations, PDF download, quiz scoring, non-repeating quizzes, "most important" ranking, summaries, deletion cascades, and clear errors when configuration is missing.

Type-check and build the frontend with:

```bash
cd frontend && npm run build
```

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `"database": "error: ServerSelectionTimeoutError"` | Atlas can't be reached. Add your current IP under **Network Access** (home IPs change). |
| `"database": "error: OperationFailure"` | Wrong username or password in `MONGODB_URI`, or `<db_password>` was left in. |
| `"database": "not configured"` | `MONGODB_URI` is missing from `backend/.env`, or the server wasn't restarted after editing it. |
| "Can't reach the backend" in the browser | The backend isn't running on port 8000. |
| Everyone is logged out after a restart | Set `JWT_SECRET` in `.env`. |
| "Groq rate limit reached" | The free tier limits tokens per minute. Wait a moment, ask for fewer quiz questions, or lower `TOP_K`. |
| Scanned PDF is slow or shows "pages unread" | Scanned pages are read by a Groq vision model, a few per minute on the free tier. Press ↻ to continue after a rate limit. |
| `ensurepip is not available` (Linux) | `sudo apt install python3-venv` |
| `Address already in use` | An old server is still running: `pkill -f uvicorn` |

---

## Deploying

The app is ready for personal use or a small group. Before opening it to the public:

- [ ] Serve the API over **HTTPS**, and set `CORS_ORIGINS` to your frontend's URL
- [ ] Set a strong `JWT_SECRET` and keep `.env` out of version control (it's already in `.gitignore`)
- [ ] Add **rate limiting** to `/api/auth/login` and `/api/auth/signup` (for example `slowapi`)
- [ ] Restrict Atlas **Network Access** to your server's IP
- [ ] Consider **email verification** and **password reset**, which aren't included yet

Build the frontend with `npm run build` and serve `frontend/dist` from any static host. Set `VITE_API_URL` to the backend URL before building. Run the backend with, for example, `uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2` behind a reverse proxy.

---

## Roadmap

- [ ] Written exam questions with model answers
- [ ] A progress page with quiz scores across all chats
- [ ] Semantic (meaning-based) search alongside BM25
- [ ] Password reset and email verification
- [ ] Flashcards with spaced repetition

---

<div align="center">

Built with FastAPI, React and Groq. Questions or ideas? Open an issue.

</div>
