import { afterEach, describe, expect, it, vi } from 'vitest';

import { api } from '../src/api';

/** Stand in for fetch and record what the client asked for. */
function stubFetch(response: { ok: boolean; status?: number; statusText?: string; body?: unknown }) {
  const calls: { url: string; init?: RequestInit }[] = [];
  vi.stubGlobal('fetch', (url: string, init?: RequestInit) => {
    calls.push({ url, init });
    return Promise.resolve({
      ok: response.ok,
      status: response.status ?? (response.ok ? 200 : 500),
      statusText: response.statusText ?? (response.ok ? 'OK' : 'Internal Server Error'),
      json: () => Promise.resolve(response.body),
      text: () => Promise.resolve(typeof response.body === 'string' ? response.body : ''),
    });
  });
  return calls;
}

/** The headers a recorded call sent, failing loudly rather than returning undefined. */
function headersOf(call: { init?: RequestInit }): Record<string, string> {
  const headers = call.init?.headers;
  if (!headers) throw new Error('the request had no headers');
  return headers as Record<string, string>;
}

/** The JSON a recorded call sent, failing loudly rather than returning undefined. */
function jsonBody(call: { init?: RequestInit }): Record<string, unknown> {
  const body = call.init?.body;
  if (typeof body !== 'string') throw new Error('the request had no JSON body');
  return JSON.parse(body) as Record<string, unknown>;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('listQuestions', () => {
  it('calls the questions endpoint and returns the list', async () => {
    const calls = stubFetch({ ok: true, body: [{ id: 1, title: 'Unknown A' }] });
    const questions = await api.listQuestions();
    expect(calls[0].url).toBe('/api/questions');
    expect(questions).toHaveLength(1);
  });
});

describe('getQuestion', () => {
  it('puts the id in the path', async () => {
    const calls = stubFetch({ ok: true, body: { id: 7 } });
    await api.getQuestion(7);
    expect(calls[0].url).toBe('/api/questions/7');
  });
});

describe('submitAttempt', () => {
  it('posts the structure as JSON', async () => {
    const calls = stubFetch({ ok: true, body: { score: 1 } });
    await api.submitAttempt(3, 'COc1ccc(C(C)=O)cc1');

    const { url, init } = calls[0];
    expect(url).toBe('/api/questions/3/attempts');
    expect(init?.method).toBe('POST');
    expect(jsonBody(calls[0])).toEqual({
      structure: 'COc1ccc(C(C)=O)cc1',
      hints_used: 0,
    });
    expect(headersOf(calls[0])['Content-Type']).toBe('application/json');
  });

  it('sends a MOL block unchanged, newlines and all', async () => {
    // Ketcher exports a molfile; it must survive JSON encoding, because the backend tells
    // SMILES from MOL blocks by looking for "M  END" in the text.
    const molfile = '\n  Ketcher\n\n  2  1  0\nM  END\n';
    const calls = stubFetch({ ok: true, body: {} });
    await api.submitAttempt(1, molfile);
    expect(jsonBody(calls[0]).structure).toBe(molfile);
  });

  it('passes the hint count when there is one', async () => {
    const calls = stubFetch({ ok: true, body: {} });
    await api.submitAttempt(1, 'CCO', 2);
    expect(jsonBody(calls[0]).hints_used).toBe(2);
  });
});

describe('errors', () => {
  it('rejects with the status and the body, so the banner can show it', async () => {
    stubFetch({ ok: false, status: 422, statusText: 'Unprocessable Content', body: 'bad formula' });
    await expect(api.submitAttempt(1, 'xyz')).rejects.toThrow(
      '422 Unprocessable Content: bad formula',
    );
  });

  it('lets a network failure through rather than swallowing it', async () => {
    vi.stubGlobal('fetch', () => Promise.reject(new Error('Failed to fetch')));
    await expect(api.listQuestions()).rejects.toThrow('Failed to fetch');
  });
});
