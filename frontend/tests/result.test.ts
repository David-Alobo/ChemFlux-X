import { describe, expect, it } from 'vitest';

import { gradeNotice, resultHeading, resultTone, scorePercent } from '../src/result';

describe('resultTone', () => {
  it('is correct for a right answer', () => {
    expect(resultTone({ correct: true, needs_review: false })).toBe('correct');
  });

  it('is review for a structure that fits the data but is not the key', () => {
    expect(resultTone({ correct: false, needs_review: true })).toBe('review');
  });

  it('is partial for everything else', () => {
    expect(resultTone({ correct: false, needs_review: false })).toBe('partial');
  });

  it('prefers correct when the backend sets both', () => {
    // Should not happen, but a student seeing "sent for review" on a right answer would be
    // worse than the other way round, so the order of the checks is deliberate.
    expect(resultTone({ correct: true, needs_review: true })).toBe('correct');
  });
});

describe('scorePercent', () => {
  it.each([
    [1, 100],
    [0, 0],
    [0.6133333, 61],
    [0.4266666, 43],
    [0.005, 1],
    [0.004, 0],
  ])('%f -> %i%%', (score, percent) => {
    expect(scorePercent(score)).toBe(percent);
  });
});

describe('resultHeading', () => {
  it('names the three outcomes', () => {
    expect(resultHeading({ correct: true, needs_review: false, score: 1 })).toBe('Correct');
    expect(resultHeading({ correct: false, needs_review: true, score: 0.8 })).toBe(
      'Sent for instructor review',
    );
    expect(resultHeading({ correct: false, needs_review: false, score: 0.6133 })).toBe(
      'Not yet: 61%',
    );
  });

  it('never shows a fractional percentage', () => {
    const heading = resultHeading({ correct: false, needs_review: false, score: 1 / 3 });
    expect(heading).toBe('Not yet: 33%');
    expect(heading).not.toMatch(/\./);
  });
});

describe('gradeNotice', () => {
  it('says nothing when the platform accepted the mark', () => {
    expect(gradeNotice({ grade_reported: true })).toBeNull();
  });

  it('says nothing when there was no gradebook involved', () => {
    expect(gradeNotice({ grade_reported: null })).toBeNull();
    expect(gradeNotice({})).toBeNull();
  });

  it('tells the student when the platform refused it', () => {
    // The panel around it is identical either way, so silence here reads as success.
    expect(gradeNotice({ grade_reported: false })).toMatch(/not recorded/i);
  });
});
