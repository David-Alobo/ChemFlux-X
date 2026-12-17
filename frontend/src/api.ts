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

/** Who the browser is talking as. See GET /api/me. */
export interface Me {
  user_id: number;
  display_name: string;
  role: 'student' | 'instructor' | 'reviewer' | 'admin';
  is_staff: boolean;
  /** True when this session came from a real LTI launch, false for the dev fallback. */
  launched: boolean;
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
  // Whether the score reached the VLE's gradebook. null means there was none to reach: the
  // app opened outside a VLE, or the activity does not accept grades. Only false is worth
  // saying out loud, and it has to be said: a student who is told nothing assumes it landed.
  grade_reported?: boolean | null;
}

// --- authoring -------------------------------------------------------------------------------

export interface Fragment {
  smarts: string;
  label: string;
  feedback: string;
}

export interface ObservedData {
  c13_signals: number | null;
  h1_signals: number | null;
  ms_mz: number | null;
  ms_tolerance: number;
}

export interface AnswerKey {
  accepted: string[];
  formula: string;
  stereo: 'ignore' | 'strict';
  observed: ObservedData;
  required_fragments: Fragment[];
  weights: Record<string, number>;
  partial_cap: number;
  allow_alternatives: boolean;
}

export interface ValidationReport {
  ok: boolean;
  errors: string[];
  warnings: string[];
  computed: Record<string, unknown>;
}

export interface QuestionAuthor extends Question {
  answer_key: AnswerKey;
  validation_report: ValidationReport;
}

// --- review queue ----------------------------------------------------------------------------

/** One attempt waiting on the author's decision. See GET /api/review. */
export interface ReviewItem {
  attempt_id: number;
  question_id: number;
  question_title: string;
  version_no: number;
  submitted_smiles: string;
  canonical_smiles: string | null;
  score: number;
  submitted_at: string;
  /** True when the structure has since been accepted, so the decision is already made. */
  already_accepted: boolean;
}

/** What a decision changed. See POST /api/review/{id}. */
export interface ReviewOutcome {
  attempt_id: number;
  accepted: boolean;
  new_version_no: number | null;
  mark_unchanged: boolean;
  message: string;
}

/**
 * A question whose author has published it to the shared bank, waiting on a reviewer.
 *
 * Only `public` questions come here: see backend/app/publication.py for why review stops
 * there. The caller never sees their own, so there is no "mine" flag to check.
 */
export interface QuestionReviewItem {
  question_id: number;
  title: string;
  prompt_md: string;
  version_no: number;
  author_name: string;
  formula: string;
  /** The answer key's accepted structures, as SMILES. */
  accepted: string[];
  /** The question's own payload: the formula and whatever else the type carries. */
  payload: Record<string, unknown>;
  /** The whole report, not a summary: the reviewer sees what the author saw. */
  validation_report: ValidationReport;
  /** The data the question rests on. A reviewer cannot open the question to find it. */
  spectra: Spectrum[];
}

/** What a question decision did. See POST /api/review/questions/{id}. */
export interface QuestionReviewOutcome {
  question_id: number;
  status: string;
  message: string;
}

/** What POST and PUT /api/questions accept. */
export interface QuestionInput {
  title: string;
  prompt_md: string;
  payload: Record<string, unknown>;
  answer_key: AnswerKey;
  visibility: string;
  licence: string;
  tags: string[];
}

/** The spectrum kinds the API will accept, in the order an author is likely to want them. */
export const SPECTRUM_KINDS = ['1H', '13C', 'DEPT', 'COSY', 'HSQC', 'HMBC', 'IR', 'MS'] as const;
export type SpectrumKind = (typeof SPECTRUM_KINDS)[number];

/** Extensions and size limit the upload endpoint enforces; checked here too, to fail fast. */
export const SPECTRUM_EXTENSIONS = ['.jdx', '.dx', '.jcamp', '.jdf'];
export const MAX_SPECTRUM_BYTES = 20 * 1024 * 1024;

/**
 * A request the API refused.
 *
 * The status is carried as a field because callers have to tell "not signed in" apart from
 * "the server is broken", and they were doing it by reading the message, which is written
 * for a developer. `message` keeps its old shape so a thrown error still reads usefully in
 * a console or a test.
 */
export class ApiError extends Error {
  /** The HTTP status the API answered with. */
  readonly status: number;

  /**
   * The sentence the API wrote, ready to show someone.
   *
   * FastAPI puts it in a `detail` field; anything else is passed through as it arrived, and
   * an empty body falls back to the status text so this is never blank.
   */
  readonly detail: string;

  /**
   * Build an error from a refused response.
   *
   * Args:
   *   status: The HTTP status code.
   *   statusText: The HTTP status text, used when the body says nothing.
   *   body: The raw response body.
   */
  constructor(status: number, statusText: string, body: string) {
    super(`${status} ${statusText}: ${body}`);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detailOf(body) || statusText;
  }
}

/**
 * Pull the human sentence out of a response body.
 *
 * Args:
 *   body: The raw response body, which may or may not be JSON.
 *
 * Returns:
 *   The `detail` string if the body is a FastAPI error, the trimmed body if it is some other
 *   text, or an empty string if there is nothing to show.
 */
function detailOf(body: string): string {
  try {
    const parsed: unknown = JSON.parse(body);
    if (parsed && typeof parsed === 'object' && 'detail' in parsed) {
      const detail = (parsed as { detail: unknown }).detail;
      if (typeof detail === 'string') return detail;
    }
  } catch {
    // Not JSON. The body itself is the best we have.
  }
  return body.trim();
}

async function fail(res: Response): Promise<never> {
  throw new ApiError(res.status, res.statusText, await res.text());
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    // The session an LTI launch sets is a cookie. Same-origin requests would send it
    // anyway; this is for the VITE_API_URL case, where the API is on another host.
    credentials: 'include',
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  });
  if (!res.ok) await fail(res);
  return res.json() as Promise<T>;
}

/** Where a deep linking choice must be posted, and the response to post. */
export interface DeepLinkResponse {
  return_url: string;
  jwt: string;
}

export const api = {
  getMe: () => request<Me>('/api/me'),
  chooseDeepLink: (questionId: number | null) =>
    request<DeepLinkResponse>('/api/lti/deeplink', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question_id: questionId }),
    }),
  listQuestions: () => request<QuestionSummary[]>('/api/questions'),
  getQuestion: (id: number) => request<Question>(`/api/questions/${id}`),
  submitAttempt: (id: number, structure: string, hintsUsed = 0) =>
    request<AttemptResult>(`/api/questions/${id}/attempts`, {
      method: 'POST',
      body: JSON.stringify({ structure, hints_used: hintsUsed }),
    }),

  getAuthorQuestion: (id: number) => request<QuestionAuthor>(`/api/questions/${id}/author`),

  createQuestion: (body: QuestionInput) =>
    request<QuestionAuthor>('/api/questions', { method: 'POST', body: JSON.stringify(body) }),

  updateQuestion: (id: number, body: QuestionInput) =>
    request<QuestionAuthor>(`/api/questions/${id}`, {
      method: 'PUT',
      body: JSON.stringify(body),
    }),

  listReview: () => request<ReviewItem[]>('/api/review'),

  decideReview: (attemptId: number, accept: boolean, note = '') =>
    request<ReviewOutcome>(`/api/review/${attemptId}`, {
      method: 'POST',
      body: JSON.stringify({ accept, note }),
    }),

  listQuestionReview: () => request<QuestionReviewItem[]>('/api/review/questions'),

  decideQuestionReview: (questionId: number, approve: boolean, note = '') =>
    request<QuestionReviewOutcome>(`/api/review/questions/${questionId}`, {
      method: 'POST',
      body: JSON.stringify({ approve, note }),
    }),

  publishQuestion: (id: number) =>
    request<QuestionAuthor>(`/api/questions/${id}/publish`, { method: 'POST' }),

  /** Dry-run validation, for showing an author what is wrong before anything is saved. */
  validateKey: (key: AnswerKey) =>
    request<ValidationReport>('/api/validate-key', {
      method: 'POST',
      body: JSON.stringify(key),
    }),

  /**
   * Upload a JCAMP-DX file. Multipart, so it cannot go through request(): setting
   * Content-Type ourselves would omit the boundary the browser generates.
   */
  async uploadSpectrum(
    id: number,
    file: File,
    kind: SpectrumKind,
    isSimulated = false,
    source?: string,
  ): Promise<Spectrum> {
    const form = new FormData();
    form.append('file', file);
    form.append('kind', kind);
    form.append('is_simulated', String(isSimulated));
    if (source) form.append('source', source);

    const res = await fetch(`${API_URL}/api/questions/${id}/spectra`, {
      method: 'POST',
      body: form,
    });
    if (!res.ok) await fail(res);
    return res.json() as Promise<Spectrum>;
  },
};
