import { describe, expect, it } from 'vitest';
import { ApiError } from '../../shared/api/apiClient';
import { CONNECTION_ERROR_MESSAGE } from '../../shared/api/describeError';
import { conversationTypeLabel } from './conversationTypeLabel';
import { NOT_AVAILABLE_MESSAGE, describeSupervisionError, isNotAvailable } from './errors';

describe('isNotAvailable', () => {
  it.each([404, 403])('un %i significa "no disponible" (flag apagado o sin acceso)', (status) => {
    expect(isNotAvailable(new ApiError(status, 'x'))).toBe(true);
  });

  it.each([400, 401, 429, 500, 503])('un %i NO se confunde con "no disponible"', (status) => {
    expect(isNotAvailable(new ApiError(status, 'x'))).toBe(false);
  });

  it('un error que no es de la API tampoco', () => {
    expect(isNotAvailable(new TypeError('Failed to fetch'))).toBe(false);
    expect(isNotAvailable(null)).toBe(false);
  });
});

describe('describeSupervisionError', () => {
  it('muestra un único mensaje neutro para 404 y 403, sin adivinar la causa', () => {
    expect(describeSupervisionError(new ApiError(404, 'Not found'))).toBe(NOT_AVAILABLE_MESSAGE);
    expect(describeSupervisionError(new ApiError(403, 'Forbidden'))).toBe(NOT_AVAILABLE_MESSAGE);
  });

  it('para el resto usa el mensaje del backend o el de conexión', () => {
    expect(describeSupervisionError(new ApiError(429, 'Demasiadas solicitudes.'))).toBe('Demasiadas solicitudes.');
    expect(describeSupervisionError(new TypeError('Failed to fetch'))).toBe(CONNECTION_ERROR_MESSAGE);
  });
});

describe('conversationTypeLabel', () => {
  it('traduce los tipos que devuelve el backend y los del contrato', () => {
    expect(conversationTypeLabel('CHILD_CHILD')).toBe('Con otro chico o chica');
    expect(conversationTypeLabel('CHILD_ADULT')).toBe('Con un adulto');
    expect(conversationTypeLabel('CHILD_GUARDIAN')).toBe('Con un tutor');
    expect(conversationTypeLabel('CHILD_AUTHORIZED_ADULT')).toBe('Con un adulto autorizado');
  });

  it('un tipo desconocido cae a un texto neutro en vez de romper', () => {
    expect(conversationTypeLabel('ALGO_NUEVO')).toBe('Conversación');
    expect(conversationTypeLabel('')).toBe('Conversación');
  });
});
