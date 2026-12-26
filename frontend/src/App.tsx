import { useCallback, useEffect, useRef, useState } from "react";
import { api, auth } from "./api";
import type { ChatDetail, ChatSummary, DocInfo, PageRef, User } from "./types";
import AuthScreen from "./components/AuthScreen";
import Sidebar from "./components/Sidebar";
import DocBar from "./components/DocBar";
import ChatPanel from "./components/ChatPanel";
import QuizPanel from "./components/QuizPanel";
import SummaryPanel from "./components/SummaryPanel";
import PageViewer from "./components/PageViewer";
import Icon, { type IconName } from "./components/Icon";
import ReadingStatus from "./components/ReadingStatus";

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(!!auth.token);
  const [bootError, setBootError] = useState<string | null>(null);

  const logout = useCallback(() => {
    auth.set(null);
    setUser(null);
    history.replaceState(null, "", location.pathname);
  }, []);

  useEffect(() => {
    auth.onUnauthorized(logout);
    if (!auth.token) return;
    api
      .me()
      .then(setUser)
      .catch((e: Error) => {
        if (/log in|login|account/i.test(e.message)) logout();
        else setBootError(`Can't reach the backend: ${e.message}`);
      })
      .finally(() => setChecking(false));
  }, [logout]);

  if (bootError)
    return (
      <div className="boot">
        <p>{bootError}</p>
        <button className="ghost" onClick={() => location.reload()}>Try again</button>
      </div>
    );
  if (checking) return <div className="boot">Loading…</div>;
  if (!user)
    return (
      <AuthScreen
        onAuthed={(token, u) => {
          auth.set(token);
          setUser(u);
        }}
      />
    );
  return <Workspace user={user} onLogout={logout} />;
}

type Tab = "chat" | "quiz" | "summary";
const TABS: { id: Tab; label: string; icon: IconName }[] = [
  { id: "chat", label: "Chat", icon: "chat" },
  { id: "quiz", label: "Quiz", icon: "quiz" },
  { id: "summary", label: "Summary & notes", icon: "notes" },
];

const HIGHLIGHTS: { icon: IconName; title: string; text: string }[] = [
  { icon: "chat", title: "Ask", text: "Answers that cite the exact page." },
  { icon: "quiz", title: "Practise", text: "Quizzes that remember what you've seen." },
  { icon: "notes", title: "Revise", text: "Summaries, key points and study notes." },
];

const chatIdFromHash = () => location.hash.match(/^#\/c\/([\w-]+)/)?.[1] ?? null;

function Workspace({ user, onLogout }: { user: User; onLogout: () => void }) {
  const [chats, setChats] = useState<ChatSummary[]>([]);
  const [chatsLoading, setChatsLoading] = useState(true);
  const [currentId, setCurrentId] = useState<string | null>(chatIdFromHash);
  const [detail, setDetail] = useState<ChatDetail | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [tab, setTab] = useState<Tab>("chat");
  const [viewing, setViewing] = useState<PageRef | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadMsg, setUploadMsg] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const landingInput = useRef<HTMLInputElement>(null);

  const refreshChats = useCallback(async () => {
    try {
      setChats((await api.listChats()).chats);
    } finally {
      setChatsLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshChats();
  }, [refreshChats]);

  useEffect(() => {
    const onHash = () => setCurrentId(chatIdFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const open = useCallback((id: string | null) => {
    location.hash = id ? `/c/${id}` : "";
    setCurrentId(id);
  }, []);

  // Load the open chat with its PDFs and saved messages.
  useEffect(() => {
    setDetail(null);
    setDetailError(null);
    setSelected(new Set());
    setUploadMsg(null);
    setTab("chat");
    if (!currentId) return;
    let live = true;
    api
      .getChat(currentId)
      .then((d) => live && setDetail(d))
      .catch((e: Error) => live && setDetailError(e.message));
    return () => {
      live = false;
    };
  }, [currentId]);

  // While scanned pages are being read, refresh the PDFs' progress.
  const readingId = detail?.documents.some((d) => d.ocr_pending && !d.ocr_error) ? detail.id : null;
  useEffect(() => {
    if (!readingId) return;
    const timer = setInterval(() => {
      api
        .getChat(readingId)
        .then((r) => setDetail((d) => (d && d.id === r.id ? { ...d, documents: r.documents } : d)))
        .catch(() => {}); // try again on the next tick
    }, 4000);
    return () => clearInterval(timer);
  }, [readingId]);

  async function retryOcr(doc: DocInfo) {
    if (!detail) return;
    try {
      await api.retryOcr(detail.id, doc.id);
      setDetail((d) => d && { ...d, documents: d.documents.map((x) => (x.id === doc.id ? { ...x, ocr_error: null } : x)) });
    } catch (e) {
      setUploadMsg((e as Error).message);
    }
  }

  const updateChat = (c: ChatSummary) =>
    setChats((cs) => [c, ...cs.filter((x) => x.id !== c.id)]);

  async function addFiles(files: FileList | File[]) {
    const list = [...files];
    if (!list.length) return;
    setUploading(true);
    setUploadMsg(null);
    try {
      let id = currentId;
      if (!id) {
        const c = await api.createChat();
        id = c.id;
        updateChat(c);
      }
      const { added, errors, chat } = await api.upload(id, list);
      updateChat(chat);
      if (id !== currentId) {
        open(id);
      } else {
        setDetail((d) => (d ? { ...d, title: chat.title, documents: [...d.documents, ...added] } : d));
      }
      if (errors.length) setUploadMsg(errors.map((e) => `${e.name}: ${e.error}`).join("\n"));
    } catch (e) {
      setUploadMsg((e as Error).message);
    } finally {
      setUploading(false);
    }
  }

  async function removeDoc(doc: DocInfo) {
    if (!detail || !confirm(`Remove “${doc.name}” from this chat? The saved PDF is deleted too.`)) return;
    await api.deleteDocument(detail.id, doc.id);
    setDetail({ ...detail, documents: detail.documents.filter((d) => d.id !== doc.id) });
    setSelected((s) => {
      const n = new Set(s);
      n.delete(doc.id);
      return n;
    });
    refreshChats();
  }

  async function deleteChat(id: string) {
    await api.deleteChat(id);
    setChats((cs) => cs.filter((c) => c.id !== id));
    if (id === currentId) open(null);
  }

  async function renameChat(id: string, title: string) {
    const c = await api.renameChat(id, title);
    setChats((cs) => cs.map((x) => (x.id === id ? c : x)));
    setDetail((d) => (d && d.id === id ? { ...d, title: c.title } : d));
  }

  const toggle = (id: string) =>
    setSelected((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });

  const docIds = selected.size ? [...selected] : undefined;
  const hasDocs = !!detail && detail.documents.length > 0;

  // Chat, quiz and summary stay locked until the PDFs in use are ready.
  const inScope = detail?.documents.filter((d) => !selected.size || selected.has(d.id)) ?? [];
  const reading = inScope.filter((d) => d.ocr_pending && !d.ocr_error);
  const unread = inScope.length > 0 && inScope.every((d) => d.ocr_pending && !d.num_chars);
  const blocked = uploading
    ? "Uploading your PDF…"
    : reading.length
      ? "Reading your PDF…"
      : unread
        ? "No pages read yet. Press ↻ on the PDF to retry."
        : null;

  return (
    <div className="app">
      <Sidebar
        user={user}
        chats={chats}
        currentId={currentId}
        loading={chatsLoading}
        onSelect={open}
        onNew={() => open(null)}
        onRename={renameChat}
        onDelete={deleteChat}
        onLogout={onLogout}
      />

      <main
        className={`main ${dragging ? "dragging" : ""}`}
        onDragOver={(e) => {
          if (e.dataTransfer.types.includes("Files")) {
            e.preventDefault();
            setDragging(true);
          }
        }}
        onDragLeave={(e) => {
          if (e.currentTarget === e.target) setDragging(false);
        }}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          addFiles(e.dataTransfer.files);
        }}
      >
        {!currentId && (
          <div className="landing">
            <span className="eyebrow"><Icon name="spark" size={14} /> Your study space</span>
            <h2>
              Hi <span className="gradtext">{user.name}</span>, what are we reading today?
            </h2>
            <p>Add one or more PDFs to start a new chat. It's saved automatically, so you can come back to it any time.</p>
            <button className={`dropzone ${uploading ? "busy" : ""}`} onClick={() => landingInput.current?.click()} disabled={uploading}>
              {uploading ? (
                <ReadingStatus docs={[]} uploading />
              ) : (
                <>
                  <span className="dropicon"><Icon name="upload" size={28} /></span>
                  <strong>Add PDFs</strong>
                  <span>Drop files here or click to browse. Scanned pages work too.</span>
                </>
              )}
            </button>
            <input ref={landingInput} type="file" accept="application/pdf,.pdf" multiple hidden onChange={(e) => { if (e.target.files) addFiles(e.target.files); e.target.value = ""; }} />
            {uploadMsg && <p className="notice error">{uploadMsg}</p>}
            <ul className="highlights">
              {HIGHLIGHTS.map((h) => (
                <li key={h.title}>
                  <span className="tile"><Icon name={h.icon} /></span>
                  <strong>{h.title}</strong>
                  <span>{h.text}</span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {currentId && detailError && (
          <div className="landing">
            <h2>This chat couldn't be opened</h2>
            <p>{detailError}</p>
            <button className="primary" onClick={() => open(null)}>Start a new chat</button>
          </div>
        )}

        {currentId && !detail && !detailError && <div className="boot inline">Opening chat…</div>}

        {detail && (
          <>
            <header className="chathead">
              <h2 className="chatname" title={detail.title}>{detail.title}</h2>
              <DocBar
                docs={detail.documents}
                selected={selected}
                busy={uploading}
                onToggle={toggle}
                onAdd={addFiles}
                onRemove={removeDoc}
                onRetry={retryOcr}
                onDownload={(d) => api.downloadDocument(detail.id, d)}
              />
              {uploadMsg && <p className="notice error">{uploadMsg}</p>}
              {(uploading || reading.length > 0) && <ReadingStatus docs={reading} uploading={uploading} />}
              <nav className="tabs" role="tablist">
                {TABS.map((t) => (
                  <button key={t.id} role="tab" aria-selected={tab === t.id} className={tab === t.id ? "tab active" : "tab"} onClick={() => setTab(t.id)}>
                    <Icon name={t.icon} size={16} />
                    {t.label}
                  </button>
                ))}
              </nav>
            </header>
            <div className="panel" hidden={tab !== "chat"}>
              <ChatPanel
                key={detail.id}
                chatId={detail.id}
                initialMessages={detail.messages}
                hasDocs={hasDocs}
                blocked={blocked}
                docIds={docIds}
                onOpenPage={setViewing}
                onActivity={refreshChats}
              />
            </div>
            <div className="panel" hidden={tab !== "quiz"}>
              <QuizPanel key={detail.id} chatId={detail.id} hasDocs={hasDocs} blocked={blocked} docIds={docIds} initialAsked={detail.quiz_questions_asked} onOpenPage={setViewing} />
            </div>
            <div className="panel" hidden={tab !== "summary"}>
              <SummaryPanel key={detail.id} chatId={detail.id} hasDocs={hasDocs} blocked={blocked} docIds={docIds} />
            </div>
          </>
        )}

        {dragging && <div className="dropveil">Drop PDFs to add them{detail ? " to this chat" : ""}</div>}
      </main>

      {viewing && detail && <PageViewer chatId={detail.id} pageRef={viewing} onClose={() => setViewing(null)} />}
    </div>
  );
}
