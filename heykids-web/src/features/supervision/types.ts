// Contrato real de la supervisión de mensajería (M4.5 / R-03):
// heykids-backend/modules/messaging/api/supervision_views.py. Es solo lectura:
// el tutor lee el historial completo de un hijo, sin enviar, editar ni borrar.
// snake_case: el shape refleja el JSON real, sin capa de mapeo.
//
// MVP aprobado = lectura completa; NO existen niveles configurables
// (FULL/MODERATE/EXCEPTIONS) ni PATCH de supervisión.

export type { CursorPage } from '../../shared/types/pagination';

export interface SupervisedConversation {
  id: string;
  // Hoy el backend devuelve CHILD_CHILD y CHILD_ADULT. El contrato de Nico
  // menciona también CHILD_GUARDIAN y CHILD_AUTHORIZED_ADULT: se aceptan
  // cualquiera (ver conversationTypeLabel), por eso es string.
  conversation_type: string;
  // La otra persona de la conversación; la otra parte siempre es el hijo.
  counterpart_alias: string;
  created_at: string;
  last_message_at: string | null;
}

export interface SupervisedMessage {
  id: string;
  conversation_id: string;
  sequence: number;
  sender_id: string;
  // TEXTO DESCIFRADO: dato sensible. No se guarda fuera del estado de la
  // pantalla (ni caché, ni storage, ni logs).
  body: string;
  created_at: string;
  cursor: string;
}

export interface ListMessagesOptions {
  before?: string;
  after?: string;
  // 1 a 100 (el backend usa 50 si no se indica).
  limit?: number;
}
