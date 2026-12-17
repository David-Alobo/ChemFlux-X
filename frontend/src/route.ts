// Where in the app we are, read from the URL hash.
//
// A hash rather than a router: the app has three screens, and react-router would add a
// dependency to a bundle that is already far too large. The hash still gives deep links, so an
// author can send a colleague a link to a draft, and the parser below is a pure function,
// which is the part worth testing.

export type Route =
  | { name: 'solve'; questionId: number | null } // the student view, '' or '#/'
  | { name: 'deeplink' } //                         '#/deeplink'
  | { name: 'author-list' } //                      '#/author'
  | { name: 'author-new' } //                       '#/author/new'
  | { name: 'author-review' } //                    '#/author/review'
  | { name: 'author-edit'; questionId: number }; //  '#/author/12'

/**
 * Read a route out of a URL hash.
 *
 * Anything unrecognised falls back to the student view rather than showing an error page: a
 * mistyped or stale link should land somewhere usable.
 *
 * @param hash The hash, with or without its leading '#', e.g. '#/author/12'.
 * @returns The route it names.
 */
export function parseRoute(hash: string): Route {
  const parts = (hash || '')
    .replace(/^#/, '')
    .split('/')
    .filter((p) => p !== '');

  if (parts[0] === 'deeplink') return { name: 'deeplink' };
  if (parts[0] !== 'author') {
    const id = Number(parts[0]);
    return { name: 'solve', questionId: Number.isInteger(id) && id > 0 ? id : null };
  }
  if (parts.length === 1) return { name: 'author-list' };
  if (parts[1] === 'new') return { name: 'author-new' };
  if (parts[1] === 'review') return { name: 'author-review' };

  const id = Number(parts[1]);
  return Number.isInteger(id) && id > 0
    ? { name: 'author-edit', questionId: id }
    : { name: 'author-list' };
}

/** The hash for a route, so links and parseRoute cannot drift apart. */
export function routeHash(route: Route): string {
  switch (route.name) {
    case 'solve':
      return route.questionId == null ? '#/' : `#/${route.questionId}`;
    case 'deeplink':
      return '#/deeplink';
    case 'author-list':
      return '#/author';
    case 'author-new':
      return '#/author/new';
    case 'author-review':
      return '#/author/review';
    case 'author-edit':
      return `#/author/${route.questionId}`;
  }
}
