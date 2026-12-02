export type TaskStatus = "todo" | "in_progress" | "done";
export type TaskPriority = "low" | "medium" | "high";

export interface User {
  id: string;
  full_name: string;
  email: string;
  created_at: string;
}

export interface Task {
  id: string;
  title: string;
  description?: string | null;
  status: TaskStatus;
  priority: TaskPriority;
  due_date?: string | null;
  category_id?: string | null;
  owner_id: string;
  created_at: string;
  updated_at: string;
}

export interface Note {
  id: string;
  title: string;
  content: string;
  tags: string[];
  category_id?: string | null;
  owner_id: string;
  created_at: string;
  updated_at: string;
}

export interface CalendarEvent {
  id: string;
  title: string;
  description?: string | null;
  starts_at: string;
  ends_at?: string | null;
  location?: string | null;
  owner_id: string;
  created_at: string;
}

export interface WorkspacePreferences {
  theme: "light" | "dark" | "system";
  compact_mode: boolean;
  default_task_priority: TaskPriority;
  daily_digest_enabled: boolean;
}

export interface UploadedDocument {
  id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  status: "uploaded" | "indexed";
  owner_id: string;
  created_at: string;
}
export interface NoteSearchResult {
  id: string;
  title: string;
  snippet: string;
  score: number;
}

export interface NoteSearchResponse {
  query: string;
  backend: string;
  prototype: boolean;
  dimensions: number;
  results: NoteSearchResult[];
  indexing: {
    notes_total: number;
    embedded_now: number;
    pending: number;
    failed: number;
  };
  message: string | null;
}

export interface ChatSource {
  id: string;
  title: string;
  score: number;
}

export interface ChatResponse {
  reply: string;
  grounded: boolean;
  sources: ChatSource[];
  retrieval: { backend: string; prototype: boolean };
}
