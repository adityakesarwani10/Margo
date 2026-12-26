import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import Icon from "./Icon";
import type { PageRef, Quiz, QuizMeta } from "../types";
import { dateTime } from "../time";

interface Props {
  chatId: string;
  hasDocs: boolean;
  blocked: string | null;
  docIds?: string[];
  initialAsked: number;
  onOpenPage: (p: PageRef) => void;
}

export default function QuizPanel({ chatId, hasDocs, blocked, docIds, initialAsked, onOpenPage }: Props) {
  const [num, setNum] = useState(5);
  const [difficulty, setDifficulty] = useState("medium");
  const [topic, setTopic] = useState("");
  const [focus, setFocus] = useState<"mixed" | "important">("important");
  const [askedSoFar, setAskedSoFar] = useState(initialAsked);
  const [quiz, setQuiz] = useState<Quiz | null>(null);
  const [past, setPast] = useState<QuizMeta[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const top = useRef<HTMLDivElement>(null);

  const loadPast = () => api.listQuizzes(chatId).then((r) => setPast(r.quizzes)).catch(() => {});
  useEffect(() => {
    loadPast();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chatId]);

  async function generate() {
    setLoading(true);
    setError(null);
    try {
      const q = await api.createQuiz(chatId, { num_questions: num, difficulty, focus, topic: topic.trim() || undefined, doc_ids: docIds });
      setQuiz(q);
      setAskedSoFar(q.questions_asked_so_far ?? askedSoFar);
      loadPast();
      top.current?.scrollIntoView({ behavior: "smooth" });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  async function openQuiz(id: string) {
    setError(null);
    try {
      setQuiz(await api.getQuiz(id));
      top.current?.scrollIntoView({ behavior: "smooth" });
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function saveAnswers(answers: (number | null)[]) {
    if (!quiz) return;
    setQuiz({ ...quiz, answers }); // instant feedback; the server confirms the score
    try {
      const saved = await api.saveAnswers(quiz.id, answers);
      setQuiz((q) => (q && q.id === saved.id ? { ...q, ...saved } : q));
      setPast((p) => p.map((x) => (x.id === saved.id ? { ...x, score: saved.score, answered: saved.answered, completed: saved.completed } : x)));
    } catch (e) {
      setError(`Your answer wasn't saved: ${(e as Error).message}`);
    }
  }

  async function removeQuiz(id: string) {
    await api.deleteQuiz(id);
    setPast((p) => p.filter((x) => x.id !== id));
    if (quiz?.id === id) setQuiz(null);
  }

  async function forget() {
    await api.resetQuizMemory(chatId);
    setAskedSoFar(0);
  }

  const answered = quiz ? quiz.answers.filter((a) => a !== null).length : 0;
  const score = quiz ? quiz.questions.filter((q, i) => quiz.answers[i] === q.correct_index).length : 0;
  const finished = quiz && answered === quiz.questions.length;

  return (
    <div className="scroll">
      <div ref={top} />
      <section className="card settings">
        <div className="card-head">
          <span className="tile"><Icon name="quiz" size={22} /></span>
          <div>
            <h2>Make a quiz</h2>
            <p className="muted">Test yourself on what matters in your PDFs.</p>
          </div>
        </div>
        <div className="focus">
          <button className={`mode ${focus === "important" ? "on" : ""}`} onClick={() => setFocus("important")}>
            <strong>Most important</strong>
            <span>Exam-likely questions on the key concepts, definitions and ideas the PDF repeats</span>
          </button>
          <button className={`mode ${focus === "mixed" ? "on" : ""}`} onClick={() => setFocus("mixed")}>
            <strong>Mixed</strong>
            <span>Questions spread across the whole document</span>
          </button>
        </div>
        <div className="row">
          <label>
            Questions
            <input type="number" min={1} max={20} value={num} onChange={(e) => setNum(Math.max(1, Math.min(20, Number(e.target.value) || 1)))} />
          </label>
          <label>
            Difficulty
            <div className="seg">
              {["easy", "medium", "hard"].map((d) => (
                <button key={d} className={difficulty === d ? "on" : ""} onClick={() => setDifficulty(d)}>
                  {d}
                </button>
              ))}
            </div>
          </label>
          <label className="grow">
            <span>
              Topic <span className="muted">(optional)</span>
            </span>
            <input value={topic} placeholder="e.g. chapter 3, photosynthesis…" onChange={(e) => setTopic(e.target.value)} />
          </label>
        </div>
        <button className="primary" disabled={!hasDocs || loading || !!blocked} onClick={generate}>
          {loading ? "Writing questions…" : quiz ? "New quiz" : "Generate quiz"}
        </button>
        {!hasDocs && <p className="muted">Add a PDF to this chat first.</p>}
        {hasDocs && blocked && <p className="muted">{blocked}</p>}
        {askedSoFar > 0 && (
          <p className="muted memory">
            New quizzes won't repeat the {askedSoFar} question{askedSoFar > 1 ? "s" : ""} you've already had in this chat.{" "}
            <button className="link" onClick={forget}>Start over</button>
          </p>
        )}
        {error && <p className="notice error">{error}</p>}
      </section>

      {quiz && (
        <>
          {quiz.notice && <p className="notice info">{quiz.notice}</p>}
          {quiz.key_terms.length > 0 && (
            <div className="terms">
              <span className="muted">Key concepts in this PDF:</span>
              {quiz.key_terms.slice(0, 12).map((t) => (
                <span key={t} className="term">{t}</span>
              ))}
            </div>
          )}
          <div className="scorebar">
            <span>
              {dateTime(quiz.created_at)}, {answered}/{quiz.questions.length} answered
            </span>
            <span className="score">Score: {score}</span>
          </div>

          {quiz.questions.map((q, qi) => {
            const picked = quiz.answers[qi];
            return (
              <section key={qi} className="card question">
                <h3>
                  <span className="qnum">{qi + 1}</span>
                  {q.question}
                </h3>
                <div className="options">
                  {q.options.map((opt, oi) => {
                    let cls = "option";
                    if (picked !== null) {
                      if (oi === q.correct_index) cls += " correct";
                      else if (oi === picked) cls += " wrong";
                      else cls += " dim";
                    }
                    return (
                      <button key={oi} className={cls} disabled={picked !== null} onClick={() => saveAnswers(quiz.answers.map((v, i) => (i === qi ? oi : v)))}>
                        <span className="letter">{"ABCD"[oi]}</span>
                        {opt}
                      </button>
                    );
                  })}
                </div>
                {picked !== null && (
                  <div className={`explain ${picked === q.correct_index ? "ok" : "no"}`}>
                    <strong>{picked === q.correct_index ? "Correct." : `Not quite. The answer is ${"ABCD"[q.correct_index]}.`}</strong>{" "}
                    {q.explanation}
                    {q.source && (
                      <button className="link" onClick={() => onOpenPage(q.source!)}>
                        {q.source.doc_name}, p. {q.source.page}
                      </button>
                    )}
                  </div>
                )}
              </section>
            );
          })}

          {finished && (
            <section className="card result">
              <h2>
                You scored {score} / {quiz.questions.length}
              </h2>
              <p className="muted">
                {score === quiz.questions.length ? "Perfect. Try a harder level?" : "Review the explanations above, then try a new quiz."}
              </p>
              <div className="row">
                <button className="ghost" onClick={() => saveAnswers(quiz.questions.map(() => null))}>Retry this quiz</button>
                <button className="primary" onClick={generate} disabled={loading || !!blocked}>New quiz</button>
              </div>
            </section>
          )}
        </>
      )}

      {past.length > 0 && (
        <section className="card history-card">
          <h2>Past quizzes</h2>
          <ul className="loglist">
            {past.map((p) => (
              <li key={p.id} className={quiz?.id === p.id ? "on" : ""}>
                <button className="logopen" onClick={() => openQuiz(p.id)}>
                  <span className={`scorepill ${p.completed ? (p.score / p.num_questions >= 0.7 ? "good" : "low") : "open"}`}>
                    {p.completed ? `${p.score}/${p.num_questions}` : `${p.answered}/${p.num_questions}`}
                  </span>
                  <span className="logtext">
                    <strong>
                      {p.focus === "important" ? "Most important" : "Mixed"}, {p.difficulty}
                      {p.topic ? `: ${p.topic}` : ""}
                    </strong>
                    <span className="muted">
                      {dateTime(p.created_at)}
                      {!p.completed && ", in progress"}
                    </span>
                  </span>
                </button>
                <button className="icon" title="Delete quiz" aria-label="Delete quiz" onClick={() => removeQuiz(p.id)}>×</button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
