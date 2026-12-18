// Typed client for the TechDoc backend. Everything goes through /api (Vite proxy or nginx).

export type State =
  | "NEW"
  | "TRANSCRIBED"
  | "EXTRACTED"
  | "NEEDS_FOLLOWUP"
  | "SECRET_BLOCKED"
  | "READY_FOR_REVIEW"
  | "APPROVED"
  | "WRITTEN_BACK"
  | "FAILED";

export type Status = "resolved" | "pending_parts" | "needs_revisit";

export interface Ticket {
  ticket_id: string;
  title: string;
  customer: string;
  site: string;
  device: { asset_id: string; type: string; model: string };
  reported_problem: string;
  priority: string;
  scheduled_start: string;
  scheduled_end: string;
  technician: string;
  status: string;
}

export interface Draft {
  problem_found: string;
  work_done: string;
  parts_used: string[];
  parts_to_order: string[];
  start_time: string | null;
  end_time: string | null;
  duration_minutes: number | null;
  status: Status | null;
  follow_up_action: string;
  customer_signoff: string;
  customer_on_site: boolean | null;
  device_mentioned: string | null;
}

export interface Question {
  id: string;
  kind: "missing" | "contradiction";
  fields: string[];
  text: string;
}

export interface ChatMessage {
  role: "assistant" | "technician";
  text: string;
  question_id: string | null;
}

export interface Finding {
  kind: string;
  field: string;
  masked: string;
}

export interface Transition {
  from_state: State;
  to_state: State;
  at: string;
  reason: string;
}

export interface Session {
  id: string;
  ticket: Ticket;
  state: State;
  transcript: string;
  draft: Draft | null;
  questions: Question[];
  pending_question_id: string | null;
  chat: ChatMessage[];
  findings: Finding[];
  history: Transition[];
  approved_by: string | null;
  appointment_id: string | null;
  error: string | null;
}

export interface Sample {
  file: string;
  ticket_id: string;
  title: string;
}

export interface AuditEntry {
  id: string;
  at: string;
  who: string;
  ticket_id: string;
  method: string;
  path: string;
  fields_changed: string[];
  payload_sha256: string;
  outcome: "ok" | "failed";
  error: string | null;
}

const BASE = "/api";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(BASE + path, init);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const detail = body.detail;
    throw new Error(typeof detail === "string" ? detail : detail ? JSON.stringify(detail) : res.statusText);
  }
  return res.json();
}

const post = <T>(path: string, body?: unknown, method = "POST") =>
  req<T>(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });

const upload = <T>(path: string, blob: Blob, filename: string) => {
  const form = new FormData();
  form.append("file", blob, filename);
  return req<T>(path, { method: "POST", body: form });
};

export const api = {
  health: () => req<{ status: string; model_backend: string }>("/health"),
  tickets: () => req<Ticket[]>("/tickets"),
  samples: () => req<Sample[]>("/samples"),
  sampleUrl: (file: string) => `${BASE}/samples/${file}`,
  newSession: (ticket_id: string) => post<Session>("/sessions", { ticket_id }),
  note: (sid: string, text: string) => post<Session>(`/sessions/${sid}/note`, { text }),
  audio: (sid: string, blob: Blob, name: string) => upload<Session>(`/sessions/${sid}/audio`, blob, name),
  answer: (sid: string, text: string) => post<Session>(`/sessions/${sid}/answer`, { text }),
  answerAudio: (sid: string, blob: Blob, name: string) => upload<Session>(`/sessions/${sid}/answer-audio`, blob, name),
  edit: (sid: string, changes: Record<string, unknown>) => post<Session>(`/sessions/${sid}/draft`, changes, "PATCH"),
  confirmRedaction: (sid: string) => post<Session>(`/sessions/${sid}/confirm-redaction`),
  approve: (sid: string) => post<Session>(`/sessions/${sid}/approve`, {}),
  writeBack: (sid: string) => post<Session>(`/sessions/${sid}/write-back`),
  audit: (ticket_id: string) => req<AuditEntry[]>(`/audit?ticket_id=${encodeURIComponent(ticket_id)}`),
};
