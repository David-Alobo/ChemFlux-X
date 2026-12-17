import { useEffect, useState } from 'react';

import { parseRoute, type Route } from './route';

/**
 * The current route, kept in step with the URL hash.
 *
 * Separate from parseRoute so that the parsing stays a pure function with its own tests and
 * only the window plumbing lives in a hook.
 *
 * @returns The route the hash currently names.
 */
export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.hash));

  useEffect(() => {
    const onChange = () => setRoute(parseRoute(window.location.hash));
    window.addEventListener('hashchange', onChange);
    return () => window.removeEventListener('hashchange', onChange);
  }, []);

  return route;
}
