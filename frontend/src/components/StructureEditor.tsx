import { useRef } from 'react';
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
  const initialised = useRef(false);
  return (
    <div className="structure-editor">
      <Editor
        staticResourcesUrl={import.meta.env.BASE_URL}
        structServiceProvider={structServiceProvider}
        disableMacromoleculesEditor
        errorHandler={(message: string) => console.error('[ketcher]', message)}
        onInit={(ketcher: Ketcher) => {
          if (initialised.current) return;
          initialised.current = true;
          // Handy for debugging and end-to-end tests (window.ketcher.setMolecule(...)).
          (window as unknown as { ketcher: Ketcher }).ketcher = ketcher;
          onReady(ketcher);
        }}
      />
    </div>
  );
}
