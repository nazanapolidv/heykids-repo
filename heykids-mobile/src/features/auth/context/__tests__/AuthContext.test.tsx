import React from 'react';
import { act, create } from 'react-test-renderer';

import { REFRESH_TOKEN_KEY, SESSION_USER_KEY, refreshSession } from '@/shared/api/sessionRefresh';
import { tokenStore } from '@/shared/api/tokenStore';
import { secureStorage } from '@/shared/storage/secureStorage';
import { bodyOf, callsTo, fakeResponse, headerOf, installFetch } from '@/shared/testing/http';

import { AuthProvider, useAuth } from '../AuthContext';

type AuthValue = ReturnType<typeof useAuth>;

const REFRESH_PATH = '/v1/accounts/session/refresh/mobile/';
const LOGIN_PATH = '/v1/accounts/children/login/mobile/';
const LOGOUT_PATH = '/v1/accounts/session/logout/mobile/';
const ADULT_LOGIN_PATH = '/v1/accounts/adults/login/mobile/';
const STORED_USER = JSON.stringify({ id: 'u1', alias: 'mobkid1', userType: 'CHILD' });
const STORED_ADULT = JSON.stringify({ id: 'a1', alias: 'tutora1', userType: 'ADULT' });

let latest: AuthValue;
let renders: AuthValue[];

function Probe() {
  latest = useAuth();
  renders.push(latest);
  return null;
}

async function mount() {
  let renderer!: ReturnType<typeof create>;
  await act(async () => {
    renderer = create(
      <AuthProvider>
        <Probe />
      </AuthProvider>
    );
  });
  return renderer;
}

async function seedStoredSession(refresh = 'refresh-guardado', user = STORED_USER) {
  await secureStorage.setItem(REFRESH_TOKEN_KEY, refresh);
  await secureStorage.setItem(SESSION_USER_KEY, user);
}

beforeEach(() => {
  renders = [];
  tokenStore.set(null);
});

describe('AuthProvider — restaurar sesión al abrir la app', () => {
  it('arranca en isLoading=true: las pantallas no deciden login vs contenido todavía', async () => {
    installFetch(() => fakeResponse(200, {}));
    await mount();

    expect(renders[0].isLoading).toBe(true);
    expect(renders[0].session).toBeNull();
  });

  it('sin nada guardado: queda sin sesión y no toca la red', async () => {
    const fetchMock = installFetch(() => fakeResponse(200, {}));
    await mount();

    expect(latest.isLoading).toBe(false);
    expect(latest.session).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('con refresh vigente: restaura la sesión SIN pedir PIN', async () => {
    await seedStoredSession('refresh-guardado');
    const fetchMock = installFetch(() => fakeResponse(200, { access: 'access-nuevo', refresh: 'refresh-rotado' }));
    await mount();

    expect(latest.isLoading).toBe(false);
    expect(latest.session).toEqual({ user: { id: 'u1', alias: 'mobkid1', userType: 'CHILD' } });
    expect(tokenStore.get()).toBe('access-nuevo');

    const calls = callsTo(fetchMock, REFRESH_PATH);
    expect(calls).toHaveLength(1);
    expect(bodyOf(calls[0])).toEqual({ refresh: 'refresh-guardado' });
    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBe('refresh-rotado');
  });

  it('con refresh rechazado: sin sesión y limpia lo guardado', async () => {
    await seedStoredSession();
    installFetch(() => fakeResponse(401, { detail: 'Sesión inválida o expirada.' }));
    await mount();

    expect(latest.session).toBeNull();
    expect(latest.isLoading).toBe(false);
    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull();
    expect(await secureStorage.getItem(SESSION_USER_KEY)).toBeNull();
  });

  it('sin red al abrir: sin sesión pero CONSERVA el refresh para reintentar', async () => {
    await seedStoredSession('refresh-guardado');
    installFetch(() => {
      throw new TypeError('Network request failed');
    });
    await mount();

    expect(latest.session).toBeNull();
    expect(latest.isLoading).toBe(false);
    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBe('refresh-guardado');
  });

  it('usuario guardado corrupto: no intenta renovar y limpia', async () => {
    await seedStoredSession('refresh-guardado', 'esto-no-es-json');
    const fetchMock = installFetch(() => fakeResponse(200, {}));
    await mount();

    expect(latest.session).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull();
    expect(await secureStorage.getItem(SESSION_USER_KEY)).toBeNull();
  });

  it('usuario guardado con un tipo desconocido: se descarta sin tocar la red', async () => {
    await seedStoredSession('refresh-guardado', JSON.stringify({ id: 'u1', alias: 'x', userType: 'PARENT' }));
    const fetchMock = installFetch(() => fakeResponse(200, {}));
    await mount();

    expect(latest.session).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull();
  });

  it('sesión de tutor guardada: se restaura como ADULT sin pedir la contraseña', async () => {
    await seedStoredSession('refresh-guardado', STORED_ADULT);
    installFetch(() => fakeResponse(200, { access: 'access-nuevo', refresh: 'refresh-rotado' }));
    await mount();

    expect(latest.session).toEqual({ user: { id: 'a1', alias: 'tutora1', userType: 'ADULT' } });
    expect(tokenStore.get()).toBe('access-nuevo');
  });

  it('refresh sin usuario guardado (instalación vieja): no restaura y limpia', async () => {
    await secureStorage.setItem(REFRESH_TOKEN_KEY, 'refresh-guardado');
    const fetchMock = installFetch(() => fakeResponse(200, {}));
    await mount();

    expect(latest.session).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull();
  });
});

const ME_PATH = '/v1/accounts/me/';

// Backend simulado: la renovación siempre funciona; /me lo decide cada test.
function backendWithMe(me: () => Response | Promise<Response>) {
  return installFetch((url) =>
    url.includes(REFRESH_PATH) ? fakeResponse(200, { access: 'access-nuevo', refresh: 'refresh-rotado' }) : me()
  );
}

describe('AuthProvider — confirmar la identidad con GET /accounts/me/ al restaurar', () => {
  it('manda lo que dice el servidor, con el access recién renovado, y actualiza lo guardado', async () => {
    await seedStoredSession();
    const fetchMock = backendWithMe(() => fakeResponse(200, { id: 'u1', alias: 'mobkid1-nuevo', user_type: 'CHILD' }));
    await mount();

    expect(latest.session).toEqual({ user: { id: 'u1', alias: 'mobkid1-nuevo', userType: 'CHILD' } });
    const calls = callsTo(fetchMock, ME_PATH);
    expect(calls).toHaveLength(1);
    expect(calls[0][1]?.method).toBe('GET');
    expect(headerOf(calls[0], 'Authorization')).toBe('Bearer access-nuevo');
    expect(JSON.parse((await secureStorage.getItem(SESSION_USER_KEY)) as string)).toEqual({
      id: 'u1',
      alias: 'mobkid1-nuevo',
      userType: 'CHILD',
    });
  });

  it('si coincide con lo guardado, no reescribe el almacenamiento', async () => {
    await seedStoredSession();
    const setItem = jest.spyOn(secureStorage, 'setItem');
    backendWithMe(() => fakeResponse(200, { id: 'u1', alias: 'mobkid1', user_type: 'CHILD' }));
    await mount();

    expect(latest.session).toEqual({ user: { id: 'u1', alias: 'mobkid1', userType: 'CHILD' } });
    expect(setItem).not.toHaveBeenCalledWith(SESSION_USER_KEY, expect.anything());
    setItem.mockRestore();
  });

  it('401: la cuenta ya no es válida → sin sesión y limpia lo guardado, SIN pedir otra renovación', async () => {
    await seedStoredSession();
    const fetchMock = backendWithMe(() => fakeResponse(401, { detail: 'Authentication credentials were not provided.' }));
    await mount();

    expect(latest.session).toBeNull();
    expect(latest.isLoading).toBe(false);
    expect(callsTo(fetchMock, REFRESH_PATH)).toHaveLength(1);
    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull();
    expect(await secureStorage.getItem(SESSION_USER_KEY)).toBeNull();
  });

  it('guardada de chico pero el servidor dice tutor → sin sesión y limpia', async () => {
    await seedStoredSession();
    backendWithMe(() => fakeResponse(200, { id: 'a1', alias: 'tutor', user_type: 'ADULT' }));
    await mount();

    expect(latest.session).toBeNull();
    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull();
  });

  it('guardada de tutor pero el servidor dice chico → sin sesión y limpia', async () => {
    await seedStoredSession('refresh-guardado', STORED_ADULT);
    backendWithMe(() => fakeResponse(200, { id: 'a1', alias: 'tutora1', user_type: 'CHILD' }));
    await mount();

    expect(latest.session).toBeNull();
    expect(await secureStorage.getItem(SESSION_USER_KEY)).toBeNull();
  });

  it('tutor confirmado por el servidor: conserva el tipo ADULT y toma el alias del servidor', async () => {
    await seedStoredSession('refresh-guardado', STORED_ADULT);
    backendWithMe(() => fakeResponse(200, { id: 'a1', alias: 'tutora1-nueva', user_type: 'ADULT' }));
    await mount();

    expect(latest.session).toEqual({ user: { id: 'a1', alias: 'tutora1-nueva', userType: 'ADULT' } });
  });

  it.each([
    ['404 (todavía no está desplegado)', () => fakeResponse(404, { detail: 'Not found.' })],
    ['500', () => fakeResponse(500, {})],
    ['429', () => fakeResponse(429, {})],
    ['una respuesta sin forma de identidad', () => fakeResponse(200, { cualquier: 'cosa' })],
  ])('%s → usa el usuario guardado y conserva la sesión', async (_name, respond) => {
    await seedStoredSession();
    backendWithMe(respond);
    await mount();

    expect(latest.session).toEqual({ user: { id: 'u1', alias: 'mobkid1', userType: 'CHILD' } });
    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBe('refresh-rotado');
  });

  it('sin red al preguntar /me → usa el usuario guardado', async () => {
    await seedStoredSession();
    installFetch((url) => {
      if (url.includes(REFRESH_PATH)) return fakeResponse(200, { access: 'access-nuevo', refresh: 'refresh-rotado' });
      throw new TypeError('Network request failed');
    });
    await mount();

    expect(latest.session).toEqual({ user: { id: 'u1', alias: 'mobkid1', userType: 'CHILD' } });
  });

  it('si la renovación no se pudo hacer, ni siquiera pregunta /me', async () => {
    await seedStoredSession();
    const fetchMock = installFetch(() => {
      throw new TypeError('Network request failed');
    });
    await mount();

    expect(latest.session).toBeNull();
    expect(callsTo(fetchMock, ME_PATH)).toHaveLength(0);
  });
});

describe('AuthProvider — login y logout', () => {
  async function loginOk() {
    installFetch((url) => {
      if (url.includes(LOGIN_PATH)) {
        return fakeResponse(200, {
          access: 'access-login',
          refresh: 'refresh-login',
          user: { id: 'u1', alias: 'mobkid1', user_type: 'CHILD' },
        });
      }
      return fakeResponse(204);
    });
    await mount();
    await act(async () => {
      await latest.login({ alias: 'mobkid1', pin: '482913' });
    });
  }

  it('login: deja sesión, access en memoria y persiste refresh + usuario', async () => {
    await loginOk();

    expect(latest.session).toEqual({ user: { id: 'u1', alias: 'mobkid1', userType: 'CHILD' } });
    expect(tokenStore.get()).toBe('access-login');
    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBe('refresh-login');
    expect(JSON.parse((await secureStorage.getItem(SESSION_USER_KEY)) as string)).toEqual({
      id: 'u1',
      alias: 'mobkid1',
      userType: 'CHILD',
    });
  });

  it('login con credenciales inválidas: propaga el mensaje real y no deja nada guardado', async () => {
    installFetch(() => fakeResponse(400, { non_field_errors: ['Credenciales inválidas.'] }));
    await mount();

    let error: { message?: string; status?: number } = {};
    await act(async () => {
      try {
        await latest.login({ alias: 'mobkid1', pin: '000000' });
      } catch (e) {
        error = e as typeof error;
      }
    });

    expect(error.message).toBe('Credenciales inválidas.');
    expect(error.status).toBe(400);
    expect(latest.session).toBeNull();
    expect(tokenStore.get()).toBeNull();
    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull();
  });

  it('login de tutor: usa el endpoint de adultos con email y contraseña y deja sesión ADULT', async () => {
    const fetchMock = installFetch(() =>
      fakeResponse(200, {
        access: 'access-tutor',
        refresh: 'refresh-tutor',
        user: { id: 'a1', alias: 'tutora1', user_type: 'ADULT' },
      })
    );
    await mount();
    await act(async () => {
      await latest.loginAdult({ email: 'tutora@test.local', password: 'una clave' });
    });

    const calls = callsTo(fetchMock, ADULT_LOGIN_PATH);
    expect(calls).toHaveLength(1);
    expect(bodyOf(calls[0])).toEqual({ email: 'tutora@test.local', password: 'una clave' });
    expect(latest.session).toEqual({ user: { id: 'a1', alias: 'tutora1', userType: 'ADULT' } });
    expect(tokenStore.get()).toBe('access-tutor');
    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBe('refresh-tutor');
    expect(JSON.parse((await secureStorage.getItem(SESSION_USER_KEY)) as string)).toEqual({
      id: 'a1',
      alias: 'tutora1',
      userType: 'ADULT',
    });
  });

  it('login de tutor con credenciales inválidas: propaga el mensaje real y no deja nada guardado', async () => {
    installFetch(() => fakeResponse(400, { non_field_errors: ['Credenciales inválidas.'] }));
    await mount();

    let error: { message?: string } = {};
    await act(async () => {
      try {
        await latest.loginAdult({ email: 'tutora@test.local', password: 'mal' });
      } catch (e) {
        error = e as typeof error;
      }
    });

    expect(error.message).toBe('Credenciales inválidas.');
    expect(latest.session).toBeNull();
    expect(tokenStore.get()).toBeNull();
    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull();
  });

  it('si un login devuelve otro tipo de cuenta que el esperado, no entra ni guarda nada', async () => {
    installFetch(() =>
      fakeResponse(200, { access: 'a', refresh: 'r', user: { id: 'a1', alias: 'tutora1', user_type: 'ADULT' } })
    );
    await mount();

    await act(async () => {
      await expect(latest.login({ alias: 'mobkid1', pin: '482913' })).rejects.toThrow();
    });

    expect(latest.session).toBeNull();
    expect(tokenStore.get()).toBeNull();
    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull();
  });

  it('los logins no tocan isLoading: el formulario no se desmonta mientras envía', async () => {
    installFetch(() => fakeResponse(400, { non_field_errors: ['Credenciales inválidas.'] }));
    await mount();
    const before = renders.length;

    await act(async () => {
      await latest.loginAdult({ email: 'tutora@test.local', password: 'mal' }).catch(() => undefined);
    });

    expect(renders.slice(before).every((value) => value.isLoading === false)).toBe(true);
  });

  it('logout: avisa al backend con el refresh y limpia todo', async () => {
    await loginOk();
    const fetchMock = installFetch(() => fakeResponse(204));

    await act(async () => {
      await latest.logout();
    });

    const calls = callsTo(fetchMock, LOGOUT_PATH);
    expect(calls).toHaveLength(1);
    expect(bodyOf(calls[0])).toEqual({ refresh: 'refresh-login' });
    expect(latest.session).toBeNull();
    expect(tokenStore.get()).toBeNull();
    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull();
    expect(await secureStorage.getItem(SESSION_USER_KEY)).toBeNull();
  });

  it('logout igual limpia aunque el backend no responda', async () => {
    await loginOk();
    installFetch(() => {
      throw new TypeError('Network request failed');
    });

    await act(async () => {
      await latest.logout();
    });

    expect(latest.session).toBeNull();
    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull();
  });

  it('si en pleno uso el servidor rechaza la renovación, la sesión termina', async () => {
    await loginOk();
    installFetch((url) =>
      url.includes(REFRESH_PATH) ? fakeResponse(401, { detail: 'Sesión inválida o expirada.' }) : fakeResponse(200, {})
    );

    await act(async () => {
      await refreshSession();
    });

    expect(latest.session).toBeNull();
    expect(await secureStorage.getItem(REFRESH_TOKEN_KEY)).toBeNull();
  });
});
