import { secureStorage } from '@/shared/storage/secureStorage';
import { bodyOf, callsTo, fakeResponse, headerOf, installFetch } from '@/shared/testing/http';

import {
  REFRESH_TOKEN_KEY,
  SESSION_USER_KEY,
  clearStoredSession,
  onSessionExpired,
  refreshSession,
} from '../sessionRefresh';
import { tokenStore } from '../tokenStore';

const REFRESH_PATH = '/v1/accounts/session/refresh/mobile/';

beforeEach(() => {
  tokenStore.set(null);
});

describe('refreshSession', () => {
  it('sin refresh guardado no llama a la red y devuelve invalid', async () => {
    const fetchMock = installFetch(() => fakeResponse(200, {}));

    await expect(refreshSession()).resolves.toBe('invalid');
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('envía el refresh guardado por POST al endpoint de mobile', async () => {
    await secureStorage.setItem(REFRESH_TOKEN_KEY, 'refresh-viejo');
    const fetchMock = installFetch(() => fakeResponse(200, { access: 'access-nuevo', refresh: 'refresh-nuevo' }));

    await refreshSession();

    const [call] = callsTo(fetchMock, REFRESH_PATH);
    expect(call[1]?.method).toBe('POST');
    expect(bodyOf(call)).toEqual({ refresh: 'refresh-viejo' });
    expect(headerOf(call, 'Content-Type')).toBe('application/json');
  });

  it('ROTA: guarda el refresh nuevo y deja el access en memoria', async () => {
    await secureStorage.setItem(REFRESH_TOKEN_KEY, 'refresh-viejo');
    installFetch(() => fakeResponse(200, { access: 'access-nuevo', refresh: 'refresh-nuevo' }));

    await expect(refreshSession()).resolves.toBe('refreshed');

    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBe('refresh-nuevo');
    expect(tokenStore.get()).toBe('access-nuevo');
  });

  it('single-flight: pedidos simultáneos comparten UNA renovación', async () => {
    await secureStorage.setItem(REFRESH_TOKEN_KEY, 'refresh-viejo');
    const fetchMock = installFetch(() => fakeResponse(200, { access: 'a', refresh: 'r' }));

    const outcomes = await Promise.all([refreshSession(), refreshSession(), refreshSession()]);

    expect(outcomes).toEqual(['refreshed', 'refreshed', 'refreshed']);
    expect(callsTo(fetchMock, REFRESH_PATH)).toHaveLength(1);
  });

  it('terminada una renovación, la siguiente usa el refresh que dejó la anterior', async () => {
    await secureStorage.setItem(REFRESH_TOKEN_KEY, 'r0');
    let n = 0;
    const fetchMock = installFetch(() => {
      n += 1;
      return fakeResponse(200, { access: `a${n}`, refresh: `r${n}` });
    });

    await refreshSession();
    await refreshSession();

    const calls = callsTo(fetchMock, REFRESH_PATH);
    expect(calls).toHaveLength(2);
    expect(bodyOf(calls[0])).toEqual({ refresh: 'r0' });
    expect(bodyOf(calls[1])).toEqual({ refresh: 'r1' });
  });

  it.each([400, 401, 403])('un %i del servidor invalida la sesión: limpia todo y avisa', async (status) => {
    await secureStorage.setItem(REFRESH_TOKEN_KEY, 'refresh-viejo');
    await secureStorage.setItem(SESSION_USER_KEY, '{"id":"1"}');
    tokenStore.set('access-viejo');
    installFetch(() => fakeResponse(status, { detail: 'Sesión inválida o expirada.' }));
    const listener = jest.fn();
    const off = onSessionExpired(listener);

    await expect(refreshSession()).resolves.toBe('invalid');

    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull();
    expect(await secureStorage.getItem(SESSION_USER_KEY)).toBeNull();
    expect(tokenStore.get()).toBeNull();
    expect(listener).toHaveBeenCalledTimes(1);
    off();
  });

  it('sin red NO descarta el refresh (no sabemos si sigue vigente)', async () => {
    await secureStorage.setItem(REFRESH_TOKEN_KEY, 'refresh-viejo');
    tokenStore.set('access-viejo');
    installFetch(() => {
      throw new TypeError('Network request failed');
    });
    const listener = jest.fn();
    const off = onSessionExpired(listener);

    await expect(refreshSession()).resolves.toBe('unavailable');

    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBe('refresh-viejo');
    expect(tokenStore.get()).toBe('access-viejo');
    expect(listener).not.toHaveBeenCalled();
    off();
  });

  it('un 5xx tampoco descarta el refresh', async () => {
    await secureStorage.setItem(REFRESH_TOKEN_KEY, 'refresh-viejo');
    installFetch(() => fakeResponse(503, { detail: 'caído' }));

    await expect(refreshSession()).resolves.toBe('unavailable');
    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBe('refresh-viejo');
  });

  it('una respuesta 200 incompleta no pisa el refresh guardado', async () => {
    await secureStorage.setItem(REFRESH_TOKEN_KEY, 'refresh-viejo');
    installFetch(() => fakeResponse(200, { access: 'solo-access' }));

    await expect(refreshSession()).resolves.toBe('unavailable');
    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBe('refresh-viejo');
    expect(tokenStore.get()).toBeNull();
  });

  it('un listener dado de baja ya no es avisado', async () => {
    await secureStorage.setItem(REFRESH_TOKEN_KEY, 'refresh-viejo');
    installFetch(() => fakeResponse(401, {}));
    const listener = jest.fn();
    onSessionExpired(listener)();

    await refreshSession();

    expect(listener).not.toHaveBeenCalled();
  });
});

describe('clearStoredSession', () => {
  it('borra refresh, usuario y access en memoria', async () => {
    await secureStorage.setItem(REFRESH_TOKEN_KEY, 'r');
    await secureStorage.setItem(SESSION_USER_KEY, 'u');
    tokenStore.set('a');

    await clearStoredSession();

    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull();
    expect(await secureStorage.getItem(SESSION_USER_KEY)).toBeNull();
    expect(tokenStore.get()).toBeNull();
  });
});
