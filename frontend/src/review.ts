// The review queue's logic, kept out of the component so it can be tested.
//
// An item is a structure a student drew that passed every check on the question's data
// without being an accepted answer. The author decides whether it is a second right
// answer. See backend/app/routers/review.py.

import { API_URL, type QuestionReviewItem, type ReviewItem } from './api';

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

// --- questions waiting for a second pair of eyes -------------------------------------------

/**
 * A one-line summary of the questions waiting for a reviewer.
 *
 * @param items The question queue.
 * @returns Text for the heading, e.g. '2 questions waiting for a reviewer.'.
 */
export function questionQueueSummary(items: QuestionReviewItem[]): string {
  if (items.length === 0) return 'No questions waiting for a reviewer.';
  const q = items.length === 1 ? 'question is' : 'questions are';
  return `${items.length} ${q} waiting for a reviewer.`;
}

/**
 * What the deterministic checks already found, for the reviewer to read first.
 *
 * RDKit has compared the formula, the signal counts and the fragments against every
 * accepted answer before the question could be published at all, so a reviewer should not
 * be re-deriving any of that by hand. A failing report should be impossible here, because
 * publish refuses an invalid key; showing it rather than hiding it means a question that
 * somehow arrived broken is visible rather than silently approvable.
 *
 * @param item The question awaiting review.
 * @returns A severity for styling, a short label for the chip, and the detail to show
 *   beneath it, which is empty when the checks pass.
 */
export function validationSummary(item: QuestionReviewItem): {
  tone: 'ok' | 'warn' | 'error';
  label: string;
  text: string;
} {
  const report = item.validation_report;
  if (!report.ok) {
    return {
      tone: 'error',
      label: 'Key does not validate',
      text: report.errors.join('; '),
    };
  }
  if (report.warnings.length > 0) {
    return {
      tone: 'warn',
      label: 'Key has warnings',
      text: report.warnings.join('; '),
    };
  }
  // No detail text: a passing check is a non-event, and spending a paragraph on it buries
  // the one thing on the card that would need reading if it ever failed.
  return { tone: 'ok', label: 'Key checks pass', text: '' };
}

/**
 * Describe the answer key in one line.
 *
 * @param item The question awaiting review.
 * @returns Text such as 'C4H8O2 · 2 accepted answers'.
 */
export function keyLabel(item: QuestionReviewItem): string {
  const n = item.accepted.length;
  const answers = n === 1 ? 'accepted answer' : 'accepted answers';
  return `${item.formula} · ${n} ${answers}`;
}

/**
 * Whether a send-back may be submitted.
 *
 * Approving needs no explanation; sending a question back does, because the author has to
 * know what to change and nothing else carries the reason to them.
 *
 * @param approve Whether the reviewer is approving.
 * @param note The note typed so far.
 * @returns Whether the decision can be sent, and why not when it cannot.
 */
export function canSubmitDecision(
  approve: boolean,
  note: string,
): { ready: boolean; reason: string } {
  if (approve) return { ready: true, reason: '' };
  if (note.trim() === '') {
    return { ready: false, reason: 'Say what needs changing before sending it back.' };
  }
  return { ready: true, reason: '' };
}

/**
 * What the whole screen has waiting, for the page heading.
 *
 * Both queues load separately, so either count may still be unknown. Saying "2 decisions"
 * while the other queue is still arriving would be wrong a moment later; this waits.
 *
 * @param questions Questions awaiting a reviewer, or null while loading.
 * @param attempts Student structures awaiting a decision, or null while loading.
 * @returns A sentence for the page subtitle.
 */
export function reviewTotal(questions: number | null, attempts: number | null): string {
  if (questions === null || attempts === null) return 'Counting what is waiting…';
  const total = questions + attempts;
  if (total === 0) return 'Nothing is waiting on you.';
  const d = total === 1 ? 'decision is' : 'decisions are';
  return `${total} ${d} waiting on you.`;
}

// --- the queue as one list of things to decide ---------------------------------------------

/** One thing waiting on the reviewer, of either kind. */
export type ReviewTask =
  | { kind: 'question'; id: string; item: QuestionReviewItem }
  | { kind: 'attempt'; id: string; item: ReviewItem };

/** A labelled run of tasks in the list. */
export interface TaskSection {
  key: 'questions' | 'attempts';
  title: string;
  tasks: ReviewTask[];
}

/**
 * The id a task is selected by.
 *
 * Prefixed by kind, because a question id and an attempt id are both small integers and
 * would otherwise collide the moment both queues held item 1.
 *
 * @param kind Which queue the task came from.
 * @param id The item's own id.
 * @returns A key unique across both queues.
 */
export function taskId(kind: 'question' | 'attempt', id: number): string {
  return `${kind}:${id}`;
}

/**
 * Build the list the reviewer picks from.
 *
 * Questions first: they block another instructor from using their own question, while a
 * flagged attempt is already marked and waiting only on a decision about the key.
 *
 * @param questions Questions awaiting a reviewer, or null while loading.
 * @param attempts Student structures awaiting a decision, or null while loading.
 * @returns The sections, each with its tasks; empty sections are dropped.
 */
export function buildTaskList(
  questions: QuestionReviewItem[] | null,
  attempts: ReviewItem[] | null,
): TaskSection[] {
  const sections: TaskSection[] = [];
  if (questions && questions.length > 0) {
    sections.push({
      key: 'questions',
      title: 'Questions from other instructors',
      tasks: questions.map((item) => ({
        kind: 'question' as const,
        id: taskId('question', item.question_id),
        item,
      })),
    });
  }
  if (attempts && attempts.length > 0) {
    sections.push({
      key: 'attempts',
      title: 'Structures students drew',
      tasks: attempts.map((item) => ({
        kind: 'attempt' as const,
        id: taskId('attempt', item.attempt_id),
        item,
      })),
    });
  }
  return sections;
}

/** Every task in the list, in the order it is shown. */
export function flattenTasks(sections: TaskSection[]): ReviewTask[] {
  return sections.flatMap((s) => s.tasks);
}

/**
 * What to select once the queue has changed.
 *
 * After a decision the task that was open is gone, and leaving the pane empty would make
 * the reviewer go back to the list for every single item. This keeps them working: hold
 * the current selection if it survived, otherwise take whatever is now in its place, and
 * failing that the last task.
 *
 * @param sections The list as it now stands.
 * @param current The id that was selected, or null.
 * @param previousIndex Where that id used to sit in the flattened list.
 * @returns The id to select, or null when nothing is left.
 */
export function nextSelection(
  sections: TaskSection[],
  current: string | null,
  previousIndex = 0,
): string | null {
  const tasks = flattenTasks(sections);
  if (tasks.length === 0) return null;
  if (current && tasks.some((t) => t.id === current)) return current;
  return tasks[Math.min(previousIndex, tasks.length - 1)].id;
}

/**
 * A one-line description of a task, for the list row.
 *
 * @param task The task.
 * @returns The title and the line of detail under it.
 */
export function taskLabel(task: ReviewTask): { title: string; detail: string } {
  if (task.kind === 'question') {
    return {
      title: task.item.title,
      detail: `${task.item.author_name} · ${task.item.formula}`,
    };
  }
  return {
    title: task.item.question_title,
    detail: `a student's structure · ${scoreLabel(task.item.score)}`,
  };
}
