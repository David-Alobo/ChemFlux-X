// Bringing a result into view after the student asks for one.
//
// The answer panel sits below the spectra, which are 460px tall, so on a laptop the feedback
// arrives off the bottom of the window: the student clicks "Check my structure" and, as far
// as they can see, nothing happens. Scrolling to it is the whole fix.
//
// The decision is here rather than in the component so it can be tested without a renderer,
// and so the reduced-motion rule is stated once.

/**
 * How to animate a scroll, given the viewer's motion preference.
 *
 * Smooth scrolling is the clearer signal -- the page visibly moves, so the student knows
 * their click did something -- but it is exactly the kind of motion people turn off, and for
 * some it causes nausea. Honour that: they still get there, just immediately.
 *
 * @param reducedMotion Whether the viewer asked for less motion.
 * @returns The behaviour to pass to scrollIntoView.
 */
export function revealBehavior(reducedMotion: boolean): ScrollBehavior {
  return reducedMotion ? 'auto' : 'smooth';
}

/**
 * Whether the viewer has asked for less motion.
 *
 * Returns false where the question cannot be asked, which is the same answer as "no
 * preference" and keeps this usable in a test environment without matchMedia.
 *
 * @param view The window to ask. Defaults to the global one.
 * @returns True if prefers-reduced-motion is set.
 */
export function prefersReducedMotion(view: Window | undefined = globalThis.window): boolean {
  return view?.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;
}

/**
 * Scroll an element just far enough to be visible.
 *
 * `block: 'nearest'` rather than 'start': the student needs to see the feedback *and* the
 * structure they drew, and scrolling the feedback to the top of the window would push the
 * editor off it.
 *
 * @param element The element to reveal. Null is ignored, so a caller holding a ref that has
 *   not attached yet needs no guard of its own.
 * @param reducedMotion Whether the viewer asked for less motion.
 */
export function reveal(element: Element | null, reducedMotion: boolean): void {
  element?.scrollIntoView({ behavior: revealBehavior(reducedMotion), block: 'nearest' });
}
