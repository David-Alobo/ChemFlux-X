import { useEffect, useState } from 'react';

import { api, type QuestionSummary } from '../api';
import { postDeepLinkResponse } from '../deeplink';

/**
 * What an instructor sees when they add the activity to a course.
 *
 * They are not here to answer a question; they are choosing what this activity will open.
 * Picking one sends a signed response back to the VLE, which then creates the activity and
 * takes the browser away from this page, so there is no success state to render.
 */
export function DeepLinkPicker() {
  const [questions, setQuestions] = useState<QuestionSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  useEffect(() => {
    let live = true;
    api
      .listQuestions()
      .then((all) => live && setQuestions(all.filter((q) => q.status === 'published')))
      .catch(() => live && setError('We could not load your questions. Reload and try again.'));
    return () => {
      live = false;
    };
  }, []);

  async function choose(questionId: number | null) {
    setSending(true);
    setError(null);
    try {
      postDeepLinkResponse(document, await api.chooseDeepLink(questionId));
    } catch {
      // The browser stays here, so saying so is the whole of the recovery.
      setError('The VLE would not accept that choice. Close this and add the activity again.');
      setSending(false);
    }
  }

  return (
    <section className="deeplink">
      <h2>What should this activity open?</h2>
      <p className="muted">
        Students who click it in your course will land straight on whatever you pick.
      </p>

      {error && <p className="banner error">{error}</p>}

      <ul className="deeplink-choices">
        <li>
          <button type="button" disabled={sending} onClick={() => choose(null)}>
            The whole question list
          </button>
          <span className="muted hint">
            Everything published in this course, for students to browse.
          </span>
        </li>
      </ul>

      {questions === null && !error && <p className="muted">One moment…</p>}
      {questions?.length === 0 && (
        <p className="banner">
          You have no published questions yet. Publish one first, or use the question list
          above and add questions later.
        </p>
      )}

      {questions !== null && questions.length > 0 && (
        <ul className="deeplink-choices">
          {questions.map((q) => (
            <li key={q.id}>
              <button type="button" disabled={sending} onClick={() => choose(q.id)}>
                {q.title}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
