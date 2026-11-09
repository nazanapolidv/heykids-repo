import { API_BASE_URL } from './config';
import { tokenStore } from './tokenStore';

// Renovación de la sesión Web (M1): POST /v1/accounts/session/refresh/web/ con
// el refresh en una cookie HttpOnly (JS no la ve) y un token CSRF. El access
// dura 15 minutos y el refresh 7 días.
//
// El refresh ROTA y el anterior queda invalidado (ROTATE_REFRESH_TOKENS +
// BLACKLIST_AFTER_ROTATION): reusarlo da 401. Por eso nunca puede haber dos
// renovaciones a la vez — la segunda quemaría la sesión —, y todo el que pida
// una mientras hay otra en curso comparte esa misma promesa.
//
// La respuesta trae solo `access`: la identidad se reconstruye aparte con
// GET /v1/accounts/me/ (ver AuthContext).

// - refreshed: hay un access nuevo en memoria.
// - invalid: el servidor rechazó la sesión (vencida, revocada o ya rotada); se
//   descarta el access y se avisa a los suscriptores.
// - unavailable: no se pudo saber (sin red, 5xx, 429, falla de CSRF). La sesión
//   NO se descarta: puede seguir siendo válida.
export type RefreshOutcome = 'refreshed' | 'invalid' | 'unavailable';

type SessionExpiredListener = () => void;
const expiredListeners = new Set<SessionExpiredListener>();

export function onSessionExpired(listener: SessionExpiredListener): () => void {
  expiredListeners.add(listener);
  return () => {
    expiredListeners.delete(listener);
  };
}

async function performRefresh(): Promise<RefreshOutcome> {
  let response: Response;
  try {
    const csrfResponse = await fetch(`${API_BASE_URL}/v1/accounts/session/csrf/`, { credentials: 'include' });
    if (!csrfResponse.ok) return 'unavailable';
    const { csrf_token: csrfToken } = (await csrfResponse.json()) as { csrf_token?: string };
    if (!csrfToken) return 'unavailable';

    response = await fetch(`${API_BASE_URL}/v1/accounts/session/refresh/web/`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
    });
  } catch {
    // Sin red: no sabemos si la sesión sigue vigente, así que no se descarta.
    return 'unavailable';
  }

  // 403 es un rechazo de CSRF, no de la sesión: no se cierra por eso.
  if (response.status === 400 || response.status === 401) {
    tokenStore.set(null);
    expiredListeners.forEach((listener) => listener());
    return 'invalid';
  }

  if (!response.ok) return 'unavailable';

  let access: string | undefined;
  try {
    access = ((await response.json()) as { access?: string }).access;
  } catch {
    return 'unavailable';
  }
  if (!access) return 'unavailable';

  tokenStore.set(access);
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
