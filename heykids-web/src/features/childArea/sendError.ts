import { ApiError } from '../../shared/api/apiClient';
import { describeError } from '../../shared/api/describeError';
import type { ChatChannel } from './types';

// Qué se le muestra al chico cuando un envío falla (igual que en Mobile).
//
// Si Moderation lo bloqueó (422 message_blocked, docs/m5-moderation.md §17)
// en un chat con otro chico, además del texto del backend se lo orienta hacia
// sus tutores (§3.3). La frase solo invita a escribirles: el backend no le dice
// al cliente si se generó una alerta, así que nunca se afirma que alguien fue
// avisado. En el chat con un tutor no aplica: ya le está escribiendo a uno.

export const BLOCKED_HELP_HINT = 'Si necesitás ayuda, escribile a uno de tus tutores.';

export interface SendErrorView {
  message: string;
  hint: string | null;
}

function isMessageBlocked(error: ApiError): boolean {
  const body = error.body as { error?: { code?: unknown } } | undefined;
  return error.status === 422 && body?.error?.code === 'message_blocked';
}

export function describeSendError(error: unknown, channel: ChatChannel): SendErrorView {
  const hint = channel === 'child' && error instanceof ApiError && isMessageBlocked(error) ? BLOCKED_HELP_HINT : null;
  return { message: describeError(error), hint };
}
