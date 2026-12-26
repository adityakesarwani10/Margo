import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Source } from "../types";

const OUTSIDE = "**Outside knowledge:**";

type HastNode = { type?: string; value?: string; children?: HastNode[] };
function hastText(node: unknown): string {
  const n = node as HastNode | undefined;
  if (!n) return "";
  if (n.type === "text") return n.value ?? "";
  return (n.children ?? []).map(hastText).join("");
}

/** Renders model Markdown. [n] citations become clickable chips; outside-knowledge paragraphs become a callout. */
export default function Markdown({ text, sources, onCite }: { text: string; sources?: Source[]; onCite?: (s: Source) => void }) {
  let prepared = text.replace(/【(\d{1,2})(?:†[^】]*)?】/g, "[$1]").replace(/\[(\d{1,2})\](?!\()/g, (m, n) =>
    sources?.some((s) => s.id === Number(n)) ? `[${n}](#cite-${n})` : m,
  );
  prepared = prepared
    .split("\n")
    .map((line) => (line.trimStart().startsWith(OUTSIDE) ? `> ${line.trimStart()}` : line))
    .join("\n");

  return (
    <div className="md">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a({ href, children }) {
            if (href?.startsWith("#cite-")) {
              const src = sources?.find((s) => s.id === Number(href.slice(6)));
              if (!src) return <>{children}</>;
              return (
                <button className="cite" title={`${src.doc_name}, page ${src.page}`} onClick={() => onCite?.(src)}>
                  {src.id}
                </button>
              );
            }
            return (
              <a href={href} target="_blank" rel="noreferrer">
                {children}
              </a>
            );
          },
          blockquote({ node, children }) {
            const isOutside = hastText(node).trimStart().startsWith("Outside knowledge:");
            return isOutside ? <aside className="outside">{children}</aside> : <blockquote>{children}</blockquote>;
          },
        }}
      >
        {prepared}
      </ReactMarkdown>
    </div>
  );
}
