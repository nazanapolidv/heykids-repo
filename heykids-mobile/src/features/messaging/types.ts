// MOCK / PROPUESTA — el módulo `messaging` todavía no existe en el backend
// (M1 solo cubrió `accounts`). Basado en v1.docx, NO es un contrato
// confirmado. El modelo usa Conversation + Participants en vez de
// sender/receiver directo, para soportar grupos más adelante sin rediseñar.
// MVP Core: solo DIRECT + TEXT; IMAGE/AUDIO y GROUP quedan preparados en el
// tipo pero son stretch/post-MVP.

export type ConversationType = 'DIRECT' | 'GROUP';

export interface Conversation {
  id: string;
  type: ConversationType;
  createdAt: string;
}

export type MessageType = 'TEXT' | 'IMAGE' | 'AUDIO';

export type MessageStatus = 'PENDING' | 'SENT' | 'BLOCKED' | 'DELETED';

export interface Message {
  id: string;
  conversationId: string;
  senderId: string;
  type: MessageType;
  status: MessageStatus;
  textContent?: string;
  createdAt: string;
  sentAt?: string;
}
