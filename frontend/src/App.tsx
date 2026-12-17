import { useEffect, useRef, useState } from 'react';
import Markdown from 'react-markdown';
import type { Ketcher } from 'ketcher-core';

import { api, type AttemptResult, type Me, type Question, type QuestionSummary } from './api';
import { accessFor, mayAuthor, refusalFor } from './access';
import { describeFailure, isDev, type Failure } from './failure';
import { Feedback } from './components/Feedback';
import { SpectraViewer } from './components/SpectraViewer';
import { StructureEditor } from './components/StructureEditor';
import { AuthorList } from './components/AuthorList';
import { ReviewQueue } from './components/ReviewQueue';
import { DeepLinkPicker } from './components/DeepLinkPicker';
import { QuestionEditor } from './components/QuestionEditor';
import { prefersReducedMotion, reveal } from './reveal';
import { hasSimulated } from './spectra';
import { EMPTY_STRUCTURE_HINT, isEmptyStructure } from './structure';
import { routeHash } from './route';
import { useRoute } from './useRoute';
import './App.css';

/** Picks the screen from the URL hash. See src/route.ts for why there is no router. */
export default function App() {
  const route = useRoute();
  const [me, setMe] = useState<Me | null>(null);
  const [identifying, setIdentifying] = useState(true);

  // Who is asking. A failure is not an error worth showing: it means "not signed in", and
  // accessFor treats that as no authoring rather than as a broken page.
  useEffect(() => {
    let live = true;
    api
      .getMe()
      .then((who) => live && setMe(who))
      .catch(() => live && setMe(null))
      .finally(() => live && setIdentifying(false));
    return () => {
      live = false;
    };
  }, []);

  const access = accessFor(route, me, identifying);

  return (
    <div className="app">
      <header className="topbar">
        <span className="brand">ChemFlux-X</span>
        <span className="tagline">Structure elucidation practice</span>
        <nav className="topnav">
          <a href={routeHash({ name: 'solve', questionId: null })}>Solve</a>
          {mayAuthor(me) && <a href={routeHash({ name: 'author-list' })}>Author</a>}
          {me && <span className="whoami">{me.display_name}</span>}
        </nav>
      </header>

      {route.name === 'solve' && <SolveView initialId={route.questionId} />}
      {access === 'allow' && route.name === 'deeplink' && <DeepLinkPicker />}
      {access === 'wait' && <p className="muted placeholder">One moment…</p>}
      {access === 'refuse' && <p className="banner error placeholder">{refusalFor(me)}</p>}
      {access === 'allow' && route.name === 'author-list' && <AuthorList />}
      {access === 'allow' && route.name === 'author-review' && <ReviewQueue />}
      {access === 'allow' && route.name === 'author-new' && <QuestionEditor questionId={null} />}
      {access === 'allow' && route.name === 'author-edit' && (
        <QuestionEditor questionId={route.questionId} />
      )}
    </div>
  );
}

function SolveView({ initialId }: { initialId: number | null }) {
  const [questions, setQuestions] = useState<QuestionSummary[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(initialId);
  const [question, setQuestion] = useState<Question | null>(null);
  const [result, setResult] = useState<AttemptResult | null>(null);
  const [submitting, setSubmitting] = useState(false);
  // Shown when Check was pressed with nothing drawn. Not an error: the app is fine and the
  // request was never made, so it sits by the button rather than in the workspace banner.
  const [emptyHint, setEmptyHint] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);
  const ketcher = useRef<Ketcher | null>(null);
  const feedback = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    api
      .listQuestions()
      .then((qs) => {
        setQuestions(qs);
        setSelectedId((current) => current ?? (qs.length ? qs[0].id : null));
      })
      .catch((e: unknown) => setFailure(describeFailure(e, isDev())));
  }, []);

  useEffect(() => {
    if (selectedId == null) return;
    setQuestion(null);
    setResult(null);
    setEmptyHint(false);
    api
      .getQuestion(selectedId)
      .then(setQuestion)
      .catch((e: unknown) => setFailure(describeFailure(e, isDev())));
  }, [selectedId]);

  // The feedback arrives below the fold on a laptop, where the student sees nothing happen.
  // Keyed on the result rather than done in submit() so it runs after the render that puts
  // the feedback on the page, and so an unchanged result does not scroll again.
  useEffect(() => {
    if (result) reveal(feedback.current, prefersReducedMotion());
  }, [result]);

  async function submit() {
    if (!question || !ketcher.current) return;
    setSubmitting(true);
    setFailure(null);
    try {
      // Molfile keeps the drawing exactly as drawn; the API accepts SMILES or MOL blocks.
      const structure = await ketcher.current.getMolfile('v2000');
      // Nothing drawn. Sending it would score zero, save an attempt, and post that zero to
      // the gradebook, so a stray click would cost the mark. The backend refuses it too.
      if (isEmptyStructure(structure)) {
        setEmptyHint(true);
        return;
      }
      setEmptyHint(false);
      setResult(await api.submitAttempt(question.id, structure));
    } catch (e) {
      setFailure(describeFailure(e, isDev()));
    } finally {
      setSubmitting(false);
    }
  }

  const simulated = question ? hasSimulated(question.spectra) : false;

  // Without a session there is no list and no question, so the sidebar and the workspace
  // would both be empty. An empty app beside an error banner reads as broken; it is not,
  // and the sentence the API wrote says what to do instead.
  if (failure?.kind === 'signed-out') {
    return <p className="banner notice placeholder">{failure.message}</p>;
  }

  return (
    <>
      <aside className="sidebar">
        <h2>Problems</h2>
        <ul>
          {questions.map((q) => (
            <li key={q.id}>
              <button
                className={q.id === selectedId ? 'active' : ''}
                onClick={() => setSelectedId(q.id)}
              >
                {q.title}
              </button>
            </li>
          ))}
        </ul>
        {questions.length === 0 && !failure && (
          <p className="muted">No problems yet. Run the seed script.</p>
        )}
      </aside>

      <main className="workspace">
        {failure && <div className="banner error">{failure.message}</div>}
        {question && (
          <>
            <section className="prompt">
              <h1>{question.title}</h1>
              <Markdown>{question.prompt_md}</Markdown>
              {simulated && (
                <p className="badge simulated">
                  Simulated spectra: cleaner than real instrument data.
                </p>
              )}
            </section>

            <section className="panel spectra">
              <SpectraViewer spectra={question.spectra} />
            </section>

            <section className="panel answer">
              <div className="answer-editor">
                <StructureEditor onReady={(k) => (ketcher.current = k)} />
              </div>
              <div className="answer-side">
                <button className="submit" onClick={submit} disabled={submitting}>
                  {submitting ? 'Checking…' : 'Check my structure'}
                </button>
                {emptyHint && <p className="banner warning">{EMPTY_STRUCTURE_HINT}</p>}
                <div className="answer-feedback" ref={feedback}>
                  {result && <Feedback result={result} />}
                </div>
              </div>
            </section>
          </>
        )}
      </main>
    </>
  );
}
