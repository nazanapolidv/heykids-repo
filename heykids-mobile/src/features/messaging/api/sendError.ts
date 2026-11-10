import { ApiError } from '@/shared/api/apiClient';

import type { ConversationChannel } from './messagingService';

// Qué se le muestra al chico cuando un envío falla.
//
// Si Moderation lo bloqueó (422 message_blocked, docs/m5-moderation.md §17)
// en un chat con otro chico, además del texto del backend se lo orienta hacia
// sus tutores (§3.3: "orientar al menor a coordinar mediante sus tutores"). La
// frase solo invita a escribirles: el backend no le dice al cliente si se generó
// una alerta, así que nunca se afirma que alguien fue avisado (R-05 del roadmap).
// En el chat con un tutor no aplica: ya le está escribiendo a uno.

export const BLOCKED_HELP_HINT = 'Si necesitás ayuda, escribile a uno de tus tutores.';

export interface SendErrorView {
  message: string;
  hint: string | null;
}

function isMessageBlocked(err: ApiError): boolean {
  const body = err.body as { error?: { code?: unknown } } | undefined;
  return err.status === 422 && body?.error?.code === 'message_blocked';
}

export function describeSendError(err: unknown, channel: ConversationChannel): SendErrorView {
  if (!(err instanceof ApiError)) return { message: 'No pudimos conectar. Probá de nuevo.', hint: null };
  const hint = channel === 'child' && isMessageBlocked(err) ? BLOCKED_HELP_HINT : null;
  return { message: err.message, hint };
}
