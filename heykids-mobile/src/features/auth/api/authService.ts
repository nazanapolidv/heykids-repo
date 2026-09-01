import { apiClient } from '@/shared/api/apiClient';
import type { ChildAuthResponse, ChildLoginPayload } from '../types';

// `API_BASE_URL` ya incluye `/api` — por eso acá el path arranca en `/v1`.
export const authService = {
  login: (payload: ChildLoginPayload) =>
    apiClient.post<ChildAuthResponse>('/v1/accounts/children/login/mobile/', payload),

  // No hay endpoint de logout confirmado en M1 todavía — por ahora el
  // logout es puramente local (ver AuthContext): se descarta el Access de
  // memoria y se borra el Refresh de SecureStore, sin llamar al backend.
};
