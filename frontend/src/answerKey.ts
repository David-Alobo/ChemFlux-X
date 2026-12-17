// Turning an author's form fields into an AnswerKey and back.
//
// All pure, so the fiddly parts — a blank field meaning "not observed" rather than zero, one
// SMILES per line, weights that no longer add up — are testable without rendering anything.

import {
  MAX_SPECTRUM_BYTES,
  SPECTRUM_EXTENSIONS,
  type AnswerKey,
  type Fragment,
  type QuestionInput,
  type ValidationReport,
} from './api';

/** The defaults the backend's AnswerKey model uses, so a new key round-trips unchanged. */
export function emptyAnswerKey(): AnswerKey {
  return {
    accepted: [],
    formula: '',
    stereo: 'ignore',
    observed: { c13_signals: null, h1_signals: null, ms_mz: null, ms_tolerance: 0.5 },
    required_fragments: [],
    weights: { formula: 0.2, c13_signals: 0.25, h1_signals: 0.2, fragments: 0.35 },
    partial_cap: 0.8,
    allow_alternatives: true,
  };
}

/** A blank draft, matching QuestionIn's own defaults. */
export function emptyQuestionInput(): QuestionInput {
  return {
    title: '',
    prompt_md: '',
    payload: {},
    answer_key: emptyAnswerKey(),
    visibility: 'private',
    licence: 'CC-BY-4.0',
    tags: [],
  };
}

/**
 * Read the accepted-answers box: one SMILES per line, blank lines and stray spaces dropped.
 *
 * @param text What the author typed.
 * @returns One entry per non-empty line.
 */
export function parseAccepted(text: string): string[] {
  return text
    .split('\n')
    .map((line) => line.trim())
    .filter((line) => line !== '');
}

/** The inverse, for filling the box when an existing key is loaded. */
export function acceptedText(accepted: string[]): string {
  return accepted.join('\n');
}

/**
 * Read a number field that is allowed to be empty.
 *
 * Empty means "not observed", which is not the same as zero: zero 13C signals is a claim about
 * the spectrum, an empty box is the absence of one. Anything unparseable is treated as empty
 * rather than becoming NaN, which would be sent as null anyway but after a React warning.
 */
export function numberOrNull(text: string): number | null {
  const trimmed = text.trim();
  if (trimmed === '') return null;
  const n = Number(trimmed);
  return Number.isFinite(n) ? n : null;
}

/** The text for such a field, with null showing as an empty box. */
export function numberText(value: number | null): string {
  return value == null ? '' : String(value);
}

/** A new, blank required fragment. */
export function emptyFragment(): Fragment {
  return { smarts: '', label: '', feedback: '' };
}

/** The key with one more fragment on the end. */
export function addFragment(key: AnswerKey): AnswerKey {
  return { ...key, required_fragments: [...key.required_fragments, emptyFragment()] };
}

/** The key without the fragment at `index`; out-of-range indices change nothing. */
export function removeFragment(key: AnswerKey, index: number): AnswerKey {
  return { ...key, required_fragments: key.required_fragments.filter((_, i) => i !== index) };
}

/** The key with one field of one fragment changed. */
export function updateFragment(
  key: AnswerKey,
  index: number,
  patch: Partial<Fragment>,
): AnswerKey {
  return {
    ...key,
    required_fragments: key.required_fragments.map((f, i) => (i === index ? { ...f, ...patch } : f)),
  };
}

/**
 * The checks that can carry weight, in the order the editor shows them.
 *
 * The molecular ion is deliberately absent. The backend reports that check but always scores
 * it at zero, because an answer key cannot be published unless its m/z matches the formula,
 * so the formula check already covers it. Keys written before that change still carry an
 * "ms" weight in their stored JSON; it is ignored at both ends, and showing a field for it
 * would promise an author something the grader will not honour.
 */
export const SCORED_CHECKS = ['formula', 'c13_signals', 'h1_signals', 'fragments'] as const;

/** What the editor labels each weight, rather than showing the raw field name. */
export const CHECK_LABELS: Record<string, string> = {
  formula: 'Molecular formula',
  c13_signals: '13C environments',
  h1_signals: '1H environments',
  fragments: 'Fragments (shared)',
};

/** Each scored weight with its current value, defaulting to 0 when a key omits one. */
export function scoredWeights(key: AnswerKey): { name: string; value: number }[] {
  return SCORED_CHECKS.map((name) => ({ name, value: key.weights[name] ?? 0 }));
}

/**
 * Whether the weights still add up, and by how much they are out.
 *
 * Only the scored checks count, so a legacy key carrying "ms": 0.1 reads as 0.90 and prompts
 * the author to rebalance, which is the truth: that 0.1 no longer buys anything.
 *
 * Not an error: the backend does not require it, and an author may deliberately make one
 * question's checks worth less. It is worth saying out loud, though, because weights that sum
 * to 1.4 quietly inflate every partial mark. Tolerance is 0.001 to absorb binary floating point.
 */
export function weightTotal(key: AnswerKey): { total: number; balanced: boolean } {
  const total = scoredWeights(key).reduce((a, w) => a + w.value, 0);
  return { total, balanced: Math.abs(total - 1) < 0.001 };
}

/** Publishing is refused unless the key validates, so the button follows the report. */
export function canPublish(report: ValidationReport | null, status: string): boolean {
  return report?.ok === true && status !== 'published';
}

/**
 * Whether a chosen file can be uploaded, checked before sending it.
 *
 * The API enforces all of this itself; repeating it here turns a 422 after a 20 MB upload into
 * an immediate message.
 *
 * @param file The file the author picked.
 * @returns ok, with the reason when it is not.
 */
export function checkSpectrumFile(file: { name: string; size: number }): {
  ok: boolean;
  reason: string;
} {
  const name = file.name.toLowerCase();
  if (!SPECTRUM_EXTENSIONS.some((ext) => name.endsWith(ext))) {
    return { ok: false, reason: `Expected a JCAMP-DX file (${SPECTRUM_EXTENSIONS.join(', ')}).` };
  }
  if (file.size > MAX_SPECTRUM_BYTES) {
    const mb = (file.size / 1024 / 1024).toFixed(1);
    return { ok: false, reason: `That file is ${mb} MB; the limit is 20 MB.` };
  }
  if (file.size === 0) return { ok: false, reason: 'That file is empty.' };
  return { ok: true, reason: '' };
}
