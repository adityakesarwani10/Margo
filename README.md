# chat-with-pdf

Log in, add PDFs, and:

- **Chat** with them. Answers are grounded in your documents with clickable page citations `[1]`. Click one to read the page it came from.
- **Outside knowledge only when it's really needed.** If your PDFs can't answer a related question, the AI may add general knowledge, always in a separate, clearly labelled *Outside knowledge* box. Turn the switch off to use your PDFs only.
- **Quiz** yourself with multiple-choice questions (1–20, easy / medium / hard, optional topic).
  - **Most important** mode asks exam-likely questions about the key concepts, definitions and ideas the PDF repeats. **Mixed** mode spreads questions across the whole document.
  - **Every quiz is new.** The app remembers what it has already asked in each chat. Each new quiz uses passages it hasn't used yet and never repeats earlier questions. *Start over* clears this memory.
- **Summaries & notes**: a summary, key points or study notes, with copy and Markdown download.
- **Everything is saved to your account**: every chat with its PDFs and full message history, every quiz with your answers and score, and every summary. Reopen any of them from the sidebar.
- Light and dark themes, which follow your system setting until you choose one.

Stack: **FastAPI** (Python) + **React/Vite/TypeScript**, **MongoDB Atlas** for storage, **Groq** as the LLM.

```
chat-with-pdf/
├── backend/
│   ├── app/
│   │   ├── main.py            # API routes (auth, chats, documents, messages, quizzes, summaries)
│   │   ├── auth.py            # email + password accounts: bcrypt hashing, JWT login tokens
│   │   ├── db.py              # MongoDB connection, indexes, GridFS storage for PDF files
│   │   ├── store.py           # loads a chat from MongoDB, caching its search index
│   │   ├── services.py        # chat / quiz / summary logic
│   │   ├── pdf_processing.py  # text extraction + page-aware chunking
│   │   ├── retrieval.py       # BM25+ keyword search, importance ranking for quizzes
│   │   ├── llm.py             # Groq client wrapper
│   │   ├── prompts.py         # all prompts in one place
│   │   └── config.py          # settings from .env
│   ├── tests/test_api.py      # end-to-end tests with a fake LLM and an in-memory MongoDB
│   ├── requirements.txt
│   └── .env.example
└── frontend/
    ├── src/
    │   ├── App.tsx            # login gate, chat list, open chat
    │   ├── api.ts             # API client: auth token, streaming chat
    │   └── components/        # AuthScreen, Sidebar, DocBar, ChatPanel, QuizPanel, SummaryPanel, …
    └── package.json
```

## 1. Set up MongoDB Atlas (free)

1. Sign in at <https://cloud.mongodb.com> and create a free **M0** cluster.
2. **Database Access** → *Add New Database User*. Pick a username and password and give it *Read and write to any database*.
3. **Network Access** → *Add IP Address* → *Add Current IP Address*. For quick local testing you can use `0.0.0.0/0` (allow from anywhere), but don't leave that on for a real deployment.
4. **Database** → *Connect* → *Drivers* → *Python*, then copy the connection string. It looks like:
   `mongodb+srv://myuser:<password>@cluster0.abcde.mongodb.net/?retryWrites=true&w=majority`
   Replace `<password>` with the user's password. If the password contains `@ : / ? # %`, URL-encode it (for example `@` becomes `%40`).

The app creates its database (`chat_with_pdf`), collections and indexes on first use.

## 2. Run it locally

You need **Python 3.10+**, **Node 18+** and a free **Groq API key** from <https://console.groq.com/keys>.

### Backend (terminal 1)

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
```

Edit `backend/.env` and set:

```
GROQ_API_KEY=...
MONGODB_URI=mongodb+srv://...      # from step 1
JWT_SECRET=...                     # any long random string, see below
```

To generate a `JWT_SECRET`: `python -c "import secrets; print(secrets.token_urlsafe(48))"`

Then start the server:

```bash
uvicorn app.main:app --reload --port 8000
```

Open <http://localhost:8000/api/health>. You should see `"api_key_set": true` and `"database": "connected"`.

### Frontend (terminal 2)

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173>, create an account, and add a PDF.

### Tests

```bash
cd backend && pytest -q
```

The tests use a fake LLM and an in-memory MongoDB (`mongomock`), so they need no API key, Atlas cluster or internet connection.

## Configuration (`backend/.env`)

| Variable | Default | What it does |
|---|---|---|
| `GROQ_API_KEY` | — | Required. |
| `GROQ_MODEL` | `llama-3.3-70b-versatile` | Any chat model from <https://console.groq.com/docs/models>. |
| `MONGODB_URI` | — | Required. Your Atlas connection string. |
| `MONGODB_DB` | `chat_with_pdf` | Database name. |
| `JWT_SECRET` | — | Signs login tokens. **Set it.** Without it, a temporary secret is used and everyone is logged out whenever the server restarts. |
| `JWT_EXPIRE_DAYS` | `7` | How long a login lasts. |
| `CORS_ORIGINS` | `http://localhost:5173` | Origins allowed to call the API (comma-separated). |
| `MAX_FILE_MB` / `MAX_FILES_PER_SESSION` | `25` / `10` | Upload limits (the second is per chat). |
| `CHUNK_CHARS` / `CHUNK_OVERLAP` / `TOP_K` | `1200` / `200` / `6` | Retrieval tuning. |

## What gets stored

| Collection | Contents |
|---|---|
| `users` | email, name, bcrypt password hash (never the password itself), created date |
| `chats` | title, owner, PDF count, timestamps, quiz memory (questions already asked, passages already used) |
| `documents` | PDF name, page count and the extracted text of every page |
| `pdfs.files` / `pdfs.chunks` | the original PDF files (GridFS), so you can download them again |
| `messages` | every question and answer, with its sources, the outside-knowledge flag, and whether it errored or was stopped |
| `quizzes` | questions, your answers, score, completed or not, settings, key concepts |
| `summaries` | generated summaries and notes, with the PDFs they cover |

Every request checks that the chat, quiz or summary belongs to the logged-in user, so users can only see their own data. Deleting a chat deletes its PDFs, messages, quizzes and notes.

Atlas's free M0 tier holds 512 MB, which is roughly a few hundred typical PDFs, depending on their size.

## How it works

1. **Upload**: `pypdf` extracts text page by page. The original file goes to GridFS and the page texts go to `documents`. Each page is split into overlapping ~1,200-character chunks that never cross page boundaries, so every chunk maps to exactly one page for citations. Chunks are rebuilt in memory when a chat is opened and cached until its PDFs change.
2. **Retrieve**: questions are matched against chunks with BM25+ keyword search (Groq has no embeddings API, and BM25 needs no model download). Short follow-ups like "why?" borrow words from your previous question.
3. **Answer**: the best chunks go to Groq as numbered sources, together with the last few messages of the saved conversation. The prompt requires a citation for every claim, and allows outside knowledge only as a last resort, in a paragraph that starts with **Outside knowledge:**. The answer streams back token by token and is saved when it finishes, or when you press Stop.
4. **Quiz**: *Most important* ranks passages by recurring concepts (terms on several pages, ignoring headers and footers) and emphasis cues ("is defined as", "important", "types of"), and always includes the best passages not used yet. Earlier questions are sent with an instruction not to repeat them. Answers are saved as you click, so the score is kept even if you leave halfway.
5. **Summaries**: pages are grouped into sections. Each section is summarized, then the notes are combined. Very long documents are sampled evenly to stay within Groq's rate limits, and the app tells you when that happens.

## Troubleshooting

- **`/api/health` shows `"database": "error: ServerSelectionTimeoutError"`**: Atlas can't be reached. Check *Network Access* allows your current IP (it changes on many home connections), and that the username and password in `MONGODB_URI` are right.
- **"MONGODB_URI is not set"**: the key is missing from `backend/.env`, or the server wasn't restarted after you edited it.
- **Everyone gets logged out after a restart**: set `JWT_SECRET` in `.env`.
- **Scanned PDFs** (images with no text layer) are rejected. Run OCR on them first (for example `ocrmypdf in.pdf out.pdf`).

## Before putting it on the internet

This is ready for personal use or a small group. For a public deployment, also:

- serve the API over **HTTPS** and set `CORS_ORIGINS` to your real frontend URL;
- add **rate limiting** on `/api/auth/login` and `/api/auth/signup` (for example with `slowapi`);
- consider **email verification** and **password reset**, which aren't included;
- restrict Atlas *Network Access* to your server's IP.

## Production build

```bash
cd frontend && npm run build      # outputs frontend/dist
```

Serve `frontend/dist` from any static host. Set `VITE_API_URL` to the backend's URL before building.
