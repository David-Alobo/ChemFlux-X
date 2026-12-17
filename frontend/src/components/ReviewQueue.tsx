import { useEffect, useState } from 'react';

import { api, type ReviewItem } from '../api';
import { QuestionReview } from './QuestionReview';
import { routeHash } from '../route';
import { decisionState, depictUrl, groupByQuestion, queueSummary, scoreLabel } from '../review';

/**
 * Everything waiting on this instructor's judgement, in one place.
 *
 * Two queues, because both are a second pair of eyes on somebody else's chemistry: other
 * instructors' questions on their way into the shared bank, and structures students drew
 * on this instructor's own questions.
 */
export function ReviewQueue() {
  return (
    <div className="review-queue">
      <header className="editor-head">
        <h1>Review</h1>
        <a className="button" href={routeHash({ name: 'author-list' })}>
          My questions
        </a>
      </header>

      <QuestionReview />
      <AttemptQueue />
    </div>
  );
}

/**
 * Structures students drew that fit the data but were not the expected answer.
 *
 * Grading tells the student their structure "has been sent to your instructor for review".
 * This is where it arrives. Accepting one adds it to the question's accepted answers as a
 * new version, so the next student drawing it gets full marks.
 */
function AttemptQueue() {
  const [items, setItems] = useState<ReviewItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const [outcome, setOutcome] = useState<string | null>(null);

  useEffect(() => {
    api
      .listReview()
      .then(setItems)
      .catch((e: Error) => setError(e.message));
  }, []);

  async function decide(attemptId: number, accept: boolean) {
    setBusy(attemptId);
    setError(null);
    try {
      const result = await api.decideReview(attemptId, accept);
      setOutcome(result.message);
      // Re-read rather than splicing the decided item out: accepting writes a new version,
      // which can settle other waiting attempts for the same structure at the same time.
      setItems(await api.listReview());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  if (error && items === null) return <div className="banner error">{error}</div>;
  if (items === null) return <p className="muted">Loading the queue…</p>;

  return (
    <section className="attempt-review">
      <h2>Structures students drew on your questions</h2>
      <p className="muted">{queueSummary(items)}</p>
      {outcome && <div className="banner notice">{outcome}</div>}
      {error && <div className="banner error">{error}</div>}

      {items.length === 0 ? (
        <p className="muted">
          When a student draws a structure that fits the data but is not an accepted answer,
          it appears here for you to accept or reject.
        </p>
      ) : (
        groupByQuestion(items).map((group) => (
          <section key={group.questionId} className="review-group">
            <h2>
              <a href={routeHash({ name: 'author-edit', questionId: group.questionId })}>
                {group.title}
              </a>
            </h2>
            {group.items.map((item) => (
              <Item
                key={item.attempt_id}
                item={item}
                busy={busy === item.attempt_id}
                onDecide={decide}
              />
            ))}
          </section>
        ))
      )}
    </section>
  );
}

function Item({
  item,
  busy,
  onDecide,
}: {
  item: ReviewItem;
  busy: boolean;
  onDecide: (attemptId: number, accept: boolean) => void;
}) {
  const structure = item.canonical_smiles ?? item.submitted_smiles;
  const { decidable, note } = decisionState(item);

  return (
    <div className="review-item">
      {/* Drawn by the backend: an instructor cannot judge CCC(=O)OC at a glance. */}
      <img className="review-structure" src={depictUrl(structure)} alt={structure} />

      <div className="review-detail">
        <code>{structure}</code>
        <p className="muted">
          v{item.version_no} · {scoreLabel(item.score)} ·{' '}
          {new Date(item.submitted_at).toLocaleDateString()}
        </p>
        {note && <p className="muted">{note}</p>}

        <div className="review-actions">
          <button
            type="button"
            disabled={busy}
            onClick={() => onDecide(item.attempt_id, true)}
            title={
              decidable
                ? 'Add this structure to the accepted answers, as a new version'
                : 'Clear this from the queue'
            }
          >
            {decidable ? 'Accept as an answer' : 'Clear'}
          </button>
          {decidable && (
            <button type="button" disabled={busy} onClick={() => onDecide(item.attempt_id, false)}>
              Reject
            </button>
          )}
        </div>

        {decidable && (
          <p className="muted small">
            Accepting changes the question from now on. It does not change this student's mark,
            which has already gone to the gradebook — adjust that in your VLE.
          </p>
        )}
      </div>
    </div>
  );
}
