import { describe, expect, it } from 'vitest';

import type { ReviewItem } from '../src/api';
import {
  decisionState,
  depictUrl,
  groupByQuestion,
  queueSummary,
  scoreLabel,
} from '../src/review';

function item(over: Partial<ReviewItem> = {}): ReviewItem {
  return {
    attempt_id: 1,
    question_id: 10,
    question_title: 'Unknown ester: C4H8O2',
    version_no: 1,
    submitted_smiles: 'CCC(=O)OC',
    canonical_smiles: 'CCC(=O)OC',
    score: 0.8,
    submitted_at: '2026-12-17T10:00:00+00:00',
    already_accepted: false,
    ...over,
  };
}

describe('groupByQuestion', () => {
  it('puts attempts on the same question together', () => {
    const groups = groupByQuestion([
      item({ attempt_id: 1, question_id: 10 }),
      item({ attempt_id: 2, question_id: 20 }),
      item({ attempt_id: 3, question_id: 10 }),
    ]);
    expect(groups.map((g) => g.questionId)).toEqual([10, 20]);
    expect(groups[0].items.map((i) => i.attempt_id)).toEqual([1, 3]);
  });

  it('keeps the longest wait first', () => {
    // The server sends oldest first; a group takes the position of its oldest item, so
    // the question somebody has been waiting longest on stays at the top.
    const groups = groupByQuestion([
      item({ attempt_id: 1, question_id: 20 }),
      item({ attempt_id: 2, question_id: 10 }),
    ]);
    expect(groups.map((g) => g.questionId)).toEqual([20, 10]);
  });

  it('keeps each group in the order it was sent', () => {
    const groups = groupByQuestion([
      item({ attempt_id: 5 }),
      item({ attempt_id: 6 }),
      item({ attempt_id: 7 }),
    ]);
    expect(groups[0].items.map((i) => i.attempt_id)).toEqual([5, 6, 7]);
  });

  it('carries the title through', () => {
    expect(groupByQuestion([item({ question_title: 'Aldehyde A' })])[0].title).toBe('Aldehyde A');
  });

  it('returns nothing for an empty queue', () => {
    expect(groupByQuestion([])).toEqual([]);
  });
});

describe('queueSummary', () => {
  it('says so when there is nothing', () => {
    expect(queueSummary([])).toBe('Nothing waiting for review.');
  });

  it('uses the singular for one of each', () => {
    expect(queueSummary([item()])).toBe('1 structure waiting on 1 question.');
  });

  it('counts questions, not attempts', () => {
    const summary = queueSummary([
      item({ attempt_id: 1, question_id: 10 }),
      item({ attempt_id: 2, question_id: 10 }),
      item({ attempt_id: 3, question_id: 20 }),
    ]);
    expect(summary).toBe('3 structures waiting on 2 questions.');
  });
});

describe('decisionState', () => {
  it('offers the decision normally', () => {
    expect(decisionState(item()).decidable).toBe(true);
  });

  it('withdraws it once the structure is already accepted', () => {
    // Accepting again writes no new version, so a button labelled "Accept" would look
    // like it had done nothing.
    const state = decisionState(item({ already_accepted: true }));
    expect(state.decidable).toBe(false);
    expect(state.note).toMatch(/already an accepted answer/i);
  });
});

describe('scoreLabel', () => {
  it.each([
    [0, 'scored 0%'],
    [0.8, 'scored 80%'],
    [1, 'scored 100%'],
    [0.666, 'scored 67%'],
  ])('renders %s as %s', (score, expected) => {
    expect(scoreLabel(score)).toBe(expected);
  });
});

describe('depictUrl', () => {
  it('points at the drawing endpoint', () => {
    expect(depictUrl('CCO')).toContain('/api/depict?');
  });

  it('escapes a structure that would otherwise break the query string', () => {
    // SMILES are full of #, + and / - all of which mean something else in a URL.
    const url = depictUrl('C#N');
    expect(url).toContain('structure=C%23N');
    expect(url).not.toContain('C#N');
  });

  it('carries the size through', () => {
    const url = depictUrl('CCO', 400, 300);
    expect(url).toContain('width=400');
    expect(url).toContain('height=300');
  });

  it('survives a MOL block, newlines and all', () => {
    const molblock = '\n  Ketcher\n\n  1  0  0\nM  END\n';
    expect(() => new URL(depictUrl(molblock), 'http://localhost')).not.toThrow();
  });
});
