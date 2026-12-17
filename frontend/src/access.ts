// What the person at the keyboard is allowed to see.
//
// The session is an HttpOnly cookie the page cannot read, so the only source of truth is
// GET /api/me. This module holds the decision itself, away from any component, so it can be
// tested without rendering: given a route and who is asking, show it, wait, or refuse.
//
// None of this is a security boundary. The backend refuses a student's request to an author
// route with 403 whatever the page does; hiding the screens is so a student is not offered
// buttons that will fail.

import type { Me } from './api';
import type { Route } from './route';

/**
 * The routes that read or change answer keys.
 *
 * 'deeplink' is here because the picker lists questions for an instructor to attach to an
 * activity, and because posting a choice signs a response as this tool. The backend refuses
 * a student either way; this keeps the screen from being offered at all.
 */
const AUTHOR_ROUTES = new Set<Route['name']>([
  'deeplink',
  'author-list',
  'author-new',
  'author-edit',
]);

/** Whether a route is part of the authoring side. */
export function isAuthorRoute(route: Route): boolean {
  return AUTHOR_ROUTES.has(route.name);
}

/**
 * Whether this person may author questions.
 *
 * Unknown means no. While /api/me is in flight, or if it failed, the answer is false, so a
 * failed request never opens the authoring screens.
 */
export function mayAuthor(me: Me | null): boolean {
  return me?.is_staff === true;
}

/** What the app should render for a route, given who is asking. */
export type Access = 'allow' | 'wait' | 'refuse';

/**
 * Decide whether to render a route, hold off, or refuse it.
 *
 * `wait` only ever applies to an authoring route: the solve side is open to everyone, so
 * there is no reason to make a student stare at a spinner while identity resolves.
 */
export function accessFor(route: Route, me: Me | null, loading: boolean): Access {
  if (!isAuthorRoute(route)) return 'allow';
  if (loading) return 'wait';
  return mayAuthor(me) ? 'allow' : 'refuse';
}

/**
 * What to tell someone who cannot author.
 *
 * A student who followed a link gets a different sentence from someone whose session never
 * resolved, because the fixes are different: one is not for them, the other may be a reload.
 */
export function refusalFor(me: Me | null): string {
  if (me === null) {
    return 'We could not tell who you are. Open the activity from your course again.';
  }
  return 'Authoring is for instructors. Ask whoever runs your course if you need access.';
}
