import { useEffect, useState } from 'react';

import { api, type QuestionSummary } from '../api';
import { routeHash } from '../route';

/**
 * The author's own questions, drafts included.
 *
 * /api/questions already returns published questions plus the caller's drafts, so there is no
 * separate endpoint to add: a draft is a question only its author can see.
 */
export function AuthorList() {
  const [questions, setQuestions] = useState<QuestionSummary[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.listQuestions().then(setQuestions).catch((e: Error) => setError(e.message));
  }, []);

  const drafts = questions.filter((q) => q.status === 'draft');
  const published = questions.filter((q) => q.status !== 'draft');

  return (
    <div className="author-list">
      <header className="editor-head">
        <h1>My questions</h1>
        <span className="head-actions">
          <a href={routeHash({ name: 'author-review' })}>Review queue</a>
          <a className="button" href={routeHash({ name: 'author-new' })}>
            New question
          </a>
        </span>
      </header>

      {error && <div className="banner error">{error}</div>}

      <Section title="Drafts" questions={drafts} empty="No drafts." />
      <Section title="Published" questions={published} empty="Nothing published yet." />
    </div>
  );
}

function Section({
  title,
  questions,
  empty,
}: {
  title: string;
  questions: QuestionSummary[];
  empty: string;
}) {
  return (
    <section>
      <h2>{title}</h2>
      {questions.length === 0 ? (
        <p className="muted">{empty}</p>
      ) : (
        <ul className="question-rows">
          {questions.map((q) => (
            <li key={q.id}>
              <a href={routeHash({ name: 'author-edit', questionId: q.id })}>{q.title}</a>
              <span className="muted">
                v{q.version_no} · {q.visibility}
              </span>
              <a className="muted" href={routeHash({ name: 'solve', questionId: q.id })}>
                preview as student
              </a>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
