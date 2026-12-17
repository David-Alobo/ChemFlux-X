// Picking and naming the spectra handed to NMRium. Kept out of the component because the
// naming rule has a sharp edge: file-collection treats a name like a URL path, so a '#', '?'
// or space in it silently truncates or mangles the entry, and `kind` comes from the server.

import type { Spectrum } from './api';

/** Kinds that NMRium cannot read; they get their own viewers in a later phase. */
const NOT_NMR = ['IR', 'MS'];

/** Only the NMR spectra, in the order the API gave them. */
export function nmrSpectra(spectra: Spectrum[]): Spectrum[] {
  return spectra.filter((s) => !NOT_NMR.includes(s.kind));
}

/** True if any spectrum was simulated, which the page has to say out loud. */
export function hasSimulated(spectra: Spectrum[]): boolean {
  return spectra.some((s) => s.is_simulated);
}

/**
 * A stable identity for a set of spectra, used as the effect key so the viewer reloads when
 * the question changes but not when React re-renders.
 */
export function spectraKey(spectra: Spectrum[]): string {
  return spectra.map((s) => s.id).join(',');
}

/**
 * The name NMRium shows in its spectra list. Anything that is not a letter, digit, dot, dash
 * or underscore becomes '-', so a kind like "1H {13C}" cannot break the file collection.
 */
export function spectrumFileName(spectrum: Pick<Spectrum, 'id' | 'kind'>): string {
  const kind = spectrum.kind.replace(/[^A-Za-z0-9._-]+/g, '-').replace(/^-+|-+$/g, '');
  return `${kind || 'NMR'}-NMR-${spectrum.id}.jdx`;
}
