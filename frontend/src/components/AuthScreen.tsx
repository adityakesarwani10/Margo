import { useEffect, useState } from "react";
import { api } from "../api";
import type { User } from "../types";
import ThemeToggle from "./ThemeToggle";
import Logo from "./Logo";
import Icon, { type IconName } from "./Icon";

const FEATURES: { icon: IconName; text: string }[] = [
  { icon: "chat", text: "Answers with page citations" },
  { icon: "quiz", text: "Quizzes that keep score" },
  { icon: "notes", text: "Summaries and study notes" },
  { icon: "scan", text: "Reads scanned PDFs" },
];

export default function AuthScreen({ onAuthed }: { onAuthed: (token: string, user: User) => void }) {
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const signup = mode === "signup";
  const [slow, setSlow] = useState(false);

  // A sleeping free-tier server takes a while to wake; say so instead of looking stuck.
  useEffect(() => {
    if (!busy) return setSlow(false);
    const timer = setTimeout(() => setSlow(true), 4000);
    return () => clearTimeout(timer);
  }, [busy]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = signup
        ? await api.signup({ name: name.trim() || undefined, email, password })
        : await api.login({ email, password });
      onAuthed(r.token, r.user);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth">
        <section className="auth-pitch">
          <div className="brand">
            <Logo />
            <h1>margo</h1>
          </div>
          <h2>
            Your PDFs, your questions, your quiz scores.
          </h2>
          <div className="sheet" aria-hidden>
            <p className="sheet-line">Chapter 4: Cell transport</p>
            <p>
              <mark>Osmosis is the movement of water</mark> across a partially permeable membrane, from a dilute
              solution to a more concentrated one.
            </p>
            <p>
              Cells placed in a hypertonic solution lose water. <mark>Plant cells become flaccid</mark> and may
              plasmolyse.
            </p>
            <div className="sheet-ask">
              <span className="sheet-q">What happens to a plant cell in salty water?</span>
              <span className="sheet-a">
                It loses water by osmosis and becomes flaccid <span className="cite static">1</span>
              </span>
            </div>
          </div>
          <ul className="features">
            {FEATURES.map((f) => (
              <li key={f.text}>
                <Icon name={f.icon} size={16} />
                {f.text}
              </li>
            ))}
          </ul>
        </section>

        <div className="auth-side">
          <div className="auth-theme">
            <ThemeToggle compact />
          </div>
          <form className="auth-card" onSubmit={submit}>
            <h2>{signup ? "Create your account" : "Welcome back"}</h2>
            <p className="muted">
              {signup ? "Already have an account?" : "New here?"}{" "}
              <button type="button" className="link" onClick={() => { setMode(signup ? "login" : "signup"); setError(null); }}>
                {signup ? "Log in" : "Create an account"}
              </button>
            </p>

            {signup && (
              <label>
                Name <span className="muted">(optional)</span>
                <input value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" maxLength={80} />
              </label>
            )}
            <label>
              Email
              <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" placeholder="you@example.com" autoFocus />
            </label>
            <label>
              Password
              <div className="pw">
                <input
                  type={showPw ? "text" : "password"}
                  required
                  minLength={signup ? 8 : 1}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  autoComplete={signup ? "new-password" : "current-password"}
                />
                <button type="button" className="pw-toggle" onClick={() => setShowPw((v) => !v)} aria-label={showPw ? "Hide password" : "Show password"}>
                  {showPw ? "Hide" : "Show"}
                </button>
              </div>
              {signup && <span className="muted field-hint">At least 8 characters.</span>}
            </label>

            {error && <p className="notice error" role="alert">{error}</p>}

            <button className="primary wide" type="submit" disabled={busy}>
              {busy ? (signup ? "Creating account…" : "Logging in…") : signup ? "Create account" : "Log in"}
            </button>
            {slow && <p className="muted waking" role="status">Waking the server. The first request can take up to a minute.</p>}
          </form>
        </div>
    </div>
  );
}
