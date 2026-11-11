import { apiClient } from '@/shared/api/apiClient';
import { mapCursorPage, type CursorPageDTO } from '@/shared/api/pagination';

import type { CursorPage, ListMessagesOptions, SupervisedConversation, SupervisedMessage } from '../types';

// Todas las rutas exigen tutela PRIMARY o SECONDARY vigente sobre ESE hijo y
// responden con Cache-Control: no-store. Detrás del flag
// M45_SUPERVISION_API_ENABLED (ver errors.ts para cómo responde apagado).
const SUPERVISION_BASE = '/v1/messaging/supervision/children';

interface ConversationDTO {
  id: string;
  conversation_type: string;
  counterpart_alias: string;
  created_at: string;
  last_message_at: string | null;
}

interface MessageDTO {
  id: string;
  conversation_id: string;
  sequence: number;
  sender_id: string;
  body: string;
  created_at: string;
  cursor: string;
}

function mapConversation(dto: ConversationDTO): SupervisedConversation {
  return {
    id: dto.id,
    conversationType: dto.conversation_type,
    counterpartAlias: dto.counterpart_alias,
    createdAt: dto.created_at,
    lastMessageAt: dto.last_message_at,
  };
}

function mapMessage(dto: MessageDTO): SupervisedMessage {
  return {
    id: dto.id,
    conversationId: dto.conversation_id,
    sequence: dto.sequence,
    senderId: dto.sender_id,
    body: dto.body,
    createdAt: dto.created_at,
    cursor: dto.cursor,
  };
}

export const supervisionService = {
  // Más recientes primero. Un cursor vale solo para el hijo con el que se
  // obtuvo: al cambiar de hijo se empieza de cero.
  listConversations: async (childId: string, cursor?: string): Promise<CursorPage<SupervisedConversation>> => {
    const query = cursor ? `?cursor=${encodeURIComponent(cursor)}` : '';
    const dto = await apiClient.get<CursorPageDTO<ConversationDTO>>(
      `${SUPERVISION_BASE}/${childId}/conversations/${query}`
    );
    return mapCursorPage(dto, mapConversation);
  },

  // Sin query: el backend rechaza parámetros desconocidos con 400.
  getConversation: async (childId: string, conversationId: string): Promise<SupervisedConversation> =>
    mapConversation(
      await apiClient.get<ConversationDTO>(`${SUPERVISION_BASE}/${childId}/conversations/${conversationId}/`)
    ),

  // Sin opciones devuelve lo más reciente (de más viejo a más nuevo dentro de
  // la página). `before` y `after` son excluyentes.
  listMessages: async (
    childId: string,
    conversationId: string,
    options: ListMessagesOptions = {}
  ): Promise<CursorPage<SupervisedMessage>> => {
    const params = new URLSearchParams();
    if (options.before) params.set('before', options.before);
    if (options.after) params.set('after', options.after);
    if (options.limit) params.set('limit', String(options.limit));
    const query = params.toString();
    const dto = await apiClient.get<CursorPageDTO<MessageDTO>>(
      `${SUPERVISION_BASE}/${childId}/conversations/${conversationId}/messages/${query ? `?${query}` : ''}`
    );
    return mapCursorPage(dto, mapMessage);
  },
};
