import { useEffect, useState } from "react";
import { api } from "../api";
import Icon from "./Icon";
import type { Summary, SummaryMeta } from "../types";
import { dateTime } from "../time";
import Markdown from "./Markdown";

const MODES = [
  { id: "summary", label: "Summary", desc: "Overview and main sections" },
  { id: "key_points", label: "Key points", desc: "The essentials as bullets" },
  { id: "study_notes", label: "Study notes", desc: "Topics, key terms, things to remember" },
];
const modeLabel = (id: string) => MODES.find((m) => m.id === id)?.label ?? id;

export default function SummaryPanel({ chatId, hasDocs, blocked, docIds }: { chatId: string; hasDocs: boolean; blocked: string | null; docIds?: string[] }) {
  const [mode, setMode] = useState("summary");
  const [result, setResult] = useState<Summary | null>(null);
  const [saved, setSaved] = useState<SummaryMeta[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    api.listSummaries(chatId).then((r) => setSaved(r.summaries)).catch(() => {});
  }, [chatId]);

  async function generate() {
    setLoading(true);
    setError(null);
    try {
      const s = await api.createSummary(chatId, { mode, doc_ids: docIds });
      setResult(s);
      setSaved((list) => [s, ...list]);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  async function openSaved(id: string) {
    try {
      setResult(await api.getSummary(id));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function remove(id: string) {
    await api.deleteSummary(id);
    setSaved((list) => list.filter((s) => s.id !== id));
    if (result?.id === id) setResult(null);
  }

  function download() {
    if (!result) return;
    const url = URL.createObjectURL(new Blob([result.content], { type: "text/markdown" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: `${result.mode}.md` });
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="scroll">
      <section className="card settings">
        <div className="card-head">
          <span className="tile"><Icon name="notes" size={22} /></span>
          <div>
            <h2>Summaries & notes</h2>
            <p className="muted">Turn long PDFs into something you can revise.</p>
          </div>
        </div>
        <div className="modes">
          {MODES.map((m) => (
            <button key={m.id} className={`mode ${mode === m.id ? "on" : ""}`} onClick={() => setMode(m.id)}>
              <strong>{m.label}</strong>
              <span>{m.desc}</span>
            </button>
          ))}
        </div>
        <button className="primary" disabled={!hasDocs || loading || !!blocked} onClick={generate}>
          {loading ? "Reading your PDFs…" : `Generate ${modeLabel(mode).toLowerCase()}`}
        </button>
        {!hasDocs && <p className="muted">Add a PDF to this chat first.</p>}
        {hasDocs && blocked && <p className="muted">{blocked}</p>}
        {error && <p className="notice error">{error}</p>}
      </section>

      {result && (
        <section className="card output">
          <div className="output-bar">
            <span className="muted">
              {modeLabel(result.mode)}, {dateTime(result.created_at)}
              {result.coverage && result.coverage.parts_read < result.coverage.parts_total &&
                `. Long document: read ${result.coverage.parts_read} of ${result.coverage.parts_total} sections.`}
            </span>
            <div className="spacer" />
            <button
              className="ghost"
              onClick={async () => {
                await navigator.clipboard.writeText(result.content);
                setCopied(true);
                setTimeout(() => setCopied(false), 1500);
              }}
            >
              {copied ? "Copied" : "Copy"}
            </button>
            <button className="ghost" onClick={download}>Download .md</button>
          </div>
          <Markdown text={result.content} />
        </section>
      )}

      {saved.length > 0 && (
        <section className="card history-card">
          <h2>Saved notes</h2>
          <ul className="loglist">
            {saved.map((s) => (
              <li key={s.id} className={result?.id === s.id ? "on" : ""}>
                <button className="logopen" onClick={() => openSaved(s.id)}>
                  <span className="logtext">
                    <strong>{modeLabel(s.mode)}</strong>
                    <span className="muted">{dateTime(s.created_at)}{s.doc_names.length ? `, ${s.doc_names.join(", ")}` : ""}</span>
                    <span className="preview">{s.preview}</span>
                  </span>
                </button>
                <button className="icon" title="Delete" aria-label="Delete saved notes" onClick={() => remove(s.id)}>×</button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
