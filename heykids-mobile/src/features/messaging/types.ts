// Contrato real de M4 (heykids-backend/modules/messaging), as-built —
// ver docs/m4-messaging.md. Reemplaza el stub especulativo pre-M4: acá
// no hay Participants/GROUP, es 1:1 entre CHILD autorizados por Contacts,
// paginado por cursor (no DRF estándar) y sin body plaintext persistido
// (el cifrado es transparente, el cliente solo ve texto plano).

export interface ConversationSummary {
  id: string;
  counterpartAlias: string;
  communicationEnabled: boolean;
  createdAt: string;
  lastMessageAt: string | null;
}

export interface MessageItem {
  id: string;
  conversationId: string;
  sequence: number;
  body: string;
  sentByMe: boolean;
  // Solo se expone al remitente original — null para el destinatario.
  clientMessageId: string | null;
  createdAt: string;
  cursor: string;
}

export interface CursorPage<T> {
  results: T[];
  nextCursor: string | null;
  hasMore: boolean;
}
