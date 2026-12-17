import { useEffect, useState } from 'react';
import Markdown from 'react-markdown';

import { api, type QuestionReviewItem } from '../api';
import {
  canSubmitDecision,
  depictUrl,
  keyLabel,
  questionQueueSummary,
  validationSummary,
} from '../review';

/**
 * Questions another instructor has published to the shared bank, awaiting a second look.
 *
 * A reviewer sees what the author sees — the prompt and the answer key — because they
 * cannot open the question itself: it is not published, so the question endpoints refuse
 * it to everyone but its author. Everything shown here comes from the queue item.
 */
export function QuestionReview() {
  const [items, setItems] = useState<QuestionReviewItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const [outcome, setOutcome] = useState<string | null>(null);

  useEffect(() => {
    api
      .listQuestionReview()
      .then(setItems)
      .catch((e: Error) => setError(e.message));
  }, []);

  async function decide(questionId: number, approve: boolean, note: string) {
    setBusy(questionId);
    setError(null);
    try {
      const result = await api.decideQuestionReview(questionId, approve, note);
      setOutcome(result.message);
      setItems(await api.listQuestionReview());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  // Quiet when there is nothing here and nothing went wrong: a reviewer with an empty
  // queue is the normal case, and a paragraph saying so on every visit is noise.
  if (items !== null && items.length === 0 && outcome === null) return null;

  return (
    <section className="question-review">
      <h2>Questions waiting for a second pair of eyes</h2>
      {items === null && error === null && <p className="muted">Loading…</p>}
      {items !== null && <p className="muted">{questionQueueSummary(items)}</p>}
      {outcome && <div className="banner notice">{outcome}</div>}
      {error && <div className="banner error">{error}</div>}

      {(items ?? []).map((item) => (
        <QuestionCard
          key={item.question_id}
          item={item}
          busy={busy === item.question_id}
          onDecide={decide}
        />
      ))}
    </section>
  );
}

function QuestionCard({
  item,
  busy,
  onDecide,
}: {
  item: QuestionReviewItem;
  busy: boolean;
  onDecide: (questionId: number, approve: boolean, note: string) => void;
}) {
  const [note, setNote] = useState('');
  const checks = validationSummary(item);
  const sendBack = canSubmitDecision(false, note);

  return (
    <article className="review-question">
      <header>
        <h3>{item.title}</h3>
        <p className="muted">
          by {item.author_name} · v{item.version_no} · {keyLabel(item)}
        </p>
      </header>

      <div className="review-question-body">
        <div className="review-prompt">
          <Markdown>{item.prompt_md}</Markdown>
        </div>
        <div className="review-answers">
          {item.accepted.map((smiles) => (
            <figure key={smiles}>
              <img src={depictUrl(smiles, 240, 180)} alt={smiles} />
              <figcaption>
                <code>{smiles}</code>
              </figcaption>
            </figure>
          ))}
        </div>
      </div>

      <p className={`banner ${checks.tone === 'ok' ? 'notice' : 'error'}`}>{checks.text}</p>
      <p className="muted small">
        The automatic checks compare the key against itself. What they cannot tell you is
        whether the question is answerable from the data given, whether the prompt says what
        it means, or whether another structure fits just as well.
      </p>

      <label>
        Note to the author
        <textarea
          rows={2}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="Required when sending it back: what should change?"
        />
      </label>

      <div className="review-actions">
        <button type="button" disabled={busy} onClick={() => onDecide(item.question_id, true, note)}>
          Approve and publish
        </button>
        <button
          type="button"
          disabled={busy || !sendBack.ready}
          title={sendBack.reason}
          onClick={() => onDecide(item.question_id, false, note)}
        >
          Send back to the author
        </button>
      </div>
      {!sendBack.ready && <p className="muted small">{sendBack.reason}</p>}
    </article>
  );
}
