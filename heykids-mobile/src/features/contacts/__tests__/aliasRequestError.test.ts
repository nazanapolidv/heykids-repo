import { ApiError } from '@/shared/api/apiClient';
import { describeAliasRequestError } from '../aliasRequestError';

describe('CP-UX alias inexistente', () => {
  it('traduce el 404 a un mensaje comprensible y neutro', () => {
    const error = new ApiError(
      404,
      'Recurso no encontrado.',
      { detail: 'Recurso no encontrado.' }
    );

    expect(describeAliasRequestError(error)).toBe(
      'No encontramos un contacto disponible con ese alias. Revisalo e intentá de nuevo.'
    );
  });

  it('conserva los errores de API distintos de 404', () => {
    const error = new ApiError(
      409,
      'La solicitud ya existe.',
      { detail: 'La solicitud ya existe.' }
    );

    expect(describeAliasRequestError(error)).toBe(
      'La solicitud ya existe.'
    );
  });

  it('usa un mensaje genérico para errores inesperados', () => {
    expect(describeAliasRequestError(new Error('network'))).toBe(
      'No pudimos conectar. Probá de nuevo.'
    );
  });
});
