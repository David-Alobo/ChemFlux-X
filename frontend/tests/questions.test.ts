import { describe, expect, it } from 'vitest';

import type { QuestionSummary } from '../src/api';
import { groupByStatus, statusExplanation, statusLabel } from '../src/questions';

function q(id: number, status: string): QuestionSummary {
  return {
    id,
    title: `Question ${id}`,
    type: 'structure_elucidation',
    status,
    visibility: 'public',
    version_no: 1,
  };
}

describe('groupByStatus', () => {
  it('keeps a question awaiting review out of the published pile', () => {
    // It is published to the bank in the author's eyes and absent from it in everyone
    // else's, so calling it published would be telling them it is live when it is not.
    const { drafts, inReview, published } = groupByStatus([q(1, 'in_review')]);
    expect(inReview.map((x) => x.id)).toEqual([1]);
    expect(drafts).toEqual([]);
    expect(published).toEqual([]);
  });

  it('splits the three piles', () => {
    const { drafts, inReview, published } = groupByStatus([
      q(1, 'draft'),
      q(2, 'in_review'),
      q(3, 'published'),
    ]);
    expect(drafts.map((x) => x.id)).toEqual([1]);
    expect(inReview.map((x) => x.id)).toEqual([2]);
    expect(published.map((x) => x.id)).toEqual([3]);
  });

  it('keeps a retired question visible rather than dropping it', () => {
    expect(groupByStatus([q(9, 'retired')]).published.map((x) => x.id)).toEqual([9]);
  });

  it('keeps the order it was given', () => {
    const { published } = groupByStatus([q(3, 'published'), q(1, 'published')]);
    expect(published.map((x) => x.id)).toEqual([3, 1]);
  });
});

describe('statusLabel', () => {
  it.each([
    ['draft', 'Draft'],
    ['in_review', 'Awaiting review'],
    ['published', 'Published'],
    ['retired', 'Retired'],
  ])('calls %s %s', (status, expected) => {
    expect(statusLabel(status)).toBe(expected);
  });

  it('shows a status it does not know rather than nothing', () => {
    expect(statusLabel('archived')).toBe('archived');
  });
});

describe('statusExplanation', () => {
  it('explains what awaiting review means for the author', () => {
    expect(statusExplanation('in_review')).toContain('another instructor');
  });

  it('says nothing about a status that speaks for itself', () => {
    expect(statusExplanation('published')).toBe('');
    expect(statusExplanation('draft')).toBe('');
  });
});
