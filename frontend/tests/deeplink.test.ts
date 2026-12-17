/**
 * @vitest-environment jsdom
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { RESPONSE_FIELD, buildReturnForm, postDeepLinkResponse } from '../src/deeplink';

const RESPONSE = {
  return_url: 'https://moodle.example.org/mod/lti/contentitem_return.php?course=2',
  jwt: 'eyJhbGciOiJSUzI1NiJ9.payload.signature',
};

beforeEach(() => {
  document.body.innerHTML = '';
});

describe('buildReturnForm', () => {
  it('posts to the URL the platform gave', () => {
    const form = buildReturnForm(document, RESPONSE);
    expect(form.method.toUpperCase()).toBe('POST');
    expect(form.action).toBe(RESPONSE.return_url);
  });

  it('carries the response under the name the specification gives it', () => {
    // 'JWT', capitalised. Moodle looks for exactly this and reports a missing one as an
    // invalid response, naming nothing.
    const form = buildReturnForm(document, RESPONSE);
    const field = form.querySelector('input') as HTMLInputElement;
    expect(field.name).toBe(RESPONSE_FIELD);
    expect(RESPONSE_FIELD).toBe('JWT');
    expect(field.value).toBe(RESPONSE.jwt);
    expect(field.type).toBe('hidden');
  });

  it('stays in this frame', () => {
    // The app is inside the platform's iframe and the return page belongs there too;
    // _top would replace the whole course page with it.
    expect(buildReturnForm(document, RESPONSE).target).toBe('');
  });

  it('is in the document, so submitting it actually navigates', () => {
    const form = buildReturnForm(document, RESPONSE);
    expect(document.body.contains(form)).toBe(true);
  });
});

describe('postDeepLinkResponse', () => {
  it('submits the form it built', () => {
    const submit = vi.fn();
    vi.spyOn(HTMLFormElement.prototype, 'submit').mockImplementation(submit);
    postDeepLinkResponse(document, RESPONSE);
    expect(submit).toHaveBeenCalledOnce();
  });
});
