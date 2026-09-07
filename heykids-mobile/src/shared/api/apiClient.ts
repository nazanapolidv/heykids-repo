// Cliente HTTP base. Todos los servicios (auth, contacts, messaging, etc.)
// deben pasar por acá para mantener un único punto de manejo de errores,
// headers y token de sesión. Espejo de heykids-web/src/shared/api/apiClient.ts.

import { tokenStore } from './tokenStore';

const API_BASE_URL = process.env.EXPO_PUBLIC_API_BASE_URL ?? 'http://localhost:8000/api';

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

interface RequestOptions extends Omit<RequestInit, 'body'> {
  body?: unknown;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  // Access Token en memoria (contrato M1) — nunca se lee de disco acá.
  const token = tokenStore.get();

  const headers: HeadersInit = {
    'Content-Type': 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...options.headers,
  };

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });

  const isJson = response.headers.get('content-type')?.includes('application/json');
  const data = isJson ? await response.json() : undefined;

  if (!response.ok) {
    // El backend (DRF) no siempre usa "detail" — errores de login infantil,
    // por ejemplo, vienen en "non_field_errors" (ver M1 §9.7: mismo mensaje
    // genérico "Credenciales inválidas." para alias inexistente, PIN
    // incorrecto o credencial bloqueada, a propósito, para no revelar cuál).
    const message = data?.detail ?? data?.non_field_errors?.[0] ?? response.statusText;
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
