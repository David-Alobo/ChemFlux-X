import { useId, useState } from 'react';
import Markdown from 'react-markdown';

import { type QuestionReviewItem } from '../api';
import { canSubmitDecision, depictUrl, validationSummary } from '../review';
import { SpectraViewer } from './SpectraViewer';
import { ValidationPanel } from './ValidationPanel';

const STRUCTURE_W = 240;
const STRUCTURE_H = 180;

/**
 * One question from another instructor, laid out for the decision.
 *
 * The reviewer sees everything the author sees — the prompt, the spectra, the answer key
 * and the whole validation report — because they cannot open the question itself: it is not
 * published, so the question endpoints refuse it to everyone but its author. Everything
 * here comes from the queue item.
 *
 * The question being asked is whether the structure can be worked out from the data given,
 * and that cannot be judged from a summary of the data. So the spectra sit in the main
 * column at full working height, next to the prompt that sends the student to them.
 */
export function QuestionDetail({
  item,
  busy,
  onDecide,
}: {
  item: QuestionReviewItem;
  busy: boolean;
  onDecide: (questionId: number, approve: boolean, note: string) => void;
}) {
  // Sending a question back is the rarer decision and the only one that needs typing, so it
  // sits behind a step rather than putting an empty box and a dead button on the screen.
  const [sendingBack, setSendingBack] = useState(false);
  const [note, setNote] = useState('');
  const noteId = useId();
  const helpId = useId();

  const checks = validationSummary(item);
  const sendBack = canSubmitDecision(false, note);

  return (
    <article className="detail" aria-busy={busy}>
      <header className="detail-head">
        <div>
          <h2>{item.title}</h2>
          <p className="detail-meta">
            {item.author_name} <span aria-hidden="true">·</span> version {item.version_no}{' '}
            <span aria-hidden="true">·</span> published to the shared bank
          </p>
        </div>
        <span className={`chip chip-${checks.tone}`}>{checks.label}</span>
      </header>

      {/* Three things the reviewer holds against each other: what is asked, what counts
          as right, and what the machine already checked. None of them is long, so they sit
          in one row and leave the width below to the spectra, which need all of it. */}
      <div className="cols cols-3">
        <section className="block">
          <h3>What the student is asked</h3>
          <div className="prose">
            <Markdown>{item.prompt_md}</Markdown>
          </div>
          <dl className="facts">
            <div>
              <dt>Formula</dt>
              <dd>{item.formula}</dd>
            </div>
            <div>
              <dt>Accepted answers</dt>
              <dd>{item.accepted.length}</dd>
            </div>
            <div>
              <dt>Spectra</dt>
              <dd>{item.spectra.length}</dd>
            </div>
          </dl>
        </section>

        <section className="block">
          <h3>
            Answer key <span className="block-aside">— not shown to students</span>
          </h3>
          <div className="structures">
            {item.accepted.map((smiles, i) => (
              <figure key={smiles}>
                <img
                  src={depictUrl(smiles, STRUCTURE_W, STRUCTURE_H)}
                  width={STRUCTURE_W}
                  height={STRUCTURE_H}
                  alt={`Accepted answer ${i + 1}: ${smiles}`}
                />
                <figcaption>{smiles}</figcaption>
              </figure>
            ))}
          </div>
        </section>

        {/* The report keeps its own card and its own colour: it is the one block here whose
            appearance carries meaning, and a reviewer should not have to read it to know
            whether the checks passed. */}
        <ValidationPanel report={item.validation_report} checking={false} />
      </div>

      {/* Full width, because this is the thing being judged. The question is whether the
          structure can be worked out from these spectra, and a reviewer cannot answer that
          from a thumbnail of them. */}
      <section className="block spectra-block">
        <h3>
          The data the student is given{' '}
          <span className="block-aside">— in the viewer they will use</span>
        </h3>
        {item.spectra.length > 0 ? (
          <SpectraViewer spectra={item.spectra} />
        ) : (
          <p className="panel-message">
            No spectra are attached. A structure question with no data cannot be answered;
            this is usually a reason to send it back.
          </p>
        )}
      </section>

      <footer className="detail-foot">
        {sendingBack ? (
          <>
            <label htmlFor={noteId}>What should the author change?</label>
            <textarea
              id={noteId}
              rows={3}
              value={note}
              autoFocus
              aria-describedby={helpId}
              onChange={(e) => setNote(e.target.value)}
            />
            <div className="foot-row">
              <p id={helpId} className="fineprint">
                {sendBack.ready
                  ? 'The author gets this note with the question. It is not stored.'
                  : sendBack.reason}
              </p>
              <div className="actions">
                <button
                  type="button"
                  className="btn btn-quiet"
                  disabled={busy}
                  onClick={() => {
                    setSendingBack(false);
                    setNote('');
                  }}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={busy || !sendBack.ready}
                  onClick={() => onDecide(item.question_id, false, note)}
                >
                  {busy ? 'Sending…' : 'Send it back'}
                </button>
              </div>
            </div>
          </>
        ) : (
          <div className="foot-row">
            <p className="fineprint">
              The checks compare the key against itself. Whether the question is answerable
              from the data given is the part only you can judge.
            </p>
            <div className="actions">
              <button
                type="button"
                className="btn"
                disabled={busy}
                onClick={() => setSendingBack(true)}
              >
                Send back…
              </button>
              <button
                type="button"
                className="btn btn-primary"
                disabled={busy}
                onClick={() => onDecide(item.question_id, true, '')}
              >
                {busy ? 'Approving…' : 'Approve and publish'}
              </button>
            </div>
          </div>
        )}
      </footer>
    </article>
  );
}
