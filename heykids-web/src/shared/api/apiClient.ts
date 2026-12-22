// Cliente HTTP base. Todos los servicios (auth, contacts, messaging, etc.)
// deben pasar por acá para mantener un único punto de manejo de errores,
// headers y token de sesión.

import { API_BASE_URL } from './config';
import { clearReadCache } from './readCache';
import { refreshSession } from './sessionRefresh';
import { tokenStore } from './tokenStore';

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

// El Access Token vive en memoria (ver tokenStore). AuthContext lo setea
// después de login/registro y lo limpia en logout.
export function setAccessToken(token: string | null): void {
  tokenStore.set(token);
  // Lo cacheado pertenece a la sesión anterior: no se debe mostrar a la nueva.
  clearReadCache();
}

// Cuando el backend no manda un mensaje propio (p. ej. el 502 de nginx con el
// servidor caído, que es HTML), no se muestra el texto técnico de HTTP: está en
// inglés ("Bad Gateway") y con HTTP/2 llega vacío.
export function fallbackErrorMessage(status: number): string {
  if (status === 429) return 'Hiciste muchos pedidos seguidos. Esperá un momento y probá de nuevo.';
  if (status >= 500) return 'El servidor no está respondiendo. Probá de nuevo en un rato.';
  if (status === 403) return 'No tenés permiso para hacer esto.';
  if (status === 404) return 'No encontramos lo que buscabas.';
  return 'Algo salió mal. Probá de nuevo.';
}

interface RequestOptions extends Omit<RequestInit, 'body'> {
  body?: unknown;
  // Para login, registro, CSRF y logout: un 401 ahí no es un access vencido,
  // no hay nada que renovar.
  skipAuthRefresh?: boolean;
}

// Ante un 401 renueva la sesión UNA vez y dice si vale la pena reintentar.
// Sin access no hay sesión que renovar. Si otro request ya renovó mientras
// éste volaba (el access cambió), alcanza con reintentar con el nuevo — no se
// pide otra renovación.
async function recoverSession(tokenUsed: string | null): Promise<boolean> {
  if (!tokenUsed) return false;
  const current = tokenStore.get();
  if (current && current !== tokenUsed) return true;
  return (await refreshSession()) === 'refreshed';
}

async function request<T>(path: string, options: RequestOptions = {}, isRetry = false): Promise<T> {
  const { skipAuthRefresh, ...fetchOptions } = options;
  const token = tokenStore.get();

  const headers: HeadersInit = {
    'Content-Type': 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...options.headers,
  };

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...fetchOptions,
    headers,
    // Necesario para que viajen la cookie HttpOnly del refresh token y la
    // cookie CSRF de Django en los flujos Web (accounts/session/*).
    credentials: 'include',
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });

  if (response.status === 401 && !skipAuthRefresh && !isRetry && (await recoverSession(token))) {
    return request<T>(path, options, true);
  }

  const isJson = response.headers.get('content-type')?.includes('application/json');
  const data = isJson ? await response.json() : undefined;

  if (!response.ok) {
    // messaging responde { error: { code, detail } } en vez de { detail }.
    const message = data?.detail ?? data?.error?.detail ?? data?.non_field_errors?.[0] ?? fallbackErrorMessage(response.status);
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
