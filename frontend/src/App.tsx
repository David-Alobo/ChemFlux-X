import { useEffect, useRef, useState } from 'react';
import Markdown from 'react-markdown';
import type { Ketcher } from 'ketcher-core';

import { api, type AttemptResult, type Question, type QuestionSummary } from './api';
import { Feedback } from './components/Feedback';
import { SpectraViewer } from './components/SpectraViewer';
import { StructureEditor } from './components/StructureEditor';
import { hasSimulated } from './spectra';
import './App.css';

export default function App() {
  const [questions, setQuestions] = useState<QuestionSummary[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [question, setQuestion] = useState<Question | null>(null);
  const [result, setResult] = useState<AttemptResult | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ketcher = useRef<Ketcher | null>(null);

  useEffect(() => {
    api
      .listQuestions()
      .then((qs) => {
        setQuestions(qs);
        if (qs.length) setSelectedId(qs[0].id);
      })
      .catch((e: Error) => setError(
          `Could not reach the API (${e.message}). Start it with: cd backend && uv run uvicorn app.main:app --reload --port 8000`,
        ));
  }, []);

  useEffect(() => {
    if (selectedId == null) return;
    setQuestion(null);
    setResult(null);
    api.getQuestion(selectedId).then(setQuestion).catch((e: Error) => setError(e.message));
  }, [selectedId]);

  async function submit() {
    if (!question || !ketcher.current) return;
    setSubmitting(true);
    setError(null);
    try {
      // Molfile keeps the drawing exactly as drawn; the API accepts SMILES or MOL blocks.
      const structure = await ketcher.current.getMolfile('v2000');
      setResult(await api.submitAttempt(question.id, structure));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSubmitting(false);
    }
  }

  const simulated = question ? hasSimulated(question.spectra) : false;

  return (
    <div className="app">
      <header className="topbar">
        <span className="brand">ChemFlux-X</span>
        <span className="tagline">Structure elucidation practice</span>
      </header>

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
        {questions.length === 0 && !error && <p className="muted">No problems yet. Run the seed script.</p>}
      </aside>

      <main className="workspace">
        {error && <div className="banner error">{error}</div>}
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
                {result && <Feedback result={result} />}
              </div>
            </section>
          </>
        )}
      </main>
    </div>
  );
}
