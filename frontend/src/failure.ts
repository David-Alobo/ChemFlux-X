// What to tell someone when a request did not work.
//
// There are three different situations behind a failed call and they need three different
// sentences. Someone who opened the tool without launching it from their course is not
// looking at a broken app, and should not be shown a status code, a JSON body, or a command
// to start a server. Someone running the app locally with the backend down should be shown
// exactly that command. Everyone else gets whatever the API said.
//
// The decision lives here rather than in a component so it can be tested without rendering,
// in the style access.ts already uses.

import { ApiError } from './api';

/** The sentence shown when the API refuses but says nothing useful about why. */
const SIGNED_OUT_FALLBACK = 'Open the activity from your course to use ChemFlux-X.';

/** The sentence shown to someone whose request never reached a server. */
const UNREACHABLE = 'ChemFlux-X is not responding. Try again in a moment.';

/** The same situation, for whoever is running the app on their own machine. */
const UNREACHABLE_DEV =
  'Could not reach the API. Start it with: cd backend && uv run uvicorn app.main:app --reload --port 8000';

/**
 * A failed request, sorted into the kind of thing that went wrong.
 *
 * `signed-out` is not an error and should not be shown as one: it means the person has no
 * session, which is the normal state of anyone who has not launched from their VLE.
 */
export type Failure = {
  kind: 'signed-out' | 'unreachable' | 'error';
  message: string;
};

/**
 * Decide what to show for a failed request.
 *
 * A 401 is the signed-out case, and the backend writes the sentence for it: one wording for
 * no session at all, another for a session that has expired, and the fixes differ. Anything
 * else the API refused is shown as the API worded it. A rejection that is not an ApiError
 * never reached the API at all, which in practice means fetch itself failed.
 *
 * Args:
 *     error: Whatever the request rejected with.
 *     dev: Whether this is a development build, which decides whether the unreachable case
 *         names the command to start the backend.
 *
 * Returns:
 *     The kind of failure and the sentence to show.
 */
export function describeFailure(error: unknown, dev: boolean): Failure {
  if (error instanceof ApiError) {
    if (error.status === 401) {
      return { kind: 'signed-out', message: error.detail || SIGNED_OUT_FALLBACK };
    }
    return { kind: 'error', message: error.detail || error.message };
  }
  return { kind: 'unreachable', message: dev ? UNREACHABLE_DEV : UNREACHABLE };
}

/**
 * Whether this build is a development one.
 *
 * Wrapped so describeFailure takes the answer as an argument and stays testable without
 * reaching into import.meta.
 *
 * Returns:
 *     True when Vite built this in development mode.
 */
export function isDev(): boolean {
  return import.meta.env.DEV === true;
}
