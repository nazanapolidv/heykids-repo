import { ApiError } from '../../shared/api/apiClient';
import { describeError } from '../../shared/api/describeError';

// Errores de /v1/contacts/adult/. El backend no detalla el motivo a propósito
// ("nunca devolver datos de terceros"), así que el mismo código cubre varias
// causas y los textos lo dicen sin adivinar cuál fue:
// - 404: el flag M45_ADULT_ADMIN_API_ENABLED está apagado, o el hijo / la
//   solicitud no existen, o ya no tenés tutela. Indistinguibles (el flag apagado
//   responde 404 incluso sin sesión).
// - 403 "La operación no está habilitada.": falta tutela vigente, falta doble
//   tutela (PRIMARY + SECONDARY) o el adulto indicado no es una cuenta activa.
// - 409: la solicitud ya no está pendiente, ya hay una pendiente, o el tutor ya
//   había decidido.
// - 400: parámetros inválidos. 429: límite de operaciones.

export type AdultsAction = 'load' | 'authorize' | 'decide' | 'intervene' | 'invitation';

export const NOT_AVAILABLE_MESSAGE =
  'Esta función puede no estar habilitada todavía, o ya no tenés acceso a este hijo.';

export function isNotAvailable(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404;
}

const MESSAGES: Record<AdultsAction, Partial<Record<number, string>>> = {
  load: {},
  authorize: {
    400: 'El código no es válido.',
    403: 'No pudimos iniciar la autorización. Revisá que el código sea de una cuenta de adulto activa y que este hijo tenga un tutor principal y uno secundario vigentes.',
    409: 'Ya hay una solicitud pendiente o una autorización vigente para este adulto.',
  },
  decide: {
    403: 'Tu tutela actual no te permite decidir sobre esta solicitud.',
    409: 'Ya registraste tu decisión sobre esta solicitud, o la solicitud ya no está pendiente.',
  },
  intervene: {
    403: 'No se pudo: este hijo necesita un tutor principal y uno secundario vigentes, y vos tenés que ser uno de ellos.',
    409: 'No se pudo: ya hay una solicitud pendiente sobre este adulto, o su estado cambió.',
  },
  invitation: {
    403: 'Solo el adulto invitado puede responder esta invitación.',
    409: 'Esta invitación ya fue respondida o ya no está pendiente.',
  },
};

export function describeAdultsError(error: unknown, action: AdultsAction): string {
  if (isNotAvailable(error)) return NOT_AVAILABLE_MESSAGE;
  if (error instanceof ApiError) {
    if (error.status === 429) return 'Hiciste muchas operaciones seguidas. Esperá un momento y probá de nuevo.';
    const specific = MESSAGES[action][error.status];
    if (specific) return specific;
  }
  return describeError(error);
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

// El "código" de un adulto es su id de cuenta (el backend todavía no tiene una
// búsqueda por alias). Se valida el formato antes de pedirle nada al servidor.
export function isValidAdultCode(code: string): boolean {
  return UUID.test(code.trim());
}
