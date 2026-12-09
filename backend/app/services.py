"""Chat, quiz and summary logic. Kept free of FastAPI so it can be tested directly."""

from __future__ import annotations

import json
import random
import re
from typing import Iterator

from . import prompts
from .config import get_settings
from .llm import LLM, LLMError
from .pdf_processing import Chunk
from .retrieval import fit_to_budget, format_context, importance_ranking, spread_pick, tokenize
from .store import Session


def _source_payload(chunks: list[Chunk]) -> list[dict]:
    return [
        {
            "id": i + 1,
            "doc_id": c.doc_id,
            "doc_name": c.doc_name,
            "page": c.page,
            "snippet": c.text[:280] + ("…" if len(c.text) > 280 else ""),
        }
        for i, c in enumerate(chunks)
    ]


def _doc_filter(session: Session, doc_ids: list[str] | None) -> set[str] | None:
    if not doc_ids:
        return None
    valid = {d for d in doc_ids if d in session.documents}
    return valid or None


# ---------------------------------------------------------------- chat

def retrieve_for_chat(session: Session, question: str, doc_ids: set[str] | None) -> list[Chunk]:
    s = get_settings()
    query = question
    # Short follow-ups ("why?", "explain more") borrow the previous question's words for retrieval.
    if len(tokenize(question)) < 4:
        prev = [m["content"] for m in session.history if m["role"] == "user"]
        if prev:
            query = f"{prev[-1]} {question}"

    hits = session.index.search(query, s.top_k, doc_ids)

    # Broad questions ("what is this PDF about?") match few keywords: add each document's opening.
    if not hits:
        seen = {c.id for c in hits}
        for doc in session.documents.values():
            if doc_ids and doc.id not in doc_ids:
                continue
            for c in doc.chunks[:2]:
                if c.id not in seen:
                    hits.append(c)
                    seen.add(c.id)
    return fit_to_budget(hits, s.context_char_budget)


def chat_stream(session: Session, llm: LLM, question: str, doc_ids: list[str] | None,
                allow_outside: bool) -> Iterator[str]:
    """Yields NDJSON lines: sources, then token deltas, then done (or error)."""
    def event(**kw) -> str:
        return json.dumps(kw, ensure_ascii=False) + "\n"

    chunks = retrieve_for_chat(session, question, _doc_filter(session, doc_ids))
    yield event(type="sources", sources=_source_payload(chunks))

    system = prompts.CHAT_ALLOW_OUTSIDE if allow_outside else prompts.CHAT_STRICT
    context = format_context(chunks) if chunks else prompts.NO_CONTEXT_NOTE
    messages = [{"role": "system", "content": system}, *session.history,
                {"role": "user", "content": f"{context}\n\nQuestion: {question}"}]

    answer = []
    try:
        for delta in llm.stream(messages, max_tokens=1500):
            answer.append(delta)
            yield event(type="token", text=delta)
    except LLMError as exc:
        yield event(type="error", message=str(exc))
        return

    full = "".join(answer)
    with session.lock:
        session.add_history("user", question)
        session.add_history("assistant", full)
    yield event(type="done", used_outside_knowledge=prompts.OUTSIDE_MARKER in full)


# ---------------------------------------------------------------- quiz

def _parse_json(text: str) -> dict:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise
        return json.loads(m.group(0))


MAX_SEEN_QUESTIONS = 60


def _select_quiz_chunks(session: Session, num_questions: int, focus: str, topic: str | None,
                        filt: set[str] | None, avoid_repeats: bool, rng: random.Random
                        ) -> tuple[list[Chunk], list[str], bool]:
    """Returns (chunks, key_terms, cycled). `cycled` is True when every candidate passage had already
    been used, so the quiz had to go back over material from earlier quizzes."""
    target = max(6, min(num_questions + 2, 14))
    pool = [c for c in session.index.chunks if not filt or c.doc_id in filt]
    key_terms: list[str] = []

    if topic:
        cands = session.index.search(topic, target * 3, filt)
        if not cands:
            raise LLMError(f'Nothing in the selected documents matches "{topic}". Try another topic.')
    elif focus == "important":
        ranked, key_terms = importance_ranking(pool)
        cands = ranked[: max(target * 3, len(ranked) // 3)]  # the top third of the document, at least
    else:
        cands = pool

    used = session.quiz_used_chunks if avoid_repeats else set()
    fresh = [c for c in cands if c.id not in used]
    cycled = avoid_repeats and len(fresh) < min(3, len(cands))
    if cycled:
        fresh = cands  # everything was covered: start a new round over the same material

    if topic or focus == "important":
        # Always take the best unused passages, then vary the rest so each quiz differs.
        # (Used passages drop out next time, so the next quiz moves down to the next-most-important.)
        must = fresh[: target // 2 + 1]
        rest = fresh[len(must): target * 2]
        chosen = must + sorted(rng.sample(rest, min(target - len(must), len(rest))), key=fresh.index)
    else:
        chosen = spread_pick(fresh, target, rng)
    return chosen, key_terms, cycled


def make_quiz(session: Session, llm: LLM, num_questions: int, difficulty: str,
              topic: str | None, doc_ids: list[str] | None, focus: str = "mixed",
              avoid_repeats: bool = True, seed: int | None = None) -> dict:
    s = get_settings()
    filt = _doc_filter(session, doc_ids)
    topic = topic.strip() if topic and topic.strip() else None
    rng = random.Random(seed)

    chunks, key_terms, cycled = _select_quiz_chunks(session, num_questions, focus, topic, filt, avoid_repeats, rng)
    chunks = fit_to_budget(chunks, s.context_char_budget)
    if not chunks:
        raise LLMError("Upload a PDF with readable text first.")

    parts = [
        format_context(chunks),
        f"Write {num_questions} questions.",
        prompts.DIFFICULTY_HINTS.get(difficulty, prompts.DIFFICULTY_HINTS["medium"]),
        prompts.FOCUS_IMPORTANT if focus == "important" else prompts.FOCUS_MIXED,
    ]
    if key_terms:
        parts.append("Concepts that recur across the document (prioritize these): " + ", ".join(key_terms))
    if topic:
        parts.append(f"Topic to focus on: {topic}")
    if avoid_repeats and session.quiz_seen_questions:
        recent = session.quiz_seen_questions[-40:]
        parts.append(prompts.AVOID_REPEATS.format(items="\n".join(f"- {q[:160]}" for q in recent)))

    raw = llm.complete(
        [{"role": "system", "content": prompts.QUIZ_SYSTEM}, {"role": "user", "content": "\n\n".join(parts)}],
        json_mode=True, max_tokens=min(400 * num_questions + 300, 7000), temperature=0.7,
    )
    try:
        data = _parse_json(raw)
    except json.JSONDecodeError as exc:
        raise LLMError("The model returned an unreadable quiz. Please try again.") from exc

    questions = []
    for q in data.get("questions", []):
        opts = q.get("options")
        idx = q.get("correct_index")
        if not (isinstance(q.get("question"), str) and isinstance(opts, list) and len(opts) == 4
                and isinstance(idx, int) and 0 <= idx < 4):
            continue
        sid = q.get("source_id")
        src = chunks[sid - 1] if isinstance(sid, int) and 1 <= sid <= len(chunks) else None
        questions.append({
            "question": q["question"].strip(),
            "options": [str(o).strip() for o in opts],
            "correct_index": idx,
            "explanation": str(q.get("explanation", "")).strip(),
            "source": {"doc_id": src.doc_id, "doc_name": src.doc_name, "page": src.page} if src else None,
        })
        if len(questions) >= num_questions:
            break

    if not questions:
        raise LLMError("The model didn't produce valid questions. Please try again.")

    with session.lock:
        if cycled:
            session.quiz_used_chunks.difference_update(c.id for c in chunks)
        session.quiz_used_chunks.update(c.id for c in chunks)
        session.quiz_seen_questions.extend(q["question"] for q in questions)
        del session.quiz_seen_questions[:-MAX_SEEN_QUESTIONS]

    notice = None
    if cycled:
        notice = ("You've been quizzed on all of this material already, so some questions may cover "
                  "familiar ideas, though they won't repeat earlier questions word for word.")
    return {"difficulty": difficulty, "topic": topic, "focus": focus, "key_terms": key_terms,
            "questions": questions, "notice": notice,
            "questions_asked_so_far": len(session.quiz_seen_questions)}


# ---------------------------------------------------------------- summary

def _page_groups(session: Session, doc_ids: set[str] | None, group_chars: int) -> list[str]:
    groups, cur, size = [], [], 0
    for doc in session.documents.values():
        if doc_ids and doc.id not in doc_ids:
            continue
        for p in doc.pages:
            if not p.text:
                continue
            block = f"[{doc.name}, p. {p.number}]\n{p.text}"
            if size + len(block) > group_chars and cur:
                groups.append("\n\n".join(cur))
                cur, size = [], 0
            cur.append(block[:group_chars])
            size += min(len(block), group_chars)
    if cur:
        groups.append("\n\n".join(cur))
    return groups


def make_summary(session: Session, llm: LLM, mode: str, doc_ids: list[str] | None) -> dict:
    s = get_settings()
    filt = _doc_filter(session, doc_ids)
    groups = _page_groups(session, filt, s.summary_group_chars)
    if not groups:
        raise LLMError("Upload a PDF with readable text first.")

    total = len(groups)
    if total > s.summary_max_groups:  # very long documents: sample evenly to stay within rate limits
        step = total / s.summary_max_groups
        groups = [groups[int(i * step)] for i in range(s.summary_max_groups)]

    instruction = prompts.SUMMARY_MODES.get(mode, prompts.SUMMARY_MODES["summary"])
    names = [d.name for d in session.documents.values() if not filt or d.id in filt]
    header = "Documents: " + ", ".join(names)

    if len(groups) == 1:
        material = groups[0]
    else:
        notes = []
        for g in groups:
            notes.append(llm.complete(
                [{"role": "system", "content": prompts.SUMMARY_MAP_SYSTEM}, {"role": "user", "content": g}],
                max_tokens=700,
            ))
        material = "\n\n---\n\n".join(notes)

    text = llm.complete(
        [{"role": "system", "content": prompts.SUMMARY_REDUCE_SYSTEM},
         {"role": "user", "content": f"{header}\n\n{material}\n\n{instruction}"}],
        max_tokens=2000,
    )
    return {
        "mode": mode,
        "content": text,
        "coverage": {"parts_read": len(groups), "parts_total": total},
    }
