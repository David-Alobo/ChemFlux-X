import { Editor } from 'ketcher-react';
import { StandaloneStructServiceProvider } from 'ketcher-standalone';
import type { Ketcher } from 'ketcher-core';
import 'ketcher-react/dist/index.css';

// Standalone = RDKit/Indigo compiled to WebAssembly in the browser, no Indigo server needed.
const structServiceProvider = new StandaloneStructServiceProvider();

interface Props {
  onReady: (ketcher: Ketcher) => void;
}

export function StructureEditor({ onReady }: Props) {
  return (
    <div className="structure-editor">
      <Editor
        staticResourcesUrl={import.meta.env.BASE_URL}
        structServiceProvider={structServiceProvider}
        disableMacromoleculesEditor
        errorHandler={(message: string) => console.error('[ketcher]', message)}
        // Always keep the latest instance: React StrictMode (dev) mounts the editor twice and
        // the first Ketcher instance is destroyed, so holding on to it breaks submissions.
        onInit={(ketcher: Ketcher) => {
          // Handy for debugging and end-to-end tests (window.ketcher.setMolecule(...)).
          (window as unknown as { ketcher: Ketcher }).ketcher = ketcher;
          onReady(ketcher);
        }}
      />
    </div>
  );
}
