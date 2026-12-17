import axios from 'axios';

type UnauthorizedHandler = () => void;

let unauthorizedHandler: UnauthorizedHandler | null = null;

export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  unauthorizedHandler = handler;
}

export const apiClient = axios.create({
  baseURL: '/api',
  withCredentials: true,
  xsrfCookieName: 'csrftoken',
  xsrfHeaderName: 'X-CSRFToken',
  withXSRFToken: true,
});

apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    if (axios.isAxiosError(error) && error.response?.status === 401) {
      const url = error.config?.url ?? '';
      const method = (error.config?.method ?? 'get').toLowerCase();
      // Ignore expected 401 responses during session bootstrap or credential login.
      const isBootstrapMe = method === 'get' && url.includes('/users/self');
      if (!isBootstrapMe && !url.includes('/auth/login')) {
        unauthorizedHandler?.();
      }
    }
    return Promise.reject(error);
  },
);

export function getApiErrorMessage(error: unknown, fallback: string): string {
  if (!axios.isAxiosError(error)) {
    return error instanceof Error && error.message ? error.message : fallback;
  }

  const data = error.response?.data;
  if (typeof data === 'string' && data.trim() && !data.trimStart().startsWith('<')) {
    return data;
  }

  if (data && typeof data === 'object') {
    const record = data as Record<string, unknown>;
    if (record.error && typeof record.error === 'object') {
      const errObj = record.error as Record<string, unknown>;
      if (errObj.details && typeof errObj.details === 'object') {
        for (const value of Object.values(errObj.details as Record<string, unknown>)) {
          if (typeof value === 'string' && value.trim()) return value;
          if (Array.isArray(value) && typeof value[0] === 'string' && value[0].trim()) {
            return value[0];
          }
        }
      }
      if (typeof errObj.message === 'string' && errObj.message.trim()) {
        return errObj.message;
      }
    }
    if (typeof record.detail === 'string' && record.detail.trim()) {
      return record.detail;
    }
    for (const value of Object.values(record)) {
      if (typeof value === 'string' && value.trim()) return value;
      if (Array.isArray(value) && typeof value[0] === 'string' && value[0].trim()) {
        return value[0];
      }
    }
  }

  if (!error.response) {
    return 'Unable to reach the server. Please check your connection.';
  }

  return fallback;
}
