/**
 * @vitest-environment jsdom
 */
import { describe, expect, it, vi } from 'vitest';

import { prefersReducedMotion, reveal, revealBehavior } from '../src/reveal';

/**
 * A window whose matchMedia answers the reduced-motion query.
 *
 * @param matches What to answer.
 * @returns Something shaped enough like a Window for prefersReducedMotion.
 */
function windowWith(matches: boolean) {
  return { matchMedia: (q: string) => ({ matches: q.includes('reduce') && matches }) } as Window;
}

describe('revealBehavior', () => {
  it('scrolls smoothly by default, so the student sees the page move', () => {
    expect(revealBehavior(false)).toBe('smooth');
  });

  it('jumps when the viewer asked for less motion', () => {
    // They still get taken there; they just are not moved through it.
    expect(revealBehavior(true)).toBe('auto');
  });
});

describe('prefersReducedMotion', () => {
  it('reads the media query', () => {
    expect(prefersReducedMotion(windowWith(true))).toBe(true);
    expect(prefersReducedMotion(windowWith(false))).toBe(false);
  });

  it('says no where the question cannot be asked', () => {
    // Same answer as "no preference", so a window without matchMedia needs no guard at the
    // call site.
    expect(prefersReducedMotion(undefined)).toBe(false);
    expect(prefersReducedMotion({} as Window)).toBe(false);
  });
});

describe('reveal', () => {
  it('scrolls the element the smallest distance that shows it', () => {
    // 'nearest', not 'start': the student needs the feedback and the structure they drew
    // on screen together, and 'start' would push the editor off the top.
    const scrollIntoView = vi.fn();
    reveal({ scrollIntoView } as unknown as Element, false);
    expect(scrollIntoView).toHaveBeenCalledWith({ behavior: 'smooth', block: 'nearest' });
  });

  it('passes the motion preference through', () => {
    const scrollIntoView = vi.fn();
    reveal({ scrollIntoView } as unknown as Element, true);
    expect(scrollIntoView).toHaveBeenCalledWith({ behavior: 'auto', block: 'nearest' });
  });

  it('does nothing when there is no element yet', () => {
    // A ref that has not attached is the normal first render, not a bug to guard at every
    // call site.
    expect(() => reveal(null, false)).not.toThrow();
  });
});
