import { useRef } from "react";
import type { DocInfo } from "../types";

interface Props {
  docs: DocInfo[];
  selected: Set<string>;
  busy: boolean;
  onToggle: (id: string) => void;
  onAdd: (files: FileList) => void;
  onRemove: (doc: DocInfo) => void;
  onRetry: (doc: DocInfo) => void;
  onDownload: (doc: DocInfo) => void;
}

/** The PDFs in this chat. Click a PDF to focus on it; with none picked, all PDFs are used. */
export default function DocBar({ docs, selected, busy, onToggle, onAdd, onRemove, onRetry, onDownload }: Props) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <div className="docbar">
      <div className="docchips" role="group" aria-label="PDFs in this chat">
        {docs.map((d) => (
          <div key={d.id} className={`docchip ${selected.has(d.id) ? "on" : ""}`}>
            <button className="docpick" onClick={() => onToggle(d.id)} aria-pressed={selected.has(d.id)} title={selected.has(d.id) ? "Focused: click to stop focusing" : "Click to focus on this PDF"}>
              <span className="docname">{d.name}</span>
              <span className="meta" role="status">
                {!d.ocr_pending ? `${d.num_pages} pp` : d.ocr_error ? `${d.ocr_pending} pp unread` : `Reading scans ${d.ocr_total - d.ocr_pending}/${d.ocr_total}`}
              </span>
            </button>
            {d.ocr_pending > 0 && d.ocr_error && (
              <button className="icon tiny" onClick={() => onRetry(d)} title={`${d.ocr_error} Click to retry.`} aria-label={`Retry reading ${d.name}`}>↻</button>
            )}
            {d.has_file && (
              <button className="icon tiny" onClick={() => onDownload(d)} title="Download PDF" aria-label={`Download ${d.name}`}>
                <svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><path d="M12 4v12" /><path d="M7 11l5 5 5-5" /><path d="M5 20h14" /></svg>
              </button>
            )}
            <button className="icon tiny" onClick={() => onRemove(d)} title="Remove from chat" aria-label={`Remove ${d.name}`}>×</button>
          </div>
        ))}
        <input ref={input} type="file" accept="application/pdf,.pdf" multiple hidden onChange={(e) => { if (e.target.files?.length) onAdd(e.target.files); e.target.value = ""; }} />
        <button className="addpdf" onClick={() => input.current?.click()} disabled={busy}>
          {busy ? <><span className="spinner" /> Reading…</> : <>+ Add PDF</>}
        </button>
      </div>
      {docs.length > 1 && (
        <span className="scope">{selected.size ? `Focused on ${selected.size} of ${docs.length}` : `Using all ${docs.length} PDFs`}</span>
      )}
    </div>
  );
}
