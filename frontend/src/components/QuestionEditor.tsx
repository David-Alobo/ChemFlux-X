import { useEffect, useRef, useState } from 'react';

import {
  api,
  type AnswerKey,
  type QuestionAuthor,
  type QuestionInput,
  type Spectrum,
  type ValidationReport,
} from '../api';
import {
  CHECK_LABELS,
  acceptedText,
  addFragment,
  canPublish,
  emptyQuestionInput,
  numberOrNull,
  numberText,
  parseAccepted,
  removeFragment,
  scoredWeights,
  updateFragment,
  weightTotal,
} from '../answerKey';
import { statusExplanation, statusLabel } from '../questions';
import { routeHash } from '../route';
import { SpectraManager } from './SpectraManager';
import { ValidationPanel } from './ValidationPanel';

const CHECK_DELAY_MS = 500;

/**
 * Create or edit a question, with the publish-time report updating as you type.
 *
 * The report is the point of this screen. It already ran on every create and publish; until
 * now the only way to see it was a raw API call, so an author found out a key was broken by
 * being refused at publish, with no indication of which part was wrong.
 */
export function QuestionEditor({ questionId }: { questionId: number | null }) {
  const [draft, setDraft] = useState<QuestionInput>(emptyQuestionInput());
  const [spectra, setSpectra] = useState<Spectrum[]>([]);
  const [status, setStatus] = useState('draft');
  const [savedId, setSavedId] = useState<number | null>(questionId);
  const [report, setReport] = useState<ValidationReport | null>(null);
  const [checking, setChecking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Load an existing question.
  useEffect(() => {
    if (questionId == null) return;
    api
      .getAuthorQuestion(questionId)
      .then((q: QuestionAuthor) => {
        setDraft({
          title: q.title,
          prompt_md: q.prompt_md,
          payload: q.payload,
          answer_key: q.answer_key,
          visibility: q.visibility,
          licence: 'CC-BY-4.0',
          tags: [],
        });
        setSpectra(q.spectra);
        setStatus(q.status);
        setSavedId(q.id);
        setReport(q.validation_report);
      })
      .catch((e: Error) => setError(e.message));
  }, [questionId]);

  // Re-validate as the key changes, debounced so a keystroke is not a request.
  const keyJson = JSON.stringify(draft.answer_key);
  const latest = useRef(0);
  useEffect(() => {
    const key = JSON.parse(keyJson) as AnswerKey;
    if (key.accepted.length === 0 || key.formula.trim() === '') {
      setReport(null);
      return;
    }

    setChecking(true);
    const run = ++latest.current;
    const timer = setTimeout(() => {
      api
        .validateKey(key)
        .then((r) => {
          if (run === latest.current) setReport(r);
        })
        .catch(() => {
          // A failed dry run is not worth a banner: the save or publish will say so properly.
        })
        .finally(() => {
          if (run === latest.current) setChecking(false);
        });
    }, CHECK_DELAY_MS);

    return () => clearTimeout(timer);
  }, [keyJson]);

  function patchKey(patch: Partial<AnswerKey>) {
    setDraft((d) => ({ ...d, answer_key: { ...d.answer_key, ...patch } }));
  }

  function patchObserved(patch: Partial<AnswerKey['observed']>) {
    setDraft((d) => ({
      ...d,
      answer_key: { ...d.answer_key, observed: { ...d.answer_key.observed, ...patch } },
    }));
  }

  async function save() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const saved =
        savedId == null
          ? await api.createQuestion(draft)
          : await api.updateQuestion(savedId, draft);
      setSavedId(saved.id);
      setStatus(saved.status);
      setReport(saved.validation_report);
      setSpectra(saved.spectra);
      setNotice(`Saved as version ${saved.version_no}.`);
      if (questionId == null) window.location.hash = routeHash({ name: 'author-edit', questionId: saved.id });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function publish() {
    if (savedId == null) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const published = await api.publishQuestion(savedId);
      setStatus(published.status);
      setReport(published.validation_report);
      setNotice('Published. Students can see it now.');
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const key = draft.answer_key;
  const weights = weightTotal(key);

  return (
    <div className="editor">
      <header className="editor-head">
        <h1>{questionId == null ? 'New question' : draft.title || 'Untitled question'}</h1>
        <span className={`badge status ${status}`}>{statusLabel(status)}</span>
        <a href={routeHash({ name: 'author-list' })}>Back to my questions</a>
      </header>

      {error && <div className="banner error">{error}</div>}
      {notice && <div className="banner notice">{notice}</div>}
      {statusExplanation(status) && (
        <div className="banner notice">{statusExplanation(status)}</div>
      )}

      <div className="editor-body">
        <section className="editor-form">
          <label>
            Title
            <input
              type="text"
              value={draft.title}
              maxLength={300}
              onChange={(e) => setDraft({ ...draft, title: e.target.value })}
            />
          </label>

          <label>
            Prompt (Markdown)
            <textarea
              rows={4}
              value={draft.prompt_md}
              onChange={(e) => setDraft({ ...draft, prompt_md: e.target.value })}
            />
          </label>

          <h3>Answer key</h3>

          <label>
            Molecular formula
            <input
              type="text"
              value={key.formula}
              placeholder="C9H10O2"
              onChange={(e) => patchKey({ formula: e.target.value })}
            />
          </label>

          <label>
            Accepted answers (SMILES, one per line)
            <textarea
              rows={3}
              value={acceptedText(key.accepted)}
              placeholder="COc1ccc(C(C)=O)cc1"
              onChange={(e) => patchKey({ accepted: parseAccepted(e.target.value) })}
            />
          </label>

          <label className="inline">
            <input
              type="checkbox"
              checked={key.stereo === 'strict'}
              onChange={(e) => patchKey({ stereo: e.target.checked ? 'strict' : 'ignore' })}
            />
            Stereochemistry must match
          </label>

          <h3>Observed data</h3>
          <p className="muted">
            Leave a box empty if the spectrum does not show it. Record what the spectrum actually
            shows, not what the structure predicts.
          </p>

          <div className="row">
            <label>
              ¹³C signals
              <input
                type="number"
                min={0}
                value={numberText(key.observed.c13_signals)}
                onChange={(e) => patchObserved({ c13_signals: numberOrNull(e.target.value) })}
              />
            </label>
            <label>
              ¹H signals
              <input
                type="number"
                min={0}
                value={numberText(key.observed.h1_signals)}
                onChange={(e) => patchObserved({ h1_signals: numberOrNull(e.target.value) })}
              />
            </label>
            <label>
              M⁺ m/z
              <input
                type="number"
                step="0.01"
                value={numberText(key.observed.ms_mz)}
                onChange={(e) => patchObserved({ ms_mz: numberOrNull(e.target.value) })}
              />
            </label>
            <label>
              ± tolerance
              <input
                type="number"
                step="0.01"
                value={numberText(key.observed.ms_tolerance)}
                onChange={(e) => patchObserved({ ms_tolerance: numberOrNull(e.target.value) ?? 0.5 })}
              />
            </label>
          </div>

          <h3>Required fragments</h3>
          <p className="muted">
            Features the data clearly demands. The feedback should hint, not give the answer away.
          </p>

          {key.required_fragments.map((f, i) => (
            <div className="fragment" key={i}>
              <div className="row">
                <label>
                  SMARTS
                  <input
                    type="text"
                    value={f.smarts}
                    placeholder="[#6][CX3](=O)[#6]"
                    onChange={(e) => patchKey(updateFragment(key, i, { smarts: e.target.value }))}
                  />
                </label>
                <label>
                  Label
                  <input
                    type="text"
                    value={f.label}
                    placeholder="Ketone carbonyl"
                    onChange={(e) => patchKey(updateFragment(key, i, { label: e.target.value }))}
                  />
                </label>
                <button className="remove" onClick={() => patchKey(removeFragment(key, i))}>
                  Remove
                </button>
              </div>
              <label>
                Feedback when it is missing
                <input
                  type="text"
                  value={f.feedback}
                  onChange={(e) => patchKey(updateFragment(key, i, { feedback: e.target.value }))}
                />
              </label>
            </div>
          ))}

          <button onClick={() => patchKey(addFragment(key))}>Add a fragment</button>

          <h3>Marking</h3>
          <div className="row">
            {scoredWeights(key).map(({ name, value }) => (
              <label key={name}>
                {CHECK_LABELS[name] ?? name}
                <input
                  type="number"
                  step="0.05"
                  min={0}
                  value={value}
                  onChange={(e) =>
                    patchKey({
                      weights: { ...key.weights, [name]: numberOrNull(e.target.value) ?? 0 },
                    })
                  }
                />
              </label>
            ))}
            <label>
              Partial cap
              <input
                type="number"
                step="0.05"
                min={0}
                max={1}
                value={key.partial_cap}
                onChange={(e) => patchKey({ partial_cap: numberOrNull(e.target.value) ?? 0.8 })}
              />
            </label>
          </div>
          {!weights.balanced && (
            <p className="banner warning">
              The weights add up to {weights.total.toFixed(2)}, not 1.00. Partial marks will be
              scaled by that total before the cap is applied.
            </p>
          )}

          <SpectraManager
            questionId={savedId}
            spectra={spectra}
            onUploaded={(s) => setSpectra((list) => [...list, s])}
          />

          <div className="editor-actions">
            <button className="save" onClick={save} disabled={busy}>
              {busy ? 'Working…' : savedId == null ? 'Create draft' : 'Save new version'}
            </button>
            <button
              className="publish"
              onClick={publish}
              disabled={busy || !canPublish(report, status)}
              title={
                status === 'published'
                  ? 'Already published'
                  : report?.ok
                    ? ''
                    : 'The answer key must validate first'
              }
            >
              Publish
            </button>
          </div>
        </section>

        <ValidationPanel report={report} checking={checking} />
      </div>
    </div>
  );
}
