import { ApiError } from './apiClient';

export const CONNECTION_ERROR_MESSAGE = 'No pudimos conectar. Probá de nuevo.';

// Texto para mostrar cuando una llamada falla: si el backend respondió
// (ApiError) se usa su mensaje; si ni siquiera hubo respuesta, el genérico de
// conexión. Espejo de heykids-web/src/shared/api/describeError.ts.
export function describeError(error: unknown): string {
  return error instanceof ApiError ? error.message : CONNECTION_ERROR_MESSAGE;
}
