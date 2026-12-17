// Handing a deep linking response back to the VLE.
//
// The platform expects a form POST from the page the instructor is looking at, not a
// server-to-server call: that is how it knows the browser session that started the request
// is the one finishing it. So the backend signs the response and this builds the form.
//
// Kept out of the component so it can be tested without a renderer. It takes the document
// rather than reaching for the global one, for the same reason.

import type { DeepLinkResponse } from './api';

/** The field name the Deep Linking 2.0 specification gives the response JWT. */
export const RESPONSE_FIELD = 'JWT';

/**
 * Build the form that returns a signed response to the platform.
 *
 * @param doc The document to build it in.
 * @param response The return URL and signed JWT from the backend.
 * @returns The form, added to the document body but not submitted.
 */
export function buildReturnForm(doc: Document, response: DeepLinkResponse): HTMLFormElement {
  const form = doc.createElement('form');
  form.method = 'POST';
  form.action = response.return_url;
  // Same frame on purpose. The app is inside the platform's iframe, and the platform
  // expects its own return page to appear there; targeting _top would replace the course.
  const field = doc.createElement('input');
  field.type = 'hidden';
  field.name = RESPONSE_FIELD;
  field.value = response.jwt;
  form.appendChild(field);
  doc.body.appendChild(form);
  return form;
}

/**
 * Send the response, leaving the platform's return page in this frame.
 *
 * @param doc The document to post from.
 * @param response The return URL and signed JWT from the backend.
 */
export function postDeepLinkResponse(doc: Document, response: DeepLinkResponse): void {
  buildReturnForm(doc, response).submit();
}
