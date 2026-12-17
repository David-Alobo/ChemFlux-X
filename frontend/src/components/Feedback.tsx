import type { AttemptResult } from '../api';
import { gradeNotice, resultHeading, resultTone } from '../result';

export function Feedback({ result }: { result: AttemptResult }) {
  const tone = resultTone(result);
  const heading = resultHeading(result);
  const notice = gradeNotice(result);

  return (
    <section className={`feedback ${tone}`} aria-live="polite">
      <h3>{heading}</h3>
      {notice && (
        <p className="grade-notice" role="status">
          {notice}
        </p>
      )}
      <ul className="feedback-messages">
        {result.feedback.map((f) => (
          <li key={f}>{f}</li>
        ))}
      </ul>
      {result.checks.length > 0 && (
        <table className="checks">
          <tbody>
            {result.checks.map((c) => (
              <tr key={c.id}>
                <td className={c.passed ? 'pass' : 'fail'}>{c.passed ? '✓' : '✗'}</td>
                <td>{c.label}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
