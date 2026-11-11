import { ApiError } from '@/shared/api/apiClient';
import { describeError } from '@/shared/api/describeError';

// Errores de la supervisión (contrato M8, adenda M8.4), con el sobre de
// messaging { error: { code, detail } }:
// - 403 feature_disabled: la supervisión está apagada en el servidor.
// - 404 resource_not_found: el hijo o la conversación no existen, o el tutor ya
//   no tiene acceso (tutela revocada, otro hijo). El backend hace esos casos
//   INDISTINGUIBLES a propósito: no hay que adivinar cuál fue. Con el flag
//   apagado y una sesión no elegible, también responde así.
// - 403 role_not_allowed: la cuenta no es de tutor.
// - 400 invalid_request: cursor vencido o inválido.
// - 401: sin sesión válida (apiClient ya intentó renovarla). 429: límite.
// Mismo criterio que heykids-web/src/features/supervision/errors.ts.

function errorCode(error: ApiError): unknown {
  const body = error.body;
  if (typeof body !== 'object' || body === null || !('error' in body)) return undefined;
  const inner = (body as { error: unknown }).error;
  return typeof inner === 'object' && inner !== null && 'code' in inner ? (inner as { code: unknown }).code : undefined;
}

export function isFeatureDisabled(error: unknown): boolean {
  return error instanceof ApiError && error.status === 403 && errorCode(error) === 'feature_disabled';
}

// "No está disponible para este tutor": función apagada o falta de acceso. No
// es un fallo pasajero: no hay nada que reintentar y no puede quedar contenido
// supervisado a la vista.
export function isNotAvailable(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 404 || error.status === 403);
}

export const FEATURE_DISABLED_MESSAGE = 'La supervisión de conversaciones todavía no está habilitada.';

export const NOT_AVAILABLE_MESSAGE = 'No se puede mostrar este contenido: ya no tenés acceso o ya no existe.';

export function describeSupervisionError(error: unknown): string {
  if (isFeatureDisabled(error)) return FEATURE_DISABLED_MESSAGE;
  return isNotAvailable(error) ? NOT_AVAILABLE_MESSAGE : describeError(error);
}
