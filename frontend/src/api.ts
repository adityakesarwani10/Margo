import type {
  ChatDetail, ChatSummary, DocInfo, Quiz, QuizMeta, Source, Summary, SummaryMeta, User,
} from "./types";

const BASE = (import.meta.env.VITE_API_URL ?? "").replace(/\/$/, "");
const TOKEN_KEY = "margo-token";

let token: string | null = (() => {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
})();
let onUnauthorized: () => void = () => {};

export const auth = {
  get token() {
    return token;
  },
  set(t: string | null) {
    token = t;
    try {
      if (t) localStorage.setItem(TOKEN_KEY, t);
      else localStorage.removeItem(TOKEN_KEY);
    } catch {
      /* storage unavailable: login lasts for this tab only */
    }
  },
  onUnauthorized(fn: () => void) {
    onUnauthorized = fn;
  },
};

function headers(extra?: HeadersInit): HeadersInit {
  return { ...(token ? { Authorization: `Bearer ${token}` } : {}), ...extra };
}

async function errorMessage(res: Response): Promise<string> {
  try {
    const body = await res.json();
    const d = body.detail;
    if (typeof d === "string") return d;
    if (d?.message) {
      const extra = (d.errors ?? []).map((e: { name: string; error: string }) => `${e.name}: ${e.error}`);
      return [d.message, ...extra].join("\n");
    }
    if (Array.isArray(d)) {
      return d
        .map((e: { loc?: string[]; msg: string }) => {
          const field = e.loc?.[e.loc.length - 1];
          if (field === "password" && e.msg.includes("at least")) return "Password must be at least 8 characters.";
          if (field === "email") return "Enter a valid email address.";
          return e.msg;
        })
        .join("\n");
    }
  } catch {
    /* fall through */
  }
  return `Request failed (${res.status})`;
}

async function call(path: string, init: RequestInit = {}): Promise<Response> {
  const res = await fetch(`${BASE}${path}`, { ...init, headers: headers(init.headers) });
  if (res.status === 401 && token && !path.startsWith("/api/auth/")) onUnauthorized();
  if (!res.ok) throw new Error(await errorMessage(res));
  return res;
}

const get = <T,>(path: string) => call(path).then((r) => r.json() as Promise<T>);
const send = <T,>(method: string, path: string, body?: unknown) =>
  call(path, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  }).then((r) => r.json() as Promise<T>);

export const api = {
  // auth
  signup: (b: { name?: string; email: string; password: string }) =>
    send<{ token: string; user: User }>("POST", "/api/auth/signup", b),
  login: (b: { email: string; password: string }) => send<{ token: string; user: User }>("POST", "/api/auth/login", b),
  me: () => get<User>("/api/auth/me"),

  // chats
  listChats: () => get<{ chats: ChatSummary[] }>("/api/chats"),
  createChat: () => send<ChatSummary>("POST", "/api/chats"),
  getChat: (id: string) => get<ChatDetail>(`/api/chats/${id}`),
  renameChat: (id: string, title: string) => send<ChatSummary>("PATCH", `/api/chats/${id}`, { title }),
  deleteChat: (id: string) => send<{ ok: boolean }>("DELETE", `/api/chats/${id}`),
  clearMessages: (id: string) => send<{ ok: boolean }>("DELETE", `/api/chats/${id}/messages`),

  // documents
  upload: (chatId: string, files: File[]) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    return call(`/api/chats/${chatId}/documents`, { method: "POST", body: fd }).then(
      (r) => r.json() as Promise<{ added: DocInfo[]; errors: { name: string; error: string }[]; chat: ChatSummary }>,
    );
  },
  retryOcr: (chatId: string, docId: string) =>
    send<{ ok: boolean }>("POST", `/api/chats/${chatId}/documents/${docId}/ocr`),
  deleteDocument: (chatId: string, docId: string) =>
    send<{ ok: boolean }>("DELETE", `/api/chats/${chatId}/documents/${docId}`),
  getPage: (chatId: string, docId: string, page: number) =>
    get<{ doc_name: string; page: number; text: string }>(`/api/chats/${chatId}/documents/${docId}/pages/${page}`),
  async downloadDocument(chatId: string, doc: DocInfo) {
    const res = await call(`/api/chats/${chatId}/documents/${doc.id}/file`);
    const url = URL.createObjectURL(await res.blob());
    const a = Object.assign(document.createElement("a"), { href: url, download: doc.name });
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },

  // quizzes
  createQuiz: (
    chatId: string,
    b: { num_questions: number; difficulty: string; focus: string; topic?: string; doc_ids?: string[] },
  ) => send<Quiz>("POST", `/api/chats/${chatId}/quizzes`, b),
  listQuizzes: (chatId: string) => get<{ quizzes: QuizMeta[] }>(`/api/chats/${chatId}/quizzes`),
  getQuiz: (id: string) => get<Quiz>(`/api/quizzes/${id}`),
  saveAnswers: (id: string, answers: (number | null)[]) => send<Quiz>("PATCH", `/api/quizzes/${id}`, { answers }),
  deleteQuiz: (id: string) => send<{ ok: boolean }>("DELETE", `/api/quizzes/${id}`),
  resetQuizMemory: (chatId: string) => send<{ ok: boolean }>("POST", `/api/chats/${chatId}/quiz-memory/reset`),

  // summaries
  createSummary: (chatId: string, b: { mode: string; doc_ids?: string[] }) =>
    send<Summary>("POST", `/api/chats/${chatId}/summaries`, b),
  listSummaries: (chatId: string) => get<{ summaries: SummaryMeta[] }>(`/api/chats/${chatId}/summaries`),
  getSummary: (id: string) => get<Summary>(`/api/summaries/${id}`),
  deleteSummary: (id: string) => send<{ ok: boolean }>("DELETE", `/api/summaries/${id}`),

  /** Streams the answer. Calls the handlers as NDJSON events arrive. */
  async chat(
    chatId: string,
    body: { message: string; doc_ids?: string[]; allow_outside_knowledge: boolean },
    on: {
      sources: (s: Source[]) => void;
      token: (t: string) => void;
      done: (outside: boolean) => void;
      error: (msg: string) => void;
    },
    signal?: AbortSignal,
  ) {
    let res: Response;
    try {
      res = await call(`/api/chats/${chatId}/messages`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal,
      });
    } catch (e) {
      if ((e as Error).name === "AbortError") throw e;
      return on.error((e as Error).message);
    }
    const reader = res.body!.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      let nl: number;
      while ((nl = buf.indexOf("\n")) >= 0) {
        const line = buf.slice(0, nl).trim();
        buf = buf.slice(nl + 1);
        if (!line) continue;
        const ev = JSON.parse(line);
        if (ev.type === "sources") on.sources(ev.sources);
        else if (ev.type === "token") on.token(ev.text);
        else if (ev.type === "done") on.done(ev.used_outside_knowledge);
        else if (ev.type === "error") on.error(ev.message);
      }
    }
  },
};
