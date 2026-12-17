import { describe, expect, it } from 'vitest';

import { accessFor, isAuthorRoute, mayAuthor, refusalFor } from '../src/access';
import type { Me } from '../src/api';
import type { Route } from '../src/route';

const SOLVE: Route = { name: 'solve', questionId: null };
const LIST: Route = { name: 'author-list' };
const NEW: Route = { name: 'author-new' };
const EDIT: Route = { name: 'author-edit', questionId: 3 };

function who(overrides: Partial<Me> = {}): Me {
  return {
    user_id: 1,
    display_name: 'Ada Lovelace',
    role: 'instructor',
    is_staff: true,
    launched: true,
    ...overrides,
  };
}

const STUDENT = who({ role: 'student', is_staff: false, display_name: 'Sam' });
const PICKER: Route = { name: 'deeplink' };

describe('isAuthorRoute', () => {
  it('knows the authoring screens', () => {
    expect([LIST, NEW, EDIT, PICKER].every(isAuthorRoute)).toBe(true);
  });

  it('leaves the solve side alone', () => {
    expect(isAuthorRoute(SOLVE)).toBe(false);
    expect(isAuthorRoute({ name: 'solve', questionId: 9 })).toBe(false);
  });
});

describe('mayAuthor', () => {
  it('follows is_staff, not the role name', () => {
    expect(mayAuthor(who())).toBe(true);
    expect(mayAuthor(who({ role: 'reviewer' }))).toBe(true);
    expect(mayAuthor(STUDENT)).toBe(false);
  });

  it('treats an unknown person as not staff', () => {
    expect(mayAuthor(null)).toBe(false);
  });

  it('does not accept a truthy non-true value', () => {
    // is_staff arrives from JSON; only an actual true should open the screens.
    expect(mayAuthor({ ...who(), is_staff: 1 as unknown as boolean })).toBe(false);
  });
});

describe('accessFor', () => {
  it('always shows the solve side, even before identity resolves', () => {
    expect(accessFor(SOLVE, null, true)).toBe('allow');
    expect(accessFor(SOLVE, STUDENT, false)).toBe('allow');
  });

  it('waits on an authoring route while identity is in flight', () => {
    expect(accessFor(LIST, null, true)).toBe('wait');
    expect(accessFor(EDIT, null, true)).toBe('wait');
  });

  it('refuses a student once identity is known', () => {
    expect(accessFor(LIST, STUDENT, false)).toBe('refuse');
    expect(accessFor(NEW, STUDENT, false)).toBe('refuse');
    expect(accessFor(EDIT, STUDENT, false)).toBe('refuse');
  });

  it('refuses when identity failed outright', () => {
    expect(accessFor(LIST, null, false)).toBe('refuse');
  });

  it('lets an instructor through', () => {
    expect(accessFor(LIST, who(), false)).toBe('allow');
    expect(accessFor(EDIT, who(), false)).toBe('allow');
  });

  it('never waits once loading is over, whoever is asking', () => {
    for (const person of [null, STUDENT, who()]) {
      expect(accessFor(LIST, person, false)).not.toBe('wait');
    }
  });
});

describe('refusalFor', () => {
  it('tells an unidentified person to launch again', () => {
    expect(refusalFor(null)).toMatch(/from your course/);
  });

  it('tells a student who to ask', () => {
    expect(refusalFor(STUDENT)).toMatch(/instructors/);
  });

  it('never says the same thing to both', () => {
    expect(refusalFor(null)).not.toBe(refusalFor(STUDENT));
  });
});

describe('the deep linking picker', () => {
  it('waits rather than refusing while identity is in flight', () => {
    expect(accessFor(PICKER, null, true)).toBe('wait');
  });

  it('is refused to a student', () => {
    // It lists questions and posting a choice signs a response as this tool.
    expect(accessFor(PICKER, STUDENT, false)).toBe('refuse');
  });

  it('is allowed to an instructor', () => {
    expect(accessFor(PICKER, who(), false)).toBe('allow');
  });
});
