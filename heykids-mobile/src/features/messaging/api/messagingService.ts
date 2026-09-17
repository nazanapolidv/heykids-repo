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

interface ListMessagesOptions {
  before?: string;
  after?: string;
  limit?: number;
}

export const messagingService = {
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

    return apiClient
      .get<CursorPageDTO<MessageDTO>>(`/v1/messaging/conversations/${conversationId}/messages/${query ? `?${query}` : ''}`)
      .then((dto) => mapPage(dto, mapMessage));
  },

  sendMessage: (conversationId: string, body: string) =>
    apiClient
      .post<MessageDTO>(`/v1/messaging/conversations/${conversationId}/messages/`, {
        body,
        client_message_id: Crypto.randomUUID(),
      })
      .then(mapMessage),
};
