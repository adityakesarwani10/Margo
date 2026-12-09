import { useEffect, useState } from "react";
import { api } from "../api";
import type { PageRef } from "../types";

/** Shows the extracted text of a cited page so users can check the answer against the source. */
export default function PageViewer({ chatId, pageRef, onClose }: { chatId: string; pageRef: PageRef; onClose: () => void }) {
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setText(null);
    api
      .getPage(chatId, pageRef.doc_id, pageRef.page)
      .then((r) => setText(r.text))
      .catch((e) => setError(e.message));
  }, [chatId, pageRef]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="overlay" onClick={onClose}>
      <div className="viewer" role="dialog" aria-modal onClick={(e) => e.stopPropagation()}>
        <header>
          <div>
            <h3>{pageRef.doc_name}</h3>
            <span className="muted">Page {pageRef.page}</span>
          </div>
          <button className="icon" onClick={onClose} aria-label="Close">
            ×
          </button>
        </header>
        <div className="pagetext">{error ?? text ?? "Loading…"}</div>
      </div>
    </div>
  );
}
