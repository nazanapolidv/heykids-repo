import { describe, expect, it } from 'vitest';
import { ApiError } from './apiClient';
import { CONNECTION_ERROR_MESSAGE, describeError } from './describeError';

describe('describeError', () => {
  it('usa el mensaje del backend cuando respondió', () => {
    expect(describeError(new ApiError(429, 'Demasiadas solicitudes.'))).toBe('Demasiadas solicitudes.');
  });

  it('usa el texto de conexión cuando ni siquiera hubo respuesta', () => {
    expect(describeError(new TypeError('Failed to fetch'))).toBe(CONNECTION_ERROR_MESSAGE);
    expect(describeError('algo raro')).toBe(CONNECTION_ERROR_MESSAGE);
    expect(describeError(undefined)).toBe(CONNECTION_ERROR_MESSAGE);
  });
});
