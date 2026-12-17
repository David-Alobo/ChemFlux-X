// The review queue's logic, kept out of the component so it can be tested.
//
// An item is a structure a student drew that passed every check on the question's data
// without being an accepted answer. The author decides whether it is a second right
// answer. See backend/app/routers/review.py.

import { API_URL, type ReviewItem } from './api';

/** A question, with the attempts waiting on it. */
export interface ReviewGroup {
  questionId: number;
  title: string;
  items: ReviewItem[];
}

/**
 * Group the queue by question, keeping the order the server sent.
 *
 * The queue arrives oldest first, which is the order to work in, but a reviewer judging an
 * alternative answer is thinking about one question's chemistry at a time. Grouping keeps
 * that context together; within a group the oldest is still first, and a group's position
 * is set by its oldest item so the longest wait stays at the top.
 *
 * @param items The queue as the server sent it, oldest first.
 * @returns One group per question, in order of each question's oldest waiting attempt.
 */
export function groupByQuestion(items: ReviewItem[]): ReviewGroup[] {
  const groups = new Map<number, ReviewGroup>();
  for (const item of items) {
    const group = groups.get(item.question_id);
    if (group) {
      group.items.push(item);
    } else {
      groups.set(item.question_id, {
        questionId: item.question_id,
        title: item.question_title,
        items: [item],
      });
    }
  }
  return [...groups.values()];
}

/**
 * A one-line summary of what is waiting.
 *
 * @param items The queue.
 * @returns Text for the heading, e.g. '3 structures waiting on 2 questions'.
 */
export function queueSummary(items: ReviewItem[]): string {
  if (items.length === 0) return 'Nothing waiting for review.';
  const questions = new Set(items.map((i) => i.question_id)).size;
  const s = items.length === 1 ? 'structure' : 'structures';
  const q = questions === 1 ? 'question' : 'questions';
  return `${items.length} ${s} waiting on ${questions} ${q}.`;
}

/**
 * What the buttons should say and do for one item.
 *
 * An item whose structure has since been accepted — because another student proposed the
 * same one, or the author added it by hand — is not really a decision any more. Saying so
 * is better than offering a choice that has already been made: accepting it writes no new
 * version, which would look like the button did nothing.
 *
 * @param item The queue item.
 * @returns Whether to offer the decision, and the note to show instead.
 */
export function decisionState(item: ReviewItem): {
  decidable: boolean;
  note: string;
} {
  if (item.already_accepted) {
    return {
      decidable: false,
      note: 'This structure is already an accepted answer. Clearing it writes no new version.',
    };
  }
  return { decidable: true, note: '' };
}

/**
 * Describe the mark a student was given, for the reviewer's context.
 *
 * The score is a fraction the backend has already capped; showing it as a percentage
 * matches what the student saw in their feedback.
 *
 * @param score The attempt's score, 0 to 1.
 * @returns Text such as 'scored 80%'.
 */
export function scoreLabel(score: number): string {
  return `scored ${Math.round(score * 100)}%`;
}

/**
 * The URL that draws a structure.
 *
 * Drawn by the backend with RDKit rather than in the browser: the picture is read-only, and
 * mounting Ketcher's WebAssembly bundle to show one would cost far more than it is worth.
 *
 * @param structure The structure, as SMILES or a MOL block.
 * @param width Image width in pixels.
 * @param height Image height in pixels.
 * @returns A URL suitable for an <img> src.
 */
export function depictUrl(structure: string, width = 320, height = 220): string {
  const params = new URLSearchParams({
    structure,
    width: String(width),
    height: String(height),
  });
  return `${API_URL}/api/depict?${params.toString()}`;
}
