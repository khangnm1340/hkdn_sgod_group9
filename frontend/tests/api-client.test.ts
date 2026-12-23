import assert from 'node:assert/strict';
import test from 'node:test';
import { AxiosError, AxiosHeaders, type InternalAxiosRequestConfig } from 'axios';
import {
  apiClient,
  getApiErrorMessage,
  setUnauthorizedHandler,
} from '../src/lib/api-client.ts';

function makeAxiosError(
  status?: number,
  data?: unknown,
  configOverrides: Partial<InternalAxiosRequestConfig> = {},
): AxiosError {
  const config: InternalAxiosRequestConfig = {
    headers: new AxiosHeaders(),
    ...configOverrides,
  };
  return new AxiosError(
    'Request failed',
    status ? 'ERR_BAD_REQUEST' : 'ERR_NETWORK',
    config,
    undefined,
    status
      ? {
          status,
          statusText: 'Error',
          headers: {},
          config,
          data,
        }
      : undefined,
  );
}

test('apiClient is configured for Django session cookie and CSRF header', () => {
  assert.equal(apiClient.defaults.baseURL, '/api');
  assert.equal(apiClient.defaults.withCredentials, true);
  assert.equal(apiClient.defaults.xsrfCookieName, 'csrftoken');
  assert.equal(apiClient.defaults.xsrfHeaderName, 'X-CSRFToken');
  assert.equal(apiClient.defaults.withXSRFToken, true);
});

test('getApiErrorMessage extracts DRF detail, field errors, and network fallback', () => {
  assert.equal(
    getApiErrorMessage(makeAxiosError(400, { detail: 'Invalid credentials.' }), 'fallback'),
    'Invalid credentials.',
  );
  assert.equal(
    getApiErrorMessage(makeAxiosError(400, { email: ['Email already exists.'] }), 'fallback'),
    'Email already exists.',
  );
  assert.equal(
    getApiErrorMessage(
      makeAxiosError(400, {
        error: {
          code: 'validation_error',
          message: 'The request contains invalid data.',
          details: { email: ['Select the address of one active Label Space account.'] },
        },
      }),
      'fallback',
    ),
    'Select the address of one active Label Space account.',
  );
  assert.equal(
    getApiErrorMessage(makeAxiosError(500, '<html>Server Error</html>'), 'fallback'),
    'fallback',
  );
  assert.equal(
    getApiErrorMessage(makeAxiosError(undefined), 'fallback'),
    'Unable to reach the server. Please check your connection.',
  );
});

test('401 response interceptor invokes handler except on bootstrap GET /users/self and /auth/login', async () => {
  let calls = 0;
  setUnauthorizedHandler(() => {
    calls += 1;
  });

  try {
    await assert.rejects(() =>
      apiClient.get('/users/self', {
        adapter: async (cfg) => Promise.reject(makeAxiosError(401, {}, cfg)),
      }),
    );
    assert.equal(calls, 0);

    await assert.rejects(() =>
      apiClient.post('/auth/login', {}, {
        adapter: async (cfg) => Promise.reject(makeAxiosError(401, {}, cfg)),
      }),
    );
    assert.equal(calls, 0);

    await assert.rejects(() =>
      apiClient.patch('/users/self', {}, {
        adapter: async (cfg) => Promise.reject(makeAxiosError(401, {}, cfg)),
      }),
    );
    assert.equal(calls, 1);

    await assert.rejects(() =>
      apiClient.get('/datasets/', {
        adapter: async (cfg) => Promise.reject(makeAxiosError(401, {}, cfg)),
      }),
    );
    assert.equal(calls, 2);
  } finally {
    setUnauthorizedHandler(null);
  }
});
