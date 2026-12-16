import type { AttemptResult } from '../api';

export function Feedback({ result }: { result: AttemptResult }) {
  const tone = result.correct ? 'correct' : result.needs_review ? 'review' : 'partial';
  const heading = result.correct
    ? 'Correct'
    : result.needs_review
      ? 'Sent for instructor review'
      : `Not yet: ${Math.round(result.score * 100)}%`;

  return (
    <section className={`feedback ${tone}`} aria-live="polite">
      <h3>{heading}</h3>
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
