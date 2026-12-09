import { useState } from "react";
import type { ChatSummary, User } from "../types";
import { ago } from "../time";
import Logo from "./Logo";
import ThemeToggle from "./ThemeToggle";

interface Props {
  user: User;
  chats: ChatSummary[];
  currentId: string | null;
  loading: boolean;
  onSelect: (id: string) => void;
  onNew: () => void;
  onRename: (id: string, title: string) => Promise<void>;
  onDelete: (id: string) => Promise<void>;
  onLogout: () => void;
}

export default function Sidebar({ user, chats, currentId, loading, onSelect, onNew, onRename, onDelete, onLogout }: Props) {
  const [confirming, setConfirming] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [filter, setFilter] = useState("");

  const shown = filter.trim()
    ? chats.filter((c) => c.title.toLowerCase().includes(filter.trim().toLowerCase()))
    : chats;

  async function commitRename(id: string) {
    const t = draft.trim();
    setEditing(null);
    if (t && t !== chats.find((c) => c.id === id)?.title) await onRename(id, t);
  }

  return (
    <aside className="sidebar">
      <div className="brand">
        <Logo />
        <div>
          <h1>chat-with-pdf</h1>
          <p>Ask, quiz and summarize your documents</p>
        </div>
      </div>

      <button className="newchat" onClick={onNew}>
        <span aria-hidden>+</span> New chat
      </button>

      <nav className="history" aria-label="Your chats">
        <div className="history-head">
          <h2>Your chats</h2>
          {chats.length > 6 && (
            <input className="filter" placeholder="Search" value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Search chats" />
          )}
        </div>
        {loading && <p className="hint">Loading…</p>}
        {!loading && chats.length === 0 && <p className="hint">Your chats will appear here, with their PDFs, quizzes and notes.</p>}
        {!loading && chats.length > 0 && shown.length === 0 && <p className="hint">No chats match “{filter}”.</p>}

        <ul>
          {shown.map((c) => (
            <li key={c.id} className={`chatitem ${c.id === currentId ? "on" : ""}`}>
              {editing === c.id ? (
                <input
                  className="rename"
                  autoFocus
                  value={draft}
                  maxLength={120}
                  onChange={(e) => setDraft(e.target.value)}
                  onBlur={() => commitRename(c.id)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") commitRename(c.id);
                    if (e.key === "Escape") setEditing(null);
                  }}
                  aria-label="Chat name"
                />
              ) : confirming === c.id ? (
                <div className="confirm">
                  <span>Delete this chat, its PDFs, quizzes and notes?</span>
                  <div>
                    <button className="danger" onClick={() => { setConfirming(null); onDelete(c.id); }}>Delete</button>
                    <button className="ghost small" onClick={() => setConfirming(null)}>Cancel</button>
                  </div>
                </div>
              ) : (
                <>
                  <button className="chatlink" onClick={() => onSelect(c.id)} aria-current={c.id === currentId ? "page" : undefined}>
                    <span className="chattitle">{c.title}</span>
                    <span className="chatmeta">
                      {ago(c.updated_at)}
                      {c.doc_count > 0 && `, ${c.doc_count} PDF${c.doc_count > 1 ? "s" : ""}`}
                    </span>
                  </button>
                  <span className="chatactions">
                    <button className="icon" title="Rename" aria-label={`Rename ${c.title}`} onClick={() => { setDraft(c.title); setEditing(c.id); }}>
                      <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M12 20h9" /><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z" /></svg>
                    </button>
                    <button className="icon" title="Delete" aria-label={`Delete ${c.title}`} onClick={() => setConfirming(c.id)}>
                      <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M3 6h18" /><path d="M8 6V4h8v2" /><path d="M19 6l-1 14H6L5 6" /></svg>
                    </button>
                  </span>
                </>
              )}
            </li>
          ))}
        </ul>
      </nav>

      <div className="sidebar-foot">
        <div className="me">
          <span className="avatar" aria-hidden>{user.name.slice(0, 1).toUpperCase()}</span>
          <span className="me-text">
            <strong>{user.name}</strong>
            <span>{user.email}</span>
          </span>
        </div>
        <div className="foot-actions">
          <ThemeToggle compact />
          <button className="ghost small" onClick={onLogout}>Log out</button>
        </div>
      </div>
    </aside>
  );
}
