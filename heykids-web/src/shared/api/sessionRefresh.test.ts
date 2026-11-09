import { afterEach, describe, expect, it, vi } from 'vitest';
import { jsonResponse, mockFetch, type RecordedCall } from '../../test/http';
import { onSessionExpired, refreshSession } from './sessionRefresh';
import { tokenStore } from './tokenStore';

function route(call: RecordedCall) {
  return `${call.method} ${new URL(call.url).pathname.replace(/^.*\/v1\//, '/v1/')}`;
}

// Servidor simulado: CSRF siempre responde; el refresh lo decide cada test.
function server(refresh: (call: RecordedCall) => Response | Promise<Response>) {
  return mockFetch((call) => {
    const r = route(call);
    if (r === 'GET /v1/accounts/session/csrf/') return jsonResponse(200, { csrf_token: 'csrf-1' });
    if (r === 'POST /v1/accounts/session/refresh/web/') return refresh(call);
    throw new Error(`ruta no simulada: ${r}`);
  });
}

afterEach(() => {
  tokenStore.set(null);
});

describe('refreshSession', () => {
  it('pide el CSRF y renueva con la cookie y el token CSRF, y deja el access nuevo en memoria', async () => {
    const calls = server(() => jsonResponse(200, { access: 'access-nuevo' }));

    await expect(refreshSession()).resolves.toBe('refreshed');

    expect(calls).toHaveLength(2);
    expect(route(calls[0])).toBe('GET /v1/accounts/session/csrf/');
    expect(route(calls[1])).toBe('POST /v1/accounts/session/refresh/web/');
    expect(calls[1].headers['X-CSRFToken']).toBe('csrf-1');
    expect(calls[1].credentials).toBe('include');
    expect(tokenStore.get()).toBe('access-nuevo');
  });

  it('el refresh rota: dos pedidos a la vez comparten UNA sola renovación (la segunda quemaría la sesión)', async () => {
    const calls = server(() => jsonResponse(200, { access: 'a' }));

    const [first, second] = await Promise.all([refreshSession(), refreshSession()]);

    expect(first).toBe('refreshed');
    expect(second).toBe('refreshed');
    expect(calls.filter((c) => route(c) === 'POST /v1/accounts/session/refresh/web/')).toHaveLength(1);
  });

  it('terminada una renovación, un pedido posterior hace otra', async () => {
    const calls = server(() => jsonResponse(200, { access: 'a' }));

    await refreshSession();
    await refreshSession();

    expect(calls.filter((c) => route(c) === 'POST /v1/accounts/session/refresh/web/')).toHaveLength(2);
  });

  describe('cuando el servidor rechaza la sesión (401)', () => {
    it('descarta el access, avisa a los suscriptores y devuelve invalid', async () => {
      server(() => jsonResponse(401, { detail: 'Sesión inválida.' }));
      tokenStore.set('access-viejo');
      const listener = vi.fn();
      const unsubscribe = onSessionExpired(listener);

      await expect(refreshSession()).resolves.toBe('invalid');

      expect(tokenStore.get()).toBeNull();
      expect(listener).toHaveBeenCalledTimes(1);
      unsubscribe();
    });

    it('un 400 también es una sesión inválida', async () => {
      server(() => jsonResponse(400, { detail: 'x' }));

      await expect(refreshSession()).resolves.toBe('invalid');
    });

    it('dejar de estar suscripto corta los avisos', async () => {
      server(() => jsonResponse(401, {}));
      const listener = vi.fn();
      onSessionExpired(listener)();

      await refreshSession();

      expect(listener).not.toHaveBeenCalled();
    });
  });

  describe('cuando no se puede saber si la sesión sigue vigente, NO se la descarta', () => {
    it.each([
      ['un 500', () => jsonResponse(500, {})],
      ['un 503', () => jsonResponse(503, {})],
      ['un 429', () => jsonResponse(429, {})],
      ['un 403 (rechazo de CSRF, no de la sesión)', () => jsonResponse(403, {})],
    ])('%s → unavailable', async (_name, respond) => {
      server(respond);
      tokenStore.set('access-vigente');
      const listener = vi.fn();
      const unsubscribe = onSessionExpired(listener);

      await expect(refreshSession()).resolves.toBe('unavailable');

      expect(tokenStore.get()).toBe('access-vigente');
      expect(listener).not.toHaveBeenCalled();
      unsubscribe();
    });

    it('sin red → unavailable', async () => {
      mockFetch(() => {
        throw new TypeError('Failed to fetch');
      });
      tokenStore.set('access-vigente');

      await expect(refreshSession()).resolves.toBe('unavailable');

      expect(tokenStore.get()).toBe('access-vigente');
    });

    it('si falla el CSRF no intenta renovar', async () => {
      const calls = mockFetch(() => jsonResponse(500, {}));

      await expect(refreshSession()).resolves.toBe('unavailable');

      expect(calls).toHaveLength(1);
    });

    it('una respuesta 200 sin access no cuenta como renovada', async () => {
      server(() => jsonResponse(200, {}));
      tokenStore.set('access-vigente');

      await expect(refreshSession()).resolves.toBe('unavailable');

      expect(tokenStore.get()).toBe('access-vigente');
    });
  });
});
