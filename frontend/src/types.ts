export interface User {
  id: string;
  email: string;
  name: string;
  created_at: string;
}

export interface ChatSummary {
  id: string;
  title: string;
  doc_count: number;
  created_at: string;
  updated_at: string;
}

export interface DocInfo {
  id: string;
  name: string;
  num_pages: number;
  num_chars: number;
  size_bytes: number | null;
  has_file: boolean;
  ocr_pending: number; // scanned pages still to be read
  ocr_total: number;
  ocr_error: string | null;
  created_at: string;
}

export interface Source {
  id: number;
  doc_id: string;
  doc_name: string;
  page: number;
  snippet: string;
}

export interface ChatMessage {
  id?: string;
  role: "user" | "assistant";
  content: string;
  sources?: Source[] | null;
  outside?: boolean;
  error?: string | null;
  stopped?: boolean;
  pending?: boolean;
  created_at?: string;
}

export interface ChatDetail extends ChatSummary {
  documents: DocInfo[];
  messages: ChatMessage[];
  quiz_questions_asked: number;
}

export interface QuizQuestion {
  question: string;
  options: string[];
  correct_index: number;
  explanation: string;
  source: { doc_id: string; doc_name: string; page: number } | null;
}

export interface QuizMeta {
  id: string;
  chat_id: string;
  created_at: string;
  updated_at: string;
  num_questions: number;
  score: number;
  answered: number;
  completed: boolean;
  difficulty: string;
  focus: "mixed" | "important";
  topic: string | null;
}

export interface Quiz extends QuizMeta {
  questions: QuizQuestion[];
  answers: (number | null)[];
  key_terms: string[];
  notice: string | null;
  questions_asked_so_far?: number;
}

export interface SummaryMeta {
  id: string;
  chat_id: string;
  mode: string;
  created_at: string;
  doc_names: string[];
  coverage: { parts_read: number; parts_total: number } | null;
  preview: string;
}

export interface Summary extends SummaryMeta {
  content: string;
}

export interface PageRef {
  doc_id: string;
  doc_name: string;
  page: number;
}
