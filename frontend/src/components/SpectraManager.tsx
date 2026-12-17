import { useRef, useState } from 'react';

import { api, SPECTRUM_KINDS, type Spectrum, type SpectrumKind } from '../api';
import { checkSpectrumFile } from '../answerKey';

/**
 * Upload JCAMP-DX files to a question and list what it already has.
 *
 * Spectra attach to the question's current version, so a question must be saved before
 * anything can be uploaded; the caller passes null while it is still a new draft.
 */
export function SpectraManager({
  questionId,
  spectra,
  onUploaded,
}: {
  questionId: number | null;
  spectra: Spectrum[];
  onUploaded: (s: Spectrum) => void;
}) {
  const [kind, setKind] = useState<SpectrumKind>('1H');
  const [isSimulated, setIsSimulated] = useState(false);
  const [source, setSource] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  async function upload() {
    const file = fileInput.current?.files?.[0];
    if (!file || questionId == null) return;

    const check = checkSpectrumFile(file);
    if (!check.ok) {
      setError(check.reason);
      return;
    }

    setBusy(true);
    setError(null);
    try {
      onUploaded(await api.uploadSpectrum(questionId, file, kind, isSimulated, source || undefined));
      if (fileInput.current) fileInput.current.value = '';
      setSource('');
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="spectra-manager">
      <h3>Spectra</h3>

      {spectra.length === 0 ? (
        <p className="muted">None yet.</p>
      ) : (
        <ul className="spectra-list">
          {spectra.map((s) => (
            <li key={s.id}>
              <span className="kind">{s.kind}</span>
              <a href={s.url} target="_blank" rel="noreferrer">
                {s.filename}
              </a>
              {s.is_simulated && <span className="badge simulated">simulated</span>}
              {s.source && <span className="muted"> · {s.source}</span>}
            </li>
          ))}
        </ul>
      )}

      {questionId == null ? (
        <p className="muted">Save the question first, then you can attach spectra to it.</p>
      ) : (
        <div className="upload">
          <label>
            Kind
            <select value={kind} onChange={(e) => setKind(e.target.value as SpectrumKind)}>
              {SPECTRUM_KINDS.map((k) => (
                <option key={k} value={k}>
                  {k}
                </option>
              ))}
            </select>
          </label>

          <input type="file" ref={fileInput} accept=".jdx,.dx,.jcamp,.jdf" />

          <label className="inline">
            <input
              type="checkbox"
              checked={isSimulated}
              onChange={(e) => setIsSimulated(e.target.checked)}
            />
            Simulated
          </label>

          <label>
            Source
            <input
              type="text"
              value={source}
              placeholder="e.g. in-house, 400 MHz CDCl3"
              onChange={(e) => setSource(e.target.value)}
            />
          </label>

          <button onClick={upload} disabled={busy}>
            {busy ? 'Uploading…' : 'Upload'}
          </button>
        </div>
      )}

      {error && <p className="banner error">{error}</p>}
    </section>
  );
}
