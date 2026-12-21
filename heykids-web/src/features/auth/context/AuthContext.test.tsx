import type { ReactNode } from 'react';
import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { apiClient, setAccessToken } from '../../../shared/api/apiClient';
import { jsonResponse, mockFetch, type RecordedCall } from '../../../test/http';
import { AuthProvider, useAuth } from './AuthContext';

const USER = { id: 'u1', alias: 'ana.123', user_type: 'ADULT' as const };

function wrapper({ children }: { children: ReactNode }) {
  return <AuthProvider>{children}</AuthProvider>;
}

function path(call: RecordedCall) {
  return new URL(call.url).pathname.replace(/^.*\/v1\//, '/v1/');
}

// Backend simulado mínimo: CSRF siempre responde; el resto lo decide cada test.
// Salvo que el test diga otra cosa, no hay sesión previa que restaurar (el
// refresh responde 401, como sin cookie).
function backend(handlers: Record<string, (call: RecordedCall) => Response>) {
  return mockFetch((call) => {
    const route = `${call.method} ${path(call)}`;
    if (route === 'GET /v1/accounts/session/csrf/') return jsonResponse(200, { csrf_token: 'csrf' });
    if (route === 'POST /v1/accounts/session/refresh/web/' && !handlers[route]) return jsonResponse(401, {});
    const handler = handlers[route];
    if (!handler) throw new Error(`ruta no simulada: ${route}`);
    return handler(call);
  });
}

// Monta el provider y espera a que termine la restauración inicial, para que no
// se mezcle con lo que cada test hace después.
async function mountAuth() {
  const hook = renderHook(() => useAuth(), { wrapper });
  await waitFor(() => expect(hook.result.current.isRestoring).toBe(false));
  return hook;
}

afterEach(() => {
  setAccessToken(null);
});

describe('AuthProvider', () => {
  it('arranca sin sesión', async () => {
    backend({});
    const { result } = await mountAuth();

    expect(result.current.session).toBeNull();
    expect(result.current.isLoading).toBe(false);
  });

  it('login guarda la sesión y deja el access token en el cliente para las próximas llamadas', async () => {
    const calls = backend({
      'POST /v1/accounts/adults/login/web/': () => jsonResponse(200, { access: 'jwt-1', user: USER }),
      'GET /v1/algo/': () => jsonResponse(200, {}),
    });
    const { result } = await mountAuth();

    await act(() => result.current.login('ana@example.com', 'secreto123'));
    await apiClient.get('/v1/algo/');

    expect(result.current.session).toEqual(USER);
    expect(result.current.isLoading).toBe(false);
    expect(calls[calls.length - 1].headers.Authorization).toBe('Bearer jwt-1');
  });

  it('si el login falla no hay sesión, se relanza el error y isLoading vuelve a false', async () => {
    backend({
      'POST /v1/accounts/adults/login/web/': () => jsonResponse(400, { detail: 'Credenciales inválidas.' }),
    });
    const { result } = await mountAuth();

    await act(async () => {
      await expect(result.current.login('ana@example.com', 'mal')).rejects.toMatchObject({
        status: 400,
        message: 'Credenciales inválidas.',
      });
    });

    expect(result.current.session).toBeNull();
    expect(result.current.isLoading).toBe(false);
  });

  it('logout limpia la sesión y el token', async () => {
    const calls = backend({
      'POST /v1/accounts/adults/login/web/': () => jsonResponse(200, { access: 'jwt-1', user: USER }),
      'POST /v1/accounts/session/logout/web/': () => jsonResponse(204),
      'GET /v1/algo/': () => jsonResponse(200, {}),
    });
    const { result } = await mountAuth();
    await act(() => result.current.login('ana@example.com', 'secreto123'));

    await act(() => result.current.logout());
    await apiClient.get('/v1/algo/');

    expect(result.current.session).toBeNull();
    expect(calls[calls.length - 1].headers.Authorization).toBeUndefined();
  });

  it('logout cierra la sesión local aunque el servidor falle', async () => {
    const calls = backend({
      'POST /v1/accounts/adults/login/web/': () => jsonResponse(200, { access: 'jwt-1', user: USER }),
      'POST /v1/accounts/session/logout/web/': () => jsonResponse(500, { detail: 'boom' }),
      'GET /v1/algo/': () => jsonResponse(200, {}),
    });
    const { result } = await mountAuth();
    await act(() => result.current.login('ana@example.com', 'secreto123'));

    await act(async () => {
      await expect(result.current.logout()).rejects.toMatchObject({ status: 500 });
    });
    await apiClient.get('/v1/algo/');

    expect(result.current.session).toBeNull();
    expect(calls[calls.length - 1].headers.Authorization).toBeUndefined();
  });

  describe('registerPrimaryTutor', () => {
    it('crea la cuenta con un alias generado y luego inicia sesión con las mismas credenciales', async () => {
      const calls = backend({
        'POST /v1/accounts/adults/register/': () => jsonResponse(201, { id: 'u1' }),
        'POST /v1/accounts/adults/login/web/': () => jsonResponse(200, { access: 'jwt-1', user: USER }),
      });
      const { result } = await mountAuth();

      await act(() => result.current.registerPrimaryTutor({ email: 'ana@example.com', password: 'secreto123' }));

      const register = calls.find((c) => c.url.endsWith('/adults/register/'))!;
      const login = calls.find((c) => c.url.endsWith('/adults/login/web/'))!;
      expect(JSON.parse(register.body!)).toMatchObject({ email: 'ana@example.com', password: 'secreto123' });
      expect(JSON.parse(register.body!).alias).toMatch(/^ana\.\d{3}$/);
      expect(JSON.parse(login.body!)).toEqual({ email: 'ana@example.com', password: 'secreto123' });
      expect(result.current.session).toEqual(USER);
    });

    it('si el alias ya existe, reintenta UNA vez con otro alias', async () => {
      let attempts = 0;
      const calls = backend({
        'POST /v1/accounts/adults/register/': () =>
          ++attempts === 1 ? jsonResponse(400, { alias: ['Ya existe.'] }) : jsonResponse(201, { id: 'u1' }),
        'POST /v1/accounts/adults/login/web/': () => jsonResponse(200, { access: 'jwt-1', user: USER }),
      });
      const { result } = await mountAuth();

      await act(() => result.current.registerPrimaryTutor({ email: 'ana@example.com', password: 'secreto123' }));

      expect(calls.filter((c) => c.url.endsWith('/adults/register/'))).toHaveLength(2);
      expect(result.current.session).toEqual(USER);
    });

    it('si el alias vuelve a chocar, no reintenta más y muestra el error', async () => {
      const calls = backend({
        'POST /v1/accounts/adults/register/': () => jsonResponse(400, { alias: ['Ya existe.'] }),
      });
      const { result } = await mountAuth();

      await act(async () => {
        await expect(
          result.current.registerPrimaryTutor({ email: 'ana@example.com', password: 'secreto123' }),
        ).rejects.toMatchObject({ status: 400 });
      });

      expect(calls.filter((c) => c.url.endsWith('/adults/register/'))).toHaveLength(2);
      expect(result.current.session).toBeNull();
      expect(result.current.isLoading).toBe(false);
    });

    it('un error que no es de alias (p. ej. email repetido) no se reintenta ni inicia sesión', async () => {
      const calls = backend({
        'POST /v1/accounts/adults/register/': () => jsonResponse(400, { email: ['Ya está registrado.'] }),
      });
      const { result } = await mountAuth();

      await act(async () => {
        await expect(
          result.current.registerPrimaryTutor({ email: 'ana@example.com', password: 'secreto123' }),
        ).rejects.toMatchObject({ status: 400 });
      });

      expect(calls.filter((c) => c.url.endsWith('/adults/register/'))).toHaveLength(1);
      expect(calls.some((c) => c.url.endsWith('/adults/login/web/'))).toBe(false);
      expect(result.current.session).toBeNull();
    });
  });

  describe('loginChild (alias + PIN)', () => {
    const CHILD = { id: 'c1', alias: 'tomi82', user_type: 'CHILD' as const };

    it('inicia sesión contra el login web de chicos, con CSRF, y deja el access para las próximas llamadas', async () => {
      const calls = backend({
        'POST /v1/accounts/children/login/web/': () => jsonResponse(200, { access: 'jwt-chico', user: CHILD }),
        'GET /v1/algo/': () => jsonResponse(200, {}),
      });
      const { result } = await mountAuth();

      await act(() => result.current.loginChild('tomi82', '482915'));
      await apiClient.get('/v1/algo/');

      const login = calls.find((c) => path(c) === '/v1/accounts/children/login/web/')!;
      expect(JSON.parse(login.body!)).toEqual({ alias: 'tomi82', pin: '482915' });
      expect(login.headers['X-CSRFToken']).toBe('csrf');
      expect(result.current.session).toEqual(CHILD);
      expect(calls[calls.length - 1].headers.Authorization).toBe('Bearer jwt-chico');
    });

    it('con credenciales inválidas no hay sesión y se relanza el mensaje del backend', async () => {
      backend({
        'POST /v1/accounts/children/login/web/': () =>
          jsonResponse(400, { non_field_errors: ['Credenciales inválidas.'] }),
      });
      const { result } = await mountAuth();

      await act(async () => {
        await expect(result.current.loginChild('tomi82', '000001')).rejects.toMatchObject({
          message: 'Credenciales inválidas.',
        });
      });

      expect(result.current.session).toBeNull();
      expect(result.current.isLoading).toBe(false);
    });
  });

  it('useAuth fuera del provider avisa con un error claro', () => {
    expect(() => renderHook(() => useAuth())).toThrow('useAuth debe usarse dentro de <AuthProvider>');
  });
});
