import { afterEach, describe, expect, it } from 'vitest';
import { mockFetch, jsonResponse } from '../../test/http';
import { ApiError, apiClient, setAccessToken } from './apiClient';
import { cachedRead } from './readCache';

afterEach(() => {
  setAccessToken(null);
});

describe('apiClient', () => {
  it('envía las cookies de sesión y no manda Authorization sin token', async () => {
    const calls = mockFetch(() => jsonResponse(200, { ok: true }));

    await apiClient.get('/v1/algo/');

    expect(calls[0].credentials).toBe('include');
    expect(calls[0].method).toBe('GET');
    expect(calls[0].headers['Content-Type']).toBe('application/json');
    expect(calls[0].headers.Authorization).toBeUndefined();
    expect(calls[0].url.endsWith('/v1/algo/')).toBe(true);
  });

  it('manda el access token como Bearer y deja de mandarlo al limpiarlo', async () => {
    const calls = mockFetch(() => jsonResponse(200, {}));

    setAccessToken('abc123');
    await apiClient.get('/v1/algo/');
    setAccessToken(null);
    await apiClient.get('/v1/algo/');

    expect(calls[0].headers.Authorization).toBe('Bearer abc123');
    expect(calls[1].headers.Authorization).toBeUndefined();
  });

  it('serializa el cuerpo como JSON solo cuando hay uno', async () => {
    const calls = mockFetch(() => jsonResponse(200, {}));

    await apiClient.post('/v1/x/', { a: 1 });
    await apiClient.post('/v1/x/');
    await apiClient.patch('/v1/x/', { b: 2 });

    expect(calls[0].body).toBe('{"a":1}');
    expect(calls[1].body).toBeUndefined();
    expect(calls[2].method).toBe('PATCH');
    expect(calls[2].body).toBe('{"b":2}');
  });

  it('usa DELETE y conserva los headers extra (CSRF) junto a los propios', async () => {
    const calls = mockFetch(() => jsonResponse(200, {}));
    setAccessToken('tok');

    await apiClient.delete('/v1/x/', { headers: { 'X-CSRFToken': 'csrf' } });

    expect(calls[0].method).toBe('DELETE');
    expect(calls[0].headers['X-CSRFToken']).toBe('csrf');
    expect(calls[0].headers.Authorization).toBe('Bearer tok');
  });

  it('devuelve undefined cuando la respuesta no trae JSON (204)', async () => {
    mockFetch(() => jsonResponse(204));

    await expect(apiClient.post('/v1/x/')).resolves.toBeUndefined();
  });

  describe('errores', () => {
    async function failWith(status: number, body?: unknown): Promise<ApiError> {
      mockFetch(() => jsonResponse(status, body));
      try {
        await apiClient.get('/v1/x/');
      } catch (error) {
        return error as ApiError;
      }
      throw new Error('se esperaba un error');
    }

    it('toma el mensaje de `detail` y conserva status y body', async () => {
      const error = await failWith(403, { detail: 'No tenés permiso.' });

      expect(error).toBeInstanceOf(ApiError);
      expect(error.status).toBe(403);
      expect(error.message).toBe('No tenés permiso.');
      expect(error.body).toEqual({ detail: 'No tenés permiso.' });
    });

    it('toma el mensaje del sobre de messaging { error: { detail } }', async () => {
      const error = await failWith(404, { error: { code: 'resource_not_found', detail: 'No existe.' } });

      expect(error.message).toBe('No existe.');
    });

    it('cae a non_field_errors[0] si no hay detail', async () => {
      const error = await failWith(400, { non_field_errors: ['Credenciales inválidas.'] });

      expect(error.message).toBe('Credenciales inválidas.');
    });

    it('prefiere detail sobre error.detail y este sobre non_field_errors', async () => {
      const both = await failWith(400, { detail: 'A', error: { detail: 'B' }, non_field_errors: ['C'] });
      const second = await failWith(400, { error: { detail: 'B' }, non_field_errors: ['C'] });

      expect(both.message).toBe('A');
      expect(second.message).toBe('B');
    });

    it('con un error de campo (sin mensaje general) deja el body para el formulario', async () => {
      const error = await failWith(400, { alias: ['Ya existe.'] });

      expect(error.status).toBe(400);
      expect(error.body).toEqual({ alias: ['Ya existe.'] });
    });

    it('un error que no es JSON igual se convierte en ApiError', async () => {
      mockFetch(() => new Response('Bad Gateway', { status: 502, statusText: 'Bad Gateway' }));

      await expect(apiClient.get('/v1/x/')).rejects.toMatchObject({
        name: 'ApiError',
        status: 502,
        message: 'El servidor no está respondiendo. Probá de nuevo en un rato.',
      });
    });

    it('sin mensaje del backend nunca muestra el texto técnico de HTTP (en inglés o vacío con HTTP/2)', async () => {
      for (const [status, expected] of [
        [429, /muchos pedidos/],
        [503, /no está respondiendo/],
        [403, /No tenés permiso/],
        [404, /No encontramos/],
        [418, /Algo salió mal/],
      ] as const) {
        mockFetch(() => new Response('', { status, statusText: '' }));
        const error = (await apiClient.get('/v1/x/').catch((e: unknown) => e)) as ApiError;
        expect(error.message).toMatch(expected);
      }
    });

    it('si fetch falla (sin red) propaga el error original, no un ApiError', async () => {
      mockFetch(() => {
        throw new TypeError('Failed to fetch');
      });

      const error = await apiClient.get('/v1/x/').catch((e: unknown) => e);

      expect(error).toBeInstanceOf(TypeError);
      expect(error).not.toBeInstanceOf(ApiError);
    });
  });

  it('cambiar el token vacía la caché de lecturas (la de la sesión anterior no se muestra)', async () => {
    let loads = 0;
    const load = async () => ++loads;

    await cachedRead('k', load);
    await cachedRead('k', load);
    expect(loads).toBe(1);

    setAccessToken('otra-sesion');
    await cachedRead('k', load);

    expect(loads).toBe(2);
  });
});
