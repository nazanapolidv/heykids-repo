import { secureStorage } from '@/shared/storage/secureStorage';
import { bodyOf, callsTo, fakeResponse, headerOf, installFetch } from '@/shared/testing/http';

import { ApiError, apiClient } from '../apiClient';
import { REFRESH_TOKEN_KEY } from '../sessionRefresh';
import { tokenStore } from '../tokenStore';

const REFRESH_PATH = '/v1/accounts/session/refresh/mobile/';

beforeEach(() => {
  tokenStore.set(null);
});

// Espera que la promesa falle (si no, el test falla) y devuelve el ApiError.
async function failure(promise: Promise<unknown>): Promise<ApiError> {
  try {
    await promise;
  } catch (error) {
    return error as ApiError;
  }
  throw new Error('Se esperaba que el request fallara y resolvió');
}

describe('apiClient — request básico', () => {
  it('adjunta el access como Bearer y manda el body como JSON', async () => {
    tokenStore.set('mi-access');
    const fetchMock = installFetch(() => fakeResponse(200, { ok: true }));

    await apiClient.post('/v1/algo/', { a: 1 });

    const [call] = callsTo(fetchMock, '/v1/algo/');
    expect(call[1]?.method).toBe('POST');
    expect(headerOf(call, 'Authorization')).toBe('Bearer mi-access');
    expect(headerOf(call, 'Content-Type')).toBe('application/json');
    expect(bodyOf(call)).toEqual({ a: 1 });
  });

  it('sin sesión no manda Authorization', async () => {
    const fetchMock = installFetch(() => fakeResponse(200, {}));

    await apiClient.get('/v1/publico/');

    expect(headerOf(callsTo(fetchMock, '/v1/publico/')[0], 'Authorization')).toBeUndefined();
  });

  it('devuelve el JSON parseado', async () => {
    installFetch(() => fakeResponse(200, { id: 7 }));
    await expect(apiClient.get<{ id: number }>('/v1/x/')).resolves.toEqual({ id: 7 });
  });

  it('un 204 sin body devuelve undefined', async () => {
    installFetch(() => fakeResponse(204));
    await expect(apiClient.post('/v1/accounts/session/logout/mobile/', {})).resolves.toBeUndefined();
  });
});

describe('apiClient — mensaje de error según el shape del backend', () => {
  const cases: [string, number, unknown, string][] = [
    ['Messaging: error.detail', 422, { error: { code: 'message_blocked', detail: 'No se envió.' } }, 'No se envió.'],
    ['detail como string', 404, { detail: 'Recurso no encontrado.' }, 'Recurso no encontrado.'],
    ['detail como array (Contacts)', 400, { detail: ['Primero', 'Segundo'] }, 'Primero'],
    ['non_field_errors (login infantil)', 400, { non_field_errors: ['Credenciales inválidas.'] }, 'Credenciales inválidas.'],
    ['error.detail gana sobre detail', 400, { error: { detail: 'A' }, detail: 'B' }, 'A'],
  ];

  it.each(cases)('%s', async (_name, status, body, expected) => {
    installFetch(() => fakeResponse(status, body));

    const error = await failure(apiClient.post('/v1/x/', {}, { skipAuthRefresh: true }));

    expect(error).toBeInstanceOf(ApiError);
    expect(error.message).toBe(expected);
    expect(error.status).toBe(status);
    expect(error.body).toEqual(body);
  });

  it('sin body JSON (502 de nginx) usa un mensaje en castellano, no el statusText', async () => {
    installFetch(() => fakeResponse(502, undefined, 'Bad Gateway'));

    const error = await failure(apiClient.get('/v1/x/'));

    expect(error).toBeInstanceOf(ApiError);
    expect(error.message).toBe('El servidor no está respondiendo. Probá de nuevo en un rato.');
  });

  it.each([
    [429, /muchos pedidos/],
    [503, /no está respondiendo/],
    [403, /No tenés permiso/],
    [404, /No encontramos/],
    [418, /Algo salió mal/],
  ])('sin mensaje del backend y statusText vacío (Android), un %i igual tiene texto', async (status, expected) => {
    installFetch(() => fakeResponse(status, undefined, ''));

    const error = await failure(apiClient.get('/v1/x/'));

    expect(error.message).toMatch(expected);
  });
});

describe('apiClient — renovación de sesión ante un 401', () => {
  async function loggedIn(refresh = 'refresh-0', access = 'access-viejo') {
    tokenStore.set(access);
    await secureStorage.setItem(REFRESH_TOKEN_KEY, refresh);
  }

  it('renueva una vez y reintenta con el access nuevo', async () => {
    await loggedIn();
    const fetchMock = installFetch((url, init) => {
      if (url.includes(REFRESH_PATH)) return fakeResponse(200, { access: 'access-nuevo', refresh: 'refresh-1' });
      const auth = (init.headers as Record<string, string>).Authorization;
      return auth === 'Bearer access-nuevo' ? fakeResponse(200, { datos: 1 }) : fakeResponse(401, { detail: 'vencido' });
    });

    await expect(apiClient.get('/v1/contacts/')).resolves.toEqual({ datos: 1 });

    expect(callsTo(fetchMock, '/v1/contacts/')).toHaveLength(2);
    expect(callsTo(fetchMock, REFRESH_PATH)).toHaveLength(1);
    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBe('refresh-1');
  });

  it('si la renovación es rechazada, falla con el 401 original y NO reintenta', async () => {
    await loggedIn();
    const fetchMock = installFetch((url) =>
      url.includes(REFRESH_PATH) ? fakeResponse(401, { detail: 'Sesión inválida o expirada.' }) : fakeResponse(401, { detail: 'vencido' })
    );

    const error = await failure(apiClient.get('/v1/contacts/'));

    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(401);
    expect(callsTo(fetchMock, '/v1/contacts/')).toHaveLength(1);
  });

  it('si el reintento vuelve a dar 401, no renueva una segunda vez', async () => {
    await loggedIn();
    const fetchMock = installFetch((url) =>
      url.includes(REFRESH_PATH) ? fakeResponse(200, { access: 'access-nuevo', refresh: 'refresh-1' }) : fakeResponse(401, { detail: 'no' })
    );

    const error = await failure(apiClient.get('/v1/contacts/'));

    expect(error.status).toBe(401);
    expect(callsTo(fetchMock, REFRESH_PATH)).toHaveLength(1);
    expect(callsTo(fetchMock, '/v1/contacts/')).toHaveLength(2);
  });

  it('skipAuthRefresh (login/logout): un 401 no dispara renovación', async () => {
    await loggedIn();
    const fetchMock = installFetch(() => fakeResponse(401, { non_field_errors: ['Credenciales inválidas.'] }));

    const error = await failure(apiClient.post('/v1/accounts/children/login/mobile/', {}, { skipAuthRefresh: true }));

    expect(error.message).toBe('Credenciales inválidas.');
    expect(callsTo(fetchMock, REFRESH_PATH)).toHaveLength(0);
  });

  it('un 401 sin sesión previa no intenta renovar', async () => {
    const fetchMock = installFetch(() => fakeResponse(401, { detail: 'no autenticado' }));

    await failure(apiClient.get('/v1/contacts/'));

    expect(callsTo(fetchMock, REFRESH_PATH)).toHaveLength(0);
  });

  it('tres pedidos simultáneos con 401 comparten UNA renovación y cada uno se reintenta', async () => {
    await loggedIn();
    const fetchMock = installFetch((url, init) => {
      if (url.includes(REFRESH_PATH)) return fakeResponse(200, { access: 'access-nuevo', refresh: 'refresh-1' });
      const auth = (init.headers as Record<string, string>).Authorization;
      return auth === 'Bearer access-nuevo' ? fakeResponse(200, { ok: url }) : fakeResponse(401, { detail: 'vencido' });
    });

    const results = await Promise.all([
      apiClient.get('/v1/contacts/'),
      apiClient.get('/v1/contacts/requests/sent/'),
      apiClient.get('/v1/contacts/requests/received/'),
    ]);

    expect(results).toHaveLength(3);
    expect(callsTo(fetchMock, REFRESH_PATH)).toHaveLength(1);
    // 3 pedidos originales + 1 renovación + 3 reintentos.
    expect(fetchMock).toHaveBeenCalledTimes(7);
  });

  it('si otro pedido ya renovó mientras éste volaba, reintenta sin pedir otra renovación', async () => {
    await loggedIn();
    let first = true;
    const fetchMock = installFetch((url, init) => {
      if (url.includes(REFRESH_PATH)) return fakeResponse(200, { access: 'x', refresh: 'y' });
      if (first) {
        first = false;
        // Mientras este pedido vuela, otra parte de la app deja un access nuevo.
        tokenStore.set('access-de-otro');
        return fakeResponse(401, { detail: 'vencido' });
      }
      const auth = (init.headers as Record<string, string>).Authorization;
      return auth === 'Bearer access-de-otro' ? fakeResponse(200, { ok: true }) : fakeResponse(401, {});
    });

    await expect(apiClient.get('/v1/contacts/')).resolves.toEqual({ ok: true });
    expect(callsTo(fetchMock, REFRESH_PATH)).toHaveLength(0);
  });
});
