import { StrictMode, type ReactNode } from 'react';
import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { apiClient, setAccessToken } from '../../../shared/api/apiClient';
import { jsonResponse, mockFetch, type RecordedCall } from '../../../test/http';
import { AuthProvider, useAuth } from './AuthContext';

// Al recargar la página el access token (en memoria) se pierde, pero la cookie
// HttpOnly de refresh sigue ahí: se renueva y se pregunta quién es con
// GET /v1/accounts/me/ (el refresh web devuelve solo `access`).

const USER = { id: 'u1', alias: 'ana.123', user_type: 'ADULT' as const };

const REFRESH = 'POST /v1/accounts/session/refresh/web/';
const ME = 'GET /v1/accounts/me/';

function route(call: RecordedCall) {
  return `${call.method} ${new URL(call.url).pathname.replace(/^.*\/v1\//, '/v1/')}`;
}

function backend(handlers: Record<string, (call: RecordedCall) => Response>) {
  return mockFetch((call) => {
    const r = route(call);
    if (r === 'GET /v1/accounts/session/csrf/') return jsonResponse(200, { csrf_token: 'csrf' });
    const handler = handlers[r];
    if (!handler) throw new Error(`ruta no simulada: ${r}`);
    return handler(call);
  });
}

function wrapper({ children }: { children: ReactNode }) {
  return <AuthProvider>{children}</AuthProvider>;
}

async function mountAuth(wrap = wrapper) {
  const hook = renderHook(() => useAuth(), { wrapper: wrap });
  await waitFor(() => expect(hook.result.current.isRestoring).toBe(false));
  return hook;
}

const count = (calls: RecordedCall[], r: string) => calls.filter((c) => route(c) === r).length;

afterEach(() => {
  setAccessToken(null);
});

describe('AuthProvider — restaurar la sesión al abrir o recargar la página', () => {
  it('mientras intenta restaurar, isRestoring es true (las rutas protegidas esperan en vez de mandar al login)', async () => {
    backend({ [REFRESH]: () => jsonResponse(401, {}) });

    const { result } = renderHook(() => useAuth(), { wrapper });

    expect(result.current.isRestoring).toBe(true);
    expect(result.current.session).toBeNull();
    await waitFor(() => expect(result.current.isRestoring).toBe(false));
  });

  it('con la cookie vigente renueva, pregunta quién es y deja la sesión armada', async () => {
    const calls = backend({
      [REFRESH]: () => jsonResponse(200, { access: 'access-restaurado' }),
      [ME]: () => jsonResponse(200, USER),
      'GET /v1/algo/': () => jsonResponse(200, {}),
    });

    const { result } = await mountAuth();
    await apiClient.get('/v1/algo/');

    expect(result.current.session).toEqual(USER);
    expect(result.current.isRestoring).toBe(false);
    expect(calls.find((c) => route(c) === ME)!.headers.Authorization).toBe('Bearer access-restaurado');
    expect(calls[calls.length - 1].headers.Authorization).toBe('Bearer access-restaurado');
  });

  it('sin cookie o con la sesión vencida (401) queda sin sesión y no pregunta quién es', async () => {
    const calls = backend({ [REFRESH]: () => jsonResponse(401, { detail: 'Sesión inválida.' }) });

    const { result } = await mountAuth();

    expect(result.current.session).toBeNull();
    expect(count(calls, ME)).toBe(0);
  });

  it('si el servidor no responde (500) queda sin sesión, sin romper', async () => {
    backend({ [REFRESH]: () => jsonResponse(500, {}) });

    const { result } = await mountAuth();

    expect(result.current.session).toBeNull();
    expect(result.current.isRestoring).toBe(false);
  });

  it('si falla preguntar quién es, no queda a medias: sin sesión y sin access en memoria', async () => {
    const calls = backend({
      [REFRESH]: () => jsonResponse(200, { access: 'access-restaurado' }),
      [ME]: () => jsonResponse(500, {}),
      'GET /v1/algo/': () => jsonResponse(200, {}),
    });

    const { result } = await mountAuth();
    await apiClient.get('/v1/algo/');

    expect(result.current.session).toBeNull();
    expect(calls[calls.length - 1].headers.Authorization).toBeUndefined();
  });

  it('una cuenta de hijo también recupera su sesión (los chicos chatean desde la Web)', async () => {
    const CHILD = { id: 'c1', alias: 'tomi82', user_type: 'CHILD' as const };
    const calls = backend({
      [REFRESH]: () => jsonResponse(200, { access: 'access-de-hijo' }),
      [ME]: () => jsonResponse(200, CHILD),
      'GET /v1/algo/': () => jsonResponse(200, {}),
    });

    const { result } = await mountAuth();
    await apiClient.get('/v1/algo/');

    expect(result.current.session).toEqual(CHILD);
    expect(calls[calls.length - 1].headers.Authorization).toBe('Bearer access-de-hijo');
  });

  it('un tipo de cuenta desconocido no tiene sesión en la Web: se descarta y se limpia el access', async () => {
    const calls = backend({
      [REFRESH]: () => jsonResponse(200, { access: 'access-raro' }),
      [ME]: () => jsonResponse(200, { id: 'x1', alias: 'raro', user_type: 'SERVICE' }),
      'GET /v1/algo/': () => jsonResponse(200, {}),
    });

    const { result } = await mountAuth();
    await apiClient.get('/v1/algo/');

    expect(result.current.session).toBeNull();
    expect(calls[calls.length - 1].headers.Authorization).toBeUndefined();
  });

  it('en desarrollo (StrictMode monta dos veces) renueva UNA sola vez: el refresh rota y el segundo uso quemaría la sesión', async () => {
    const calls = backend({
      [REFRESH]: () => jsonResponse(200, { access: 'access-restaurado' }),
      [ME]: () => jsonResponse(200, USER),
    });

    const { result } = await mountAuth(({ children }) => (
      <StrictMode>
        <AuthProvider>{children}</AuthProvider>
      </StrictMode>
    ));

    expect(result.current.session).toEqual(USER);
    expect(count(calls, REFRESH)).toBe(1);
  });
});

describe('AuthProvider — sesión que se vence mientras se usa', () => {
  async function loggedIn(extra: Record<string, (call: RecordedCall) => Response>) {
    const calls = backend({
      [REFRESH]: () => jsonResponse(200, { access: 'access-1' }),
      [ME]: () => jsonResponse(200, USER),
      ...extra,
    });
    const hook = await mountAuth();
    expect(hook.result.current.session).toEqual(USER);
    return { ...hook, calls };
  }

  it('si el servidor rechaza la renovación, la sesión se cierra y se descarta el access', async () => {
    let refreshes = 0;
    const calls = backend({
      // La primera renovación (al montar) funciona; la segunda, ya con la sesión
      // vencida, es rechazada.
      [REFRESH]: () => (++refreshes === 1 ? jsonResponse(200, { access: 'access-1' }) : jsonResponse(401, {})),
      [ME]: () => jsonResponse(200, USER),
      'GET /v1/algo/': () => jsonResponse(401, { detail: 'Token vencido.' }),
    });
    const { result } = await mountAuth();
    expect(result.current.session).toEqual(USER);

    await act(async () => {
      await expect(apiClient.get('/v1/algo/')).rejects.toMatchObject({ status: 401 });
    });

    expect(result.current.session).toBeNull();
    expect(count(calls, REFRESH)).toBe(2);
  });

  it('si la renovación solo no pudo hacerse (sin red), la sesión se mantiene', async () => {
    let refreshes = 0;
    backend({
      [REFRESH]: () => (++refreshes === 1 ? jsonResponse(200, { access: 'access-1' }) : jsonResponse(503, {})),
      [ME]: () => jsonResponse(200, USER),
      'GET /v1/algo/': () => jsonResponse(401, {}),
    });
    const { result } = await mountAuth();

    await act(async () => {
      await expect(apiClient.get('/v1/algo/')).rejects.toMatchObject({ status: 401 });
    });

    expect(result.current.session).toEqual(USER);
  });

  it('una renovación exitosa en medio del uso no cierra ni cambia la sesión', async () => {
    let refreshes = 0;
    const { result } = await loggedIn({
      [REFRESH]: () => jsonResponse(200, { access: `access-${++refreshes}` }),
      'GET /v1/algo/': (call) =>
        call.headers.Authorization === 'Bearer access-1' ? jsonResponse(401, {}) : jsonResponse(200, { ok: true }),
    });

    await act(async () => {
      await expect(apiClient.get('/v1/algo/')).resolves.toEqual({ ok: true });
    });

    // La del montaje + la del 401 de /algo/.
    expect(refreshes).toBe(2);
    expect(result.current.session).toEqual(USER);
  });
});
