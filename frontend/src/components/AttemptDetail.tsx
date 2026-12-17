import { type ReviewItem } from '../api';
import { decisionState, depictUrl, scoreLabel } from '../review';
import { routeHash } from '../route';

const STRUCTURE_W = 240;
const STRUCTURE_H = 180;

/**
 * One structure a student drew that fit the data without being an accepted answer.
 *
 * Grading tells the student their structure "has been sent to your instructor for review".
 * This is where it arrives. Accepting adds it to the question's accepted answers as a new
 * version, so the next student drawing it gets full marks.
 */
export function AttemptDetail({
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
    <article className="detail" aria-busy={busy}>
      <header className="detail-head">
        <div>
          <h2>{item.question_title}</h2>
          <p className="detail-meta">
            version {item.version_no} <span aria-hidden="true">·</span>{' '}
            <a href={routeHash({ name: 'author-edit', questionId: item.question_id })}>
              open the question
            </a>
          </p>
        </div>
        <span className="chip chip-neutral">{scoreLabel(item.score)}</span>
      </header>

      <div className="cols">
        <section className="block">
          <h3>Is this a second right answer?</h3>
          <p className="prose">
            It passes every check this question&apos;s data can make — the formula, the
            signal counts, the required fragments — but it is not one of the accepted
            answers. Accepting it adds it to the key as a new version, so the next student
            who draws it gets full marks.
          </p>
          <dl className="facts">
            <div>
              <dt>Submitted</dt>
              <dd>
                <time dateTime={item.submitted_at}>
                  {new Date(item.submitted_at).toLocaleString()}
                </time>
              </dd>
            </div>
            <div>
              <dt>Marked</dt>
              <dd>{scoreLabel(item.score)}</dd>
            </div>
          </dl>
          {note && <p className="banner warning">{note}</p>}
        </section>

        <section className="block side">
          <h3>What the student drew</h3>
          <div className="structures">
            <figure>
              {/* Drawn by the backend: an instructor cannot judge CCC(=O)OC at a glance. */}
              <img
                src={depictUrl(structure, STRUCTURE_W, STRUCTURE_H)}
                width={STRUCTURE_W}
                height={STRUCTURE_H}
                alt={`The structure the student submitted: ${structure}`}
              />
              <figcaption>{structure}</figcaption>
            </figure>
          </div>
        </section>
      </div>

      <footer className="detail-foot">
        <div className="foot-row">
          <p className="fineprint">
            {decidable
              ? "This student's mark has already gone to the gradebook and does not change here. Adjust it in your VLE if you want to."
              : 'Clearing it only takes it out of this queue.'}
          </p>
          <div className="actions">
            {decidable && (
              <button
                type="button"
                className="btn"
                disabled={busy}
                onClick={() => onDecide(item.attempt_id, false)}
              >
                Reject
              </button>
            )}
            <button
              type="button"
              className="btn btn-primary"
              disabled={busy}
              onClick={() => onDecide(item.attempt_id, true)}
            >
              {busy ? 'Saving…' : decidable ? 'Accept as an answer' : 'Clear from the queue'}
            </button>
          </div>
        </div>
      </footer>
    </article>
  );
}
