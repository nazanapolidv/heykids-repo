import { afterEach, describe, expect, it } from 'vitest';
import { jsonResponse, mockFetch, type RecordedCall } from '../../test/http';
import { apiClient, setAccessToken } from './apiClient';
import { tokenStore } from './tokenStore';

// El access dura 15 minutos: cuando vence, el backend responde 401 y el cliente
// tiene que renovar la sesión y repetir el pedido sin que el tutor lo note.

function route(call: RecordedCall) {
  return `${call.method} ${new URL(call.url).pathname.replace(/^.*\/v1\//, '/v1/')}`;
}

interface Behavior {
  // Qué responde /algo/ según el access con el que se lo llama.
  data: (authorization: string | undefined) => Response;
  refresh?: () => Response;
}

function server(behavior: Behavior) {
  return mockFetch((call) => {
    const r = route(call);
    if (r === 'GET /v1/accounts/session/csrf/') return jsonResponse(200, { csrf_token: 'csrf' });
    if (r === 'POST /v1/accounts/session/refresh/web/') {
      return behavior.refresh?.() ?? jsonResponse(200, { access: 'access-2' });
    }
    return behavior.data(call.headers.Authorization);
  });
}

const refreshCalls = (calls: RecordedCall[]) =>
  calls.filter((c) => route(c) === 'POST /v1/accounts/session/refresh/web/');

afterEach(() => {
  setAccessToken(null);
});

describe('apiClient — renovación ante un 401', () => {
  it('renueva la sesión y repite el pedido con el access nuevo', async () => {
    const calls = server({
      data: (auth) => (auth === 'Bearer access-2' ? jsonResponse(200, { ok: true }) : jsonResponse(401, {})),
    });
    setAccessToken('access-1');

    await expect(apiClient.get('/v1/algo/')).resolves.toEqual({ ok: true });

    const algo = calls.filter((c) => route(c) === 'GET /v1/algo/');
    expect(algo.map((c) => c.headers.Authorization)).toEqual(['Bearer access-1', 'Bearer access-2']);
    expect(refreshCalls(calls)).toHaveLength(1);
    expect(tokenStore.get()).toBe('access-2');
  });

  it('con varios pedidos vencidos a la vez, renueva UNA sola vez y todos se repiten', async () => {
    const calls = server({
      data: (auth) => (auth === 'Bearer access-2' ? jsonResponse(200, { ok: true }) : jsonResponse(401, {})),
    });
    setAccessToken('access-1');

    const results = await Promise.all([apiClient.get('/v1/a/'), apiClient.get('/v1/b/'), apiClient.get('/v1/c/')]);

    expect(results).toEqual([{ ok: true }, { ok: true }, { ok: true }]);
    expect(refreshCalls(calls)).toHaveLength(1);
  });

  it('si otro pedido ya renovó mientras éste volaba, reintenta con el access nuevo sin renovar de nuevo', async () => {
    let release!: () => void;
    const gate = new Promise<void>((resolve) => (release = resolve));
    const calls = mockFetch(async (call) => {
      const r = route(call);
      if (r === 'GET /v1/accounts/session/csrf/') return jsonResponse(200, { csrf_token: 'csrf' });
      if (r === 'POST /v1/accounts/session/refresh/web/') return jsonResponse(200, { access: 'access-2' });
      // El primer pedido sale con el access viejo y recién vuelve (401) cuando
      // el otro ya cambió el token.
      if (call.headers.Authorization === 'Bearer access-1') {
        await gate;
        return jsonResponse(401, {});
      }
      return jsonResponse(200, { ok: true });
    });
    setAccessToken('access-1');

    const slow = apiClient.get('/v1/lento/');
    tokenStore.set('access-2'); // otro pedido renovó mientras tanto
    release();

    await expect(slow).resolves.toEqual({ ok: true });
    expect(refreshCalls(calls)).toHaveLength(0);
  });

  it('si la renovación es rechazada, falla con el 401 original', async () => {
    server({ data: () => jsonResponse(401, { detail: 'Token vencido.' }), refresh: () => jsonResponse(401, {}) });
    setAccessToken('access-1');

    await expect(apiClient.get('/v1/algo/')).rejects.toMatchObject({ status: 401, message: 'Token vencido.' });
    expect(tokenStore.get()).toBeNull();
  });

  it('si no se pudo renovar (sin red / 500), falla con el 401 y NO descarta el access', async () => {
    server({ data: () => jsonResponse(401, {}), refresh: () => jsonResponse(500, {}) });
    setAccessToken('access-1');

    await expect(apiClient.get('/v1/algo/')).rejects.toMatchObject({ status: 401 });
    expect(tokenStore.get()).toBe('access-1');
  });

  it('reintenta una sola vez: si tras renovar sigue dando 401, falla (no hay bucle)', async () => {
    let attempts = 0;
    const calls = server({
      data: () => {
        // Si hubiera bucle, que falle acá con un mensaje claro y no por memoria.
        if (++attempts > 10) throw new Error('bucle de reintentos');
        return jsonResponse(401, {});
      },
    });
    setAccessToken('access-1');

    await expect(apiClient.get('/v1/algo/')).rejects.toMatchObject({ status: 401 });

    expect(calls.filter((c) => route(c) === 'GET /v1/algo/')).toHaveLength(2);
    expect(refreshCalls(calls)).toHaveLength(1);
  });

  it('sin sesión (sin access) un 401 no intenta renovar', async () => {
    const calls = server({ data: () => jsonResponse(401, { detail: 'Credenciales inválidas.' }) });

    await expect(apiClient.get('/v1/algo/')).rejects.toMatchObject({ status: 401 });

    expect(calls).toHaveLength(1);
  });

  it('con skipAuthRefresh (login, logout…) un 401 no intenta renovar', async () => {
    const calls = server({ data: () => jsonResponse(401, {}) });
    setAccessToken('access-1');

    await expect(apiClient.post('/v1/login/', {}, { skipAuthRefresh: true })).rejects.toMatchObject({ status: 401 });

    expect(calls).toHaveLength(1);
  });

  it('otros errores (403, 404, 500) no disparan una renovación', async () => {
    for (const status of [403, 404, 500]) {
      const calls = server({ data: () => jsonResponse(status, {}) });
      setAccessToken('access-1');

      await expect(apiClient.get('/v1/algo/')).rejects.toMatchObject({ status });

      expect(calls).toHaveLength(1);
    }
  });

  it('un POST se repite con el mismo cuerpo tras renovar', async () => {
    const calls = server({
      data: (auth) => (auth === 'Bearer access-2' ? jsonResponse(200, { ok: true }) : jsonResponse(401, {})),
    });
    setAccessToken('access-1');

    await apiClient.post('/v1/algo/', { texto: 'hola' });

    const posts = calls.filter((c) => route(c) === 'POST /v1/algo/');
    expect(posts).toHaveLength(2);
    expect(posts.map((c) => c.body)).toEqual(['{"texto":"hola"}', '{"texto":"hola"}']);
  });
});
