import { describe, expect, it } from 'vitest';

import { isEmptyStructure } from '../src/structure';

/** An empty canvas, as Ketcher exports it. */
const EMPTY_KETCHER = `
  Ketcher 12172026152

  0  0  0     0  0            999 V2000
M  END
`;

/** Ethanol, as Ketcher exports it: a counts line reporting three atoms. */
const ETHANOL = `
  Ketcher 12172026152

  3  2  0     0  0            999 V2000
    0.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    0.8660    0.5000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    1.7320    0.0000    0.0000 O   0  0  0  0  0  0  0  0  0  0  0  0
  1  2  1  0     0  0
  2  3  1  0     0  0
M  END
`;

describe('isEmptyStructure', () => {
  it('calls a canvas that was never drawn on empty', () => {
    expect(isEmptyStructure(EMPTY_KETCHER)).toBe(true);
  });

  it('calls a drawn molecule not empty', () => {
    expect(isEmptyStructure(ETHANOL)).toBe(false);
  });

  it.each([
    ['an empty string', ''],
    ['whitespace', '   \n  '],
  ])('calls %s empty', (_label, text) => {
    expect(isEmptyStructure(text)).toBe(true);
  });

  it('treats SMILES as something to submit', () => {
    expect(isEmptyStructure('CCO')).toBe(false);
  });

  it('counts the atoms of a chemically impossible drawing rather than calling it empty', () => {
    // Five bonds on a carbon. The backend will mark it wrong; it is still a real answer and
    // must reach the backend to be marked, not be swallowed here.
    const badValence = `
  Ketcher 12172026152

  6  5  0     0  0            999 V2000
    0.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    0.8660    0.5000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    1.7320    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    0.0000    1.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
    0.0000   -1.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
   -1.0000    0.0000    0.0000 C   0  0  0  0  0  0  0  0  0  0  0  0
  1  2  1  0     0  0
  1  3  1  0     0  0
  1  4  1  0     0  0
  1  5  1  0     0  0
  1  6  1  0     0  0
M  END
`;
    expect(isEmptyStructure(badValence)).toBe(false);
  });

  it('says not empty when it cannot tell, so a real answer is never thrown away', () => {
    // A MOL block whose counts line is missing or unreadable. The backend decides.
    expect(isEmptyStructure('M  END')).toBe(false);
    expect(isEmptyStructure('\n\n\nnot a counts line\nM  END')).toBe(false);
  });
});
