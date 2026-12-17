import { describe, expect, it } from 'vitest';

import { ApiError } from '../src/api';
import { describeFailure } from '../src/failure';

/** Build the error the client throws for a refused response. */
function refused(status: number, statusText: string, body: string): ApiError {
  return new ApiError(status, statusText, body);
}

describe('ApiError', () => {
  it('pulls the sentence out of a FastAPI detail body', () => {
    const e = refused(401, 'Unauthorized', '{"detail":"Sign in through your course."}');
    expect(e.detail).toBe('Sign in through your course.');
    expect(e.status).toBe(401);
  });

  it('keeps a plain-text body as it arrived', () => {
    expect(refused(422, 'Unprocessable Content', 'bad formula').detail).toBe('bad formula');
  });

  it('falls back to the status text when the body is empty', () => {
    expect(refused(500, 'Internal Server Error', '').detail).toBe('Internal Server Error');
  });

  it('keeps the old message shape, so a console or a test still reads usefully', () => {
    expect(refused(422, 'Unprocessable Content', 'bad formula').message).toBe(
      '422 Unprocessable Content: bad formula',
    );
  });
});

describe('describeFailure', () => {
  it('treats a 401 as signed out, not as an error', () => {
    const f = describeFailure(
      refused(401, 'Unauthorized', '{"detail":"Sign in through your course to use ChemFlux-X."}'),
      false,
    );
    expect(f.kind).toBe('signed-out');
    expect(f.message).toBe('Sign in through your course to use ChemFlux-X.');
  });

  it('shows the expired-session wording when that is what the API said', () => {
    const f = describeFailure(
      refused(401, 'Unauthorized', '{"detail":"Your session is no longer valid."}'),
      false,
    );
    expect(f.kind).toBe('signed-out');
    expect(f.message).toBe('Your session is no longer valid.');
  });

  it('never leaves the signed-out message blank', () => {
    const f = describeFailure(refused(401, '', ''), false);
    expect(f.kind).toBe('signed-out');
    expect(f.message).toBe('Open the activity from your course to use ChemFlux-X.');
  });

  it('shows what the API said for any other refusal', () => {
    const f = describeFailure(refused(422, 'Unprocessable Content', 'bad formula'), false);
    expect(f.kind).toBe('error');
    expect(f.message).toBe('bad formula');
  });

  it('names the command to start the backend only in a development build', () => {
    const down = new TypeError('Failed to fetch');
    expect(describeFailure(down, true).message).toContain('uvicorn');
    expect(describeFailure(down, false).message).not.toContain('uvicorn');
    expect(describeFailure(down, false).kind).toBe('unreachable');
  });

  it('never shows a status code or a JSON body to someone who is signed out', () => {
    const f = describeFailure(
      refused(401, 'Unauthorized', '{"detail":"Sign in through your course to use ChemFlux-X."}'),
      true,
    );
    expect(f.message).not.toContain('401');
    expect(f.message).not.toContain('{');
    expect(f.message).not.toContain('uvicorn');
  });
});
