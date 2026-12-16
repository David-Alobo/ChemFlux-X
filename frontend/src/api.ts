// Typed client for the ChemFlux-X backend.

// Empty = same origin: the Vite dev server (and nginx in Docker) forward /api to the backend,
// which avoids CORS and Safari's localhost/IPv6 quirks. Set VITE_API_URL only to call an
// API on another host.
export const API_URL: string = import.meta.env.VITE_API_URL ?? '';

export interface Spectrum {
  id: number;
  kind: string;
  filename: string;
  url: string;
  is_simulated: boolean;
  source: string | null;
  meta: Record<string, unknown>;
}

export interface QuestionSummary {
  id: number;
  title: string;
  type: string;
  status: string;
  visibility: string;
  version_no: number;
}

export interface Question extends QuestionSummary {
  version_id: number;
  prompt_md: string;
  payload: { formula?: string; [k: string]: unknown };
  spectra: Spectrum[];
}

export interface Check {
  id: string;
  label: string;
  passed: boolean;
  weight: number;
  feedback: string;
}

export interface AttemptResult {
  attempt_id: number;
  score: number;
  correct: boolean;
  needs_review: boolean;
  canonical_smiles: string | null;
  feedback: string[];
  checks: Check[];
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`${res.status} ${res.statusText}: ${body}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  listQuestions: () => request<QuestionSummary[]>('/api/questions'),
  getQuestion: (id: number) => request<Question>(`/api/questions/${id}`),
  submitAttempt: (id: number, structure: string, hintsUsed = 0) =>
    request<AttemptResult>(`/api/questions/${id}/attempts`, {
      method: 'POST',
      body: JSON.stringify({ structure, hints_used: hintsUsed }),
    }),
};
