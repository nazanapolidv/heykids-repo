import { ApiError } from '@/shared/api/apiClient';

const ALIAS_NOT_AVAILABLE_MESSAGE =
  'No encontramos un contacto disponible con ese alias. Revisalo e intentá de nuevo.';

const CONNECTION_ERROR_MESSAGE =
  'No pudimos conectar. Probá de nuevo.';

/**
 * Traducción de errores exclusivamente para solicitar un
 * contacto por alias desde la pantalla infantil.
 *
 * Un 404 no revela si el alias existe, está inactivo
 * o no se encuentra disponible por otro motivo.
 */
export function describeAliasRequestError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 404) {
      return ALIAS_NOT_AVAILABLE_MESSAGE;
    }

    return error.message;
  }

  return CONNECTION_ERROR_MESSAGE;
}
