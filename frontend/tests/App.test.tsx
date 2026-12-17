/**
 * @vitest-environment jsdom
 *
 * What the page offers each kind of person.
 *
 * access.test.ts already covers the decision itself, as a pure function. This covers the
 * wiring around it, which is where the decision can be correct and the page still wrong: a
 * link rendered from the wrong predicate, a screen rendered beside its refusal instead of
 * instead of it, a name shown for nobody. The backend refuses an author route with 403
 * whatever happens here (backend/tests/integration/test_auth.py, and a real Moodle launch in
 * docs/lti-testing.md); this is about not offering a student buttons that would fail.
 */

import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import type { Me } from '../src/api';

// The heavy children, stubbed so this file never loads Ketcher's WebAssembly or NMRium.
// Each renders a marker, so a test can tell "the screen appeared" from "something rendered".
vi.mock('../src/components/StructureEditor', () => ({
  StructureEditor: () => <div data-testid="structure-editor" />,
}));
vi.mock('../src/components/SpectraViewer', () => ({
  SpectraViewer: () => <div data-testid="spectra-viewer" />,
}));
vi.mock('../src/components/AuthorList', () => ({
  AuthorList: () => <div data-testid="author-list">My questions</div>,
}));
vi.mock('../src/components/QuestionEditor', () => ({
  QuestionEditor: () => <div data-testid="question-editor" />,
}));
vi.mock('react-markdown', () => ({ default: ({ children }: { children: string }) => <p>{children}</p> }));

vi.mock('../src/api', async (importOriginal) => {
  const original = await importOriginal<typeof import('../src/api')>();
  return {
    ...original,
    api: {
      getMe: vi.fn(),
      listQuestions: vi.fn(),
      getQuestion: vi.fn(),
      attempt: vi.fn(),
    },
  };
});

const { api } = await import('../src/api');
const App = (await import('../src/App')).default;

const INSTRUCTOR: Me = {
  user_id: 3,
  display_name: 'Tina Teacher',
  role: 'instructor',
  is_staff: true,
  launched: true,
};
const STUDENT: Me = {
  user_id: 2,
  display_name: 'Sam Student',
  role: 'student',
  is_staff: false,
  launched: true,
};

/** Put the app on a route before rendering, the way a deep link would. */
function at(hash: string): void {
  window.location.hash = hash;
}

beforeEach(() => {
  at('');
  vi.mocked(api.listQuestions).mockResolvedValue([]);
  vi.mocked(api.getQuestion).mockResolvedValue(
    undefined as unknown as Awaited<ReturnType<typeof api.getQuestion>>,
  );
});

afterEach(cleanup);

describe('the top bar', () => {
  it('offers Author to an instructor, with their name', async () => {
    vi.mocked(api.getMe).mockResolvedValue(INSTRUCTOR);
    render(<App />);

    expect(await screen.findByRole('link', { name: 'Author' })).toBeDefined();
    expect(screen.getByText('Tina Teacher')).toBeDefined();
  });

  it('does not offer Author to a student', async () => {
    vi.mocked(api.getMe).mockResolvedValue(STUDENT);
    render(<App />);

    // Wait for identity to land, or the assertion passes before the link could have appeared.
    expect(await screen.findByText('Sam Student')).toBeDefined();
    expect(screen.queryByRole('link', { name: 'Author' })).toBeNull();
  });

  it('does not offer Author when nobody could be identified', async () => {
    vi.mocked(api.getMe).mockRejectedValue(new Error('401'));
    render(<App />);

    await waitFor(() => expect(api.getMe).toHaveBeenCalled());
    expect(screen.queryByRole('link', { name: 'Author' })).toBeNull();
    expect(screen.getByRole('link', { name: 'Solve' })).toBeDefined();
  });
});

describe('following the Author link', () => {
  it('lands on the authoring screen', async () => {
    vi.mocked(api.getMe).mockResolvedValue(INSTRUCTOR);
    render(<App />);

    // The href and the route parser are each tested on their own; this is the one check
    // that they agree, and that useRoute notices the hash changing underneath it.
    await userEvent.click(await screen.findByRole('link', { name: 'Author' }));

    expect(await screen.findByTestId('author-list')).toBeDefined();
  });
});

describe('the authoring routes', () => {
  it('open for an instructor', async () => {
    at('#/author');
    vi.mocked(api.getMe).mockResolvedValue(INSTRUCTOR);
    render(<App />);

    expect(await screen.findByTestId('author-list')).toBeDefined();
  });

  it('refuse a student, and say who to ask', async () => {
    at('#/author');
    vi.mocked(api.getMe).mockResolvedValue(STUDENT);
    render(<App />);

    expect(await screen.findByText(/Authoring is for instructors/)).toBeDefined();
    expect(screen.queryByTestId('author-list')).toBeNull();
  });

  it('refuse an unidentified visitor, and suggest the course', async () => {
    at('#/author');
    vi.mocked(api.getMe).mockRejectedValue(new Error('401'));
    render(<App />);

    expect(await screen.findByText(/Open the activity from your course again/)).toBeDefined();
    expect(screen.queryByTestId('author-list')).toBeNull();
  });

  it('hold off while identity is still in flight, rather than refusing', async () => {
    // Never resolves: this is the state between the first paint and GET /api/me coming back.
    // Refusing here would flash "Authoring is for instructors" at every instructor.
    vi.mocked(api.getMe).mockReturnValue(new Promise(() => {}));
    at('#/author');
    render(<App />);

    expect(await screen.findByText('One moment…')).toBeDefined();
    expect(screen.queryByText(/Authoring is for instructors/)).toBeNull();
    expect(screen.queryByTestId('author-list')).toBeNull();
  });

  it('refuse the editor too, not just the list', async () => {
    at('#/author/12');
    vi.mocked(api.getMe).mockResolvedValue(STUDENT);
    render(<App />);

    expect(await screen.findByText(/Authoring is for instructors/)).toBeDefined();
    expect(screen.queryByTestId('question-editor')).toBeNull();
  });
});

describe('the solve route', () => {
  it('is open to a student', async () => {
    vi.mocked(api.getMe).mockResolvedValue(STUDENT);
    render(<App />);

    await waitFor(() => expect(api.listQuestions).toHaveBeenCalled());
    expect(screen.queryByText(/Authoring is for instructors/)).toBeNull();
  });

  it('is open before anyone has been identified at all', async () => {
    vi.mocked(api.getMe).mockReturnValue(new Promise(() => {}));
    render(<App />);

    // No spinner on the solve side: a student should never wait on identity to read a problem.
    await waitFor(() => expect(api.listQuestions).toHaveBeenCalled());
    expect(screen.queryByText('One moment…')).toBeNull();
  });
});
