import { type KeyboardEvent, useEffect, useMemo, useState } from 'react';

import { api, type QuestionReviewItem, type ReviewItem } from '../api';
import { QuestionDetail } from './QuestionReview';
import { AttemptDetail } from './AttemptDetail';
import { routeHash } from '../route';
import {
  buildTaskList,
  flattenTasks,
  nextSelection,
  reviewTotal,
  taskLabel,
  type ReviewTask,
} from '../review';

/**
 * Everything waiting on this instructor's judgement, in one place.
 *
 * A list of what is waiting beside one pane for the thing being judged. Both queues belong
 * on one screen because both are the same job — a second pair of eyes on somebody else's
 * chemistry — and both need the same thing from the reviewer: the whole question in front
 * of them, not a summary of it. A card board could not give them that, and three cards on
 * a wide screen is mostly empty window.
 */
export function ReviewQueue() {
  const [questions, setQuestions] = useState<QuestionReviewItem[] | null>(null);
  const [attempts, setAttempts] = useState<ReviewItem[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState<string | null>(null);
  // Phones have room for the list or the detail, not both.
  const [showList, setShowList] = useState(true);

  const sections = useMemo(() => buildTaskList(questions, attempts), [questions, attempts]);
  const tasks = useMemo(() => flattenTasks(sections), [sections]);
  const current = tasks.find((t) => t.id === selected) ?? null;
  const loading = questions === null || attempts === null;

  useEffect(() => {
    Promise.all([api.listQuestionReview(), api.listReview()])
      .then(([q, a]) => {
        setQuestions(q);
        setAttempts(a);
        setSelected(nextSelection(buildTaskList(q, a), null));
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  /** Re-read both queues after a decision and keep the reviewer on a task. */
  async function refresh(message: string) {
    const wasAt = Math.max(
      0,
      tasks.findIndex((t) => t.id === selected),
    );
    const [q, a] = await Promise.all([api.listQuestionReview(), api.listReview()]);
    setQuestions(q);
    setAttempts(a);
    setSelected(nextSelection(buildTaskList(q, a), null, wasAt));
    setOutcome(message);
  }

  async function decideQuestion(questionId: number, approve: boolean, note: string) {
    setBusy(true);
    setError(null);
    try {
      const result = await api.decideQuestionReview(questionId, approve, note);
      await refresh(result.message);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function decideAttempt(attemptId: number, accept: boolean) {
    setBusy(true);
    setError(null);
    try {
      const result = await api.decideReview(attemptId, accept);
      // Re-read rather than splicing the decided item out: accepting writes a new version,
      // which can settle other waiting attempts for the same structure at the same time.
      await refresh(result.message);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function choose(id: string) {
    setSelected(id);
    setShowList(false);
  }

  /** Up and down move through the queue, the way any list of things to work through does. */
  function onListKey(e: KeyboardEvent) {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    e.preventDefault();
    const at = tasks.findIndex((t) => t.id === selected);
    const to = Math.min(tasks.length - 1, Math.max(0, at + (e.key === 'ArrowDown' ? 1 : -1)));
    if (tasks[to]) setSelected(tasks[to].id);
  }

  return (
    <div className={`review${showList ? '' : ' show-detail'}`}>
      <header className="review-top">
        <div>
          <h1>Review</h1>
          <p className="page-sub">
            {error && !loading ? error : reviewTotal(questions?.length ?? null, attempts?.length ?? null)}
          </p>
        </div>
        <a href={routeHash({ name: 'author-list' })}>My questions</a>
      </header>

      <nav className="review-list" aria-label="Waiting for review" onKeyDown={onListKey}>
        {loading && !error && <ListSkeleton />}
        {!loading && tasks.length === 0 && (
          <p className="queue-empty">
            Nothing is waiting. Questions another instructor publishes to the shared bank
            arrive here, and so do structures a student drew that fit the data without being
            an accepted answer.
          </p>
        )}
        {sections.map((section) => (
          <section key={section.key}>
            <h2>
              {section.title} <span className="count">{section.tasks.length}</span>
            </h2>
            <ul>
              {section.tasks.map((task) => (
                <TaskRow
                  key={task.id}
                  task={task}
                  active={task.id === selected}
                  onChoose={choose}
                />
              ))}
            </ul>
          </section>
        ))}
      </nav>

      <main className="review-detail">
        {/* Announced, not only drawn: a decision replaces whatever was open here, so
            without this a screen-reader user is told nothing about what happened. */}
        <div role="status" aria-live="polite">
          {outcome && <p className="banner notice">{outcome}</p>}
        </div>
        {error && <p className="banner error">{error}</p>}

        <button type="button" className="link back" onClick={() => setShowList(true)}>
          ← Back to the queue
        </button>

        {loading && !error && <p className="muted">Loading…</p>}
        {!loading && current === null && tasks.length > 0 && (
          <p className="muted">Pick something from the list.</p>
        )}
        {!loading && tasks.length === 0 && (
          <p className="detail-empty">You are up to date.</p>
        )}
        {current?.kind === 'question' && (
          <QuestionDetail item={current.item} busy={busy} onDecide={decideQuestion} />
        )}
        {current?.kind === 'attempt' && (
          <AttemptDetail item={current.item} busy={busy} onDecide={decideAttempt} />
        )}
      </main>
    </div>
  );
}

function TaskRow({
  task,
  active,
  onChoose,
}: {
  task: ReviewTask;
  active: boolean;
  onChoose: (id: string) => void;
}) {
  const { title, detail } = taskLabel(task);
  return (
    <li>
      <button
        type="button"
        className={active ? 'active' : ''}
        aria-current={active ? 'true' : undefined}
        onClick={() => onChoose(task.id)}
      >
        <span className="row-title">{title}</span>
        <span className="row-detail">{detail}</span>
      </button>
    </li>
  );
}

/** Placeholder rows, so the list does not jump when the queues arrive. */
function ListSkeleton() {
  return (
    <div aria-hidden="true">
      <div className="skel skel-row" />
      <div className="skel skel-row" />
      <div className="skel skel-row" />
    </div>
  );
}
