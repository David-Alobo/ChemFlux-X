// Whether there is anything to submit.
//
// Pressing Check on an empty canvas used to be graded: it scored zero, was saved as an
// attempt, and posted that zero to the VLE gradebook, so one stray click could cost a
// student the mark for the question. The backend refuses an empty submission outright; this
// catches it before a request is made at all, so the student gets an immediate nudge rather
// than a round trip and an error.
//
// It lives here rather than in the component so it can be tested without rendering, in the
// style access.ts already uses.

/**
 * Whether a structure from the editor holds no atoms.
 *
 * Ketcher exports an empty canvas as a V2000 MOL block whose counts line reports zero
 * atoms. That line is the fourth, and its first three characters are the atom count.
 *
 * The answer is false whenever emptiness is not certain. This check only ever suppresses a
 * request, so a wrong answer here would throw away a real submission; the backend applies
 * the same rule with a chemistry toolkit behind it and is the one that decides.
 *
 * @param molfile - The MOL block (or SMILES) the editor produced.
 * @returns True when there is nothing to submit.
 */
export function isEmptyStructure(molfile: string): boolean {
  if (!molfile?.trim()) return true;
  if (!molfile.includes('M  END')) return false;

  const countsLine = molfile.split(/\r?\n/)[3];
  if (countsLine === undefined) return false;

  const atoms = Number.parseInt(countsLine.slice(0, 3), 10);
  return Number.isInteger(atoms) && atoms === 0;
}

/** What to tell someone who pressed Check without drawing anything. */
export const EMPTY_STRUCTURE_HINT = 'Draw a structure before checking it.';
