// How a graded attempt is presented. Kept out of the component so it can be tested directly:
// the three outcomes (correct, sent for review, partial) are the part worth getting right, and
// they are easy to get wrong because "needs_review" and "correct" can both be true-ish.

import type { AttemptResult } from './api';

export type Tone = 'correct' | 'review' | 'partial';

/**
 * Which of the three outcomes an attempt is.
 *
 * `correct` wins over `needs_review`: the backend sets needs_review on a structure that fits
 * every check but is not the answer key, so a structure that *is* the key is simply correct.
 */
export function resultTone(result: Pick<AttemptResult, 'correct' | 'needs_review'>): Tone {
  if (result.correct) return 'correct';
  return result.needs_review ? 'review' : 'partial';
}

/** The score as a whole percentage, as shown to the student. */
export function scorePercent(score: number): number {
  return Math.round(score * 100);
}

/** The heading above the feedback. */
export function resultHeading(
  result: Pick<AttemptResult, 'correct' | 'needs_review' | 'score'>,
): string {
  switch (resultTone(result)) {
    case 'correct':
      return 'Correct';
    case 'review':
      return 'Sent for instructor review';
    case 'partial':
      return `Not yet: ${scorePercent(result.score)}%`;
  }
}
