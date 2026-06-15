export const API_URL = (import.meta.env.VITE_API_URL as string) || "http://localhost:8000";

export interface StepStatus {
  step_name: string;
  status: string; // pending | running | done | failed
  attempt: number;
  metrics: Record<string, unknown> | null;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface DocStatus {
  document_id: string;
  filename: string;
  status: string; // uploaded | processing | ingested | failed
  current_step: string | null;
  page_count: number | null;
  error: string | null;
  steps: StepStatus[];
}

export interface QueryResult {
  query: string;
  route: string;
  answer: string;
  citations: string[];
  reasoning: string | null;
  contradiction_report: ContradictionReport | null;
}

export interface JudgedItem {
  candidate_id: string;
  kind: string;
  verdict: string;
  severity: string | null;
  reasoning: string;
  summary: string;
}

export interface ContradictionReport {
  summary: { confirmed: number; benign: number; by_verdict: Record<string, number> };
  confirmed: JudgedItem[];
  benign: JudgedItem[];
}

async function parse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = await res.text();
    try {
      detail = JSON.parse(detail).detail ?? detail;
    } catch {
      /* keep raw text */
    }
    throw new Error(`${res.status}: ${detail}`);
  }
  return res.json() as Promise<T>;
}

export async function uploadDocument(file: File) {
  const form = new FormData();
  form.append("file", file);
  return parse<{ id: string; filename: string; status: string }>(
    await fetch(`${API_URL}/documents`, { method: "POST", body: form })
  );
}

export async function getStatus(id: string) {
  return parse<DocStatus>(await fetch(`${API_URL}/documents/${id}/status`));
}

export async function queryDocument(id: string, query: string) {
  return parse<QueryResult>(
    await fetch(`${API_URL}/documents/${id}/query`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ query }),
    })
  );
}

export interface DocumentSummary {
  id: string;
  filename: string;
  status: string;
  current_step: string | null;
  page_count: number | null;
  created_at: string | null;
}

export interface StepOutput {
  step_name: string;
  status: string;
  metrics: Record<string, unknown> | null;
  output: Record<string, unknown> | null;
  error: string | null;
}

export async function listDocuments() {
  return parse<DocumentSummary[]>(await fetch(`${API_URL}/documents`));
}

export async function getStepOutput(id: string, step: string) {
  return parse<StepOutput>(await fetch(`${API_URL}/documents/${id}/steps/${step}`));
}
