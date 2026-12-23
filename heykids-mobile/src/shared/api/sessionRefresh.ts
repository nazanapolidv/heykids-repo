import { secureStorage } from '@/shared/storage/secureStorage';

import { API_BASE_URL } from './config';
import { fetchWithTimeout } from './fetchWithTimeout';
import { tokenStore } from './tokenStore';

// Renovación de sesión (M1: POST /v1/accounts/session/refresh/mobile/).
// El refresh ROTA: el backend devuelve uno nuevo y el anterior queda inválido
// (verificado: reusarlo da 401). Por eso nunca puede haber dos renovaciones
// a la vez — la segunda quemaría la sesión — y el nuevo se persiste antes de
// devolver el control.

export const REFRESH_TOKEN_KEY = 'heykids_refresh_token';
// El refresh no trae el usuario y el access no incluye el alias, así que se
// guarda aparte (no es un secreto) para poder restaurar la sesión al abrir.
export const SESSION_USER_KEY = 'heykids_session_user';

export type RefreshOutcome = 'refreshed' | 'invalid' | 'unavailable';

type SessionExpiredListener = () => void;
const expiredListeners = new Set<SessionExpiredListener>();

export function onSessionExpired(listener: SessionExpiredListener): () => void {
  expiredListeners.add(listener);
  return () => {
    expiredListeners.delete(listener);
  };
}

export async function clearStoredSession(): Promise<void> {
  tokenStore.set(null);
  await Promise.all([secureStorage.deleteItem(REFRESH_TOKEN_KEY), secureStorage.deleteItem(SESSION_USER_KEY)]);
}

async function performRefresh(): Promise<RefreshOutcome> {
  const refresh = await secureStorage.getItem(REFRESH_TOKEN_KEY);
  if (!refresh) return 'invalid';

  let response: Response;
  try {
    response = await fetchWithTimeout(`${API_BASE_URL}/v1/accounts/session/refresh/mobile/`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh }),
    });
  } catch {
    // Sin red: no sabemos si el refresh sigue vigente, así que no se descarta.
    return 'unavailable';
  }

  if (response.status === 400 || response.status === 401 || response.status === 403) {
    await clearStoredSession();
    expiredListeners.forEach((listener) => listener());
    return 'invalid';
  }

  if (!response.ok) return 'unavailable';

  const data = (await response.json()) as { access?: string; refresh?: string };
  if (!data.access || !data.refresh) return 'unavailable';

  tokenStore.set(data.access);
  await secureStorage.setItem(REFRESH_TOKEN_KEY, data.refresh);
  return 'refreshed';
}

let inFlight: Promise<RefreshOutcome> | null = null;

export function refreshSession(): Promise<RefreshOutcome> {
  if (!inFlight) {
    inFlight = performRefresh().finally(() => {
      inFlight = null;
    });
  }
  return inFlight;
}
