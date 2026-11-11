// Contrato real de la supervisión de mensajería (R-03, M8 §3 y adenda M8.4):
// heykids-backend/modules/messaging/api/supervision_views.py. Es solo lectura:
// el tutor lee el historial completo de un hijo, sin enviar, editar ni borrar.
// MVP aprobado = lectura completa; NO hay niveles configurables.

export type { CursorPage } from '@/shared/api/pagination';

export interface SupervisedConversation {
  id: string;
  // El backend serializa CHILD_CHILD o CHILD_ADULT (adenda M8.4). Se acepta
  // cualquier texto para que un valor nuevo no rompa la pantalla.
  conversationType: string;
  // La otra persona de la conversación; la otra parte siempre es el hijo.
  counterpartAlias: string;
  createdAt: string;
  lastMessageAt: string | null;
}

export interface SupervisedMessage {
  id: string;
  conversationId: string;
  sequence: number;
  senderId: string;
  // TEXTO DESCIFRADO: dato sensible. Vive solo en el estado de la pantalla:
  // nunca en SecureStore, caché, logs ni analytics (M8 §1).
  body: string;
  createdAt: string;
  cursor: string;
}

export interface ListMessagesOptions {
  before?: string;
  after?: string;
  // 1 a 100 (el backend usa 50 si no se indica).
  limit?: number;
}
