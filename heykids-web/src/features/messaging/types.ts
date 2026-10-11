// Contrato real de messaging para conversaciones CHILD_ADULT
// (heykids-backend/modules/messaging/api/adult_views.py, M4.5). Solo lo que
// usa el tutor en Web: leer historial y responder. Crear la conversación es
// exclusivo del hijo (resolve/ es CHILD-only) — decisión confirmada con Nico.
// Se mantiene snake_case: el shape refleja el JSON real, sin capa de mapeo.

export interface ChatMessage {
  id: string;
  conversation_id: string;
  sequence: number;
  body: string;
  sent_by_me: boolean;
  // Solo se expone al remitente original; null para el destinatario.
  client_message_id: string | null;
  created_at: string;
  cursor: string;
}

// Paginación por cursor firmado (no es el PageNumberPagination de DRF).
export interface CursorPage<T> {
  results: T[];
  next_cursor: string | null;
  has_more: boolean;
}

// Una fila de la bandeja del tutor (GET adult-conversations/). El backend solo
// incluye chats con autorización vigente, así que communication_enabled llega
// siempre en true hoy; se respeta igual por si el contrato cambia. No trae el
// texto del último mensaje, solo cuándo fue.
export interface AdultConversationSummary {
  conversation_id: string;
  child_id: string;
  child_alias: string;
  communication_enabled: boolean;
  created_at: string;
  last_message_at: string | null;
}

export interface ListMessagesOptions {
  before?: string;
  after?: string;
  limit?: number;
}
