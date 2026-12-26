import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { ChatMessage, PageRef } from "../types";
import Markdown from "./Markdown";
import Icon, { type IconName } from "./Icon";

interface Props {
  chatId: string;
  initialMessages: ChatMessage[];
  onActivity: () => void;
  hasDocs: boolean;
  blocked: string | null; // why questions can't be sent yet
  docIds?: string[];
  onOpenPage: (p: PageRef) => void;
}

const STARTERS: { icon: IconName; text: string }[] = [
  { icon: "spark", text: "What is this document about?" },
  { icon: "notes", text: "List the key terms and what they mean" },
  { icon: "quiz", text: "What are the main conclusions?" },
];

export default function ChatPanel({ chatId, initialMessages, onActivity, hasDocs, blocked, docIds, onOpenPage }: Props) {
  const [messages, setMessages] = useState<ChatMessage[]>(initialMessages);
  const [confirmClear, setConfirmClear] = useState(false);
  const [input, setInput] = useState("");
  const [allowOutside, setAllowOutside] = useState(true);
  const [streaming, setStreaming] = useState(false);
  const abort = useRef<AbortController | null>(null);
  const bottom = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages]);

  const patchLast = (fn: (m: ChatMessage) => ChatMessage) =>
    setMessages((ms) => [...ms.slice(0, -1), fn(ms[ms.length - 1])]);

  async function ask(text: string) {
    const q = text.trim();
    if (!q || streaming || !hasDocs || blocked) return;
    setInput("");
    setStreaming(true);
    setMessages((ms) => [...ms, { role: "user", content: q }, { role: "assistant", content: "", pending: true }]);
    abort.current = new AbortController();
    try {
      await api.chat(
        chatId,
        { message: q, doc_ids: docIds, allow_outside_knowledge: allowOutside },
        {
          sources: (sources) => patchLast((m) => ({ ...m, sources })),
          token: (t) => patchLast((m) => ({ ...m, content: m.content + t })),
          done: (outside) => patchLast((m) => ({ ...m, pending: false, outside })),
          error: (error) => patchLast((m) => ({ ...m, pending: false, error })),
        },
        abort.current.signal,
      );
    } catch (e) {
      if ((e as Error).name !== "AbortError") patchLast((m) => ({ ...m, pending: false, error: (e as Error).message }));
      else patchLast((m) => ({ ...m, pending: false, stopped: true }));
    } finally {
      setStreaming(false);
      onActivity();
    }
  }

  async function clear() {
    abort.current?.abort();
    await api.clearMessages(chatId);
    setMessages([]);
    setConfirmClear(false);
  }

  return (
    <div className="chat">
      <div className="messages">
        {messages.length === 0 && (
          <div className="empty">
            <span className="tile big"><Icon name="chat" size={28} /></span>
            <h2>{hasDocs ? "Ask anything about your PDFs" : "Add a PDF to get started"}</h2>
            <p>
              Answers come from your documents with page citations. Outside knowledge is only used when your PDFs can't
              answer, and it's always labelled.
            </p>
            {hasDocs && (
              <div className="starters">
                {STARTERS.map((s) => (
                  <button key={s.text} onClick={() => ask(s.text)} disabled={!!blocked}>
                    <Icon name={s.icon} />
                    {s.text}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {messages.map((m, i) =>
          m.role === "user" ? (
            <div key={i} className="msg user">
              {m.content}
            </div>
          ) : (
            <div key={i} className="msg bot">
              <span className="botmark"><Icon name="spark" size={16} /></span>
              <div className="bubble">
              {m.pending && !m.content && <span className="typing"><i /><i /><i /></span>}
              {m.content && (
                <Markdown text={m.content} sources={m.sources ?? undefined} onCite={(s) => onOpenPage(s)} />
              )}
              {m.error && <p className="notice error">{m.error}</p>}
              {m.stopped && !m.error && <p className="muted stopped">Stopped</p>}
              {!m.pending && m.sources && m.sources.length > 0 && !m.error && (
                <details className="sources">
                  <summary>
                    {m.sources.length} source{m.sources.length > 1 ? "s" : ""}
                    {m.outside && <span className="badge">includes outside knowledge</span>}
                  </summary>
                  <ul>
                    {m.sources.map((s) => (
                      <li key={s.id}>
                        <button className="srcbtn" onClick={() => onOpenPage(s)}>
                          <span className="cite static">{s.id}</span>
                          <span className="srcname">{s.doc_name}</span>
                          <span className="srcpage">p. {s.page}</span>
                        </button>
                        <p>{s.snippet}</p>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
              </div>
            </div>
          ),
        )}
        <div ref={bottom} />
      </div>

      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          ask(input);
        }}
      >
        <textarea
          value={input}
          placeholder={blocked ?? (hasDocs ? "Ask a question about your PDFs…" : "Upload a PDF first")}
          disabled={!hasDocs}
          rows={2}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              ask(input);
            }
          }}
        />
        <div className="composer-bar">
          <label className="switch" title="When off, answers use only your PDFs">
            <input type="checkbox" checked={allowOutside} onChange={(e) => setAllowOutside(e.target.checked)} />
            <span className="track" />
            Allow outside knowledge when needed
          </label>
          <div className="spacer" />
          {messages.length > 0 && !streaming &&
            (confirmClear ? (
              <>
                <span className="muted">Clear all messages?</span>
                <button type="button" className="danger" onClick={clear}>Clear</button>
                <button type="button" className="ghost" onClick={() => setConfirmClear(false)}>Cancel</button>
              </>
            ) : (
              <button type="button" className="ghost" onClick={() => setConfirmClear(true)}>
                Clear messages
              </button>
            ))}
          {streaming ? (
            <button type="button" className="primary" onClick={() => abort.current?.abort()}>
              Stop
            </button>
          ) : (
            <button type="submit" className="primary" disabled={!input.trim() || !hasDocs || !!blocked} title={blocked ?? undefined}>
              {blocked ? "Please wait…" : <>Send <Icon name="send" size={15} /></>}
            </button>
          )}
        </div>
      </form>
    </div>
  );
}
