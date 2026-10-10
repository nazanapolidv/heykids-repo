import * as Crypto from 'expo-crypto';

import { apiClient } from '@/shared/api/apiClient';
import type { ConversationSummary, CursorPage, MessageItem } from '../types';

// Base real: /api/v1/messaging/. Todo IsChild (M4 §1: solo CHILD↔CHILD).
// El envío/lectura es HTTP; WebSocket (docs/m4-messaging.md §12-17) queda
// para una segunda etapa — acá refrescamos por polling.

interface ConversationDTO {
  id: string;
  counterpart_alias: string;
  communication_enabled: boolean;
  created_at: string;
  last_message_at: string | null;
}

interface MessageDTO {
  id: string;
  conversation_id: string;
  sequence: number;
  body: string;
  sent_by_me: boolean;
  client_message_id: string | null;
  created_at: string;
  cursor: string;
}

interface CursorPageDTO<T> {
  results: T[];
  next_cursor: string | null;
  has_more: boolean;
}

function mapConversation(dto: ConversationDTO): ConversationSummary {
  return {
    id: dto.id,
    counterpartAlias: dto.counterpart_alias,
    communicationEnabled: dto.communication_enabled,
    createdAt: dto.created_at,
    lastMessageAt: dto.last_message_at,
  };
}

function mapMessage(dto: MessageDTO): MessageItem {
  return {
    id: dto.id,
    conversationId: dto.conversation_id,
    sequence: dto.sequence,
    body: dto.body,
    sentByMe: dto.sent_by_me,
    clientMessageId: dto.client_message_id,
    createdAt: dto.created_at,
    cursor: dto.cursor,
  };
}

function mapPage<Dto, T>(dto: CursorPageDTO<Dto>, mapItem: (item: Dto) => T): CursorPage<T> {
  return { results: dto.results.map(mapItem), nextCursor: dto.next_cursor, hasMore: dto.has_more };
}

// CHILD↔CHILD vive en /conversations/; CHILD↔tutor (M4.5) en /adult-conversations/.
// Los mensajes de ambos tienen el mismo DTO y el mismo paginado por cursor.
export type ConversationChannel = 'child' | 'adult';

const MESSAGES_BASE: Record<ConversationChannel, string> = {
  child: '/v1/messaging/conversations',
  adult: '/v1/messaging/adult-conversations',
};

interface AdultConversationRefDTO {
  id: string;
  conversation_type: 'CHILD_ADULT';
  created_at: string;
}

interface ListMessagesOptions {
  before?: string;
  after?: string;
  limit?: number;
  channel?: ConversationChannel;
}

export const messagingService = {
  // Necesita el adult_id del tutor: hoy el Hijo no tiene cómo obtenerlo
  // (pendiente un endpoint tipo adult-counterparts del lado de Messaging).
  resolveAdultConversation: (adultId: string) =>
    apiClient
      .post<AdultConversationRefDTO>('/v1/messaging/adult-conversations/resolve/', { adult_id: adultId })
      .then((dto) => ({ id: dto.id, createdAt: dto.created_at })),

  resolveConversation: (relationshipId: string) =>
    apiClient
      .post<ConversationDTO>('/v1/messaging/conversations/resolve/', { relationship_id: relationshipId })
      .then(mapConversation),

  listConversations: (cursor?: string) =>
    apiClient
      .get<CursorPageDTO<ConversationDTO>>(
        `/v1/messaging/conversations/${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ''}`
      )
      .then((dto) => mapPage(dto, mapConversation)),

  getConversation: (conversationId: string) =>
    apiClient.get<ConversationDTO>(`/v1/messaging/conversations/${conversationId}/`).then(mapConversation),

  listMessages: (conversationId: string, options: ListMessagesOptions = {}) => {
    const params = new URLSearchParams();
    if (options.before) params.set('before', options.before);
    if (options.after) params.set('after', options.after);
    if (options.limit) params.set('limit', String(options.limit));
    const query = params.toString();

    const base = MESSAGES_BASE[options.channel ?? 'child'];

    return apiClient
      .get<CursorPageDTO<MessageDTO>>(`${base}/${conversationId}/messages/${query ? `?${query}` : ''}`)
      .then((dto) => mapPage(dto, mapMessage));
  },

  sendMessage: (conversationId: string, body: string, channel: ConversationChannel = 'child') =>
    apiClient
      .post<MessageDTO>(`${MESSAGES_BASE[channel]}/${conversationId}/messages/`, {
        body,
        client_message_id: Crypto.randomUUID(),
      })
      .then(mapMessage),
};
