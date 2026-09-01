import { apiClient } from '../../../shared/api/apiClient';
import type { AuthUser } from '../../../shared/types/user';

// La Web es exclusivamente el Centro de Control Parental: solo hay
// autenticación de adultos (Tutor Principal o Secundario). El login
// infantil (alias + PIN) vive únicamente en Mobile.
//
// Contrato real: docs/m1-backend-foundation-accounts.md (módulo accounts,
// M1 — cerrado y desplegado a staging). Los endpoints Web que dependen de
// la cookie de sesión (login, refresh, logout) requieren un CSRF token
// obtenido previamente vía GET session/csrf/.

const ACCOUNTS_BASE = '/v1/accounts';

export interface AdultLoginPayload {
  email: string;
  password: string;
}

export interface RegisterAdultPayload {
  email: string;
  alias: string;
  password: string;
}

interface RegisterAdultResponse {
  id: string;
  email: string;
  alias: string;
  user_type: AuthUser['user_type'];
}

interface WebLoginResponse {
  access: string;
  user: AuthUser;
}

async function getCsrfToken(): Promise<string> {
  const { csrf_token } = await apiClient.get<{ csrf_token: string }>(`${ACCOUNTS_BASE}/session/csrf/`);
  return csrf_token;
}

export const authService = {
  // No inicia sesión: el backend no emite tokens en el registro. Hay que
  // loguearse aparte con las mismas credenciales (ver AuthContext).
  register: (payload: RegisterAdultPayload) =>
    apiClient.post<RegisterAdultResponse>(`${ACCOUNTS_BASE}/adults/register/`, payload),

  login: async (payload: AdultLoginPayload) => {
    const csrfToken = await getCsrfToken();
    return apiClient.post<WebLoginResponse>(`${ACCOUNTS_BASE}/adults/login/web/`, payload, {
      headers: { 'X-CSRFToken': csrfToken },
    });
  },

  logout: async () => {
    const csrfToken = await getCsrfToken();
    await apiClient.post<void>(`${ACCOUNTS_BASE}/session/logout/web/`, undefined, {
      headers: { 'X-CSRFToken': csrfToken },
    });
  },
};
