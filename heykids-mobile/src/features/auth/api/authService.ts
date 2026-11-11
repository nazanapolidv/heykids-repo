import { apiClient } from '@/shared/api/apiClient';
import type { AdultLoginPayload, AuthResponse, ChildLoginPayload, SessionIdentityResponse } from '../types';

// `API_BASE_URL` ya incluye `/api` — por eso acá el path arranca en `/v1`.
// La renovación de sesión vive en `shared/api/sessionRefresh` (la usa el
// propio apiClient); login y logout no deben dispararla ante un 401.
// Chico y tutor comparten renovación, logout y /me: solo cambia el login.
export const authService = {
  login: (payload: ChildLoginPayload) =>
    apiClient.post<AuthResponse>('/v1/accounts/children/login/mobile/', payload, { skipAuthRefresh: true }),

  // Igual que el del chico, ante credenciales inválidas responde un mensaje
  // genérico ("Credenciales inválidas."): no revela si el email existe.
  loginAdult: (payload: AdultLoginPayload) =>
    apiClient.post<AuthResponse>('/v1/accounts/adults/login/mobile/', payload, { skipAuthRefresh: true }),

  // Quién es la sesión actual. El refresh no devuelve el usuario, así que al
  // abrir la app se pregunta acá. Sin renovación ante un 401: se llama justo
  // después de renovar, y un 401 significa que la cuenta ya no es válida.
  me: () => apiClient.get<SessionIdentityResponse>('/v1/accounts/me/', { skipAuthRefresh: true }),

  // M1 §8.11: si el refresh ya está vencido/invalidado, el backend igual
  // responde 204 — no hace falta manejar ese caso especialmente acá.
  logout: (refresh: string) =>
    apiClient.post<void>('/v1/accounts/session/logout/mobile/', { refresh }, { skipAuthRefresh: true }),
};
