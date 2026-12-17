import { describe, expect, it } from 'vitest';

import type { AnswerKey } from '../src/api';
import {
  acceptedText,
  addFragment,
  canPublish,
  checkSpectrumFile,
  emptyAnswerKey,
  emptyQuestionInput,
  numberOrNull,
  numberText,
  parseAccepted,
  CHECK_LABELS,
  removeFragment,
  scoredWeights,
  updateFragment,
  weightTotal,
} from '../src/answerKey';

describe('emptyAnswerKey', () => {
  it('matches the backend defaults', () => {
    const key = emptyAnswerKey();
    expect(key.stereo).toBe('ignore');
    expect(key.partial_cap).toBe(0.8);
    expect(key.allow_alternatives).toBe(true);
    expect(key.observed.ms_tolerance).toBe(0.5);
  });

  it('starts balanced', () => {
    expect(weightTotal(emptyAnswerKey()).balanced).toBe(true);
  });

  it('is a fresh object each time, not shared state', () => {
    const a = emptyAnswerKey();
    a.formula = 'C9H10O2';
    expect(emptyAnswerKey().formula).toBe('');
  });

  it('gives a draft the licence and visibility the API defaults to', () => {
    const q = emptyQuestionInput();
    expect(q.visibility).toBe('private');
    expect(q.licence).toBe('CC-BY-4.0');
  });
});

describe('parseAccepted', () => {
  it('takes one SMILES per line', () => {
    expect(parseAccepted('CCO\nOCC')).toEqual(['CCO', 'OCC']);
  });

  it('drops blank lines and surrounding space', () => {
    expect(parseAccepted('  CCO  \n\n\n  OCC\n')).toEqual(['CCO', 'OCC']);
  });

  it('is empty for an empty box', () => {
    expect(parseAccepted('')).toEqual([]);
    expect(parseAccepted('   \n  ')).toEqual([]);
  });

  it('round-trips through acceptedText', () => {
    const accepted = ['COc1ccc(C(C)=O)cc1', 'CC(=O)c1ccc(OC)cc1'];
    expect(parseAccepted(acceptedText(accepted))).toEqual(accepted);
  });
});

describe('numberOrNull', () => {
  it.each([
    ['7', 7],
    ['0', 0], // zero is a claim about the spectrum, not an absence
    ['150.1', 150.1],
    ['  12  ', 12],
    ['-3', -3],
  ])('%o -> %o', (text, expected) => {
    expect(numberOrNull(text)).toBe(expected);
  });

  it.each(['', '   ', 'abc', '1.2.3'])('%o is null, not NaN', (text) => {
    expect(numberOrNull(text)).toBeNull();
  });

  it('round-trips through numberText', () => {
    expect(numberOrNull(numberText(7))).toBe(7);
    expect(numberOrNull(numberText(null))).toBeNull();
    expect(numberText(0)).toBe('0'); // not '' — the box must still show the zero
  });
});

describe('fragments', () => {
  const withTwo = (): AnswerKey => addFragment(addFragment(emptyAnswerKey()));

  it('adds a blank fragment', () => {
    const key = addFragment(emptyAnswerKey());
    expect(key.required_fragments).toEqual([{ smarts: '', label: '', feedback: '' }]);
  });

  it('does not mutate the key it was given', () => {
    const before = emptyAnswerKey();
    addFragment(before);
    expect(before.required_fragments).toEqual([]);
  });

  it('updates one fragment and leaves the other alone', () => {
    const key = updateFragment(withTwo(), 1, { label: 'Ketone' });
    expect(key.required_fragments[0].label).toBe('');
    expect(key.required_fragments[1].label).toBe('Ketone');
  });

  it('keeps the other fields of the fragment it patches', () => {
    let key = updateFragment(withTwo(), 0, { smarts: '[CX3]=O' });
    key = updateFragment(key, 0, { label: 'Carbonyl' });
    expect(key.required_fragments[0]).toEqual({
      smarts: '[CX3]=O',
      label: 'Carbonyl',
      feedback: '',
    });
  });

  it('removes by index', () => {
    const key = removeFragment(updateFragment(withTwo(), 0, { label: 'first' }), 0);
    expect(key.required_fragments).toHaveLength(1);
    expect(key.required_fragments[0].label).toBe('');
  });

  it('ignores an index that is not there', () => {
    expect(removeFragment(withTwo(), 9).required_fragments).toHaveLength(2);
  });
});

describe('weightTotal', () => {
  it('is balanced for the defaults, despite floating point', () => {
    const { total, balanced } = weightTotal(emptyAnswerKey());
    expect(balanced).toBe(true);
    expect(total).toBeCloseTo(1, 10);
  });

  it('notices weights that no longer add up', () => {
    const key = emptyAnswerKey();
    key.weights.fragments = 0.75;
    const { total, balanced } = weightTotal(key);
    expect(balanced).toBe(false);
    expect(total).toBeCloseTo(1.4, 10);
  });

  it('handles an author removing a check entirely', () => {
    const key = emptyAnswerKey();
    delete key.weights.fragments;
    expect(weightTotal(key).total).toBeCloseTo(0.65, 10);
  });

  it('ignores an ms weight left over from an older key', () => {
    const key = emptyAnswerKey();
    key.weights.ms = 0.1;
    const { total, balanced } = weightTotal(key);
    expect(total).toBeCloseTo(1, 10);
    expect(balanced).toBe(true);
  });

  it('reads a fully legacy key as 0.90, which is the truth about it', () => {
    // What a key written before the molecular ion stopped being scored looks like.
    const key = emptyAnswerKey();
    key.weights = { formula: 0.2, c13_signals: 0.2, h1_signals: 0.15, ms: 0.1, fragments: 0.35 };
    const { total, balanced } = weightTotal(key);
    expect(total).toBeCloseTo(0.9, 10);
    expect(balanced).toBe(false);
  });
});

describe('scoredWeights', () => {
  it('offers exactly the checks the backend will pay for', () => {
    expect(scoredWeights(emptyAnswerKey()).map((w) => w.name)).toEqual([
      'formula',
      'c13_signals',
      'h1_signals',
      'fragments',
    ]);
  });

  it('never offers the molecular ion, even when a key still carries a weight for it', () => {
    const key = emptyAnswerKey();
    key.weights.ms = 0.1;
    expect(scoredWeights(key).some((w) => w.name === 'ms')).toBe(false);
  });

  it('reads a missing weight as zero rather than undefined', () => {
    const key = emptyAnswerKey();
    delete key.weights.c13_signals;
    expect(scoredWeights(key).find((w) => w.name === 'c13_signals')?.value).toBe(0);
  });

  it('has a human label for every scored check', () => {
    for (const { name } of scoredWeights(emptyAnswerKey())) {
      expect(CHECK_LABELS[name]).toBeTruthy();
    }
  });
});

describe('canPublish', () => {
  const ok = { ok: true, errors: [], warnings: [], computed: {} };
  const bad = { ok: false, errors: ['formula mismatch'], warnings: [], computed: {} };

  it('allows a valid draft', () => {
    expect(canPublish(ok, 'draft')).toBe(true);
  });

  it('refuses an invalid key', () => {
    expect(canPublish(bad, 'draft')).toBe(false);
  });

  it('refuses when nothing has been validated yet', () => {
    expect(canPublish(null, 'draft')).toBe(false);
  });

  it('refuses a question that is already published', () => {
    expect(canPublish(ok, 'published')).toBe(false);
  });
});

describe('checkSpectrumFile', () => {
  it.each(['nmr.jdx', 'NMR.JDX', 'a.dx', 'b.jcamp', 'c.jdf'])('accepts %o', (name) => {
    expect(checkSpectrumFile({ name, size: 1000 }).ok).toBe(true);
  });

  it.each(['spectrum.pdf', 'data.csv', 'noextension'])('rejects %o', (name) => {
    const { ok, reason } = checkSpectrumFile({ name, size: 1000 });
    expect(ok).toBe(false);
    expect(reason).toContain('JCAMP-DX');
  });

  it('rejects a file over the 20 MB limit before uploading it', () => {
    const { ok, reason } = checkSpectrumFile({ name: 'big.jdx', size: 21 * 1024 * 1024 });
    expect(ok).toBe(false);
    expect(reason).toContain('21.0 MB');
  });

  it('accepts a file exactly on the limit', () => {
    expect(checkSpectrumFile({ name: 'edge.jdx', size: 20 * 1024 * 1024 }).ok).toBe(true);
  });

  it('rejects an empty file', () => {
    expect(checkSpectrumFile({ name: 'empty.jdx', size: 0 }).reason).toContain('empty');
  });
});
