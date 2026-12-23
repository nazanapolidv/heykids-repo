// Cliente HTTP base. Todos los servicios (auth, contacts, messaging, etc.)
// deben pasar por acá para mantener un único punto de manejo de errores,
// headers y token de sesión. Espejo de heykids-web/src/shared/api/apiClient.ts.

import { API_BASE_URL } from './config';
import { fetchWithTimeout } from './fetchWithTimeout';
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

// Cuando el backend no manda un mensaje propio (p. ej. el 502 de nginx con el
// servidor caído, que es HTML), no se usa el texto técnico de HTTP: está en
// inglés ("Bad Gateway") y en Android/HTTP2 suele llegar vacío, lo que dejaba
// el aviso de error en blanco.
export function fallbackErrorMessage(status: number): string {
  if (status === 429) return 'Hiciste muchos pedidos seguidos. Esperá un momento y probá de nuevo.';
  if (status >= 500) return 'El servidor no está respondiendo. Probá de nuevo en un rato.';
  if (status === 403) return 'No tenés permiso para hacer esto.';
  if (status === 404) return 'No encontramos lo que buscabas.';
  return 'Algo salió mal. Probá de nuevo.';
}

interface RequestOptions extends Omit<RequestInit, 'body'> {
  body?: unknown;
  // Para login/logout: un 401 ahí no es un access vencido, no hay que renovar.
  skipAuthRefresh?: boolean;
}

// Ante un 401 renueva la sesión UNA vez y dice si vale la pena reintentar.
// Si otro request ya renovó mientras éste volaba (el access cambió), alcanza
// con reintentar con el nuevo — no se pide otra renovación.
async function recoverSession(tokenUsed: string | null): Promise<boolean> {
  if (!tokenUsed) return false;
  const current = tokenStore.get();
  if (current && current !== tokenUsed) return true;
  return (await refreshSession()) === 'refreshed';
}

async function request<T>(path: string, options: RequestOptions = {}, isRetry = false): Promise<T> {
  const { skipAuthRefresh, ...fetchOptions } = options;
  // Access Token en memoria (contrato M1) — nunca se lee de disco acá.
  const token = tokenStore.get();

  const headers: HeadersInit = {
    'Content-Type': 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...options.headers,
  };

  const response = await fetchWithTimeout(`${API_BASE_URL}${path}`, {
    ...fetchOptions,
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });

  if (response.status === 401 && !skipAuthRefresh && !isRetry && (await recoverSession(token))) {
    return request<T>(path, options, true);
  }

  const isJson = response.headers.get('content-type')?.includes('application/json');
  const data = isJson ? await response.json() : undefined;

  if (!response.ok) {
    // El backend (DRF) no siempre usa el mismo shape de error:
    // - "error.detail" (M4 messaging — envelope propio: {error:{code,detail,fields}});
    // - "detail" como string (la mayoría de accounts/contacts, ej. 403/404/409);
    // - "detail" como array (algunos 400 de validación en contacts, ej.
    //   ValidationError({"detail": [...]}) en translate_contact_error);
    // - "non_field_errors" (login infantil — M1 §9.7: mismo mensaje genérico
    //   "Credenciales inválidas." ante alias/PIN/bloqueo, a propósito).
    const detail = Array.isArray(data?.detail) ? data.detail[0] : data?.detail;
    const message = data?.error?.detail ?? detail ?? data?.non_field_errors?.[0] ?? fallbackErrorMessage(response.status);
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
