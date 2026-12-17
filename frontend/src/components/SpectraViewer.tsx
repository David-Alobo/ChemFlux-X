import { useEffect, useState } from 'react';
import { init } from '@zakodium/nmrium-core-plugins';
import type { CoreReadReturn } from '@zakodium/nmrium-core';
import { FileCollection } from 'file-collection';
import { NMRium } from 'nmrium';

import type { Spectrum } from '../api';
import { nmrSpectra, spectraKey, spectrumFileName } from '../spectra';

// One core for the whole app: registering the loader plugins is not free.
const core = init();

type Loaded = Pick<CoreReadReturn, 'state' | 'aggregator'>;

/**
 * Fetches the question's JCAMP-DX files from the API and shows them in NMRium.
 * Only NMR spectra are passed to NMRium; IR/MS get their own viewers later.
 */
export function SpectraViewer({ spectra }: { spectra: Spectrum[] }) {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [error, setError] = useState<string | null>(null);

  const nmr = nmrSpectra(spectra);
  const key = spectraKey(nmr);

  useEffect(() => {
    let cancelled = false;
    setLoaded(null);
    setError(null);

    (async () => {
      const files = new FileCollection();
      for (const s of nmr) {
        const text = fetch(s.url).then((r) => {
          if (!r.ok) throw new Error(`Could not load ${s.filename} (${r.status})`);
          return r.text();
        });
        // The file name is what NMRium shows in its spectra list, and file-collection treats
        // it as a URL path, so spectrumFileName strips anything that would mangle it.
        await files.appendText(spectrumFileName(s), text);
      }
      const { state, aggregator } = await core.read(files);
      if (!state.data?.spectra?.length) throw new Error('no spectra could be parsed from the files');
      if (!cancelled) setLoaded({ state, aggregator });
    })().catch((e: unknown) => {
      if (!cancelled) setError(e instanceof Error ? e.message : String(e));
    });

    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  if (error) return <div className="panel-message error">Spectra failed to load: {error}</div>;
  if (nmr.length === 0) return <div className="panel-message">No NMR spectra for this problem.</div>;
  if (!loaded) return <div className="panel-message">Loading spectra…</div>;

  return (
    <div className="spectra-viewer">
      <NMRium core={core} state={loaded.state} aggregator={loaded.aggregator} workspace="exercise" />
    </div>
  );
}
