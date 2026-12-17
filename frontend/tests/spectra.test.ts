import { describe, expect, it } from 'vitest';

import type { Spectrum } from '../src/api';
import { hasSimulated, nmrSpectra, spectraKey, spectrumFileName } from '../src/spectra';

function spectrum(partial: Partial<Spectrum> & Pick<Spectrum, 'id' | 'kind'>): Spectrum {
  return {
    filename: `${partial.kind}.jdx`,
    url: `/api/spectra/${partial.id}/file`,
    is_simulated: false,
    source: null,
    meta: {},
    ...partial,
  };
}

const ONE_H = spectrum({ id: 1, kind: '1H', is_simulated: true });
const THIRTEEN_C = spectrum({ id: 2, kind: '13C', is_simulated: true });
const IR = spectrum({ id: 3, kind: 'IR' });
const MS = spectrum({ id: 4, kind: 'MS' });

describe('nmrSpectra', () => {
  it('drops the kinds NMRium cannot read', () => {
    expect(nmrSpectra([ONE_H, IR, THIRTEEN_C, MS]).map((s) => s.kind)).toEqual(['1H', '13C']);
  });

  it('keeps the order the API gave', () => {
    expect(nmrSpectra([THIRTEEN_C, ONE_H]).map((s) => s.id)).toEqual([2, 1]);
  });

  it('copes with a question that has no NMR at all', () => {
    expect(nmrSpectra([IR, MS])).toEqual([]);
    expect(nmrSpectra([])).toEqual([]);
  });
});

describe('hasSimulated', () => {
  it('is true when any spectrum is simulated', () => {
    expect(hasSimulated([IR, ONE_H])).toBe(true);
  });

  it('is false for all-real and for empty', () => {
    expect(hasSimulated([IR, MS])).toBe(false);
    expect(hasSimulated([])).toBe(false);
  });
});

describe('spectraKey', () => {
  it('changes when the set changes', () => {
    expect(spectraKey([ONE_H, THIRTEEN_C])).toBe('1,2');
    expect(spectraKey([ONE_H])).not.toBe(spectraKey([ONE_H, THIRTEEN_C]));
  });

  it('is stable for the same set', () => {
    expect(spectraKey([ONE_H, THIRTEEN_C])).toBe(spectraKey([ONE_H, THIRTEEN_C]));
  });

  it('is empty for no spectra', () => {
    expect(spectraKey([])).toBe('');
  });
});

describe('spectrumFileName', () => {
  it('names an ordinary spectrum', () => {
    expect(spectrumFileName({ id: 1, kind: '1H' })).toBe('1H-NMR-1.jdx');
    expect(spectrumFileName({ id: 12, kind: '13C' })).toBe('13C-NMR-12.jdx');
  });

  it.each([
    ['1H {13C}', '1H-13C-NMR-7.jdx'],
    ['1H#frag', '1H-frag-NMR-7.jdx'],
    ['1H?x=1', '1H-x-1-NMR-7.jdx'],
    ['../../etc', '..-..-etc-NMR-7.jdx'],
  ])('makes %o path-safe', (kind, expected) => {
    const name = spectrumFileName({ id: 7, kind });
    expect(name).toBe(expected);
    expect(name).not.toMatch(/[#?\s]/);
  });

  it('falls back when the kind has nothing usable in it', () => {
    expect(spectrumFileName({ id: 3, kind: '???' })).toBe('NMR-NMR-3.jdx');
    expect(spectrumFileName({ id: 3, kind: '' })).toBe('NMR-NMR-3.jdx');
  });

  it('gives every spectrum of a question a different name', () => {
    const names = [ONE_H, THIRTEEN_C].map(spectrumFileName);
    expect(new Set(names).size).toBe(names.length);
  });
});
