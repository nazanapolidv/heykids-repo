import { describe, expect, it } from 'vitest';
import { ApiError } from '../../shared/api/apiClient';
import { CONNECTION_ERROR_MESSAGE } from '../../shared/api/describeError';
import {
  NOT_AVAILABLE_MESSAGE,
  describeAdultsError,
  isNotAvailable,
  isValidAdultCode,
  type AdultsAction,
} from './errors';

describe('isValidAdultCode', () => {
  it('acepta un UUID en minúsculas o mayúsculas, con espacios alrededor', () => {
    expect(isValidAdultCode('276033a6-9b0f-4985-97bd-1b793212115a')).toBe(true);
    expect(isValidAdultCode('276033A6-9B0F-4985-97BD-1B793212115A')).toBe(true);
    expect(isValidAdultCode('  276033a6-9b0f-4985-97bd-1b793212115a \n')).toBe(true);
  });

  it.each([
    '',
    'hola',
    '276033a6-9b0f-4985-97bd-1b793212115',
    '276033a69b0f498597bd1b793212115a',
    '276033a6-9b0f-4985-97bd-1b793212115aa',
    'zz6033a6-9b0f-4985-97bd-1b793212115a',
    'x276033a6-9b0f-4985-97bd-1b793212115a',
    'código: 276033a6-9b0f-4985-97bd-1b793212115a',
  ])(
    'rechaza %j',
    (code) => {
      expect(isValidAdultCode(code)).toBe(false);
    },
  );
});

describe('isNotAvailable', () => {
  it('solo el 404 cuenta (flag apagado o sin acceso: el backend no los distingue)', () => {
    expect(isNotAvailable(new ApiError(404, 'x'))).toBe(true);
    expect(isNotAvailable(new ApiError(403, 'x'))).toBe(false);
    expect(isNotAvailable(new ApiError(409, 'x'))).toBe(false);
    expect(isNotAvailable(new Error('x'))).toBe(false);
    expect(isNotAvailable(null)).toBe(false);
  });
});

describe('describeAdultsError', () => {
  const actions: AdultsAction[] = ['load', 'authorize', 'decide', 'intervene', 'invitation'];

  it.each(actions)('un 404 en %s es siempre el mensaje de "no disponible"', (action) => {
    expect(describeAdultsError(new ApiError(404, 'Not found.'), action)).toBe(NOT_AVAILABLE_MESSAGE);
  });

  it.each(actions)('un 429 en %s pide esperar, con cualquier acción', (action) => {
    expect(describeAdultsError(new ApiError(429, 'throttled'), action)).toContain('Esperá un momento');
  });

  it('cada acción explica sus 403 y 409 con su propio texto', () => {
    const texts = new Set<string>();
    for (const action of ['authorize', 'decide', 'intervene', 'invitation'] as const) {
      for (const status of [403, 409]) {
        const text = describeAdultsError(new ApiError(status, 'genérico del backend'), action);
        expect(text).not.toBe('genérico del backend');
        texts.add(text);
      }
    }
    expect(texts.size).toBe(8);
  });

  it('el 400 al autorizar dice que el código no es válido', () => {
    expect(describeAdultsError(new ApiError(400, 'x'), 'authorize')).toBe('El código no es válido.');
  });

  it('el 409 al decidir avisa que ya había decidido, sin asegurar cuál de las dos causas fue', () => {
    const text = describeAdultsError(new ApiError(409, 'x'), 'decide');
    expect(text).toContain('Ya registraste tu decisión');
    expect(text).toContain('o la solicitud ya no está pendiente');
  });

  it('el 403 al autorizar no afirma una sola causa: lista las posibles', () => {
    const text = describeAdultsError(new ApiError(403, 'x'), 'authorize');
    expect(text).toContain('cuenta de adulto activa');
    expect(text).toContain('tutor principal y uno secundario');
  });

  it('un status sin texto propio usa el mensaje del backend', () => {
    expect(describeAdultsError(new ApiError(500, 'Falló el servidor.'), 'decide')).toBe('Falló el servidor.');
    expect(describeAdultsError(new ApiError(403, 'Detalle.'), 'load')).toBe('Detalle.');
  });

  it('sin respuesta del servidor usa el mensaje de conexión', () => {
    expect(describeAdultsError(new TypeError('Failed to fetch'), 'decide')).toBe(CONNECTION_ERROR_MESSAGE);
  });
});
