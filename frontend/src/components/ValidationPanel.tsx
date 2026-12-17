import type { ValidationReport } from '../api';

/** One row of report.computed.accepted, as app/grading/validation.py builds it. */
interface AcceptedInfo {
  smiles: string;
  formula: string;
  c13_environments: number;
  h1_environments: number;
  monoisotopic_mass: number;
}

/**
 * The publish-time report, shown while the author is still editing.
 *
 * The distinction the backend draws is worth preserving in the UI: an error blocks publishing,
 * a warning does not. Fewer observed signals than environments is the common warning, and it is
 * often correct (accidental overlap is real), so it must not look like a mistake.
 */
export function ValidationPanel({
  report,
  checking,
}: {
  report: ValidationReport | null;
  checking: boolean;
}) {
  if (checking && !report) return <aside className="validation checking">Checking…</aside>;
  if (!report) {
    return <aside className="validation idle">Enter a formula and an answer to check it.</aside>;
  }

  const dbe = report.computed.dbe;
  const accepted = report.computed.accepted as AcceptedInfo[] | undefined;

  return (
    <aside className={`validation ${report.ok ? 'ok' : 'bad'} ${checking ? 'checking' : ''}`}>
      <h3>
        {report.ok ? 'Answer key validates' : 'Answer key has errors'}
        {checking && <span className="muted"> · rechecking</span>}
      </h3>

      {report.errors.length > 0 && (
        <>
          <h4>Errors — these stop the question being published</h4>
          <ul className="errors">
            {report.errors.map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ul>
        </>
      )}

      {report.warnings.length > 0 && (
        <>
          <h4>Warnings — worth a look, but not blocking</h4>
          <ul className="warnings">
            {report.warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        </>
      )}

      {typeof dbe === 'number' && (
        <p className="computed">
          Degree of unsaturation: <strong>{dbe}</strong>
        </p>
      )}

      {accepted && accepted.length > 0 && (
        <table className="computed-accepted">
          <thead>
            <tr>
              <th>Accepted answer</th>
              <th>Formula</th>
              <th>¹³C</th>
              <th>¹H</th>
              <th>Mass</th>
            </tr>
          </thead>
          <tbody>
            {accepted.map((a) => (
              <tr key={a.smiles}>
                <td className="smiles">{a.smiles}</td>
                <td>{a.formula}</td>
                <td>{a.c13_environments}</td>
                <td>{a.h1_environments}</td>
                <td>{a.monoisotopic_mass.toFixed(2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </aside>
  );
}
