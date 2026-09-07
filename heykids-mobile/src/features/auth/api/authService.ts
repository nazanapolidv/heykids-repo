import { apiClient } from '@/shared/api/apiClient';
import type { ChildAuthResponse, ChildLoginPayload } from '../types';

// `API_BASE_URL` ya incluye `/api` — por eso acá el path arranca en `/v1`.
export const authService = {
  login: (payload: ChildLoginPayload) =>
    apiClient.post<ChildAuthResponse>('/v1/accounts/children/login/mobile/', payload),

  // M1 §8.11: si el refresh ya está vencido/invalidado, el backend igual
  // responde 204 — no hace falta manejar ese caso especialmente acá.
  logout: (refresh: string) => apiClient.post<void>('/v1/accounts/session/logout/mobile/', { refresh }),
};
