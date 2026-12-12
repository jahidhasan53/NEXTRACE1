const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || '/api/v1';

/**
 * In-memory access token store.
 * Tokens are intentionally never persisted in browser localStorage.
 */
let inMemoryAccessToken: string | null = null;

export function setInMemoryAccessToken(token: string | null): void {
  inMemoryAccessToken = token;
}

export function getInMemoryAccessToken(): string | null {
  return inMemoryAccessToken;
}

function readCookie(name: string): string | null {
  if (typeof document === 'undefined') {
    return null;
  }
  const encoded = `${encodeURIComponent(name)}=`;
  const parts = document.cookie.split(';');
  for (const part of parts) {
    const trimmed = part.trim();
    if (trimmed.startsWith(encoded)) {
      return decodeURIComponent(trimmed.slice(encoded.length));
    }
  }
  return null;
}

export class ApiError extends Error {
  readonly status: number;
  readonly errorCode: string;

  constructor(message: string, status: number, errorCode = 'API_ERROR') {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.errorCode = errorCode;
  }
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const headers = new Headers(options.headers);
  if (!headers.has('Content-Type') && options.body) {
    headers.set('Content-Type', 'application/json');
  }

  if (inMemoryAccessToken && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${inMemoryAccessToken}`);
  }

  const csrfToken = readCookie('nextrace_csrf_token');
  if (csrfToken && !headers.has('X-CSRF-Token')) {
    headers.set('X-CSRF-Token', csrfToken);
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
    credentials: 'include',
  });

  if (!response.ok) {
    let detail = `Request failed with status ${response.status}`;
    let errorCode = `HTTP_${response.status}`;
    try {
      const errBody = (await response.json()) as {
        detail?: string;
        error_code?: string;
      };
      if (errBody.detail) {
        detail = errBody.detail;
      }
      if (errBody.error_code) {
        errorCode = errBody.error_code;
      }
    } catch {
      // Preserve generic message when response body is not JSON
    }
    throw new ApiError(detail, response.status, errorCode);
  }

  return (await response.json()) as T;
}

