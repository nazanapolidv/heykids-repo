import { ApiError } from '../../shared/api/apiClient';
import { describeError } from '../../shared/api/describeError';

// Errores de la supervisión (contrato de Nico, rama feat/m8-supervision,
// docs/m8-contrato-integracion-nazareno.md), todos con el sobre de messaging
// { error: { code, detail } }:
// - 403 feature_disabled: el flag M45_SUPERVISION_API_ENABLED está apagado y el
//   tutor es un adulto activo autenticado. Antes se confundía con "sin acceso".
// - 404 resource_not_found: el hijo o la conversación no existen, o el tutor ya
//   no tiene acceso (tutela revocada, otro hijo, tutor ajeno). El backend hace
//   esos casos INDISTINGUIBLES a propósito, así que no hay que adivinar cuál.
// - 403 role_not_allowed: la cuenta no es de tutor (no pasa en Web).
// - 400 invalid_request: cursor vencido o inválido.
// - 401: sin sesión válida (apiClient ya intentó renovarla). 429: límite de lecturas.

function errorCode(error: ApiError): unknown {
  const body = error.body;
  if (typeof body !== 'object' || body === null || !('error' in body)) return undefined;
  const inner = (body as { error: unknown }).error;
  return typeof inner === 'object' && inner !== null && 'code' in inner ? (inner as { code: unknown }).code : undefined;
}

// La supervisión está apagada para todos: no es un problema de este tutor.
export function isFeatureDisabled(error: unknown): boolean {
  return error instanceof ApiError && error.status === 403 && errorCode(error) === 'feature_disabled';
}

// "No está disponible para este tutor": flag apagado o falta de acceso.
export function isNotAvailable(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 404 || error.status === 403);
}

export const FEATURE_DISABLED_MESSAGE = 'La supervisión de conversaciones todavía no está habilitada.';

export const NOT_AVAILABLE_MESSAGE = 'No se puede mostrar este contenido: ya no tenés acceso o ya no existe.';

export function describeSupervisionError(error: unknown): string {
  if (isFeatureDisabled(error)) return FEATURE_DISABLED_MESSAGE;
  return isNotAvailable(error) ? NOT_AVAILABLE_MESSAGE : describeError(error);
}
