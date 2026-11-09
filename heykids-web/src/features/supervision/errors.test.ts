import { describe, expect, it } from 'vitest';
import { ApiError } from '../../shared/api/apiClient';
import { CONNECTION_ERROR_MESSAGE } from '../../shared/api/describeError';
import { conversationTypeLabel } from './conversationTypeLabel';
import {
  FEATURE_DISABLED_MESSAGE,
  NOT_AVAILABLE_MESSAGE,
  describeSupervisionError,
  isFeatureDisabled,
  isNotAvailable,
} from './errors';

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

const featureDisabled = () => new ApiError(403, 'Funcionalidad no disponible.', { error: { code: 'feature_disabled', detail: 'x' } });

describe('isFeatureDisabled', () => {
  it('es true solo para un 403 con el código feature_disabled (supervisión apagada)', () => {
    expect(isFeatureDisabled(featureDisabled())).toBe(true);
  });

  it('un 403 por otro motivo (rol no permitido) o sin cuerpo NO es "apagada"', () => {
    const roleNotAllowed = new ApiError(403, 'x', { error: { code: 'role_not_allowed', detail: 'x' } });

    expect(isFeatureDisabled(roleNotAllowed)).toBe(false);
    expect(isFeatureDisabled(new ApiError(403, 'x'))).toBe(false);
    expect(isFeatureDisabled(new ApiError(403, 'x', { detail: 'x' }))).toBe(false);
  });

  it('un 404 (sin acceso) tampoco, ni un error que no es de la API', () => {
    expect(isFeatureDisabled(new ApiError(404, 'x', { error: { code: 'resource_not_found' } }))).toBe(false);
    expect(isFeatureDisabled(new TypeError('Failed to fetch'))).toBe(false);
    expect(isFeatureDisabled(null)).toBe(false);
  });

  it('sigue contando como "no disponible" para no mostrar contenido ni reintentar', () => {
    expect(isNotAvailable(featureDisabled())).toBe(true);
  });
});

describe('describeSupervisionError — apagada vs. sin acceso', () => {
  it('feature_disabled dice que todavía no está habilitada, distinto de "sin acceso"', () => {
    expect(describeSupervisionError(featureDisabled())).toBe(FEATURE_DISABLED_MESSAGE);
    expect(FEATURE_DISABLED_MESSAGE).not.toBe(NOT_AVAILABLE_MESSAGE);
  });

  it('un 404 sigue diciendo que ya no tiene acceso o ya no existe', () => {
    const notFound = new ApiError(404, 'x', { error: { code: 'resource_not_found', detail: 'x' } });

    expect(describeSupervisionError(notFound)).toBe(NOT_AVAILABLE_MESSAGE);
  });
});
