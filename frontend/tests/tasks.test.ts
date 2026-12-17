import { describe, expect, it } from 'vitest';

import type { QuestionReviewItem, ReviewItem } from '../src/api';
import {
  buildTaskList,
  flattenTasks,
  nextSelection,
  reviewTotal,
  taskId,
  taskLabel,
} from '../src/review';

function question(id: number, over: Partial<QuestionReviewItem> = {}): QuestionReviewItem {
  return {
    question_id: id,
    title: `Question ${id}`,
    prompt_md: 'Formula C4H8O2.',
    version_no: 1,
    author_name: 'Ada',
    formula: 'C4H8O2',
    accepted: ['CCOC(C)=O'],
    payload: { formula: 'C4H8O2' },
    validation_report: { ok: true, errors: [], warnings: [], computed: {} },
    spectra: [],
    ...over,
  };
}

function attempt(id: number, over: Partial<ReviewItem> = {}): ReviewItem {
  return {
    attempt_id: id,
    question_id: 90 + id,
    question_title: `Attempt on ${id}`,
    version_no: 1,
    submitted_smiles: 'CCC(=O)OC',
    canonical_smiles: 'CCC(=O)OC',
    score: 0.8,
    submitted_at: '2026-12-17T19:15:02',
    already_accepted: false,
    ...over,
  };
}

describe('taskId', () => {
  it('keeps the two queues apart', () => {
    // Both are small integers from separate tables, so item 1 exists in each.
    expect(taskId('question', 1)).not.toBe(taskId('attempt', 1));
  });
});

describe('buildTaskList', () => {
  it('puts questions before attempts', () => {
    // A question in review blocks its author from using it; a flagged attempt is already
    // marked and waits only on a decision about the key.
    const sections = buildTaskList([question(1)], [attempt(1)]);
    expect(sections.map((s) => s.key)).toEqual(['questions', 'attempts']);
  });

  it('drops a section with nothing in it', () => {
    expect(buildTaskList([], [attempt(1)]).map((s) => s.key)).toEqual(['attempts']);
    expect(buildTaskList([question(1)], []).map((s) => s.key)).toEqual(['questions']);
  });

  it('is empty while the queues are still loading', () => {
    expect(buildTaskList(null, null)).toEqual([]);
  });

  it('gives every task an id unique across both queues', () => {
    const tasks = flattenTasks(buildTaskList([question(1)], [attempt(1)]));
    expect(new Set(tasks.map((t) => t.id)).size).toBe(2);
  });
});

describe('nextSelection', () => {
  const sections = buildTaskList([question(1), question(2)], [attempt(1)]);

  it('selects the first task when nothing is selected', () => {
    expect(nextSelection(sections, null)).toBe(taskId('question', 1));
  });

  it('keeps the current selection when it is still there', () => {
    expect(nextSelection(sections, taskId('question', 2))).toBe(taskId('question', 2));
  });

  it('takes whatever is now in the decided task’s place', () => {
    // Deciding the first question leaves the reviewer on the next one rather than sending
    // them back to the list for every single item.
    const after = buildTaskList([question(2)], [attempt(1)]);
    expect(nextSelection(after, taskId('question', 1), 0)).toBe(taskId('question', 2));
  });

  it('falls back to the last task when the end of the queue is decided', () => {
    const after = buildTaskList([question(1)], []);
    expect(nextSelection(after, taskId('attempt', 1), 2)).toBe(taskId('question', 1));
  });

  it('selects nothing when the queue is empty', () => {
    expect(nextSelection([], taskId('question', 1))).toBeNull();
  });
});

describe('taskLabel', () => {
  it('names a question by its title and author', () => {
    const [task] = flattenTasks(buildTaskList([question(1)], null));
    expect(taskLabel(task)).toEqual({ title: 'Question 1', detail: 'Ada · C4H8O2' });
  });

  it('names an attempt by the question it was drawn for', () => {
    // The attempt's own title means nothing to a reviewer; the question does.
    const [task] = flattenTasks(buildTaskList(null, [attempt(1)]));
    expect(taskLabel(task).title).toBe('Attempt on 1');
    expect(taskLabel(task).detail).toContain('scored 80%');
  });
});

describe('reviewTotal', () => {
  it('waits rather than announcing a number that is about to change', () => {
    expect(reviewTotal(2, null)).toContain('Counting');
    expect(reviewTotal(null, 1)).toContain('Counting');
  });

  it('adds both queues up', () => {
    expect(reviewTotal(2, 1)).toBe('3 decisions are waiting on you.');
  });

  it('agrees with itself in the singular', () => {
    expect(reviewTotal(1, 0)).toBe('1 decision is waiting on you.');
  });

  it('says so when there is nothing to do', () => {
    expect(reviewTotal(0, 0)).toBe('Nothing is waiting on you.');
  });
});
