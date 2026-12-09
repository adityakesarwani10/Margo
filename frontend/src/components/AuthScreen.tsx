import { useState } from "react";
import { api } from "../api";
import type { User } from "../types";
import ThemeToggle from "./ThemeToggle";
import Logo from "./Logo";

export default function AuthScreen({ onAuthed }: { onAuthed: (token: string, user: User) => void }) {
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const signup = mode === "signup";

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
      <div className="auth-top">
        <div className="brand">
          <Logo />
          <h1>chat-with-pdf</h1>
        </div>
        <ThemeToggle compact />
      </div>

      <div className="auth-body">
        <section className="auth-pitch" aria-hidden>
          <div className="sheet">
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
          <h2>Your PDFs, your questions, your quiz scores. All saved.</h2>
          <p>Log in to pick up any chat where you left it.</p>
        </section>

        <form className="auth-card" onSubmit={submit} noValidate>
          <h2>{signup ? "Create your account" : "Log in"}</h2>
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
            <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" autoFocus />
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

          <button className="primary wide" type="submit" disabled={busy || !email || !password}>
            {busy ? (signup ? "Creating account…" : "Logging in…") : signup ? "Create account" : "Log in"}
          </button>
        </form>
      </div>
    </div>
  );
}
