import { describe, expect, it } from 'vitest';
import { jsonResponse, mockFetch } from '../../../test/http';
import { authService } from './authService';

const USER = { id: 'u1', alias: 'ana.123', user_type: 'ADULT' as const };

describe('authService', () => {
  it('login pide primero el token CSRF y lo manda en el POST', async () => {
    const calls = mockFetch((call) =>
      call.url.endsWith('/session/csrf/')
        ? jsonResponse(200, { csrf_token: 'csrf-1' })
        : jsonResponse(200, { access: 'jwt', user: USER }),
    );

    const result = await authService.login({ email: 'ana@example.com', password: 'secreto123' });

    expect(calls).toHaveLength(2);
    expect(calls[0].method).toBe('GET');
    expect(calls[0].url.endsWith('/v1/accounts/session/csrf/')).toBe(true);
    expect(calls[1].method).toBe('POST');
    expect(calls[1].url.endsWith('/v1/accounts/adults/login/web/')).toBe(true);
    expect(calls[1].headers['X-CSRFToken']).toBe('csrf-1');
    expect(JSON.parse(calls[1].body!)).toEqual({ email: 'ana@example.com', password: 'secreto123' });
    expect(result).toEqual({ access: 'jwt', user: USER });
  });

  it('si no se pudo obtener el CSRF, no intenta el login', async () => {
    const calls = mockFetch(() => jsonResponse(500, { detail: 'boom' }));

    await expect(authService.login({ email: 'a@b.com', password: 'x' })).rejects.toMatchObject({ status: 500 });

    expect(calls).toHaveLength(1);
  });

  it('register no pide CSRF y manda email, alias y contraseña', async () => {
    const calls = mockFetch(() => jsonResponse(201, { id: 'u1', email: 'a@b.com', alias: 'a.123', user_type: 'ADULT' }));

    await authService.register({ email: 'a@b.com', alias: 'a.123', password: 'secreto123' });

    expect(calls).toHaveLength(1);
    expect(calls[0].url.endsWith('/v1/accounts/adults/register/')).toBe(true);
    expect(JSON.parse(calls[0].body!)).toEqual({ email: 'a@b.com', alias: 'a.123', password: 'secreto123' });
  });

  it('logout pide CSRF y lo manda al endpoint de cierre de sesión web', async () => {
    const calls = mockFetch((call) =>
      call.url.endsWith('/session/csrf/') ? jsonResponse(200, { csrf_token: 'csrf-2' }) : jsonResponse(204),
    );

    await authService.logout();

    expect(calls[1].url.endsWith('/v1/accounts/session/logout/web/')).toBe(true);
    expect(calls[1].headers['X-CSRFToken']).toBe('csrf-2');
  });
});
