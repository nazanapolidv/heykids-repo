import { apiClient } from '../../../shared/api/apiClient';
import type { AuthUser } from '../../../shared/types/user';

// Tutores (email + contraseña) y chicos (alias + PIN) inician sesión en la
// Web con el mismo esquema: access en el body y refresh en cookie HttpOnly.
// Renovación, logout y /me son los mismos para los dos.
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

export interface ChildLoginPayload {
  alias: string;
  pin: string;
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
  const { csrf_token } = await apiClient.get<{ csrf_token: string }>(`${ACCOUNTS_BASE}/session/csrf/`, {
    skipAuthRefresh: true,
  });
  return csrf_token;
}

export const authService = {
  // No inicia sesión: el backend no emite tokens en el registro. Hay que
  // loguearse aparte con las mismas credenciales (ver AuthContext).
  register: (payload: RegisterAdultPayload) =>
    apiClient.post<RegisterAdultResponse>(`${ACCOUNTS_BASE}/adults/register/`, payload, { skipAuthRefresh: true }),

  login: async (payload: AdultLoginPayload) => {
    const csrfToken = await getCsrfToken();
    return apiClient.post<WebLoginResponse>(`${ACCOUNTS_BASE}/adults/login/web/`, payload, {
      headers: { 'X-CSRFToken': csrfToken },
      skipAuthRefresh: true,
    });
  },

  // Ante alias inexistente, PIN incorrecto o cuenta bloqueada responde siempre
  // "Credenciales inválidas.": no revela cuál de los tres fue.
  loginChild: async (payload: ChildLoginPayload) => {
    const csrfToken = await getCsrfToken();
    return apiClient.post<WebLoginResponse>(`${ACCOUNTS_BASE}/children/login/web/`, payload, {
      headers: { 'X-CSRFToken': csrfToken },
      skipAuthRefresh: true,
    });
  },

  logout: async () => {
    const csrfToken = await getCsrfToken();
    await apiClient.post<void>(`${ACCOUNTS_BASE}/session/logout/web/`, undefined, {
      headers: { 'X-CSRFToken': csrfToken },
      skipAuthRefresh: true,
    });
  },

  // Quién es la sesión actual. El refresh web devuelve solo `access` (sin
  // alias), así que al recargar la página la identidad se reconstruye con esto.
  // Sirve para tutores y para chicos: user_type dice a qué área va cada uno.
  me: () => apiClient.get<AuthUser>(`${ACCOUNTS_BASE}/me/`),
};
