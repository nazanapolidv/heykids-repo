import { ApiError } from '../../shared/api/apiClient';
import { describeError } from '../../shared/api/describeError';

// Errores de la supervisión, medidos contra el backend real:
// - 404 { error: { code: "resource_not_found" } }: el hijo o la conversación no
//   existen, el tutor ya no tiene acceso (tutela revocada, otro hijo, tutor
//   ajeno) O el flag M45_SUPERVISION_API_ENABLED está apagado. El backend los
//   hace INDISTINGUIBLES a propósito (el flag apagado responde igual, incluso
//   sin sesión), así que el cliente no puede saber cuál de los casos es y no
//   debe adivinarlo.
// - 403 role_not_allowed: la cuenta no es de tutor.
// - 400 invalid_request: cursor vencido o inválido.
// - 401: sin sesión válida. 429: límite de lecturas.

// "No está disponible para este tutor": cualquiera de los casos del primer punto.
export function isNotAvailable(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 404 || error.status === 403);
}

export const NOT_AVAILABLE_MESSAGE =
  'No se puede mostrar este contenido: la supervisión puede no estar habilitada todavía, o ya no tenés acceso.';

export function describeSupervisionError(error: unknown): string {
  return isNotAvailable(error) ? NOT_AVAILABLE_MESSAGE : describeError(error);
}
