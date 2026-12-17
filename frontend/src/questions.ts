// How an author's own questions are described back to them.
//
// Kept out of the components so the rules are testable: which pile a question belongs in,
// and what its status is called in words. See backend/app/models.py for the statuses and
// backend/app/publication.py for what moves a question between them.

import type { QuestionSummary } from './api';

/** An author's questions, split into the piles they are asked about. */
export interface QuestionPiles {
  drafts: QuestionSummary[];
  inReview: QuestionSummary[];
  published: QuestionSummary[];
}

/**
 * Split an author's questions by what has happened to them.
 *
 * A question awaiting review is neither: it is not a draft the author can still work on
 * without consequence, and it is not in the bank. Listing it as published would tell its
 * author their question is live when nobody can find it yet.
 *
 * @param questions The author's questions, as /api/questions returns them.
 * @returns The three piles, each in the order given.
 */
export function groupByStatus(questions: QuestionSummary[]): QuestionPiles {
  return {
    drafts: questions.filter((q) => q.status === 'draft'),
    inReview: questions.filter((q) => q.status === 'in_review'),
    // Anything else, so a retired question stays visible rather than vanishing from the
    // only screen its author has.
    published: questions.filter((q) => q.status !== 'draft' && q.status !== 'in_review'),
  };
}

/**
 * The status in words, for a badge.
 *
 * @param status The status as the API gives it.
 * @returns Text to show; the raw status if it is one this build does not know.
 */
export function statusLabel(status: string): string {
  switch (status) {
    case 'draft':
      return 'Draft';
    case 'in_review':
      return 'Awaiting review';
    case 'published':
      return 'Published';
    case 'retired':
      return 'Retired';
    default:
      return status;
  }
}

/**
 * What to tell an author about where their question stands.
 *
 * @param status The status as the API gives it.
 * @returns A sentence, or '' when the status speaks for itself.
 */
export function statusExplanation(status: string): string {
  if (status === 'in_review') {
    return 'Published to the shared bank, waiting for another instructor to look it over. ' +
      'It is not in the bank until they approve it.';
  }
  return '';
}
