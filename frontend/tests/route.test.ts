import { describe, expect, it } from 'vitest';

import { parseRoute, routeHash, type Route } from '../src/route';

describe('parseRoute', () => {
  it.each(['', '#', '#/', '/'])('%o is the student view with nothing chosen', (hash) => {
    expect(parseRoute(hash)).toEqual({ name: 'solve', questionId: null });
  });

  it('reads a question id', () => {
    expect(parseRoute('#/12')).toEqual({ name: 'solve', questionId: 12 });
  });

  it.each(['#/author', '#/author/'])('%o is the author list', (hash) => {
    expect(parseRoute(hash)).toEqual({ name: 'author-list' });
  });

  it('reads the new-question route', () => {
    expect(parseRoute('#/author/new')).toEqual({ name: 'author-new' });
  });

  it('reads an edit route', () => {
    expect(parseRoute('#/author/7')).toEqual({ name: 'author-edit', questionId: 7 });
  });

  it('works without the leading hash', () => {
    expect(parseRoute('/author/7')).toEqual({ name: 'author-edit', questionId: 7 });
  });

  it.each(['#/author/zero', '#/author/0', '#/author/-3', '#/author/1.5'])(
    '%o falls back to the author list rather than erroring',
    (hash) => {
      expect(parseRoute(hash)).toEqual({ name: 'author-list' });
    },
  );

  it.each(['#/nonsense', '#/0', '#/-1'])('%o falls back to the student view', (hash) => {
    expect(parseRoute(hash)).toEqual({ name: 'solve', questionId: null });
  });

  it('ignores anything after the part it understands', () => {
    expect(parseRoute('#/author/7/extra')).toEqual({ name: 'author-edit', questionId: 7 });
  });
});

describe('routeHash', () => {
  const routes: Route[] = [
    { name: 'solve', questionId: null },
    { name: 'solve', questionId: 12 },
    { name: 'author-list' },
    { name: 'author-new' },
    { name: 'author-edit', questionId: 7 },
  ];

  it.each(routes)('round-trips %o', (route) => {
    expect(parseRoute(routeHash(route))).toEqual(route);
  });

  it('writes the hashes a link would use', () => {
    expect(routeHash({ name: 'author-new' })).toBe('#/author/new');
    expect(routeHash({ name: 'author-edit', questionId: 7 })).toBe('#/author/7');
  });
});

describe('the deep linking picker route', () => {
  it('is reached by #/deeplink', () => {
    expect(parseRoute('#/deeplink')).toEqual({ name: 'deeplink' });
  });

  it('round-trips through routeHash', () => {
    expect(parseRoute(routeHash({ name: 'deeplink' }))).toEqual({ name: 'deeplink' });
  });

  it('does not swallow a question whose id happens to start the same way', () => {
    // '#/12' is a question, not the picker. Only the exact word routes here.
    expect(parseRoute('#/deeplinks')).toEqual({ name: 'solve', questionId: null });
  });
});

describe('the review queue route', () => {
  it('parses #/author/review', () => {
    expect(parseRoute('#/author/review')).toEqual({ name: 'author-review' });
  });

  it('round-trips through routeHash', () => {
    expect(parseRoute(routeHash({ name: 'author-review' }))).toEqual({ name: 'author-review' });
  });

  it('does not swallow a question id', () => {
    // 'review' and 'new' are the only non-numeric segments; anything else is an id.
    expect(parseRoute('#/author/12')).toEqual({ name: 'author-edit', questionId: 12 });
  });
});
