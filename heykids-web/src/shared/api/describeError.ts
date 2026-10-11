import { ApiError } from './apiClient';

export const CONNECTION_ERROR_MESSAGE = 'No pudimos conectar con el servidor.';

// Texto para mostrarle al tutor cuando una llamada falla. Si el backend
// respondió (ApiError) se usa su mensaje; si ni siquiera hubo respuesta, el
// genérico de conexión. Las pantallas no deberían armar este texto a mano.
export function describeError(error: unknown): string {
  return error instanceof ApiError ? error.message : CONNECTION_ERROR_MESSAGE;
}
