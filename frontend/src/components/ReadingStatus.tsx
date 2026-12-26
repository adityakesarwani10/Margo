import type { DocInfo } from "../types";

const SECONDS_PER_PAGE = 30; // measured on Groq's free tier

/** Animated "page being scanned" card, shown while a PDF uploads or its scanned pages are read. */
export default function ReadingStatus({ docs, uploading }: { docs: DocInfo[]; uploading: boolean }) {
  const total = docs.reduce((n, d) => n + d.ocr_total, 0);
  const left = docs.reduce((n, d) => n + d.ocr_pending, 0);
  const done = total - left;
  const minutes = Math.max(1, Math.ceil((left * SECONDS_PER_PAGE) / 60));

  return (
    <div className="reading">
      <div className="scanpage" aria-hidden="true">
        <i /><i /><i /><i /><i />
        <b />
      </div>
      <div className="reading-body">
        <strong>{uploading ? "Uploading your PDF…" : "Reading your scanned pages…"}</strong>
        <span className="muted">
          {uploading ? "This takes a few seconds." : `${done} of ${total} pages, about ${minutes} min left. You can ask once it's done.`}
        </span>
        <div
          className={`bar ${uploading ? "loop" : ""}`}
          role="progressbar"
          aria-label="Reading progress"
          aria-valuemin={0}
          aria-valuemax={total}
          aria-valuenow={uploading ? undefined : done}
        >
          <span style={uploading ? undefined : { width: `${total ? (done / total) * 100 : 0}%` }} />
        </div>
      </div>
    </div>
  );
}
