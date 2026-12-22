// Contratos reales que usa el chico en la Web (los mismos que la app Mobile).
// Se mantiene snake_case: el shape refleja el JSON del backend, sin mapeo.

export type { CursorPage } from '../../shared/types/pagination';

// Con quién es el chat: otro chico (M4, /conversations/) o un tutor (M4.5,
// /adult-conversations/). Los mensajes tienen el mismo formato en los dos.
export type ChatChannel = 'child' | 'adult';

// GET /v1/messaging/conversations/ — chats con otros chicos.
export interface ChildConversation {
  id: string;
  counterpart_alias: string;
  communication_enabled: boolean;
  created_at: string;
  last_message_at: string | null;
}

// GET /v1/messaging/adult-counterparts/ — tutores con los que puede chatear.
// conversation_id es null hasta que el chico abre el chat por primera vez.
export interface AdultCounterpart {
  adult_id: string;
  alias: string;
  conversation_id: string | null;
  communication_enabled: boolean;
  last_message_at: string | null;
}

// GET /v1/contacts/ (paginado por número de página, no por cursor).
// `id` es el de la relación de contacto: con él se abre el chat (resolve).
export interface ChildContact {
  id: string;
  alias: string;
  status: string;
  communication_enabled: boolean;
  created_at: string;
}

export interface PageNumberPage<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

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

export interface ListMessagesOptions {
  before?: string;
  after?: string;
  limit?: number;
}

// Lo que la lista de chats le pasa a la conversación al abrirla (estado del
// router). Si se entra por URL directa o se recarga, la conversación lo busca.
export interface ChatRouteState {
  alias: string;
  communicationEnabled: boolean;
}
