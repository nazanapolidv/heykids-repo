// Cliente HTTP base. Todos los servicios (auth, contacts, messaging, etc.)
// deben pasar por acá para mantener un único punto de manejo de errores,
// headers y token de sesión.

import { clearReadCache } from './readCache';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000/api';

export class ApiError extends Error {
  status: number;
  body: unknown;

  constructor(status: number, message: string, body?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.body = body;
  }
}

// El Access Token vive en memoria, nunca en localStorage ni en una cookie
// legible por JS (ver docs/m1-backend-foundation-accounts.md §7.6/9.10).
// AuthContext lo setea después de login/registro y lo limpia en logout.
let accessToken: string | null = null;

export function setAccessToken(token: string | null): void {
  accessToken = token;
  // Lo cacheado pertenece a la sesión anterior: no se debe mostrar a la nueva.
  clearReadCache();
}

interface RequestOptions extends Omit<RequestInit, 'body'> {
  body?: unknown;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: HeadersInit = {
    'Content-Type': 'application/json',
    ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
    ...options.headers,
  };

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
    // Necesario para que viajen la cookie HttpOnly del refresh token y la
    // cookie CSRF de Django en los flujos Web (accounts/session/*).
    credentials: 'include',
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });

  const isJson = response.headers.get('content-type')?.includes('application/json');
  const data = isJson ? await response.json() : undefined;

  if (!response.ok) {
    // messaging responde { error: { code, detail } } en vez de { detail }.
    const message = data?.detail ?? data?.error?.detail ?? data?.non_field_errors?.[0] ?? response.statusText;
    throw new ApiError(response.status, message, data);
  }

  return data as T;
}

export const apiClient = {
  get: <T>(path: string, options?: RequestOptions) => request<T>(path, { ...options, method: 'GET' }),
  post: <T>(path: string, body?: unknown, options?: RequestOptions) =>
    request<T>(path, { ...options, method: 'POST', body }),
  patch: <T>(path: string, body?: unknown, options?: RequestOptions) =>
    request<T>(path, { ...options, method: 'PATCH', body }),
  delete: <T>(path: string, options?: RequestOptions) => request<T>(path, { ...options, method: 'DELETE' }),
};
